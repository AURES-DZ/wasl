"""REP-1..3 acceptance (light): schema/allowlist fields, per-tool
switches, payload cap + TTL drop, Zero-Cloud zero egress, and file
jobs never blocked by pending telemetry. All SIMULATION loopback;
Phone-schema conformance value is the payload banner produced here.
"""
import json
import shutil
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import telemetry as telem  # noqa: E402
from core.store import Store  # noqa: E402
from core.identity import create_identity  # noqa: E402
from sim_harness import Device, SimulatedPair, blake3_of  # noqa: E402

RECORD_KEYS = {
    "tool", "taskType", "outcome", "startedAt", "task_ref", "dedupe_fingerprint",
    "job_kind", "policy", "priority", "state_class", "attempts",
    "duration_ms", "duration_bucket", "size_bucket", "chunk_bucket",
    "error_signature", "progress_bucket",
}
V1_KEYS = {
    "v", "toolId", "projectId", "taskType", "startedAt", "durationMs",
    "outcome", "errorCode", "errorSignature", "queueDepth", "version", "seq",
}


def fake_manifest(job_id, name):
    segs = [{"idx": 0, "offset": 0, "length": 50, "blake3": "0" * 64}]
    return {"version": 1, "kind": "files", "job_id": job_id,
            "files": [{"rel_path": name, "src_path": "/nonexistent/" + name,
                       "size": 50, "whole_blake3": "1" * 64, "segments": segs}]}


