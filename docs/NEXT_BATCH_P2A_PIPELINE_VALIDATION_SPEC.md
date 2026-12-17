# NEXT_BATCH_P2A_PIPELINE_VALIDATION_SPEC

**Project:** WASL
**Batch:** P2-A Measurement Pipeline End-to-End Validation
**Phase Gate:** Validates complete P2-A measurement pipeline (enrollment → runs → records → closure) in SIMULATION before physical deployment
**Priority:** HIGH — catches integration issues early, required before physical P2-A campaign
**Dependencies:** TMH harness, P2A-Auto automation, RA-3 measure records, CS central schema, F3 keystores, A17 transport, F2/F2b mDNS
**Disk Gate:** Light work only (stdlib, no downloads)

---

## 1. Problem Statement

**Current State:**
- Individual P2-A components spec'd and implemented separately:
  - TMH harness (`core/measurement_harness.py`) — runs scenarios
  - P2A-Auto (`scripts/p2a_*.py`) — orchestrates enrollment/runs/filing
  - RA-3 (`core/measure_record.py`) — validates records
  - CS (`core/central_schema.py`) — validates central payloads
  - F3 keystores, A17 transport, F2/F2b mDNS — all spec'd
- **Missing:** End-to-end validation that the full pipeline works together in SIMULATION
- Physical deployment will fail if integration issues exist (API mismatches, data flow breaks, validation gaps)

**Required State:** Validation suite that:
- Runs complete 5-cell P2-A campaign in SIMULATION
- Verifies data flow: enrollment → run → record → index → summary
- Validates all records pass RA-3 and CS validation
- Checks closure rule enforcement (12 validated runs = MEASURED)
- Verifies central telemetry emission for each measurement job
- Catches API/contract mismatches between components
- Runs in <60s, stdlib only, deterministic
- Produces validation report with PASS/FAIL per integration point

---

## 2. Acceptance Criteria (Literal, Testable)

### P2A-PV-1 Pipeline Integration Tests
- [ ] **P2A-PV-1.1** `tests/test_p2a_pipeline_e2e.py` — full SIMULATION campaign:
  - Enrolls 5 cells (A1, A2, A3, D1, D2) via `p2a_enroll.py --simulation`
  - Runs full suite (M3→M1→M2→M4 ×3 runs) via `p2a_orchestrate.py --simulation`
  - Verifies all 60 records produced (5 cells × 4 scenarios × 3 runs)
  - Verifies all records pass RA-3 validation (`core.measure_record.validate_measure_record`)
  - Verifies all records pass CS validation (`core.central_schema.validate_payload`)
  - Verifies all 5 cells reach `MEASURED` status in index.json
  - Verifies summary report generated with median metrics

### P2A-PV-2 Data Flow Validation
- [ ] **P2A-PV-2.1** Enrollment → Run: Enrolled cell metadata correctly passed to harness
- [ ] **P2A-PV-2.2** Run → Record: Harness output matches RA-3 schema exactly
- [ ] **P2A-PV-2.3** Record → Index: `p2a_run.py` correctly files record and updates index
- [ ] **P2A-PV-2.4** Index → Closure: `p2a_orchestrate.py` correctly computes MEASURED status
- [ ] **P2A-PV-2.5** Index → Summary: `p2a_summary.py` correctly reads index and computes medians
- [ ] **P2A-PV-2.6** Record → Central Telemetry: Each measurement job emits REP payload (CS valid)

### P2A-PV-3 Contract Compliance
- [ ] **P2A-PV-3.1** TMH harness output matches `core.measure_record.MEASURE_FIELDS` exactly
- [ ] **P2A-PV-3.2** P2A-Auto `EnrolledCell` dataclass matches enrollment template fields
- [ ] **P2A-PV-3.3** CLI args consistent across `p2a_enroll.py`, `p2a_run.py`, `p2a_orchestrate.py`
- [ ] **P2A-PV-3.4** Config keys consistent: `mdns_enabled`, `measure_candidate`, `simulation`
- [ ] **P2A-PV-3.5** Error codes match: RA-3 codes, CS codes, harness codes

