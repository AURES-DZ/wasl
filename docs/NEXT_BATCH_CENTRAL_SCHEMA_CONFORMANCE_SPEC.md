# NEXT_BATCH_CENTRAL_SCHEMA_CONFORMANCE_SPEC

**Project:** WASL
**Batch:** Central Telemetry Schema Conformance Verification
**Phase Gate:** Unblocks "Central conformance / live transport: NOT VERIFIED" — required for P2-B evidence credibility
**Priority:** HIGH — validates REP sender against published central schema (GitHub `my-main:docs/TELEMETRY-AGGREGATOR.md`)
**Dependencies:** REP sender implemented (`core/telemetry.py` REP0-7), central schema v1 fetched
**Disk Gate:** Light work only (stdlib, no downloads)

---

## 1. Problem Statement

**Current State:** REP sender implemented and verified (REP0-7: `c65474f`→`41651fa`→`166b3c0`). Central schema v1 fetched from GitHub `my-main:docs/TELEMETRY-AGGREGATOR.md`. But **central conformance is `NOT VERIFIED`** because:
- No automated tests verify payload conforms to central schema
- No test validates field mappings (WASL→central enums)
- No test validates payload cap (4096 bytes), fingerprint format, clock skew tolerance
- No test validates primary transport expectation (MCP gateway `telemetry_report`)
- Security exclusion (SEC-1/2 jobs) verified in code but not tested as conformance

**Required State:** Complete conformance test suite that:
- Validates every REP payload against central schema v1
- Tests all enum mappings (`taskType`, `outcome`)
- Tests fingerprint computation (SHA-256 of `toolId|taskType|errorCode|errorSignature|versionWindow`)
- Tests payload size cap (4096 bytes)
- Tests clock skew constraint (future ≤300000ms from `startedAt`)
- Tests security exclusion (no security-reason jobs in payloads)
- All tests stdlib only, SIMULATION mode, <5s

---

## 2. Central Schema v1 (from GitHub `my-main:docs/TELEMETRY-AGGREGATOR.md`)

### Flat Report Fields
| Field | Type | Required | Constraints |
|-------|------|----------|-------------|
| `v` | integer | ✓ | Schema version (1) |
| `toolId` | string | ✓ | `"wasl"` |
| `projectId` | string | | Project identifier |
| `sessionId` | string | | Session identifier |
| `taskType` | string | ✓ | Enum: `build`, `test`, `deploy`, `runtime`, `sync`, `other` |
| `startedAt` | integer | ✓ | Unix ms, future skew ≤300000ms |
| `durationMs` | integer | ✓ | ≥0 |
| `outcome` | string | ✓ | Enum: `ok`, `fail`, `timeout` |
| `errorCode` | string | | Error code if failed |
| `errorSignature` | string | | SHA-256 fingerprint component |
| `queueDepth` | integer | | Queue depth at start |
| `version` | string | | Tool version |
| `seq` | integer | | Sequence number |

### Payload Constraints
- **Max size:** 4096 bytes (JSON encoded)
- **Primary transport:** MCP gateway `telemetry_report` method
- **Identity:** Certificate-based (mTLS client cert)
- **Fingerprint:** SHA-256(`toolId|taskType|errorCode|errorSignature|versionWindow`)

### WASL→Central Mappings (from REP2 alignment `18957b7`)
| WASL | Central |
|------|---------|
| `transfer` | `runtime` |
| `sync` | `sync` |
| `git` | `other` |
| `Completed` | `ok` |
| `Failed` (timeout reason) | `timeout` |
| `Failed` (other) | `fail` |
| `StorageFull`, `Conflict` | **Not emitted** (resting states, counted in envelope header only) |

---

## 3. Acceptance Criteria (Literal, Testable)

### CS-1 Payload Structure Validation
- [ ] **CS-1.1** Every emitted payload contains all required fields: `v`, `toolId`, `taskType`, `startedAt`, `durationMs`, `outcome`
- [ ] **CS-1.2** `v` = 1 (integer)
- [ ] **CS-1.3** `toolId` = `"wasl"` (string)
- [ ] **CS-1.4** `taskType` ∈ `{build, test, deploy, runtime, sync, other}` (central enum)
- [ ] **CS-1.5** `outcome` ∈ `{ok, fail, timeout}` (central enum)
- [ ] **CS-1.6** `startedAt` = Unix milliseconds (integer), future ≤300000ms from emission time
- [ ] **CS-1.7** `durationMs` ≥ 0 (integer)
- [ ] **CS-1.8** Optional fields present only when applicable: `projectId`, `sessionId`, `errorCode`, `errorSignature`, `queueDepth`, `version`, `seq`

