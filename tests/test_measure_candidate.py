"""Prototype-spec §5 light delivery tests for measure_candidate.

Default off, value validation, unimplemented-candidate refusal gate,
mtls-tcp baseline measurement record (sanitized, daemon-merged
counters), and off-behaviour unchanged. All transfers here are
SIMULATION on loopback and claim no P2-A physical cell.
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.store import Store  # noqa: E402
from sim_harness import Device, SimulatedPair, blake3_of  # noqa: E402
from core.identity import create_identity  # noqa: E402


class TestMeasureCandidateFlag(unittest.TestCase):
    def test_1_new_store_defaults_off(self):
        d = tempfile.mkdtemp(prefix="wasl-test-flag-", dir="/tmp/opencode")
        try:
            store = Store(Path(d) / "dev")
            try:
                self.assertEqual(store.get_setting("measure_candidate"), "off")
            finally:
                store.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_2_set_read_values_and_invalid_rejected(self):
        root = Path(tempfile.mkdtemp(prefix="wasl-test-flag-", dir="/tmp/opencode"))
        dev = Device(root, "A")
        create_identity(dev.data_dir, "DeviceA")
        try:
            dev.start()
            self.assertEqual(dev.status()["measure_candidate"], "off")
            for value in ("mtls-tcp", "quinn", "iroh", "off"):
                r = dev.call("set_measure_candidate", {"value": value})
                self.assertTrue(r.get("ok"), r)
                self.assertEqual(r["measure_candidate"], value)
                self.assertEqual(dev.status()["measure_candidate"], value)
            bad = dev.call("set_measure_candidate", {"value": "bogus"})
            self.assertFalse(bad.get("ok"))
            self.assertEqual(bad.get("measure_candidate"), "off")
            self.assertEqual(dev.status()["measure_candidate"], "off")
        finally:
            dev.stop(kill=True)
            shutil.rmtree(root, ignore_errors=True)


class TestMeasureCandidateGate(unittest.TestCase):
    def test_3_quinn_refused_then_off_completes_same_job(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            r = sim.a.call("set_measure_candidate", {"value": "quinn"})
            self.assertTrue(r.get("ok"), r)
            src = sim.write_src("gate.bin", 32 * 1024, seed=101)
            job_id = sim.send(src)
            job = sim.a.wait_job(job_id, {"Waiting"}, timeout=30)
            self.assertEqual(job["reason"], "candidate_not_implemented")
            events = {e["event"] for e in sim.a.db(
                "SELECT event FROM job_events WHERE job_id=?", (job_id,))}
            self.assertIn("measure_refused", events)
            self.assertFalse((sim.dest_dir() / "gate.bin").exists(),
                             "refused candidate must not complete as mTLS")
            self.assertTrue(sim.a.call("ping").get("ok"), "daemon stays alive")
            sim.a.call("set_measure_candidate", {"value": "off"})
            sim.a.wait_job(job_id, {"Completed"}, timeout=60)
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "gate.bin"))

    def test_6_off_job_has_no_measure_events(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            self.assertEqual(sim.a.status()["measure_candidate"], "off")
            src = sim.write_src("plain.bin", 32 * 1024, seed=103)
            job_id = sim.send(src)
            sim.a.wait_job(job_id, {"Completed"}, timeout=60)
            events = {e["event"] for e in sim.a.db(
                "SELECT event FROM job_events WHERE job_id=?", (job_id,))}
            self.assertFalse({e for e in events if e.startswith("measure_")},
                             events)


class TestMeasureRecord(unittest.TestCase):
    def test_4_mtls_tcp_record_and_5_sanitization(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b, size=16384)
            sim.a.call("set_measure_candidate", {"value": "mtls-tcp"})
            try:
                src = sim.write_src("measured.bin", 64 * 1024, seed=107)
                job_id = sim.send(src)
                sim.a.wait_job(job_id, {"Completed"}, timeout=60)
                clean = {
                    "job_id": job_id, "cell": "SIM-01", "model": "simulation",
                    "oem": "none", "os_build": "sim", "wasl_commit": "test",
                    "scenario": "M1", "run": 1, "candidate": "mtls-tcp",
                    "candidate_implemented": False,
                    "network": {"ap": "sim", "band": "sim", "rtt_ms": 1,
                                "nat_case": "same"},
                    "verdict": "MEASURED_SIMULATION",
                    "cpu_pct": 1.0, "cpu_source": "simulation",
                    "ram_peak": 1024, "ram_source": "simulation",
                }
                r = sim.a.call("measure_record", {"record": clean})
                self.assertTrue(r.get("ok"), r)
                rec = r["measure_record"]
                self.assertTrue(rec["candidate_implemented"],
                                "daemon forces implemented=true for mtls-tcp")
                self.assertEqual(rec["transport_baseline"], "mTLS/TCP")
                self.assertEqual(rec["bytes_total"], 64 * 1024)
                self.assertEqual(rec["segments_verified"], 4)
                self.assertEqual(rec["resent_verified"], 0)
                self.assertGreaterEqual(rec["segments_sent_total"], 4)
                # Forbidden field: peer fingerprint key -> whole record rejected.
                bad = dict(clean, peer_fp="ab" * 32)
                r2 = sim.a.call("measure_record", {"record": bad})
                self.assertFalse(r2.get("ok"))
                self.assertEqual(r2.get("error"), "measure_record_forbidden_field")
                # Unknown field rejected too.
                r3 = sim.a.call("measure_record",
                                {"record": dict(clean, bogus_field=1)})
                self.assertFalse(r3.get("ok"))
                self.assertEqual(r3.get("error"), "measure_record_unknown_field")
                events = {e["event"] for e in sim.a.db(
                    "SELECT event FROM job_events WHERE job_id=?", (job_id,))}
                self.assertIn("measure_record", events)
                self.assertIn("measure_record_rejected", events)
            finally:
                sim.a.call("set_measure_candidate", {"value": "off"})

    def test_7_record_completeness_gates(self):
        # RA-3/F1: daemon path enforces section-4 completeness with
        # incomplete_measure_fields; incomplete records never stored.
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b, size=16384)
            src = sim.write_src("complete.bin", 32 * 1024, seed=109)
            job_id = sim.send(src)
            sim.a.wait_job(job_id, {"Completed"}, timeout=60)
            base = {"job_id": job_id, "cell": "SIM-01",
                    "candidate": "mtls-tcp", "run": 1}
            # M2 without kill_proof, and with done==total: rejected.
            for rec in (dict(base, scenario="M2"),
                        dict(base, scenario="M2", kill_proof={
                            "done_bytes_at_kill": 100, "total_bytes": 100})):
                r = sim.a.call("measure_record", {"record": rec})
                self.assertFalse(r.get("ok"), r)
                self.assertEqual(r.get("error"), "measure_record_incomplete_measure_fields")
                self.assertEqual(r.get("field"), "kill_proof")
            # M1 missing ram_source: rejected naming the field.
            r = sim.a.call("measure_record", {"record": dict(
                base, scenario="M1", cpu_pct=1.0, cpu_source="sim",
                ram_peak=1024)})
            self.assertFalse(r.get("ok"), r)
            self.assertEqual(r.get("error"), "measure_record_incomplete_measure_fields")
            self.assertEqual(r.get("field"), "ram_source")
            # Complete M2 and M1 records stored.
            r = sim.a.call("measure_record", {"record": dict(
                base, scenario="M2", kill_proof={
                    "done_bytes_at_kill": 50, "total_bytes": 100})})
            self.assertTrue(r.get("ok"), r)
            r = sim.a.call("measure_record", {"record": dict(
                base, scenario="M1", cpu_pct=1.0, cpu_source="sim",
                ram_peak=1024, ram_source="sim")})
            self.assertTrue(r.get("ok"), r)
            self.assertEqual(sim.a.status()["measure_candidate"], "off")


if __name__ == "__main__":
    unittest.main()