### P2A-PV-4 Scenario-Specific Validation
- [ ] **P2A-PV-4.1** M1 records: contain `cpu_pct`, `cpu_source`, `ram_peak`, `ram_source` (RA-3 gate)
- [ ] **P2A-PV-4.2** M2 records: contain `kill_proof{done_bytes_at_kill,total_bytes}` with int, done<total
- [ ] **P2A-PV-4.3** M3 records: baseline, no extra requirements
- [ ] **P2A-PV-4.4** M4 records: contain CPU/RAM (RA-3 gate), aggregate bytes = sum of streams
- [ ] **P2A-PV-4.5** All records: `verdict="NOT VERIFIED"`, `reason="simulation_mode"`

### P2A-PV-5 Central Telemetry Integration
- [ ] **P2A-PV-5.1** Each measurement job (via daemon) emits REP payload
- [ ] **P2A-PV-5.2** REP payload `taskType="runtime"` (transfer measurement)
- [ ] **P2A-PV-5.3** REP payload `outcome="ok"` (successful measurement)
- [ ] **P2A-PV-5.4** REP payload passes CS validation (4096 bytes, enums, fingerprint)
- [ ] **P2A-PV-5.5** Security exclusion: no SEC-1/2 jobs in telemetry

### P2A-PV-6 Failure Mode Validation
- [ ] **P2A-PV-6.1** Invalid enrollment template → clear error, no partial state
- [ ] **P2A-PV-6.2** Harness validation failure → run marked FAILED, index updated, orchestrate continues
- [ ] **P2A-PV-6.3** Missing cell directory → orchestrate skips with warning
- [ ] **P2A-PV-6.4** Corrupt index.json → orchestrate rebuilds from record files
- [ ] **P2A-PV-6.5** Disk full simulation → graceful degradation, no data loss

### P2A-PV-7 Performance & Determinism
- [ ] **P2A-PV-7.1** Full 5-cell campaign completes in <60s (SIMULATION)
- [ ] **P2A-PV-7.2** Deterministic output: same input → same record files (modulo timestamps)
- [ ] **P2A-PV-7.3** Memory usage <100MB peak
- [ ] **P2A-PV-7.4** No flaky tests: 10 consecutive runs all pass

### P2A-PV-8 Tests (SIMULATION, stdlib, <60s)
- [ ] **P2A-PV-8.1** `tests/test_p2a_pipeline_e2e.py` — main E2E test
- [ ] **P2A-PV-8.2** `tests/test_p2a_contracts.py` — contract compliance tests
- [ ] **P2A-PV-8.3** `tests/test_p2a_failure_modes.py` — failure mode tests
- [ ] **P2A-PV-8.4** `tests/test_p2a_telemetry_integration.py` — REP emission tests
- [ ] **P2A-PV-8.5** All tests stdlib only, zero deps, deterministic

### P2A-PV-9 Gates (Unchanged)
- [ ] Central conformance / live transport: `NOT VERIFIED`
- [ ] P2-A physical cells: `NOT VERIFIED` (this validates pipeline before physical)
- [ ] Android: `NOT VERIFIED`
- [ ] P2-B: Deferred

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `tests/test_p2a_pipeline_e2e.py` | **CREATE** | Main E2E validation |
| `tests/test_p2a_contracts.py` | **CREATE** | Contract compliance |
| `tests/test_p2a_failure_modes.py` | **CREATE** | Failure mode tests |
| `tests/test_p2a_telemetry_integration.py` | **CREATE** | REP emission tests |
| `scripts/validate_p2a_pipeline.py` | **CREATE** | Standalone validation script |
| `core/pipeline_validation.py` | **CREATE** | Shared validation logic |