### CS-2 Field Mapping Validation
- [ ] **CS-2.1** WASL `transfer` job → central `taskType` = `runtime`
- [ ] **CS-2.2** WASL `sync` job → central `taskType` = `sync`
- [ ] **CS-2.3** WASL `git`/other job → central `taskType` = `other`
- [ ] **CS-2.4** WASL `Completed` → central `outcome` = `ok`
- [ ] **CS-2.5** WASL `Failed` with timeout reason → central `outcome` = `timeout`
- [ ] **CS-2.6** WASL `Failed` without timeout reason → central `outcome` = `fail`
- [ ] **CS-2.7** WASL `StorageFull`/`Conflict` (resting) → **never emitted** as central report

### CS-3 Fingerprint Validation
- [ ] **CS-3.1** `errorSignature` (when present) = SHA-256(`toolId|taskType|errorCode|errorSignature|versionWindow`) hex lowercase
- [ ] **CS-3.2** `versionWindow` = first 3 chars of `version` (e.g., `"0.2"` from `"0.2.0-sim"`)
- [ ] **CS-3.3** Fingerprint computation matches central spec exactly

### CS-4 Payload Size & Constraints
- [ ] **CS-4.1** JSON-encoded payload ≤ 4096 bytes
- [ ] **CS-4.2** Oversized payload → truncated/rejected with `errorCode` = `payload_too_large`
- [ ] **CS-4.3** `startedAt` future skew ≤ 300000ms (5 min) from emission wall time

### CS-5 Security Exclusion Validation
- [ ] **CS-5.1** No payload emitted for security-reason jobs (SEC-1/2 hardening `eb7ba05`)
- [ ] **CS-5.2** Security-result counters (`security_jobs_total`, `security_jobs_blocked`) never appear in payload fields
- [ ] **CS-5.3** Internal envelope header may contain security counters (not in central payload)

### CS-6 Transport Expectation (Placeholder)
- [ ] **CS-6.1** Payload structured for MCP gateway `telemetry_report` method
- [ ] **CS-6.2** Certificate identity field present (placeholder for live transport)
- [ ] **CS-6.3** Conformance = `NOT VERIFIED` until live named-environment proof

### CS-7 Tests (SIMULATION, stdlib, <5s)
- [ ] **CS-7.1** `tests/test_central_schema_conformance.py` — comprehensive conformance tests
- [ ] **CS-7.2** Test matrix: all job types × all outcomes × field combinations
- [ ] **CS-7.3** Property-based tests: random valid payloads always pass validation
- [ ] **CS-7.4** Negative tests: invalid enums, missing fields, oversized payloads → rejection
- [ ] **CS-7.5** Fingerprint computation tests: known inputs → expected SHA-256
- [ ] **CS-7.6** Security exclusion tests: security jobs produce no central payload
- [ ] **CS-7.7** All tests stdlib only (`json`, `hashlib`, `time`, `unittest`), zero deps
- [ ] **CS-7.8** Test runtime <5s total

---

## 4. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `core/central_schema.py` | **CREATE** | Central schema validation + fingerprint computation (stdlib) |
| `core/telemetry.py` | **MODIFY** | Import `central_schema` for validation (optional, for self-check) |
| `tests/test_central_schema_conformance.py` | **CREATE** | Full conformance test suite |

