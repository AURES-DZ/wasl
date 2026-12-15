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
from sim_harness import SimulatedPair, blake3_of  # noqa: E402

RECORD_KEYS = {
    "tool", "taskType", "outcome", "startedAt", "task_ref", "dedupe_fingerprint",
    "job_kind", "policy", "priority", "state_class", "attempts",
    "duration_bucket", "size_bucket", "chunk_bucket", "error_signature",
    "progress_bucket",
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


if __name__ == "__main__":
    unittest.main()
