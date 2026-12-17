# NEXT_BATCH_RA3_MEASURE_RECORD_UNIFICATION_SPEC

**Project:** WASL
**Batch:** RA-3 — Measure Record Completeness Gate Unification (Critical for P2-A/P2-B)
**Phase Gate:** Enforces measurement integrity — blocks incomplete/forged records in BOTH paths
**Priority:** HIGH — unblocks P2-A measurement infrastructure, required for P2-B decision
**Dependencies:** F1 batch complete (REP0-7, SEC-1/2), `p2a_record.py` exists, daemon handler exists
**Disk Gate:** Light work only (stdlib, no downloads)

---

## 1. Problem Statement

**Current State (Duplicated Logic):**
- `scripts/p2a_record.py` — CLI tool for operators to build measurement records (lines 94-148 `build_record()`)
- `core/daemon.py` — Daemon handler `_measure_record()` (lines 739-832)
- **Both implement identical validation logic** for:
  - Field allowlist (`_MEASURE_FIELDS` / `ALLOWLIST`)
  - Network sub-object fields (`_MEASURE_NETWORK_FIELDS` / `NETWORK_FIELDS`)
  - Kill proof sub-object fields (`_MEASURE_KILL_FIELDS` / inline)
  - Forbidden field scanning (`_measure_scan_forbidden` / `scan_forbidden`)
  - **RA-3 Completeness Gates:**
    - M2 scenario: requires `kill_proof{done_bytes_at_kill, total_bytes}` as integers with `done < total`
    - M1/M4 scenarios: require `cpu_pct`, `cpu_source`, `ram_peak`, `ram_source`
- **Risk:** Divergence → records accepted by one path, rejected by the other → measurement integrity failure

**Required State (Unified):**
- Single source of truth in `core/measure_record.py`
- Both paths import and use shared validation
- Identical error codes and rejection behavior
- Tests verify both paths reject same invalid records

---

## 2. Acceptance Criteria (Literal, Testable)

### RA3-1 Shared Module Creation
- [ ] **RA3-1.1** Create `core/measure_record.py` with:
  - `MEASURE_FIELDS` (frozenset) — all allowed top-level fields
  - `MEASURE_NETWORK_FIELDS` (frozenset) — allowed `network` sub-fields
  - `MEASURE_KILL_FIELDS` (frozenset) — allowed `kill_proof` sub-fields
  - `FORBIDDEN_KEY_PARTS` (tuple) — forbidden substrings in field names
  - `FORBIDDEN_EXACT_KEYS` (frozenset) — exact forbidden field names (lowercase)
  - `VALID_SCENARIOS` = `{"M1", "M2", "M3", "M4"}`
  - `VALID_CANDIDATES` = `{"off", "mtls-tcp", "quinn", "iroh"}`
  - `VALID_RUNS` = `{1, 2, 3}`

- [ ] **RA3-1.2** `scan_forbidden(node) -> str | None` — returns offending field name (never content)
- [ ] **RA3-1.3** `validate_measure_record(record: dict) -> tuple[bool, str | None, str | None]`
  - Returns `(True, None, None)` if valid
  - Returns `(False, error_code, field)` if invalid
  - Error codes: `forbidden_field`, `unknown_field`, `unknown_network_field`, `unknown_kill_field`, `invalid_scenario`, `invalid_candidate`, `invalid_run`, `incomplete_measure_fields`, `job_not_found`

- [ ] **RA3-1.4** `apply_measure_defaults(record: dict, candidate: str, job_counters: dict | None) -> dict`
  - Adds `transport_baseline = "mTLS/TCP"`
  - Adds `candidate_implemented = (candidate == "mtls-tcp")`
  - Merges job counters (bytes_total, segments_sent_total, segments_verified, resent_verified)
  - Removes `job_id` from output
  - Sets default `verdict = "NOT VERIFIED"`

### RA3-2 Completeness Gates (RA-3 Core Requirement)
- [ ] **RA3-2.1** M2 scenario validation:
  - `kill_proof` must be dict
  - `done_bytes_at_kill` and `total_bytes` must be present
  - Both must be `int` (not `bool`) and `>= 0`
  - Must satisfy `done_bytes_at_kill < total_bytes`
  - **Rejection:** `incomplete_measure_fields` with field `"kill_proof"`

- [ ] **RA3-2.2** M1/M4 scenario validation:
  - `cpu_pct` and `ram_peak` must be `int` or `float` (not `bool`)
  - `cpu_source` and `ram_source` must be non-empty `str`
  - **Rejection:** `incomplete_measure_fields` with specific field name

- [ ] **RA3-2.3** M3 scenario: no additional completeness requirements (baseline transport)

### RA3-3 Path Unification
- [ ] **RA3-3.1** `scripts/p2a_record.py` imports from `core.measure_record`:
  - Uses `validate_measure_record()` for all validation
  - Uses `apply_measure_defaults()` for output
  - Removes local `ALLOWLIST`, `NETWORK_FIELDS`, `CANDIDATES`, `scan_forbidden`, `build_record` validation logic
  - Keeps CLI argument parsing and `counters_from_db()`

