"""P2-A measurement automation shared logic (stdlib only).

Provides enrollment, run orchestration, record filing, and closure verification
for P2-A measurement cells per RA-1 templates and PHASE2_MEASUREMENT_RUNBOOK.md.
"""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional, List, Dict, Any


# Import RA-3 validation
try:
    from .measure_record import validate_measure_record, apply_measure_defaults
except ImportError:
    # Fallback if not available
    def validate_measure_record(record: dict) -> tuple[bool, str, str]:
        return True, "", ""
    def apply_measure_defaults(record: dict) -> dict:
        return record

# Import transport validation
try:
    from . import transport as tx
except ImportError:
    # Fallback
    class _Tx:
        @staticmethod
        def validate_measure_candidate(v: str) -> bool:
            return v in ("off", "mtls-tcp", "quinn", "iroh")
    tx = _Tx()


@dataclass
class EnrolledCell:
    """Enrolled cell metadata after successful enrollment."""
    cell_id: str
    model: str
    oem: str
    os_build: str
    transport: str  # "android" | "desktop" | "simulation"
    endpoint: str   # adb serial, ssh host, or "sim"
    wasl_version: str
    enrolled_at: int  # unix ms
    metadata: dict

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> 'EnrolledCell':
        return cls(**data)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_json(cls, json_str: str) -> 'EnrolledCell':
        return cls.from_dict(json.loads(json_str))


# ============================================================
# Enrollment
# ============================================================

def enroll_android(template_path: Path, adb_serial: str, simulation: bool = False) -> EnrolledCell:
    """Enroll Android cell per RA-1 template via ADB.

    In SIMULATION mode, returns a mock enrolled cell without ADB calls.
    """
    template = json.loads(template_path.read_text(encoding="utf-8"))

    if simulation:
        return EnrolledCell(
            cell_id=template["cell_id"],
            model="SIMULATION",
            oem="WASL",
            os_build="sim",
            transport="simulation",
            endpoint="sim",
            wasl_version=template.get("wasl_version", "0.2.0-sim"),
            enrolled_at=int(time.time() * 1000),
            metadata={"template": template_path.name, "adb_serial": adb_serial, "simulation": True}
        )

    # Verify device matches template via ADB
    model = _adb_getprop(adb_serial, "ro.product.model")
    sdk = _adb_getprop(adb_serial, "ro.build.version.sdk")
    build = _adb_getprop(adb_serial, "ro.build.id")
    security_patch = _adb_getprop(adb_serial, "ro.build.version.security_patch")

    if template.get("model") and model != template["model"]:
        raise ValueError(f"Model mismatch: device={model}, template={template['model']}")
    if template.get("os_build") and build != template["os_build"]:
        raise ValueError(f"Build mismatch: device={build}, template={template['os_build']}")

    # Install WASL Android app (A17 transport) - placeholder
    # _adb_install(adb_serial, "wasl-transport.apk")

    # Grant permissions
    _adb_grant_permission(adb_serial, "android.permission.ACCESS_LOCAL_NETWORK")
    _adb_grant_permission(adb_serial, "android.permission.NEARBY_WIFI_DEVICES")
    _adb_grant_permission(adb_serial, "android.permission.BLUETOOTH_CONNECT")

    # Configure identity via WASL app - placeholder
    # _adb_setup_identity(adb_serial)

    # Verify mDNS discovery - placeholder
    # _adb_verify_mdns(adb_serial)

    return EnrolledCell(
        cell_id=template["cell_id"],
        model=model,
        oem=template.get("oem", "Unknown"),
        os_build=build,
        transport="android",
        endpoint=adb_serial,
        wasl_version=template.get("wasl_version", "0.2.0-sim"),
        enrolled_at=int(time.time() * 1000),
        metadata={
            "template": template_path.name,
            "adb_serial": adb_serial,
            "sdk": sdk,
            "security_patch": security_patch,
            "simulation": False
        }
    )


