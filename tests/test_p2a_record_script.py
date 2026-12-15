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
             "transport_baseline": "forged"},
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
        self.assertEqual(cm.exception.kind, "unknown_field")


if __name__ == "__main__":
    unittest.main()
