"""P2-A Measurement Automation tests (SIMULATION, stdlib only, <5s per test)."""

import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.p2a_automation import (
    EnrolledCell,
    enroll_android,
    enroll_desktop,
    enroll_simulation,
    run_measurement,
    run_full_suite,
    file_record,
    update_index,
    get_index,
    is_cell_measured,
    generate_summary,
    SCENARIOS,
    DEFAULT_CANDIDATE,
    RUNS_PER_SCENARIO,
)


class TestEnrollment(unittest.TestCase):
    """Test cell enrollment functions."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-p2a-", dir="/tmp/opencode"))
        self.templates_dir = self.dir / "templates"
        self.templates_dir.mkdir()

        # Create a mock Android template
        android_template = {
            "cell_id": "LAB-AND-01",
            "description": "A1 Pixel 8 — Unrestricted",
            "model": "Pixel 8",
            "oem": "Google",
            "os_version_exact": "14",
            "os_build": "AP1A.240405.002",
            "security_patch": "2024-04-05",
            "arch": "arm64",
            "wasl_commit": "abc123",
            "network_env": "wifi",
            "battery_opt_state": "unrestricted",
            "permissions_state": "granted",
            "verdict": "NOT VERIFIED",
            "enrolled_at": None,
            "notes": "Template only."
        }
        (self.templates_dir / "LAB-AND-01.json").write_text(json.dumps(android_template), encoding="utf-8")

        # Create a mock Desktop template
        desktop_template = {
            "cell_id": "LAB-DESK-01",
            "description": "D1 Windows 11",
            "model": "Desktop",
            "oem": "Custom",
            "os_version_exact": "Windows 11",
            "os_build": "22H2",
            "security_patch": "2024-04",
            "arch": "x64",
            "wasl_commit": "abc123",
            "network_env": "ethernet",
            "battery_opt_state": "N/A",
            "permissions_state": "granted",
            "verdict": "NOT VERIFIED",
            "enrolled_at": None,
            "notes": "Template only."
        }
        (self.templates_dir / "LAB-DESK-01.json").write_text(json.dumps(desktop_template), encoding="utf-8")

        # Create SIM-HOST-01 template
        sim_template = {
            "cell_id": "SIM-HOST-01",
            "description": "D3 Simulation Host",
            "model": "Simulation Host",
            "oem": "N/A",
            "os_version_exact": "Ubuntu 24.04",
            "os_build": "6.8.0",
            "security_patch": "N/A",
            "arch": "aarch64",
            "wasl_commit": "abc123",
            "network_env": "loopback",
            "battery_opt_state": "N/A",
            "permissions_state": "N/A",
            "verdict": "MEASURED_SIMULATION",
            "enrolled_at": "2026-12-17T00:00:00Z",
            "notes": "Reference simulation."
        }
        (self.templates_dir / "SIM-HOST-01.json").write_text(json.dumps(sim_template), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_enroll_simulation(self):
        """SIMULATION enrollment produces valid cell with sim metadata."""
        cell = enroll_simulation(self.templates_dir / "SIM-HOST-01.json")

        self.assertEqual(cell.cell_id, "SIM-HOST-01")
        self.assertEqual(cell.model, "SIMULATION")
        self.assertEqual(cell.oem, "WASL")
        self.assertEqual(cell.os_build, "sim")
        self.assertEqual(cell.transport, "simulation")
        self.assertEqual(cell.endpoint, "sim")
        self.assertTrue(cell.metadata.get("simulation"))
        self.assertGreater(cell.enrolled_at, 0)

    def test_enroll_android_simulation(self):
        """Android enrollment in SIMULATION mode produces mock cell."""
        cell = enroll_android(self.templates_dir / "LAB-AND-01.json", "emulator-5554", simulation=True)

        self.assertEqual(cell.cell_id, "LAB-AND-01")
        self.assertEqual(cell.model, "SIMULATION")
        self.assertEqual(cell.transport, "simulation")
        self.assertTrue(cell.metadata.get("simulation"))

    def test_enroll_desktop_simulation(self):
        """Desktop enrollment in SIMULATION mode produces mock cell."""
        cell = enroll_desktop(self.templates_dir / "LAB-DESK-01.json", "localhost", simulation=True)

        self.assertEqual(cell.cell_id, "LAB-DESK-01")
        self.assertEqual(cell.model, "SIMULATION")
        self.assertEqual(cell.transport, "simulation")
        self.assertTrue(cell.metadata.get("simulation"))

    def test_enrolled_cell_serialization(self):
        """EnrolledCell serializes and deserializes correctly."""
        cell = enroll_simulation(self.templates_dir / "SIM-HOST-01.json")
        json_str = cell.to_json()
        cell2 = EnrolledCell.from_json(json_str)

        self.assertEqual(cell.cell_id, cell2.cell_id)
        self.assertEqual(cell.model, cell2.model)
        self.assertEqual(cell.enrolled_at, cell2.enrolled_at)
        self.assertEqual(cell.metadata, cell2.metadata)


class TestMeasurementRun(unittest.TestCase):
    """Test measurement run orchestration."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-p2a-run-", dir="/tmp/opencode"))
        self.output_dir = self.dir / "records"
        self.output_dir.mkdir()

        # Create a mock enrolled cell
        self.cell = EnrolledCell(
            cell_id="SIM-HOST-01",
            model="SIMULATION",
            oem="WASL",
            os_build="sim",
            transport="simulation",
            endpoint="sim",
            wasl_version="0.2.0-sim",
            enrolled_at=int(time.time() * 1000),
            metadata={"simulation": True}
        )

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_run_measurement_invalid_scenario(self):
        """Invalid scenario returns error."""
        result = run_measurement(self.cell, "INVALID", 1, DEFAULT_CANDIDATE, simulation=True)
        self.assertFalse(result["ok"])
        self.assertIn("invalid_scenario", result["error"])

    def test_run_measurement_invalid_run(self):
        """Invalid run number returns error."""
        result = run_measurement(self.cell, "M1", 99, DEFAULT_CANDIDATE, simulation=True)
        self.assertFalse(result["ok"])
        self.assertIn("invalid_run", result["error"])

    def test_file_record(self):
        """Record filing creates correctly named file."""
        record = {"test": "data", "scenario": "M1", "run": 1}
        path = file_record("SIM-HOST-01", "M1", 1, DEFAULT_CANDIDATE, record, self.output_dir)

        self.assertTrue(path.exists())
        self.assertIn("M1_run1_mtls-tcp_", path.name)
        self.assertTrue(path.name.endswith(".json"))

        # Verify content
        loaded = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(loaded["test"], "data")

    def test_update_index_and_closure(self):
        """Index updates correctly and closure triggers MEASURED status."""
        # File 12 records (4 scenarios × 3 runs)
        for scenario in SCENARIOS:
            for run in range(1, RUNS_PER_SCENARIO + 1):
                record = {"scenario": scenario, "run": run}
                path = file_record("TEST-CELL", scenario, run, DEFAULT_CANDIDATE, record, self.output_dir)
                update_index("TEST-CELL", scenario, run, path, self.output_dir, True)

        # Check cell is MEASURED
        self.assertTrue(is_cell_measured("TEST-CELL", self.output_dir))

        index = get_index("TEST-CELL", self.output_dir)
        self.assertEqual(index["status"], "MEASURED")
        self.assertEqual(len(index["runs"]), 4)
        for scenario in SCENARIOS:
            self.assertEqual(len(index["runs"][scenario]), 3)

    def test_update_index_incomplete(self):
        """Incomplete runs keep status IN_PROGRESS."""
        # File only 2 runs for M1
        for run in [1, 2]:
            record = {"scenario": "M1", "run": run}
            path = file_record("TEST-CELL-2", "M1", run, DEFAULT_CANDIDATE, record, self.output_dir)
            update_index("TEST-CELL-2", "M1", run, path, self.output_dir, True)

        self.assertFalse(is_cell_measured("TEST-CELL-2", self.output_dir))
        index = get_index("TEST-CELL-2", self.output_dir)
        self.assertEqual(index["status"], "IN_PROGRESS")


