# NEXT_BATCH_P2A_MEASUREMENT_AUTOMATION_SPEC

**Project:** WASL
**Batch:** P2-A Cell Enrollment & Measurement Automation
**Phase Gate:** Automates P2-A physical cell provisioning, enrollment, and measurement runs per runbook
**Priority:** HIGH — enables reproducible P2-A measurements at scale, feeds P2-B decision
**Dependencies:** TMH harness (`NEXT_BATCH_TRANSPORT_MEASUREMENT_HARNESS_SPEC`), RA-1 templates (`docs/lab-enrollment/`), runbook (`PHASE2_MEASUREMENT_RUNBOOK.md`), A17 Android transport
**Disk Gate:** Light work only (stdlib, no downloads)

---

## 1. Problem Statement

**Current State:**
- P2-A lab matrix defined: 5 cells (A1 Pixel 8, A2 Galaxy S24×2, A3 Xiaomi 14, D1 Windows 11, D2 Ubuntu 24.04)
- RA-1 enrollment templates exist: `docs/lab-enrollment/LAB-AND-01..06`, `LAB-DESK-01..02`, `SIM-HOST-01`
- Runbook defined: `PHASE2_MEASUREMENT_RUNBOOK.md` (cell IDs, enrollment, run order M3→M1→M2→M4, record filing, closure rule)
- TMH harness spec exists for running individual measurements
- **Missing:** Automation to orchestrate multi-cell enrollment, run sequencing, record collection, and closure verification

**Required State:** Automation tooling that:
- Provisions/enrolls physical cells per RA-1 templates (via ADB for Android, SSH for desktop)
- Executes measurement runs in prescribed order (M3→M1→M2→M4 per cell)
- Collects and validates measure records via TMH harness + RA-3 validation
- Files records per runbook naming convention
- Enforces closure rule: all 3 runs per scenario per cell completed + validated before cell = MEASURED
- Works in SIMULATION mode for CI (mock devices)
- Honest: cells remain `NOT VERIFIED` until physical measurement complete

---

## 2. Acceptance Criteria (Literal, Testable)

### P2A-A-1 Cell Enrollment Automation
- [ ] **P2A-A-1.1** `scripts/p2a_enroll.py` — enrolls a cell per RA-1 template:
  ```bash
  p2a_enroll.py --template LAB-AND-01 --device-id <adb_serial> --out enrolled_cell.json
  p2a_enroll.py --template LAB-DESK-01 --host <ssh_host> --out enrolled_cell.json
  ```
- [ ] **P2A-A-1.2** Android enrollment (via ADB):
  - Verifies device matches template (model, OEM, OS build, SDK)
  - Installs WASL Android app (A17 transport) via ADB
  - Grants `ACCESS_LOCAL_NETWORK`, Nearby, Bluetooth permissions
  - Configures WASL identity (generates/stores Ed25519 in Keystore via F3)
  - Verifies mDNS discovery works (F2/F2b)
  - Records enrolled cell metadata: `cell_id`, `model`, `oem`, `os_build`, `adb_serial`, `wasl_version`
- [ ] **P2A-A-1.3** Desktop enrollment (via SSH):
  - Verifies host matches template (OS, architecture)
  - Deploys WASL binary + config
  - Configures identity (file-based or keystore via F3)
  - Verifies mDNS discovery works
  - Records enrolled cell metadata
- [ ] **P2A-A-1.4** SIMULATION enrollment: Creates mock cell record with `model="SIMULATION"`, `oem="WASL"`, `os_build="sim"`

### P2A-A-2 Measurement Run Orchestration
- [ ] **P2A-A-2.1** `scripts/p2a_run.py` — runs measurement sequence for enrolled cell:
  ```bash
  p2a_run.py --cell enrolled_cell.json --scenario M1 --run 1 --candidate mtls-tcp
  p2a_run.py --cell enrolled_cell.json --full-suite  # Runs M3→M1→M2→M4 ×3 runs
  ```
- [ ] **P2A-A-2.2** Run order enforcement (per runbook): M3 (baseline) → M1 → M2 → M4
- [ ] **P2A-A-2.3** Per scenario: 3 runs (run=1,2,3) for median calculation
- [ ] **P2A-A-2.4** Identity pinned first: verifies peer fingerprint before any measurement run
- [ ] **P2A-A-2.5** Invokes TMH harness (`wasl measure run`) for each run
- [ ] **P2A-A-2.6** Validates each record via RA-3 (`core.measure_record.validate_measure_record`)
- [ ] **P2A-A-2.7** On validation failure: retries once, then marks run FAILED, continues

