"""Daemon measure_record handler tests (stdlib only, SIMULATION)."""

import json
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.daemon import DeviceDaemon
from core.store import Store
from core import identity as idmod


class TestDaemonMeasureRecord(unittest.TestCase):
    """Test daemon's _measure_record handler."""

    def setUp(self):
        """Create a temporary database and daemon instance."""
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name) / "wasl-data"
        self.data_dir.mkdir(parents=True)
        # Create identity first
        idmod.create_identity(str(self.data_dir), "Test Device", simulation=True)
        # DeviceDaemon creates its own Store internally
        self.daemon = DeviceDaemon(
            str(self.data_dir),
            tls_port=50000,
            control_port=50001,
            discovery_port=50002,
            simulation=True
        )
        self.store = self.daemon.store

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_valid_m3_record_returns_ok(self):
        """Valid M3 record returns ok with sanitized record."""
        record = {
            "cell": "LAB-AND-01",
            "model": "Pixel 8",
            "oem": "Google",
            "os_build": "AP1A.240405.002",
            "wasl_commit": "abc123",
            "scenario": "M3",
            "run": 1,
            "candidate": "mtls-tcp",
            "verdict": "NOT VERIFIED",
            "duration_s": 1.5,
            "bytes_total": 1024 * 1024,
            "segments_sent_total": 100,
            "segments_verified": 100,
            "resent_verified": 0,
            "resume_first_chunk_s": 0.1,
            "resume_complete_s": 1.0,
            "discovery_s": 0.5,
        }
        result = self.daemon._measure_record(record)
        self.assertTrue(result["ok"])
        self.assertIn("measure_record", result)
        mr = result["measure_record"]
        self.assertEqual(mr["transport_baseline"], "mTLS/TCP")
        self.assertTrue(mr["candidate_implemented"])
        self.assertEqual(mr["verdict"], "NOT VERIFIED")

    def test_invalid_m1_missing_cpu_pct_rejected(self):
        """Invalid M1 record missing cpu_pct returns error."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M1",
            "run": 1,
            "candidate": "mtls-tcp",
            "cpu_source": "proc_stat",
            "ram_peak": 50000000,
            "ram_source": "meminfo",
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "measure_record_incomplete_measure_fields")
        self.assertEqual(result["field"], "cpu_pct")

    def test_invalid_m2_missing_kill_proof_rejected(self):
        """Invalid M2 record missing kill_proof returns error."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M2",
            "run": 1,
            "candidate": "mtls-tcp",
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "measure_record_incomplete_measure_fields")
        self.assertEqual(result["field"], "kill_proof")

    def test_forbidden_field_rejected(self):
        """Record with forbidden field (peer_fp) returns error."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M3",
            "run": 1,
            "candidate": "mtls-tcp",
            "peer_fp": "abc123",
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "measure_record_forbidden_field")

    def test_unknown_field_rejected(self):
        """Record with unknown field returns error."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M3",
            "run": 1,
            "candidate": "mtls-tcp",
            "unknown_field": "value",
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "measure_record_unknown_field")

    def test_invalid_candidate_rejected(self):
        """Invalid candidate returns error."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M3",
            "run": 1,
            "candidate": "invalid_candidate",
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "measure_record_invalid_measure_candidate")

    def test_invalid_scenario_rejected(self):
        """Invalid scenario returns error."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M5",
            "run": 1,
            "candidate": "mtls-tcp",
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "measure_record_invalid_measure_scenario")

    def test_invalid_run_rejected(self):
        """Invalid run number returns error."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M3",
            "run": 4,
            "candidate": "mtls-tcp",
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "measure_record_invalid_measure_run")

    def test_job_counters_merged_when_job_id_provided(self):
        """Job counters merged when valid job_id provided."""
        # Create a manifest and job using the proper API
        manifest = {
            "version": 1,
            "files": [
                {"path": "test.txt", "size": 1024, "segments": [
                    {"idx": 0, "offset": 0, "length": 512, "blake3": "hash1"},
                    {"idx": 1, "offset": 512, "length": 512, "blake3": "hash2"},
                ]}
            ]
        }
        job = self.store.create_job(
            job_id="test-job-123",
            role="sender",
            peer_fp="test-fingerprint",
            peer_device_id="test-device",
            policy="immediately",
            priority="normal",
            manifest=manifest,
            segment_size=512,
        )
        # Mark some chunks as verified
        self.store.mark_chunk_verified(job["job_id"], 0, 0)
        self.store.mark_chunk_verified(job["job_id"], 0, 1)

        record = {
            "cell": "LAB-AND-01",
            "scenario": "M3",
            "run": 1,
            "candidate": "mtls-tcp",
            "job_id": job["job_id"],
        }
        result = self.daemon._measure_record(record)
        self.assertTrue(result["ok"])
        mr = result["measure_record"]
        self.assertEqual(mr["bytes_total"], 1024)
        self.assertEqual(mr["segments_verified"], 2)

    def test_job_not_found_returns_error(self):
        """Non-existent job_id returns job_not_found error."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M3",
            "run": 1,
            "candidate": "mtls-tcp",
            "job_id": "nonexistent-job-id",
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "job_not_found")

    def test_kill_proof_done_ge_total_rejected(self):
        """M2 kill_proof with done >= total rejected."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M2",
            "run": 1,
            "candidate": "mtls-tcp",
            "kill_proof": {"done_bytes_at_kill": 1000, "total_bytes": 500},
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "measure_record_incomplete_measure_fields")

    def test_m1_ram_source_empty_rejected(self):
        """M1 with empty ram_source rejected."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M1",
            "run": 1,
            "candidate": "mtls-tcp",
            "cpu_pct": 10.0,
            "cpu_source": "proc_stat",
            "ram_peak": 50000000,
            "ram_source": "",
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "measure_record_incomplete_measure_fields")
        self.assertEqual(result["field"], "ram_source")

    def test_unknown_kill_proof_field_rejected(self):
        """Unknown field in kill_proof rejected."""
        record = {
            "cell": "LAB-AND-01",
            "scenario": "M2",
            "run": 1,
            "candidate": "mtls-tcp",
            "kill_proof": {"done_bytes_at_kill": 100, "total_bytes": 200, "extra": "value"},
        }
        result = self.daemon._measure_record(record)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "measure_record_unknown_kill_proof_field")


if __name__ == "__main__":
    unittest.main()