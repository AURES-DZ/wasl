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
                        version: str | None) -> str:
    """SHA-256(toolId|taskType|errorCode||versionWindow) - errorSignature component is empty."""
    version_window = (version or "")[:3]
    parts = [
        tool_id,
        task_type,
        error_code or "",
        "",  # errorSignature component (empty per central spec - it's the output, not input)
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
            TOOL_ID, task_type, error_code, version
        )

    # Validate before return
    ok, err = validate_payload(payload)
    if not ok:
        raise ValueError(f"Generated invalid payload: {err}")

    return payload