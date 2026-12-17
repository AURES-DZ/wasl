"""Light unit tests for scripts/p2a_record.py (no daemons, no builds)."""
import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.store import Store  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "p2a_record", Path(__file__).resolve().parent.parent / "scripts" / "p2a_record.py")
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def fake_manifest(job_id):
    segs = [{"idx": i, "offset": i * 50, "length": 50, "blake3": "0" * 64}
            for i in range(2)]
    return {"version": 1, "kind": "files", "job_id": job_id,
            "files": [{"rel_path": "x.bin", "src_path": "/nonexistent/x.bin",
                       "size": 100, "whole_blake3": "1" * 64, "segments": segs}]}


class TestP2ARecordScript(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="wasl-test-rec-", dir="/tmp/opencode")
        self.store = Store(Path(self.dir) / "dev")
        self.store.create_job(job_id="j1", role="outbound", peer_fp="fp",
                              peer_device_id="dev", policy="when_available",
                              priority="normal", manifest=fake_manifest("j1"),
                              segment_size=50, manual_approved=1)
        self.store.log_event("j1", "segment_sent", "0:0")
        self.store.log_event("j1", "segment_sent", "0:0")  # resent verified
        self.store.log_event("j1", "segment_sent", "0:1")
        self.store.store_manifest(fake_manifest("j1"))
        self.store.mark_chunk_verified("j1", 0, 0)
        self.store.mark_chunk_verified("j1", 0, 1)

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_counters_merged_from_db(self):
        counters = mod.counters_from_db(str(self.store.db_path), "j1")
        self.assertEqual(counters["bytes_total"], 100)
        self.assertEqual(counters["segments_sent_total"], 3)
        self.assertEqual(counters["segments_verified"], 2)
        self.assertEqual(counters["resent_verified"], 1)

    def test_build_record_forces_baseline_and_implemented(self):
        rec = mod.build_record(
            {"cell": "LAB-AND-01", "scenario": "M1", "run": 1,
             "candidate": "mtls-tcp", "candidate_implemented": False,
             "transport_baseline": "forged",
             "cpu_pct": 1.0, "cpu_source": "sim",
             "ram_peak": 1024, "ram_source": "sim"},
            {"bytes_total": 100})
        self.assertTrue(rec["candidate_implemented"])
        self.assertEqual(rec["transport_baseline"], "mTLS/TCP")
        self.assertEqual(rec["verdict"], "NOT VERIFIED")

    def test_forbidden_and_unknown_rejected(self):
        with self.assertRaises(mod.RecordRejected) as cm:
            mod.build_record({"cell": "X", "peer_fp": "ab" * 32})
        self.assertEqual(cm.exception.field, "peer_fp")
        with self.assertRaises(mod.RecordRejected) as cm:
            mod.build_record({"cell": "X", "src_path": "/tmp/x"})
        self.assertEqual(cm.exception.field, "src_path")
        with self.assertRaises(mod.RecordRejected) as cm:
            mod.build_record({"cell": "X", "bogus_field": 1})
        self.assertEqual(cm.exception.kind, "measure_record_unknown_field")

    def test_section4_completeness_gates(self):
        # RA-3/F1: M2 requires kill_proof{done<total ints}; M1/M4
        # require cpu_pct/cpu_source/ram_peak/ram_source. Incomplete
        # records rejected as incomplete_measure_fields, never emitted.
        base = {"cell": "LAB-AND-01", "run": 1, "candidate": "mtls-tcp"}

        def rejected(fields, field):
            with self.assertRaises(mod.RecordRejected) as cm:
                mod.build_record(dict(base, **fields))
            self.assertEqual(cm.exception.kind, "measure_record_incomplete_measure_fields")
            self.assertEqual(cm.exception.field, field)

        rejected({"scenario": "M2"}, "kill_proof")
        rejected({"scenario": "M2",
                  "kill_proof": {"done_bytes_at_kill": 100, "total_bytes": 100}},
                 "kill_proof")
        rejected({"scenario": "M2",
                  "kill_proof": {"done_bytes_at_kill": 50.5, "total_bytes": 100}},
                 "kill_proof")
        rejected({"scenario": "M2",
                  "kill_proof": {"done_bytes_at_kill": 50}}, "kill_proof")
        rejected({"scenario": "M1", "cpu_pct": 1.0, "cpu_source": "sim",
                  "ram_peak": 1024}, "ram_source")
        rejected({"scenario": "M4", "cpu_pct": 1.0, "ram_peak": 1024,
                  "ram_source": "sim"}, "cpu_source")
        # Complete records pass.
        rec = mod.build_record(dict(base, scenario="M2", kill_proof={
            "done_bytes_at_kill": 50, "total_bytes": 100}))
        self.assertEqual(rec["scenario"], "M2")
        rec = mod.build_record(dict(base, scenario="M4", cpu_pct=2.0,
                                    cpu_source="sim", ram_peak=2048,
                                    ram_source="sim"))
        self.assertEqual(rec["scenario"], "M4")
        # kill_proof subfield names enforced like the daemon handler.
        with self.assertRaises(mod.RecordRejected) as cm:
            mod.build_record(dict(base, scenario="M2", kill_proof={
                "done_bytes_at_kill": 1, "total_bytes": 2, "bogus_sub": 3}))
        self.assertEqual(cm.exception.kind, "measure_record_unknown_kill_proof_field")


if __name__ == "__main__":
    unittest.main()