- [ ] **RA3-3.2** `core/daemon.py` imports from `core.measure_record`:
  - `_measure_record()` uses `validate_measure_record()`
  - Uses `apply_measure_defaults()` for sanitization
  - Removes local `_MEASURE_FIELDS`, `_MEASURE_NETWORK_FIELDS`, `_MEASURE_KILL_FIELDS`, `_FORBIDDEN_KEY_PARTS`
  - Removes local `_measure_scan_forbidden()` and validation logic
  - Keeps job lookup, event logging, and store integration

### RA3-4 Error Code Consistency
- [ ] **RA3-4.1** Both paths return identical error codes for identical invalid inputs
- [ ] **RA3-4.2** Error codes (literal strings):
  - `measure_record_forbidden_field`
  - `measure_record_unknown_field`
  - `measure_record_unknown_network_field`
  - `measure_record_unknown_kill_field`
  - `invalid_measure_scenario`
  - `invalid_measure_candidate`
  - `invalid_measure_run`
  - `incomplete_measure_fields`
  - `job_not_found`

### RA3-5 Tests (SIMULATION, stdlib, <5s)
- [ ] **RA3-5.1** `tests/test_measure_record_shared.py` — shared module unit tests:
  - Valid M1/M2/M3/M4 records pass
  - Forbidden fields rejected (`forbidden_field`)
  - Unknown fields rejected (`unknown_field`)
  - Invalid scenario/candidate/run rejected
  - M2: missing kill_proof, non-int values, done>=total → `incomplete_measure_fields`
  - M1/M4: missing cpu/ram fields, wrong types → `incomplete_measure_fields`
  - `apply_measure_defaults` adds baseline flags and merges counters

- [ ] **RA3-5.2** `tests/test_p2a_record_cli.py` — CLI integration tests:
  - Valid record via CLI → stdout JSON with defaults applied
  - Invalid record via CLI → stderr JSON error with correct code
  - `--db` + `--job-id` merges counters correctly
  - `--extra-json` merged before validation

- [ ] **RA3-5.3** `tests/test_daemon_measure_record.py` — daemon handler tests (extend existing):
  - Valid record → `{"ok": True, "measure_record": ...}` with defaults
  - Invalid record → `{"ok": False, "error": ..., "field": ...}` with correct code
  - Job not found → `job_not_found`
  - Event logging for both accept/reject

- [ ] **RA3-5.4** Cross-path consistency test:
  - Same invalid record rejected by both CLI and daemon with identical error code/field
  - Same valid record produces equivalent sanitized output (modulo job counters)

- [ ] **RA3-5.5** All tests stdlib only, zero deps, SIMULATION mode

### RA3-6 Gates (Unchanged)
- [ ] Central conformance / live transport: `NOT VERIFIED`
- [ ] P2-A physical cells: `NOT VERIFIED`
- [ ] Android: `NOT VERIFIED`
- [ ] P2-B: Deferred

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `core/measure_record.py` | **CREATE** | Shared validation + defaults module |
| `scripts/p2a_record.py` | **MODIFY** | Import shared, remove local validation |
| `core/daemon.py` | **MODIFY** | Import shared, remove local validation |
| `tests/test_measure_record_shared.py` | **CREATE** | Shared module unit tests |
| `tests/test_p2a_record_cli.py` | **CREATE** | CLI integration tests |
| `tests/test_daemon_measure_record.py` | **MODIFY** | Extend existing tests for consistency |