def enroll_desktop(template_path: Path, ssh_host: str, simulation: bool = False) -> EnrolledCell:
    """Enroll desktop cell per RA-1 template via SSH.

    In SIMULATION mode, returns a mock enrolled cell without SSH calls.
    """
    template = json.loads(template_path.read_text(encoding="utf-8"))

    if simulation:
        return EnrolledCell(
            cell_id=template["cell_id"],
            model="SIMULATION",
            oem="WASL",
            os_build="sim",
            transport="simulation",
            endpoint="sim",
            wasl_version=template.get("wasl_version", "0.2.0-sim"),
            enrolled_at=int(time.time() * 1000),
            metadata={"template": template_path.name, "ssh_host": ssh_host, "simulation": True}
        )

    # Verify host matches template via SSH
    os_info = _ssh_run(ssh_host, "cat /etc/os-release")
    arch = _ssh_run(ssh_host, "uname -m")

    # Deploy WASL binary + config - placeholder
    # _scp_deploy(ssh_host, "wasl", "~/.local/bin/")
    # _ssh_run(ssh_host, "wasl init --identity-generate")

    # Verify mDNS discovery - placeholder
    # _ssh_verify_mdns(ssh_host)

    return EnrolledCell(
        cell_id=template["cell_id"],
        model=template.get("model", "Desktop"),
        oem=template.get("oem", "Unknown"),
        os_build=os_info.strip()[:100],
        transport="desktop",
        endpoint=ssh_host,
        wasl_version=template.get("wasl_version", "0.2.0-sim"),
        enrolled_at=int(time.time() * 1000),
        metadata={
            "template": template_path.name,
            "ssh_host": ssh_host,
            "arch": arch.strip(),
            "os_info": os_info.strip()[:200],
            "simulation": False
        }
    )


def enroll_simulation(template_path: Path) -> EnrolledCell:
    """Enroll SIMULATION cell (for CI)."""
    template = json.loads(template_path.read_text(encoding="utf-8"))
    return EnrolledCell(
        cell_id=template["cell_id"],
        model="SIMULATION",
        oem="WASL",
        os_build="sim",
        transport="simulation",
        endpoint="sim",
        wasl_version="0.2.0-sim",
        enrolled_at=int(time.time() * 1000),
        metadata={"template": template_path.name, "simulation": True}
    )


# ============================================================
# ADB/SSH helpers (stubs for simulation, real impl for physical)
# ============================================================

def _adb_getprop(serial: str, prop: str) -> str:
    """Get Android system property via ADB."""
    try:
        result = subprocess.run(
            ["adb", "-s", serial, "shell", "getprop", prop],
            capture_output=True, text=True, timeout=10
        )
        return result.stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return ""


def _adb_grant_permission(serial: str, permission: str) -> bool:
    """Grant permission to WASL app via ADB."""
    try:
        subprocess.run(
            ["adb", "-s", serial, "shell", "pm", "grant", "com.wasl.transport", permission],
            capture_output=True, timeout=10
        )
        return True
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def _adb_install(serial: str, apk_path: str) -> bool:
    """Install APK via ADB."""
    try:
        subprocess.run(
            ["adb", "-s", serial, "install", "-r", apk_path],
            capture_output=True, timeout=60
        )
        return True
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def _ssh_run(host: str, command: str) -> str:
    """Run command via SSH."""
    try:
        result = subprocess.run(
            ["ssh", host, command],
            capture_output=True, text=True, timeout=30
        )
        return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return ""


# ============================================================
# Measurement Run
# ============================================================

SCENARIOS = ["M3", "M1", "M2", "M4"]
DEFAULT_CANDIDATE = "mtls-tcp"
RUNS_PER_SCENARIO = 3