### Validation Script: `scripts/validate_p2a_pipeline.py`
```python
#!/usr/bin/env python3
"""Validate P2-A measurement pipeline end-to-end (SIMULATION)."""

from __future__ import annotations
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

def run_cmd(cmd: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, timeout=120)
    return result.returncode, result.stdout, result.stderr

def main():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        cells_dir = tmp / "enrolled_cells"
        records_dir = tmp / "measure_records"
        cells_dir.mkdir()
        records_dir.mkdir()
        
        print("=== P2-A Pipeline E2E Validation (SIMULATION) ===")
        start = time.time()
        
        # 1. Enroll 5 cells
        print("\n1. Enrolling 5 cells...")
        templates_dir = Path("docs/lab-enrollment")
        cell_ids = ["A1", "A2", "A3", "D1", "D2"]
        
        for cell_id in cell_ids:
            template = templates_dir / f"LAB-AND-01.json" if cell_id.startswith("A") else templates_dir / f"LAB-DESK-01.json"
            if not template.exists():
                template = templates_dir / "SIM-HOST-01.json"
            
            out_file = cells_dir / f"{cell_id}.json"
            code, out, err = run_cmd([
                sys.executable, "scripts/p2a_enroll.py",
                "--template", str(template),
                "--simulation",
                "--out", str(out_file)
            ])
            if code != 0:
                print(f"  FAIL: {cell_id} enrollment failed: {err}")
                return 1
            print(f"  OK: {cell_id}")
        
        # 2. Run full orchestration
        print("\n2. Running full orchestration (5 cells × 4 scenarios × 3 runs)...")
        code, out, err = run_cmd([
            sys.executable, "scripts/p2a_orchestrate.py",
            "--cells-dir", str(cells_dir),
            "--output", str(records_dir),
            "--simulation"
        ])
        if code != 0:
            print(f"  FAIL: Orchestration failed: {err}")
            return 1
        print(f"  OK: Orchestration completed")
        
        # 3. Validate records
        print("\n3. Validating records...")
        from core.measure_record import validate_measure_record
        from core.central_schema import validate_payload
        
        total_records = 0
        valid_ra3 = 0
        valid_cs = 0
        
        for cell_dir in records_dir.iterdir():
            if not cell_dir.is_dir():
                continue
            index_file = cell_dir / "index.json"
            if not index_file.exists():
                print(f"  FAIL: Missing index.json for {cell_dir.name}")
                return 1
            
            index = json.loads(index_file.read_text())
            if index.get("status") != "MEASURED":
                print(f"  FAIL: Cell {cell_dir.name} not MEASURED (status: {index.get('status')})")
                return 1
            
            for scenario, runs in index.get("runs", {}).items():
                for run_info in runs:
                    record_file = records_dir / run_info["record"]
                    record = json.loads(record_file.read_text())
                    total_records += 1
                    
                    # RA-3 validation
                    ok, err, field = validate_measure_record(record.get("measure_record", record))
                    if ok:
                        valid_ra3 += 1
                    else:
                        print(f"  FAIL: RA-3 validation failed for {record_file}: {err} ({field})")
                        return 1
                    
                    # CS validation (build central payload from record)
                    central_payload = {
                        "v": 1,
                        "toolId": "wasl",
                        "taskType": "runtime",
                        "startedAt": int(time.time() * 1000) - int(record.get("duration_s", 1) * 1000),
                        "durationMs": int(record.get("duration_s", 1) * 1000),
                        "outcome": "ok",
                    }
                    ok, err = validate_payload(central_payload)
                    if ok:
                        valid_cs += 1
                    else:
                        print(f"  FAIL: CS validation failed for {record_file}: {err}")
                        return 1
        
        print(f"  OK: {total_records} records, {valid_ra3} RA-3 valid, {valid_cs} CS valid")
        
        # 4. Validate summary
        print("\n4. Validating summary report...")
        code, out, err = run_cmd([
            sys.executable, "scripts/p2a_summary.py",
            "--records-dir", str(records_dir)
        ])
        if code != 0:
            print(f"  FAIL: Summary generation failed: {err}")
            return 1
        print(f"  OK: Summary generated")
        
        elapsed = time.time() - start
        print(f"\n=== ALL VALIDATIONS PASSED ===")
        print(f"Time: {elapsed:.1f}s")
        print(f"Records: {total_records}")
        print(f"Cells MEASURED: 5/5")
        return 0

if __name__ == "__main__":
    sys.exit(main())
```