### P2A-A-3 Record Filing & Closure
- [ ] **P2A-A-3.1** Record naming: `measure_records/<cell_id>/<scenario>_run<run>_<candidate>_<timestamp>.json`
- [ ] **P2A-A-3.2** Index file: `measure_records/<cell_id>/index.json` with:
  ```json
  {
    "cell_id": "A1",
    "model": "Pixel 8",
    "oem": "Google",
    "os_build": "AP1A.240405.002",
    "runs": {
      "M3": [{"run": 1, "record": "...", "validated": true}, {"run": 2, ...}, {"run": 3, ...}],
      "M1": [...],
      "M2": [...],
      "M4": [...]
    },
    "status": "IN_PROGRESS" | "MEASURED" | "FAILED"
  }
  ```
- [ ] **P2A-A-3.3** Closure rule: cell status = `MEASURED` iff all 12 runs (4 scenarios × 3 runs) validated
- [ ] **P2A-A-3.4** Summary report: `p2a_summary.py` generates markdown table of all cells + median metrics

### P2A-A-4 Multi-Cell Orchestration
- [ ] **P2A-A-4.1** `scripts/p2a_orchestrate.py` — runs full P2-A campaign:
  ```bash
  p2a_orchestrate.py --cells-dir enrolled_cells/ --output measure_records/
  ```
- [ ] **P2A-A-4.2** Parallel execution: runs independent cells concurrently (max 2 at a time)
- [ ] **P2A-A-4.3** Progress tracking: live dashboard (stdout) showing cell/scenario/run status
- [ ] **P2A-A-4.4** Failure isolation: failed cell doesn't block others
- [ ] **P2A-A-4.5** Resume capability: re-run only failed/incomplete runs

### P2A-A-5 SIMULATION Mode (CI)
- [ ] **P2A-A-5.1** `--simulation` flag on all scripts: uses mock enrollment + TMH SIMULATION
- [ ] **P2A-A-5.2** Completes full 5-cell campaign in <30s
- [ ] **P2A-A-5.3** Produces valid record structure with `verdict: "NOT VERIFIED"`, `reason: "simulation_mode"`
- [ ] **P2A-A-5.4** All scripts stdlib only, zero deps, <5s per script in SIMULATION

### P2A-A-6 Tests (SIMULATION, stdlib, <5s)
- [ ] **P2A-A-6.1** `tests/test_p2a_enroll.py`: enrollment produces valid cell metadata
- [ ] **P2A-A-6.2** `tests/test_p2a_run.py`: runs scenarios, produces RA-3 valid records
- [ ] **P2A-A-6.3** `tests/test_p2a_orchestrate.py`: multi-cell run, closure rule enforced
- [ ] **P2A-A-6.4** `tests/test_p2a_summary.py`: summary report generation
- [ ] **P2A-A-6.5** Cross-test: enrolled cell → run → record → index → summary → all valid

### P2A-A-7 Gates (Unchanged)
- [ ] Central conformance / live transport: `NOT VERIFIED`
- [ ] P2-A physical cells: `NOT VERIFIED` (this automation enables them)
- [ ] Android: `NOT VERIFIED`
- [ ] P2-B: Deferred

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `scripts/p2a_enroll.py` | **CREATE** | Cell enrollment per RA-1 template |
| `scripts/p2a_run.py` | **CREATE** | Single-cell measurement run orchestration |
| `scripts/p2a_orchestrate.py` | **CREATE** | Multi-cell campaign orchestration |
| `scripts/p2a_summary.py` | **CREATE** | Summary report generation |
| `core/p2a_automation.py` | **CREATE** | Shared automation logic (enrollment, run, filing) |
| `tests/test_p2a_automation.py` | **CREATE** | SIMULATION tests |