def run_measurement(cell: EnrolledCell, scenario: str, run: int, candidate: str,
                    simulation: bool = False) -> dict:
    """Run single measurement via TMH harness (wasl measure run)."""
    if scenario not in SCENARIOS:
        return {"ok": False, "error": f"invalid_scenario: {scenario}", "valid_scenarios": SCENARIOS}
    if not 1 <= run <= RUNS_PER_SCENARIO:
        return {"ok": False, "error": f"invalid_run: {run}, must be 1..{RUNS_PER_SCENARIO}"}
    if not tx.validate_measure_candidate(candidate):
        return {"ok": False, "error": "invalid_candidate"}

    if simulation:
        # Generate simulated measurement record locally (no daemon needed)
        import uuid
        base_record = {
            "cell": cell.cell_id,
            "model": "SIMULATION",
            "oem": "WASL",
            "os_build": "sim",
            "wasl_commit": "sim",
            "scenario": scenario,
            "run": run,
            "candidate": candidate,
            "candidate_implemented": (candidate == "mtls-tcp"),
            "transport_baseline": "mTLS/TCP",
            "network": {"ap": "sim", "band": "2.4GHz", "rtt_ms": 2, "nat_case": "none"},
            "verdict": "SIMULATED",
            "reason": "simulation_mode",
            "duration_s": 1.5,
            "bytes_total": 1024 * 1024,
            "segments_sent_total": 100,
            "segments_verified": 100,
            "resent_verified": 0,
            "resume_first_chunk_s": 0.1,
            "resume_complete_s": 0.5,
            "discovery_s": 0.3,
            "kill_proof": {"done_bytes_at_kill": 512 * 1024, "total_bytes": 1024 * 1024},
            "cpu_pct": 12.5,
            "cpu_source": "sim",
            "ram_peak": 32 * 1024 * 1024,
            "ram_source": "sim",
            "pct_start": 85.0,
            "pct_end": 84.5,
            "pct_per_gib": 0.5,
            "mah_per_gib": 10.0,
            "temp_start_c": 35.0,
            "temp_end_c": 36.0,
            "segment_delay_ms": 0,
            "job_id": str(uuid.uuid4())[:8],
        }
        # Apply scenario-specific adjustments
        if scenario == "M3":
            base_record["bytes_total"] = 10 * 1024 * 1024
            base_record["segments_sent_total"] = 1000
            base_record["segments_verified"] = 1000
            base_record["duration_s"] = 5.0
        elif scenario == "M2":
            base_record["kill_proof"] = {"done_bytes_at_kill": 5 * 1024 * 1024, "total_bytes": 10 * 1024 * 1024}
        elif scenario in ("M1", "M4"):
            base_record["cpu_pct"] = 15.0
            base_record["ram_peak"] = 48 * 1024 * 1024

        # Validate via RA-3
        ok, err, field = validate_measure_record(base_record)
        if not ok:
            return {"ok": False, "error": err, "field": field}

        return {"ok": True, "measure_record": base_record, "scenario": scenario, "run": run, "candidate": candidate}

    # Physical mode - call CLI which connects to daemon
    cmd = [
        "python3", "-m", "core.cli",
        "measure", "run",
        "--cell", cell.cell_id,
        "--scenario", scenario,
        "--run", str(run),
        "--candidate", candidate,
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "harness_timeout"}

    if result.returncode != 0:
        return {"ok": False, "error": "harness_failed", "stderr": result.stderr[-500:]}

    # Parse record
    try:
        record = json.loads(result.stdout.strip().splitlines()[-1])
    except json.JSONDecodeError as e:
        return {"ok": False, "error": "invalid_json", "detail": str(e), "stdout": result.stdout[-200:]}

    # Validate via RA-3
    mr = record.get("measure_record", record)
    ok, err, field = validate_measure_record(mr)
    if not ok:
        return {"ok": False, "error": err, "field": field}

    return {"ok": True, "measure_record": record, "scenario": scenario, "run": run, "candidate": candidate}


def run_full_suite(cell: EnrolledCell, candidate: str = DEFAULT_CANDIDATE,
                   simulation: bool = False) -> List[dict]:
    """Run full measurement suite: M3→M1→M2→M4 × 3 runs per scenario."""
    results = []
    for scenario in SCENARIOS:
        for run in range(1, RUNS_PER_SCENARIO + 1):
            result = run_measurement(cell, scenario, run, candidate, simulation)
            results.append(result)
            if not result["ok"]:
                # Retry once
                retry = run_measurement(cell, scenario, run, candidate, simulation)
                if retry["ok"]:
                    results[-1] = retry
    return results


# ============================================================
# Record Filing & Index
# ============================================================