class TestSummaryReport(unittest.TestCase):
    """Test summary report generation."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-p2a-sum-", dir="/tmp/opencode"))
        self.output_dir = self.dir / "records"
        self.output_dir.mkdir()

        self.cells = [
            EnrolledCell(
                cell_id="SIM-HOST-01",
                model="SIMULATION",
                oem="WASL",
                os_build="sim",
                transport="simulation",
                endpoint="sim",
                wasl_version="0.2.0-sim",
                enrolled_at=int(time.time() * 1000),
                metadata={"simulation": True}
            ),
            EnrolledCell(
                cell_id="LAB-AND-01",
                model="Pixel 8",
                oem="Google",
                os_build="AP1A.240405.002",
                transport="android",
                endpoint="emulator-5554",
                wasl_version="0.2.0-sim",
                enrolled_at=int(time.time() * 1000),
                metadata={"simulation": True}
            ),
        ]

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_generate_summary(self):
        """Summary report generates valid markdown."""
        # File some records for first cell
        for scenario in SCENARIOS:
            for run in range(1, RUNS_PER_SCENARIO + 1):
                record = {"scenario": scenario, "run": run}
                path = file_record("SIM-HOST-01", scenario, run, DEFAULT_CANDIDATE, record, self.output_dir)
                update_index("SIM-HOST-01", scenario, run, path, self.output_dir, True)

        summary = generate_summary(self.output_dir, self.cells)

        self.assertIn("# P2-A Measurement Campaign Summary", summary)
        self.assertIn("SIM-HOST-01", summary)
        self.assertIn("LAB-AND-01", summary)
        self.assertIn("MEASURED", summary)
        self.assertIn("| Cell | Model | OEM |", summary)


class TestP2AEnrollScript(unittest.TestCase):
    """Test p2a_enroll.py CLI (SIMULATION mode)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-p2a-cli-", dir="/tmp/opencode"))
        self.templates_dir = self.dir / "templates"
        self.templates_dir.mkdir()

        template = {
            "cell_id": "TEST-CELL",
            "model": "TestModel",
            "oem": "TestOEM",
            "os_build": "1.0",
            "transport": "simulation",
            "endpoint": "sim",
            "wasl_version": "0.2.0-sim",
            "enrolled_at": 0,
            "metadata": {}
        }
        (self.templates_dir / "TEST-CELL.json").write_text(json.dumps(template), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_cli_simulation(self):
        """CLI simulation enrollment works."""
        import subprocess
        out_file = self.dir / "enrolled.json"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
        result = subprocess.run([
            sys.executable, "scripts/p2a_enroll.py",
            "--template", "TEST-CELL",
            "--simulation",
            "--out", str(out_file),
            "--templates-dir", str(self.templates_dir)
        ], capture_output=True, text=True, timeout=10, env=env, cwd=str(Path(__file__).resolve().parent.parent))

        self.assertEqual(result.returncode, 0, f"stderr: {result.stderr}")
        self.assertTrue(out_file.exists())

        cell = EnrolledCell.from_json(out_file.read_text(encoding="utf-8"))
        self.assertEqual(cell.cell_id, "TEST-CELL")
        self.assertEqual(cell.model, "SIMULATION")
        self.assertTrue(cell.metadata.get("simulation"))


class TestP2ARunScript(unittest.TestCase):
    """Test p2a_run.py CLI (SIMULATION mode)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-p2a-run-cli-", dir="/tmp/opencode"))
        self.output_dir = self.dir / "records"
        self.output_dir.mkdir()

        # Create enrolled cell
        cell = EnrolledCell(
            cell_id="TEST-CELL",
            model="SIMULATION",
            oem="WASL",
            os_build="sim",
            transport="simulation",
            endpoint="sim",
            wasl_version="0.2.0-sim",
            enrolled_at=int(time.time() * 1000),
            metadata={"simulation": True}
        )
        self.cell_file = self.dir / "cell.json"
        self.cell_file.write_text(cell.to_json(), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_cli_single_run(self):
        """CLI single run works."""
        import subprocess
        env = os.environ.copy()
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
        result = subprocess.run([
            sys.executable, "scripts/p2a_run.py",
            "--cell", str(self.cell_file),
            "--scenario", "M1",
            "--run", "1",
            "--candidate", "mtls-tcp",
            "--simulation",
            "--output-dir", str(self.output_dir)
        ], capture_output=True, text=True, timeout=10, env=env, cwd=str(Path(__file__).resolve().parent.parent))

        self.assertEqual(result.returncode, 0, f"stderr: {result.stderr}")
        self.assertIn("Record written", result.stdout)

        # Check record was filed (exclude index.json)
        records = [r for r in self.output_dir.glob("TEST-CELL/*.json") if r.name != "index.json"]
        self.assertEqual(len(records), 1)

    def test_cli_full_suite(self):
        """CLI full suite runs all scenarios."""
        import subprocess
        env = os.environ.copy()
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
        result = subprocess.run([
            sys.executable, "scripts/p2a_run.py",
            "--cell", str(self.cell_file),
            "--full-suite",
            "--candidate", "mtls-tcp",
            "--simulation",
            "--output-dir", str(self.output_dir)
        ], capture_output=True, text=True, timeout=30, env=env, cwd=str(Path(__file__).resolve().parent.parent))

        self.assertEqual(result.returncode, 0, f"stderr: {result.stderr}")

        # Check 12 records filed (4 scenarios × 3 runs)
        records = list(self.output_dir.glob("TEST-CELL/*.json"))
        # Exclude index.json
        records = [r for r in records if r.name != "index.json"]
        self.assertEqual(len(records), 12)


class TestP2AOrchestrateScript(unittest.TestCase):
    """Test p2a_orchestrate.py CLI (SIMULATION mode)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-p2a-orc-", dir="/tmp/opencode"))
        self.cells_dir = self.dir / "cells"
        self.cells_dir.mkdir()
        self.output_dir = self.dir / "records"
        self.output_dir.mkdir()

        # Create 2 enrolled cells
        for cell_id in ["CELL-A", "CELL-B"]:
            cell = EnrolledCell(
                cell_id=cell_id,
                model="SIMULATION",
                oem="WASL",
                os_build="sim",
                transport="simulation",
                endpoint="sim",
                wasl_version="0.2.0-sim",
                enrolled_at=int(time.time() * 1000),
                metadata={"simulation": True}
            )
            (self.cells_dir / f"{cell_id}.json").write_text(cell.to_json(), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_cli_multi_cell(self):
        """CLI multi-cell orchestration works."""
        import subprocess
        env = os.environ.copy()
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
        result = subprocess.run([
            sys.executable, "scripts/p2a_orchestrate.py",
            "--cells-dir", str(self.cells_dir),
            "--output", str(self.output_dir),
            "--candidate", "mtls-tcp",
            "--simulation",
            "--max-parallel", "2"
        ], capture_output=True, text=True, timeout=60, env=env, cwd=str(Path(__file__).resolve().parent.parent))

        self.assertEqual(result.returncode, 0, f"stderr: {result.stderr}")
        self.assertIn("ALL CELLS MEASURED", result.stdout)

        # Check summary
        summary = self.output_dir / "SUMMARY.md"
        self.assertTrue(summary.exists())
        content = summary.read_text(encoding="utf-8")
        self.assertIn("CELL-A", content)
        self.assertIn("CELL-B", content)
        self.assertIn("MEASURED", content)


class TestP2ASummaryScript(unittest.TestCase):
    """Test p2a_summary.py CLI."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-p2a-sum-cli-", dir="/tmp/opencode"))
        self.output_dir = self.dir / "records"
        self.output_dir.mkdir()
        self.cells_dir = self.dir / "cells"
        self.cells_dir.mkdir()

        # Create enrolled cell
        cell = EnrolledCell(
            cell_id="TEST-CELL",
            model="SIMULATION",
            oem="WASL",
            os_build="sim",
            transport="simulation",
            endpoint="sim",
            wasl_version="0.2.0-sim",
            enrolled_at=int(time.time() * 1000),
            metadata={"simulation": True}
        )
        (self.cells_dir / "TEST-CELL.json").write_text(cell.to_json(), encoding="utf-8")

        # File some records
        for scenario in SCENARIOS:
            for run in range(1, RUNS_PER_SCENARIO + 1):
                record = {"scenario": scenario, "run": run}
                from core.p2a_automation import file_record, update_index
                path = file_record("TEST-CELL", scenario, run, DEFAULT_CANDIDATE, record, self.output_dir)
                update_index("TEST-CELL", scenario, run, path, self.output_dir, True)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_cli_summary(self):
        """CLI summary generation works."""
        import subprocess
        out_file = self.dir / "summary.md"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
        result = subprocess.run([
            sys.executable, "scripts/p2a_summary.py",
            "--records", str(self.output_dir),
            "--cells-dir", str(self.cells_dir),
            "--out", str(out_file)
        ], capture_output=True, text=True, timeout=10, env=env, cwd=str(Path(__file__).resolve().parent.parent))

        self.assertEqual(result.returncode, 0, f"stderr: {result.stderr}")
        self.assertTrue(out_file.exists())

        content = out_file.read_text(encoding="utf-8")
        self.assertIn("TEST-CELL", content)
        self.assertIn("MEASURED", content)


if __name__ == "__main__":
    unittest.main()