### Shared Module: `core/central_schema.py`
```python
"""Central telemetry schema validation (stdlib only)."""

from __future__ import annotations
import hashlib
import json
import time
from typing import Any

CENTRAL_SCHEMA_VERSION = 1
TOOL_ID = "wasl"
MAX_PAYLOAD_BYTES = 4096
MAX_FUTURE_SKEW_MS = 300_000

VALID_TASK_TYPES = frozenset({"build", "test", "deploy", "runtime", "sync", "other"})
VALID_OUTCOMES = frozenset({"ok", "fail", "timeout"})

WASL_TO_CENTRAL_TASK = {
    "transfer": "runtime",
    "sync": "sync",
    "git": "other",
    "other": "other",
}

WASL_TO_CENTRAL_OUTCOME = {
    "Completed": "ok",
    "Failed": "fail",  # default, overridden if timeout reason
}

RESTING_STATES = frozenset({"StorageFull", "Conflict"})


def map_task_type(wasl_job_type: str) -> str:
    return WASL_TO_CENTRAL_TASK.get(wasl_job_type, "other")


def map_outcome(wasl_status: str, error_reason: str | None = None) -> str:
    if wasl_status in RESTING_STATES:
        raise ValueError("Resting state not emitted")
    if wasl_status == "Failed" and error_reason and "timeout" in error_reason.lower():
        return "timeout"
    return WASL_TO_CENTRAL_OUTCOME.get(wasl_status, "fail")


def compute_fingerprint(tool_id: str, task_type: str, error_code: str | None,
                        error_signature: str | None, version: str | None) -> str:
    """SHA-256(toolId|taskType|errorCode|errorSignature|versionWindow)"""
    version_window = (version or "")[:3]
    parts = [
        tool_id,
        task_type,
        error_code or "",
        error_signature or "",
        version_window,
    ]
    data = "|".join(parts).encode()
    return hashlib.sha256(data).hexdigest()


def validate_payload(payload: dict) -> tuple[bool, str | None]:
    """Validate payload against central schema v1.
    Returns (True, None) if valid, (False, error_message) if invalid.
    """
    # Required fields
    required = ("v", "toolId", "taskType", "startedAt", "durationMs", "outcome")
    for field in required:
        if field not in payload:
            return False, f"missing_required_field:{field}"

    # Version
    if payload["v"] != CENTRAL_SCHEMA_VERSION:
        return False, f"invalid_schema_version:{payload['v']}"

    # Tool ID
    if payload["toolId"] != TOOL_ID:
        return False, f"invalid_tool_id:{payload['toolId']}"

    # Enums
    if payload["taskType"] not in VALID_TASK_TYPES:
        return False, f"invalid_task_type:{payload['taskType']}"
    if payload["outcome"] not in VALID_OUTCOMES:
        return False, f"invalid_outcome:{payload['outcome']}"

    # startedAt: integer, future skew ≤ 5 min
    started_at = payload["startedAt"]
    if not isinstance(started_at, int):
        return False, "startedAt_not_integer"
    now_ms = int(time.time() * 1000)
    if started_at > now_ms + MAX_FUTURE_SKEW_MS:
        return False, f"startedAt_future_skew_exceeded:{started_at - now_ms}ms"

    # durationMs: integer ≥ 0
    duration = payload["durationMs"]
    if not isinstance(duration, int) or duration < 0:
        return False, "durationMs_invalid"

    # Payload size
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    if len(encoded) > MAX_PAYLOAD_BYTES:
        return False, f"payload_too_large:{len(encoded)}bytes"

    # Fingerprint validation (if errorSignature present)
    if "errorSignature" in payload and payload["errorSignature"]:
        expected = compute_fingerprint(
            payload["toolId"],
            payload["taskType"],
            payload.get("errorCode"),
            payload.get("errorSignature"),
            payload.get("version"),
        )
        if payload["errorSignature"] != expected:
            return False, "fingerprint_mismatch"

    return True, None


def build_central_payload(
    wasl_job_type: str,
    wasl_status: str,
    started_at_ms: int,
    duration_ms: int,
    error_code: str | None = None,
    error_reason: str | None = None,
    project_id: str | None = None,
    session_id: str | None = None,
    queue_depth: int | None = None,
    version: str | None = None,
    seq: int | None = None,
) -> dict | None:
    """Build central payload from WASL job data.
    Returns None for resting states (not emitted).
    """
    if wasl_status in RESTING_STATES:
        return None

    task_type = map_task_type(wasl_job_type)
    outcome = map_outcome(wasl_status, error_reason)

    payload = {
        "v": CENTRAL_SCHEMA_VERSION,
        "toolId": TOOL_ID,
        "taskType": task_type,
        "startedAt": started_at_ms,
        "durationMs": duration_ms,
        "outcome": outcome,
    }

    if project_id:
        payload["projectId"] = project_id
    if session_id:
        payload["sessionId"] = session_id
    if error_code:
        payload["errorCode"] = error_code
    if queue_depth is not None:
        payload["queueDepth"] = queue_depth
    if version:
        payload["version"] = version
    if seq is not None:
        payload["seq"] = seq

    # Compute fingerprint if error present
    if error_code:
        payload["errorSignature"] = compute_fingerprint(
            TOOL_ID, task_type, error_code, None, version
        )

    # Validate before return
    ok, err = validate_payload(payload)
    if not ok:
        raise ValueError(f"Generated invalid payload: {err}")

    return payload
```

---

## 5. Security Considerations

- **No secrets in payload:** Fingerprint uses only public/error fields, no private keys
- **Size limit enforced:** Prevents amplification/DoS via oversized telemetry
- **Clock skew bounded:** Prevents timestamp manipulation
- **Security exclusion verified:** Tests ensure SEC-1/2 jobs never leak to central

---

## 6. Disk Gate Compliance

- Zero downloads, zero new dependencies (stdlib only: `hashlib`, `json`, `time`, `typing`)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 7. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create `core/central_schema.py` with validation + fingerprint + builder
2. Create `tests/test_central_schema_conformance.py` (full test matrix)
3. Optionally integrate validation into `core/telemetry.py` REP sender (self-check)
4. Run full test suite (49+ new tests)
5. Measure disk before/after
6. Report: `cycle:WASLExec:completed:central-schema-conformance`

**Blockers for Live Verification:**
- Requires MCP gateway `telemetry_report` endpoint (live named environment)
- Requires certificate identity (mTLS client cert)
- Until then: central conformance = `NOT VERIFIED` (tests pass in SIMULATION only)

---

## 8. Monitoring Line (Research Handoff)

```
research:wasl:1:1:central-schema-conformance-spec-delivered
```

---

*Generated by continuous improvement policy cycle 9 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*