### Shared Module: `core/p2a_automation.py`
```python
"""P2-A measurement automation shared logic (stdlib only)."""

from __future__ import annotations
import json
import subprocess
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

from .measure_record import validate_measure_record, apply_measure_defaults


@dataclass
class EnrolledCell:
    cell_id: str
    model: str
    oem: str
    os_build: str
    transport: str  # "android" | "desktop" | "simulation"
    endpoint: str   # adb serial, ssh host, or "sim"
    wasl_version: str
    enrolled_at: int  # unix ms
    metadata: dict


def enroll_android(template_path: Path, adb_serial: str) -> EnrolledCell:
    """Enroll Android cell per RA-1 template via ADB."""
    # Read template
    template = json.loads(template_path.read_text())
    
    # Verify device matches template via ADB
    # adb -s <serial> shell getprop ro.product.model
    # adb -s <serial> shell getprop ro.build.version.sdk
    # ...
    
    # Install WASL Android app (A17)
    # adb -s <serial> install -r wasl-transport.apk
    
    # Grant permissions
    # adb -s <serial> shell pm grant com.wasl.transport android.permission.ACCESS_LOCAL_NETWORK
    # ...
    
    # Configure identity via WASL app intent
    # adb -s <serial> shell am start -n com.wasl.transport/.IdentitySetup
    
    # Verify mDNS discovery
    # ...
    
    return EnrolledCell(
        cell_id=template["cell_id"],
        model=template["model"],
        oem=template["oem"],
        os_build=template["os_build"],
        transport="android",
        endpoint=adb_serial,
        wasl_version=template.get("wasl_version", "0.2.0-sim"),
        enrolled_at=int(time.time() * 1000),
        metadata={"template": template_path.name, "adb_serial": adb_serial}
    )


def enroll_desktop(template_path: Path, ssh_host: str) -> EnrolledCell:
    """Enroll desktop cell per RA-1 template via SSH."""
    template = json.loads(template_path.read_text())
    
    # Verify host matches template via SSH
    # ssh <host> "uname -a && cat /etc/os-release"
    
    # Deploy WASL binary + config
    # scp wasl <host>:~/.local/bin/
    # ssh <host> "wasl init --identity-generate"
    
    # Verify mDNS discovery
    # ...
    
    return EnrolledCell(
        cell_id=template["cell_id"],
        model=template["model"],
        oem=template["oem"],
        os_build=template["os_build"],
        transport="desktop",
        endpoint=ssh_host,
        wasl_version=template.get("wasl_version", "0.2.0-sim"),
        enrolled_at=int(time.time() * 1000),
        metadata={"template": template_path.name, "ssh_host": ssh_host}
    )


def enroll_simulation(template_path: Path) -> EnrolledCell:
    """Enroll SIMULATION cell (for CI)."""
    template = json.loads(template_path.read_text())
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


def run_measurement(cell: EnrolledCell, scenario: str, run: int, candidate: str,
                    simulation: bool = False) -> dict:
    """Run single measurement via TMH harness."""
    # Build wasl measure run command
    cmd = [
        "wasl", "measure", "run",
        "--cell", cell.cell_id,
        "--scenario", scenario,
        "--run", str(run),
        "--candidate", candidate,
    ]
    if simulation:
        cmd.append("--simulation")
    
    # Execute
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    
    if result.returncode != 0:
        return {"ok": False, "error": "harness_failed", "stderr": result.stderr}
    
    # Parse record
    try:
        record = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        return {"ok": False, "error": "invalid_json", "detail": str(e)}
    
    # Validate via RA-3
    ok, err, field = validate_measure_record(record.get("measure_record", record))
    if not ok:
        return {"ok": False, "error": err, "field": field}
    
    return {"ok": True, "measure_record": record}


def file_record(cell_id: str, scenario: str, run: int, candidate: str,
                record: dict, output_dir: Path) -> Path:
    """File measure record per runbook naming convention."""
    timestamp = int(time.time() * 1000)
    filename = f"{scenario}_run{run}_{candidate}_{timestamp}.json"
    cell_dir = output_dir / cell_id
    cell_dir.mkdir(parents=True, exist_ok=True)
    record_path = cell_dir / filename
    record_path.write_text(json.dumps(record, indent=2))
    return record_path


def update_index(cell_id: str, scenario: str, run: int, record_path: Path,
                 output_dir: Path, validated: bool) -> None:
    """Update cell index.json."""
    index_path = output_dir / cell_id / "index.json"
    if index_path.exists():
        index = json.loads(index_path.read_text())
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
    
    index_path.write_text(json.dumps(index, indent=2))
```

---

## 4. Security Considerations

- **ADB/SSH credentials:** Never logged; passed via environment/stdin only
- **Device verification:** Template matching prevents wrong-device enrollment
- **Permission grants:** Only minimum required permissions (ACCESS_LOCAL_NETWORK, Nearby, BT)
- **Record integrity:** RA-3 validation on every record before filing
- **No secrets in records:** Only performance metrics, no keys or content

---

## 5. Disk Gate Compliance

- Zero downloads, zero new deps (stdlib only: `subprocess`, `json`, `pathlib`, `dataclasses`)
- ADB/SSH are system tools, not Python dependencies
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create `core/p2a_automation.py` with shared logic
2. Create `scripts/p2a_enroll.py` (Android ADB + desktop SSH + simulation)
3. Create `scripts/p2a_run.py` (single-cell run orchestration)
4. Create `scripts/p2a_orchestrate.py` (multi-cell campaign)
5. Create `scripts/p2a_summary.py` (markdown summary report)
5. Write `tests/test_p2a_automation.py` (SIMULATION)
6. Run full test suite (49+ new tests)
7. Measure disk before/after
8. Report: `cycle:WASLExec:completed:p2a-measurement-automation`

**Blockers for Physical Verification:**
- Requires physical devices (5 P2-A cells)
- Requires ADB access to Android devices (A1/A2/A3)
- Requires SSH access to desktop hosts (D1/D2)
- Requires WASL Android app (A17) built and signed
- All physical cells remain `NOT VERIFIED` until measured

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:p2a-measurement-automation-spec-delivered
```

---

*Generated by continuous improvement policy cycle 12 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*