### Shared Module Structure (`core/measure_record.py`)
```python
"""Shared measure record validation and sanitization (stdlib only)."""

from __future__ import annotations
import re
from typing import Any

# --- Allowlists ---
MEASURE_FIELDS = frozenset({
    "cell", "model", "oem", "os_build", "wasl_commit", "scenario", "run",
    "candidate", "candidate_implemented", "transport_baseline", "network",
    "verdict", "reason", "duration_s", "bytes_total", "segments_sent_total",
    "segments_verified", "resent_verified", "resume_first_chunk_s",
    "resume_complete_s", "discovery_s", "kill_proof", "cpu_pct",
    "cpu_source", "ram_peak", "ram_source", "pct_start", "pct_end",
    "pct_per_gib", "mah_per_gib", "temp_start_c", "temp_end_c",
    "segment_delay_ms", "job_id",
})

MEASURE_NETWORK_FIELDS = frozenset({"ap", "band", "rtt_ms", "nat_case"})
MEASURE_KILL_FIELDS = frozenset({"done_bytes_at_kill", "total_bytes"})

FORBIDDEN_EXACT_KEYS = frozenset({
    "src", "dest", "peer_fp", "peer_addr", "address", "ip", "ip_address",
    "content", "file_content", "token", "api_key", "dest_dir", "filename",
    "file_name", "file_path",
})
FORBIDDEN_KEY_PARTS = ("path", "secret", "serial", "fingerprint",
                       "password", "private_key")

VALID_SCENARIOS = frozenset({"M1", "M2", "M3", "M4"})
VALID_CANDIDATES = frozenset({"off", "mtls-tcp", "quinn", "iroh"})
VALID_RUNS = frozenset({1, 2, 3})


def scan_forbidden(node: Any) -> str | None:
    """Return offending field name (never its content) or None."""
    if isinstance(node, dict):
        for k, v in node.items():
            lk = str(k).lower()
            if lk in FORBIDDEN_EXACT_KEYS or any(p in lk for p in FORBIDDEN_KEY_PARTS):
                return str(k)
            hit = scan_forbidden(v)
            if hit:
                return hit
    elif isinstance(node, (list, tuple)):
        for item in node:
            hit = scan_forbidden(item)
            if hit:
                return hit
    elif isinstance(node, str):
        if re.fullmatch(r"[0-9a-f]{64}", node.strip()) or "PRIVATE KEY" in node:
            return "<value>"
    return None


def validate_measure_record(record: dict) -> tuple[bool, str | None, str | None]:
    """
    Validate a measure record.
    Returns (True, None, None) if valid.
    Returns (False, error_code, field) if invalid.
    """
    if not isinstance(record, dict):
        return False, "measure_record_not_object", "<record>"

    bad = scan_forbidden(record)
    if bad:
        return False, "measure_record_forbidden_field", bad

    for k in record:
        if k not in MEASURE_FIELDS:
            return False, "measure_record_unknown_field", str(k)

    for sub_key, allowed in (("network", MEASURE_NETWORK_FIELDS),
                              ("kill_proof", MEASURE_KILL_FIELDS)):
        sub_obj = record.get(sub_key)
        if isinstance(sub_obj, dict):
            for k in sub_obj:
                if k not in allowed:
                    return False, f"measure_record_unknown_{sub_key}_field", str(k)
        elif sub_obj is not None:
            return False, f"measure_{sub_key}_not_object", sub_key

    candidate = record.get("candidate")
    if candidate is not None and candidate not in VALID_CANDIDATES:
        return False, "invalid_measure_candidate", str(candidate)

    scenario = record.get("scenario")
    if scenario is not None and scenario not in VALID_SCENARIOS:
        return False, "invalid_measure_scenario", str(scenario)

    run_no = record.get("run")
    if run_no is not None and run_no not in VALID_RUNS:
        return False, "invalid_measure_run", str(run_no)

    # RA-3 Completeness Gates
    if scenario == "M2":
        kp = record.get("kill_proof")
        if not isinstance(kp, dict):
            return False, "incomplete_measure_fields", "kill_proof"
        done_b, total_b = kp.get("done_bytes_at_kill"), kp.get("total_bytes")
        if not (isinstance(done_b, int) and not isinstance(done_b, bool)
                and isinstance(total_b, int) and not isinstance(total_b, bool)
                and done_b >= 0 and done_b < total_b):
            return False, "incomplete_measure_fields", "kill_proof"

    if scenario in ("M1", "M4"):
        for f in ("cpu_pct", "cpu_source", "ram_peak", "ram_source"):
            v = record.get(f)
            if f in ("cpu_source", "ram_source"):
                if not isinstance(v, str) or not v.strip():
                    return False, "incomplete_measure_fields", f
            elif not isinstance(v, (int, float)) or isinstance(v, bool):
                return False, "incomplete_measure_fields", f

    return True, None, None


def apply_measure_defaults(record: dict, candidate: str, job_counters: dict | None) -> dict:
    """Apply daemon-forced semantics and merge job counters."""
    sanitized = {k: v for k, v in record.items() if k != "job_id"}
    sanitized["transport_baseline"] = "mTLS/TCP"
    sanitized["candidate_implemented"] = (candidate == "mtls-tcp")
    sanitized.setdefault("verdict", "NOT VERIFIED")
    if job_counters:
        sanitized.update(job_counters)
    return sanitized
```

---

## 4. Security Considerations

- **Forbidden field scanning** prevents accidental leakage of paths, secrets, fingerprints, private keys
- **No content exposure** — error returns field name only, never field value
- **Completeness gates** prevent forged/incomplete measurement records from polluting P2-A dataset
- **Single source of truth** eliminates divergence attack surface

---

## 5. Disk Gate Compliance

- Zero downloads, zero new dependencies (stdlib only: `re`, `typing`, `frozenset`)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create `core/measure_record.py` with shared validation logic
2. Refactor `scripts/p2a_record.py` to import and use shared module
3. Refactor `core/daemon.py` `_measure_record()` to import and use shared module
4. Create `tests/test_measure_record_shared.py` (unit tests)
5. Create `tests/test_p2a_record_cli.py` (CLI integration tests)
6. Extend `tests/test_measure_candidate.py` for cross-path consistency
7. Run full test suite (49+ tests)
8. Measure disk before/after
9. Report: `cycle:WASLExec:completed:RA3-measure-record-unification`

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:RA3-measure-record-unification-spec-delivered
```

---

*Generated by continuous improvement policy cycle 5 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*