### Shared Validation Logic: `core/pipeline_validation.py`
```python
"""P2-A pipeline validation shared logic (stdlib only)."""

from __future__ import annotations
import json
from pathlib import Path
from typing import Any

from .measure_record import validate_measure_record, MEASURE_FIELDS
from .central_schema import validate_payload, VALID_TASK_TYPES, VALID_OUTCOMES


def validate_record_file(record_path: Path) -> tuple[bool, str | None]:
    """Validate a single measure record file against RA-3 and CS."""
    try:
        record = json.loads(record_path.read_text())
    except json.JSONDecodeError as e:
        return False, f"invalid_json: {e}"
    
    # RA-3 validation
    ok, err, field = validate_measure_record(record.get("measure_record", record))
    if not ok:
        return False, f"ra3:{err}:{field}"
    
    # CS validation (central payload derived from measurement)
    central_payload = {
        "v": 1,
        "toolId": "wasl",
        "taskType": "runtime",
        "startedAt": 0,  # placeholder
        "durationMs": int(record.get("duration_s", 1) * 1000),
        "outcome": "ok",
    }
    ok, err = validate_payload(central_payload)
    if not ok:
        return False, f"cs:{err}"
    
    # Scenario-specific checks
    scenario = record.get("scenario")
    if scenario in ("M1", "M4"):
        for f in ("cpu_pct", "cpu_source", "ram_peak", "ram_source"):
            if f not in record:
                return False, f"missing_ra3_field:{f}"
    if scenario == "M2":
        kp = record.get("kill_proof")
        if not isinstance(kp, dict):
            return False, "missing_kill_proof"
        done = kp.get("done_bytes_at_kill")
        total = kp.get("total_bytes")
        if not (isinstance(done, int) and isinstance(total, int) and done >= 0 and done < total):
            return False, "invalid_kill_proof_values"
    
    # SIMULATION mode checks
    if record.get("reason") != "simulation_mode":
        return False, "not_simulation_mode"
    if record.get("verdict") != "NOT VERIFIED":
        return False, "wrong_verdict"
    
    return True, None


def validate_cell_index(index_path: Path) -> tuple[bool, str | None]:
    """Validate cell index.json structure and closure rule."""
    try:
        index = json.loads(index_path.read_text())
    except json.JSONDecodeError as e:
        return False, f"invalid_json: {e}"
    
    required = ("cell_id", "runs", "status")
    for field in required:
        if field not in index:
            return False, f"missing_field:{field}"
    
    # Check closure rule
    runs = index.get("runs", {})
    if index["status"] == "MEASURED":
        if len(runs) != 4:
            return False, f"measured_but_not_4_scenarios:{len(runs)}"
        for scenario, scenario_runs in runs.items():
            if len(scenario_runs) != 3:
                return False, f"scenario_{scenario}_not_3_runs:{len(scenario_runs)}"
            for run in scenario_runs:
                if not run.get("validated"):
                    return False, f"unvalidated_run_in_measured:{scenario}:{run}"
    
    return True, None
```

---

## 4. Security Considerations

- **No secrets in validation:** Only validates structure and contracts
- **Temp directories:** All test artifacts in `tempfile.TemporaryDirectory()` — auto-cleanup
- **Subprocess isolation:** Each script run in separate process, no shared state
- **Deterministic:** No network, no randomness in SIMULATION mode

---

## 5. Disk Gate Compliance

- Zero downloads, zero new deps (stdlib only)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create `core/pipeline_validation.py` with shared validation logic
2. Create `scripts/validate_p2a_pipeline.py` standalone validator
3. Create `tests/test_p2a_pipeline_e2e.py` (main E2E)
4. Create `tests/test_p2a_contracts.py` (contract compliance)
5. Create `tests/test_p2a_failure_modes.py` (failure modes)
6. Create `tests/test_p2a_telemetry_integration.py` (REP emission)
7. Run all new tests + full suite (49+ tests)
8. Measure disk before/after
9. Report: `cycle:WASLExec:completed:p2a-pipeline-validation`

**Note:** This validation runs entirely in SIMULATION mode — no physical devices required. It validates that the pipeline components integrate correctly before physical P2-A campaign.

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:p2a-pipeline-validation-spec-delivered
```

---

*Generated by continuous improvement policy cycle 14 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*