class TestAggregateUnit(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="wasl-test-rep-", dir="/tmp/opencode")
        self.store = Store(Path(self.dir) / "dev")
        self.store.set_setting("zero_cloud", "0")  # enable sender for aggregation

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _job(self, jid, name, state="Completed", reason=""):
        job = self.store.create_job(
            job_id=jid, role="outbound", peer_fp="peer-secret-fp-value",
            peer_device_id="peer-device-secret", policy="when_available",
            priority="normal", manifest=fake_manifest(jid, name),
            segment_size=50, manual_approved=1)
        self.store.update_job(jid, state=state, reason=reason)
        return job

    def test_aggregate_allowlist_excludes_sensitive(self):
        self._job("j-ok", "REP_SENTINEL_NAME.bin")
        self._job("j-fail", "other.bin", state="Failed", reason="connection_lost")
        self._job("j-sec", "sec.bin", state="AbandonedSecurity",
                  reason="peer_revoked")
        # Security-rejected (REP-1): excluded as record AND signature,
        # including the segment_nack:revoked relabelling trap.
        self._job("j-secrej1", "SEC_SENTINEL_A.bin", state="Failed",
                  reason="hello_rejected:revoked")
        self._job("j-secrej2", "SEC_SENTINEL_B.bin", state="Failed",
                  reason="segment_nack:revoked")
        self.store.log_discovery("j-ok", "lan", "revoked_rejected", "")
        self.store.log_network("out", "127.0.0.1", 1, "lan", "revoked_rejected")
        payload = telem.aggregate(self.store, now=time.time())
        text = json.dumps(payload)
        self.assertNotIn("REP_SENTINEL_NAME", text)
        self.assertNotIn("SEC_SENTINEL", text)
        self.assertNotIn("security_rejected", text)
        self.assertNotIn("revoked", text)
        self.assertNotIn("peer-secret-fp-value", text)
        self.assertNotIn("peer-device-secret", text)
        for counter in (payload["discovery_counters"]
                        + payload["network_counters"]):
            self.assertNotEqual(counter["result_class"], "security_rejected")
        records = payload["tools"]["transfer"]["records"]
        self.assertEqual(len(records), 2, "security-abandoned job excluded")
        for rec in records:
            self.assertTrue(set(rec) <= RECORD_KEYS, set(rec) - RECORD_KEYS)
            self.assertEqual(len(rec["dedupe_fingerprint"]), 32)
            self.assertIn(rec["taskType"], telem.TASK_TYPES)
            self.assertIn(rec["outcome"], telem.OUTCOMES)
            self.assertIsInstance(rec["startedAt"], int)
            self.assertLessEqual(rec["startedAt"],
                                 payload["generated_at"] + telem.CLOCK_SKEW_TOLERANCE_S)
            self.assertIsInstance(rec["duration_ms"], int)
            self.assertGreaterEqual(rec["duration_ms"], 0)
            self.assertLessEqual(rec["duration_ms"], telem.DURATION_MS_MAX)
        self.assertNotIn("clock_skew_tolerance_s", payload)
        self.assertEqual(telem.TASK_TYPES,
                         ("build", "test", "deploy", "runtime", "sync", "other"))
        self.assertEqual(telem.OUTCOMES, ("ok", "fail", "timeout"))
        self.assertEqual(telem.PAYLOAD_CAP_BYTES, 4096)
        self.assertEqual(telem.validate_payload(payload), [])
        tampered = json.loads(json.dumps(payload))
        tampered["tools"]["transfer"]["records"][0]["outcome"] = "completed"
        self.assertTrue(any("bad_outcome" in e
                            for e in telem.validate_payload(tampered)))
        sigs = {r["error_signature"] for r in records}
        self.assertIn("transport_interrupted", sigs)
        self.assertEqual(payload["schema"], "wasl-telemetry/1")
        self.assertEqual(payload["tools"]["sync"]["records"], [])
        self.assertEqual(payload["tools"]["git"]["records"], [])

    def test_payload_cap_truncates(self):
        for i in range(300):
            self._job(f"j{i}", f"f{i}.bin")
        payload = telem.aggregate(self.store, now=time.time())
        self.assertLessEqual(len(telem.payload_bytes(payload)),
                             telem.PAYLOAD_CAP_BYTES)
        self.assertTrue(payload["truncated"])
        self.assertGreater(payload["dropped_records"], 0)

    def test_storage_full_conflict_counted_not_emitted(self):
        # F1 ruling: resting states are header counters only, never
        # records (no central outcome exists for them).
        self._job("j-ok2", "ok2.bin")
        self._job("j-full", "full.bin", state="StorageFull",
                  reason="destination_storage_full")
        self._job("j-conf", "conf.bin", state="Conflict",
                  reason="destination_conflict")
        payload = telem.aggregate(self.store, now=time.time())
        self.assertEqual(payload["pending_storage_full"], 1)
        self.assertEqual(payload["pending_conflict"], 1)
        records = payload["tools"]["transfer"]["records"]
        self.assertEqual(len(records), 1)
        sigs = {r["error_signature"] for r in records}
        self.assertNotIn("storage_full", sigs)
        self.assertNotIn("conflict", sigs)

    def test_v1_reports_literal_fields_ms_and_seq(self):
        self._job("j-v1ok", "v1.bin")
        self._job("j-v1fail", "v1f.bin", state="Failed",
                  reason="connection_lost")
        payload = telem.aggregate(self.store, now=time.time())
        reports = telem.emit_v1_reports(payload, self.store)
        self.assertEqual(len(reports), 2)
        self.assertEqual([r["seq"] for r in reports], [1, 2])
        for rep in reports:
            self.assertEqual(set(rep), V1_KEYS)
            self.assertEqual(rep["v"], 1)
            self.assertEqual(rep["toolId"], "wasl")
            self.assertEqual(rep["projectId"], "wasl")
            self.assertEqual(rep["taskType"], "runtime")
            self.assertIn(rep["outcome"], telem.OUTCOMES)
            self.assertIsInstance(rep["startedAt"], int)
            self.assertLessEqual(
                rep["startedAt"],
                payload["generated_at"] * 1000 + telem.CLOCK_SKEW_TOLERANCE_MS)
            self.assertIsInstance(rep["durationMs"], int)
            self.assertGreaterEqual(rep["durationMs"], 0)
            self.assertLessEqual(rep["durationMs"], telem.DURATION_MS_MAX)
            # Central schema: errorCode = raw error, errorSignature = SHA-256 fingerprint
            self.assertIsInstance(rep["errorCode"], str)
            self.assertLessEqual(len(rep["errorCode"]), 64)
            self.assertIsInstance(rep["errorSignature"], str)
            # For non-"none" errors, errorSignature should be 64-char hex
            if rep["errorCode"] and rep["errorCode"] != "none":
                self.assertEqual(len(rep["errorSignature"]), 64)
                self.assertTrue(all(c in "0123456789abcdef" for c in rep["errorSignature"]))
            self.assertEqual(rep["queueDepth"], payload["queue_depth"])
            self.assertEqual(rep["version"], "0.1")
            self.assertNotIn("clock_skew_tolerance_s", rep)
        self.assertEqual(
            telem.validate_v1_reports(reports, payload["generated_at"]), [])
        merged = dict(payload, v1_reports=reports)
        self.assertEqual(telem.validate_payload(merged), [])
        self.assertEqual(self.store.get_setting("telemetry_seq"), "2")

    def test_v1_seq_survives_reopen_and_continues(self):
        self._job("j-seq1", "seq.bin")
        payload = telem.aggregate(self.store, now=time.time())
        first = telem.emit_v1_reports(payload, self.store)
        self.assertEqual([r["seq"] for r in first], [1])
        self.store.close()
        self.store = Store(Path(self.dir) / "dev")
        second = telem.emit_v1_reports(payload, self.store)
        self.assertEqual([r["seq"] for r in second], [2])
        self.assertEqual(
            telem.validate_v1_reports(first + second,
                                      payload["generated_at"]), [])

    def test_v1_validation_rejects_tampering(self):
        self._job("j-tamp", "tamp.bin")
        payload = telem.aggregate(self.store, now=time.time())
        good = telem.emit_v1_reports(payload, self.store)
        gen = payload["generated_at"]

        def errors(mutate):
            reps = json.loads(json.dumps(good))
            mutate(reps)
            return telem.validate_v1_reports(reps, gen)

        self.assertTrue(any("seq" in e for e in
                            errors(lambda r: r.append(dict(r[0])))))
        self.assertTrue(any("unknown" in e for e in
                            errors(lambda r: r[0].update(bogus_field=1))))
        self.assertTrue(any("missing" in e for e in
                            errors(lambda r: r[0].pop("outcome"))))
        self.assertTrue(any("startedAt_future_skew" in e for e in errors(
            lambda r: r[0].update(startedAt=gen * 1000 + 300001))))
        self.assertTrue(any("bad_outcome" in e for e in
                            errors(lambda r: r[0].update(outcome="completed"))))
        self.assertTrue(any("bad_taskType" in e for e in
                            errors(lambda r: r[0].update(taskType="transfer"))))
        self.assertTrue(any("durationMs_out_of_range" in e for e in errors(
            lambda r: r[0].update(durationMs=telem.DURATION_MS_MAX + 1))))
        self.assertTrue(any("unknown" in e and "clock_skew_tolerance_s" in e
                            for e in errors(
                                lambda r: r[0].update(
                                    clock_skew_tolerance_s=300))))

    def test_v1_seq_corrupt_fails_closed(self):
        # Binding defect 1 (verdict on d538649): a corrupt/negative
        # telemetry_seq high-water mark must fail closed — no emission,
        # no overwrite — never silently restart seq at 1.
        self._job("j-corrupt", "corrupt.bin")
        payload = telem.aggregate(self.store, now=time.time())
        for bad in ("bogus", "-3", "1.5"):
            self.store.set_setting("telemetry_seq", bad)
            with self.assertRaises(ValueError):
                telem.emit_v1_reports(payload, self.store)
            self.assertEqual(self.store.get_setting("telemetry_seq"), bad,
                             "corrupt mark must not be overwritten")
        self.store.set_setting("telemetry_seq", "0")
        reports = telem.emit_v1_reports(payload, self.store)
        self.assertEqual([r["seq"] for r in reports], [1])

    def test_pending_counters_ignore_window_age(self):
        # Binding defect 2 (verdict on d538649): pending counters are a
        # current snapshot like queue_depth, not window-clipped; the
        # security exclusion still applies before counting, and
        # records remain window-filtered.
        now = time.time()
        old = now - 7 * 86400
        self._job("j-recent", "recent.bin")
        self._job("j-oldfull", "oldfull.bin", state="StorageFull",
                  reason="destination_storage_full")
        self._job("j-oldconf", "oldconf.bin", state="Conflict",
                  reason="destination_conflict")
        self._job("j-oldok", "oldok.bin")
        self._job("j-oldsecrej", "oldsec.bin", state="StorageFull",
                  reason="hello_rejected:revoked")
        for jid in ("j-oldfull", "j-oldconf", "j-oldok", "j-oldsecrej"):
            self.store.conn.execute(
                "UPDATE jobs SET created_at=?, updated_at=? WHERE job_id=?",
                (old, old, jid))
        payload = telem.aggregate(self.store, now=now)
        self.assertEqual(payload["pending_storage_full"], 1)
        self.assertEqual(payload["pending_conflict"], 1)
        records = payload["tools"]["transfer"]["records"]
        self.assertEqual(len(records), 1, "records remain window-filtered")