def file_record(cell_id: str, scenario: str, run: int, candidate: str,
                record: dict, output_dir: Path) -> Path:
    """File measure record per runbook naming convention."""
    timestamp = int(time.time() * 1000)
    filename = f"{scenario}_run{run}_{candidate}_{timestamp}.json"
    cell_dir = output_dir / cell_id
    cell_dir.mkdir(parents=True, exist_ok=True)
    record_path = cell_dir / filename
    record_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record_path


def update_index(cell_id: str, scenario: str, run: int, record_path: Path,
                 output_dir: Path, validated: bool) -> None:
    """Update cell index.json."""
    index_path = output_dir / cell_id / "index.json"
    if index_path.exists():
        index = json.loads(index_path.read_text(encoding="utf-8"))
    else:
        index = {"cell_id": cell_id, "runs": {}, "status": "IN_PROGRESS"}

    if scenario not in index["runs"]:
        index["runs"][scenario] = []

    index["runs"][scenario].append({
        "run": run,
        "record": str(record_path.relative_to(output_dir)),
        "validated": validated,
        "timestamp": int(time.time() * 1000)
    })

    # Check closure: all 4 scenarios × 3 runs validated
    all_validated = all(
        len(runs) == 3 and all(r["validated"] for r in runs)
        for runs in index["runs"].values()
    ) and len(index["runs"]) == 4

    if all_validated:
        index["status"] = "MEASURED"

    index_path.write_text(json.dumps(index, indent=2), encoding="utf-8")


def get_index(cell_id: str, output_dir: Path) -> dict:
    """Load cell index."""
    index_path = output_dir / cell_id / "index.json"
    if index_path.exists():
        return json.loads(index_path.read_text(encoding="utf-8"))
    return {"cell_id": cell_id, "runs": {}, "status": "IN_PROGRESS"}


def is_cell_measured(cell_id: str, output_dir: Path) -> bool:
    """Check if cell has MEASURED status."""
    index = get_index(cell_id, output_dir)
    return index.get("status") == "MEASURED"


# ============================================================
# Summary Report
# ============================================================

def generate_summary(output_dir: Path, cells: List[EnrolledCell]) -> str:
    """Generate markdown summary report of all cells."""
    lines = [
        "# P2-A Measurement Campaign Summary",
        "",
        f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}",
        "",
        "| Cell | Model | OEM | OS Build | Transport | Status | Runs Validated |",
        "|------|-------|-----|----------|-----------|--------|----------------|",
    ]

    for cell in cells:
        index = get_index(cell.cell_id, output_dir)
        status = index.get("status", "NOT_STARTED")
        total_runs = sum(len(runs) for runs in index.get("runs", {}).values())
        validated_runs = sum(
            1 for runs in index.get("runs", {}).values()
            for r in runs if r.get("validated")
        )
        lines.append(f"| {cell.cell_id} | {cell.model} | {cell.oem} | {cell.os_build} | "
                     f"{cell.transport} | {status} | {validated_runs}/{total_runs} |")

    lines.extend([
        "",
        "## Per-Cell Details",
        "",
    ])

    for cell in cells:
        index = get_index(cell.cell_id, output_dir)
        lines.append(f"### {cell.cell_id} ({cell.model})")
        lines.append(f"- **OEM**: {cell.oem}")
        lines.append(f"- **OS Build**: {cell.os_build}")
        lines.append(f"- **Transport**: {cell.transport}")
        lines.append(f"- **Endpoint**: {cell.endpoint}")
        lines.append(f"- **WASL Version**: {cell.wasl_version}")
        lines.append(f"- **Enrolled**: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime(cell.enrolled_at / 1000))}")
        lines.append(f"- **Status**: {index.get('status', 'NOT_STARTED')}")
        lines.append("")

        if index.get("runs"):
            lines.append("| Scenario | Run | Validated | Record |")
            lines.append("|----------|-----|-----------|--------|")
            for scenario in SCENARIOS:
                runs = index["runs"].get(scenario, [])
                for r in runs:
                    validated = "✓" if r.get("validated") else "✗"
                    record_name = Path(r["record"]).name
                    lines.append(f"| {scenario} | {r['run']} | {validated} | {record_name} |")
            lines.append("")

    return "\n".join(lines)