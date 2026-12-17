"""P2-A Record CLI integration tests (stdlib only, SIMULATION)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class TestP2ARecordCLI(unittest.TestCase):
    """Test p2a_record.py CLI."""

    def run_cli(self, args, cwd=None):
        """Run p2a_record CLI and return (returncode, stdout, stderr)."""
        if cwd is None:
            cwd = str(Path(__file__).resolve().parent.parent)
        env = {"PYTHONPATH": cwd}
        result = subprocess.run(
            [sys.executable, "scripts/p2a_record.py"] + args,
            capture_output=True, text=True, timeout=10, env=env, cwd=cwd
        )
        return result.returncode, result.stdout, result.stderr

    def test_valid_record_m3(self):
        """Valid M3 record via CLI → stdout JSON with defaults applied."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M3",
            "--run", "1",
            "--candidate", "mtls-tcp",
            "--model", "Pixel 8",
            "--oem", "Google",
            "--os-build", "AP1A.240405.002",
            "--wasl-commit", "abc123",
        ])
        assert rc == 0, f"stderr: {stderr}"
        record = json.loads(stdout)
        assert record["cell"] == "LAB-AND-01"
        assert record["scenario"] == "M3"
        assert record["transport_baseline"] == "mTLS/TCP"
        assert record["candidate_implemented"] is True
        assert record["verdict"] == "NOT VERIFIED"

    def test_valid_record_m1_with_cpu_ram(self):
        """Valid M1 record with required CPU/RAM fields."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M1",
            "--run", "1",
            "--candidate", "mtls-tcp",
            "--cpu-pct", "15.5",
            "--cpu-source", "proc_stat",
            "--ram-peak", "50000000",
            "--ram-source", "meminfo",
        ])
        assert rc == 0, f"stderr: {stderr}"
        record = json.loads(stdout)
        assert record["scenario"] == "M1"
        assert record["cpu_pct"] == 15.5
        assert record["cpu_source"] == "proc_stat"
        assert record["ram_peak"] == 50000000
        assert record["ram_source"] == "meminfo"

    def test_invalid_m1_missing_cpu_pct(self):
        """Invalid M1 record missing cpu_pct → error."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M1",
            "--run", "1",
            "--candidate", "mtls-tcp",
            "--cpu-source", "proc_stat",
            "--ram-peak", "50000000",
            "--ram-source", "meminfo",
        ])
        assert rc == 2
        error = json.loads(stdout)
        assert error["ok"] is False
        assert error["error"] == "measure_record_incomplete_measure_fields"
        assert error["field"] == "cpu_pct"

    def test_invalid_m2_kill_proof_done_ge_total(self):
        """Invalid M2 record with done >= total → error."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M2",
            "--run", "1",
            "--candidate", "mtls-tcp",
            "--extra-json", '{"kill_proof": {"done_bytes_at_kill": 1000, "total_bytes": 500}}',
        ])
        assert rc == 2
        error = json.loads(stdout)
        assert error["ok"] is False
        assert error["error"] == "measure_record_incomplete_measure_fields"
        assert error["field"] == "kill_proof"

    def test_forbidden_field_rejected(self):
        """Record with forbidden field (peer_fp) → error."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M3",
            "--run", "1",
            "--candidate", "mtls-tcp",
            "--extra-json", '{"peer_fp": "abc123"}',
        ])
        assert rc == 2
        error = json.loads(stdout)
        assert error["ok"] is False
        assert error["error"] == "measure_record_forbidden_field"

    def test_unknown_field_rejected(self):
        """Record with unknown field → error."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M3",
            "--run", "1",
            "--candidate", "mtls-tcp",
            "--extra-json", '{"unknown_field": "value"}',
        ])
        assert rc == 2
        error = json.loads(stdout)
        assert error["ok"] is False
        assert error["error"] == "measure_record_unknown_field"

    def test_invalid_candidate_rejected(self):
        """Invalid candidate → error."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M3",
            "--run", "1",
            "--candidate", "invalid_candidate",
        ])
        assert rc == 2
        error = json.loads(stdout)
        assert error["ok"] is False
        assert error["error"] == "measure_record_invalid_measure_candidate"

    def test_invalid_scenario_rejected(self):
        """Invalid scenario → error."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M5",
            "--run", "1",
            "--candidate", "mtls-tcp",
        ])
        assert rc == 2
        error = json.loads(stdout)
        assert error["ok"] is False
        assert error["error"] == "measure_record_invalid_measure_scenario"

    def test_invalid_run_rejected(self):
        """Invalid run number → error."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M3",
            "--run", "4",
            "--candidate", "mtls-tcp",
        ])
        assert rc == 2
        error = json.loads(stdout)
        assert error["ok"] is False
        assert error["error"] == "measure_record_invalid_measure_run"

    def test_extra_json_merged_before_validation(self):
        """--extra-json merged before validation (can provide kill_proof for M2)."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M2",
            "--run", "1",
            "--candidate", "mtls-tcp",
            "--extra-json", '{"kill_proof": {"done_bytes_at_kill": 100, "total_bytes": 200}}',
        ])
        assert rc == 0, f"stderr: {stderr}"
        record = json.loads(stdout)
        assert record["kill_proof"]["done_bytes_at_kill"] == 100
        assert record["kill_proof"]["total_bytes"] == 200

    def test_output_to_file(self):
        """--out writes to file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "record.json"
            rc, stdout, stderr = self.run_cli([
                "--cell", "LAB-AND-01",
                "--scenario", "M3",
                "--run", "1",
                "--candidate", "mtls-tcp",
                "--out", str(out_file),
            ])
            assert rc == 0, f"stderr: {stderr}"
            assert out_file.exists()
            record = json.loads(out_file.read_text())
            assert record["cell"] == "LAB-AND-01"

    def test_invalid_extra_json(self):
        """Invalid JSON in --extra-json → error."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M3",
            "--run", "1",
            "--candidate", "mtls-tcp",
            "--extra-json", "not valid json",
        ])
        assert rc == 2
        error = json.loads(stdout)
        assert error["ok"] is False
        assert error["error"] == "invalid_extra_json"

    def test_extra_json_not_object(self):
        """--extra-json not an object → error."""
        rc, stdout, stderr = self.run_cli([
            "--cell", "LAB-AND-01",
            "--scenario", "M3",
            "--run", "1",
            "--candidate", "mtls-tcp",
            "--extra-json", '["array", "not", "object"]',
        ])
        assert rc == 2
        error = json.loads(stdout)
        assert error["ok"] is False
        assert error["error"] == "extra_json_not_object"


if __name__ == "__main__":
    import unittest
    unittest.main()