class TestTelemetryDaemon(unittest.TestCase):
    def _listener(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(4)
        return s, s.getsockname()[1]

    def _expect_no_connection(self, listener):
        listener.settimeout(1.0)
        with self.assertRaises(socket.timeout):
            listener.accept()

    def test_zero_cloud_and_switches_gate_egress(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            listener, port = self._listener()
            try:
                src = sim.write_src("REP_SENTINEL.bin", 32 * 1024, seed=201)
                job_id = sim.send(src)
                sim.a.wait_job(job_id, {"Completed"}, timeout=60)
                addr = f"127.0.0.1:{port}"
                sim.a.call("set_telemetry", {"addr": addr})
                # Phase 1: Zero-Cloud (default on) overrides everything.
                r = sim.a.call("telemetry_export_now", {})
                self.assertFalse(r["result"]["sent"])
                self.assertEqual(r["result"]["reason"], "zero_cloud_disabled")
                self._expect_no_connection(listener)
                # Phase 2: every tool switch off FIRST (while Zero-Cloud
                # still on, so the background scheduler cannot race an
                # export), then Zero-Cloud off.
                for tool in ("transfer", "sync", "git"):
                    sim.a.call("set_diagnostics", {"tool": tool, "value": False})
                sim.a.call("set_zero_cloud", {"enabled": False})
                r = sim.a.call("telemetry_export_now", {})
                self.assertEqual(r["result"]["reason"], "diagnostics_keys_off")
                self._expect_no_connection(listener)
                # Phase 3: transfer switch on -> scheduled export over the
                # persistent queue reaches the configured loopback addr.
                # Either the control-triggered pass or the background
                # scheduler pass may perform the single send (serialized
                # by the telemetry lock + last-export marker); accept the
                # one connection either way and require no second one.
                sim.a.call("set_diagnostics", {"tool": "transfer", "value": True})
                r = sim.a.call("telemetry_export_now", {})
                listener.settimeout(15)
                conn, _ = listener.accept()
                data = b""
                while not data.endswith(b"\n"):
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                conn.close()
                self.assertLessEqual(len(data), telem.PAYLOAD_CAP_BYTES + 1)
                payload = json.loads(data.decode())
                self.assertEqual(payload["schema"], "wasl-telemetry/1")
                self.assertNotIn("REP_SENTINEL", data.decode())
                self.assertNotIn("security_rejected", data.decode())
                self.assertNotIn("revoked", data.decode())
                recs = payload["tools"]["transfer"]["records"]
                self.assertTrue(any(rec["progress_bucket"] == "complete"
                                    for rec in recs), recs)
                # Phase 4: Zero-Cloud back on -> no further egress.
                sim.a.call("set_zero_cloud", {"enabled": True})
                # force interval due by clearing last-export marker
                sim.a.call("set_telemetry", {"addr": addr})
                r = sim.a.call("telemetry_export_now", {})
                self.assertEqual(r["result"]["reason"], "zero_cloud_disabled")
                self._expect_no_connection(listener)
            finally:
                listener.close()

    def test_ttl_drop_and_file_job_not_blocked(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            sim.a.call("set_zero_cloud", {"enabled": False})
            # Aggregator addr points at a closed loopback port: sends fail
            # and the export stays pending Interrupted (never blocks files).
            dead_port = self._listener()
            dead_port[0].close()
            sim.a.call("set_telemetry", {
                "addr": f"127.0.0.1:{dead_port[1]}", "ttl_hours": 0.001,
                "policy": "wifi_only", "interval_hours": 0})
            sim.a.call("set_env", {"network_kind": "cellular"})
            r = sim.a.call("telemetry_export_now", {})
            self.assertEqual(r["result"]["reason"],
                             "wifi_only_network_unavailable")
            pending = [j for j in sim.a.status()["jobs"] if j["role"] == "telemetry"]
            self.assertTrue(pending)
            self.assertEqual(pending[0]["state"], "Waiting")
            # File transfer completes despite the pending telemetry job.
            src = sim.write_src("filefirst.bin", 32 * 1024, seed=203)
            job_id = sim.send(src)
            sim.a.wait_job(job_id, {"Completed"}, timeout=60)
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "filefirst.bin"))
            # TTL=3.6s: passes after expiry drop the export securely.
            sim.a.call("set_env", {"network_kind": "lan"})
            job = None
            deadline = time.time() + 25
            while time.time() < deadline:
                sim.a.call("telemetry_export_now", {})
                job = sim.a.job(pending[0]["job_id"])
                if job["state"] == "Cancelled":
                    break
                time.sleep(0.5)
            self.assertEqual(job["state"], "Cancelled")
            self.assertEqual(job["reason"], "telemetry_ttl_expired")
            self.assertEqual(sim.a.db(
                "SELECT COUNT(*) n FROM manifests WHERE manifest_hash=?",
                (pending[0]["manifest_hash"],))[0]["n"], 0)

    def test_set_telemetry_hardening_rejects_without_state_change(self):
        # RA-4: invalid numbers/address are rejected and NO setting
        # changes (validated before storing anything).
        root = Path(tempfile.mkdtemp(prefix="wasl-test-hard-", dir="/tmp/opencode"))
        dev = Device(root, "A")
        create_identity(dev.data_dir, "DeviceA")
        keys = ("telemetry_addr", "telemetry_ttl_hours",
                "telemetry_window_hours", "telemetry_interval_hours",
                "telemetry_policy")

        def snapshot():
            return {k: dev.db(
                "SELECT value v FROM settings WHERE key=?", (k,))[0]["v"]
                for k in keys}

        try:
            dev.start()
            r = dev.call("set_telemetry", {
                "addr": "127.0.0.1:9999", "ttl_hours": 12,
                "window_hours": 6, "interval_hours": 2,
                "policy": "when_available"})
            self.assertTrue(r.get("ok"), r)
            before = snapshot()
            self.assertEqual(before["telemetry_addr"], "127.0.0.1:9999")
            bad_calls = (
                ({"addr": "noport"}, "invalid_telemetry_addr"),
                ({"addr": "127.0.0.1:0"}, "invalid_telemetry_addr"),
                ({"addr": "127.0.0.1:65536"}, "invalid_telemetry_addr"),
                ({"addr": ":9999"}, "invalid_telemetry_addr"),
                ({"addr": "has space:9999"}, "invalid_telemetry_addr"),
                ({"ttl_hours": -1}, "invalid_telemetry_number"),
                ({"window_hours": "abc"}, "invalid_telemetry_number"),
                ({"interval_hours": True}, "invalid_telemetry_number"),
                # Mixed valid+invalid: nothing at all is stored.
                ({"addr": "127.0.0.1:10000", "ttl_hours": -5},
                 "invalid_telemetry_number"),
            )
            for args, err in bad_calls:
                r = dev.call("set_telemetry", args)
                self.assertFalse(r.get("ok"), args)
                self.assertEqual(r.get("error"), err, args)
                self.assertEqual(snapshot(), before, args)
        finally:
            dev.stop(kill=True)
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
