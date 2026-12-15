"""Diagnostics telemetry sender (REP-1..3): derived, aggregated, scheduled.

Derived ONLY from existing activity sources (jobs, job_events,
discovery_attempts, network_log) — no second log. Aggregated fields
only: task type/policy, attempt counts, duration/size BUCKETS,
classified failure signatures, provider/result counters, queue depth,
version and collection window. Excluded by construction: file names or
paths (manifests are never read here), contents, peer identities or
addresses, chunk hashes, and security-sensitive jobs/events
(AbandonedSecurity jobs and trust_events are never aggregated).

Exports ride the same persistent store (role="telemetry" jobs whose
manifests are encrypted at rest like file jobs) at low priority, on
REP policies only, droppable past TTL or when the pending cap is full,
and never ahead of file transfers. Zero-Cloud disables the sender
entirely, overriding the per-tool switches.

Phone aggregator schema conformance is NOT VERIFIED in this slice: the
schema file was not present in the local workspace when implemented
(see docs/PHASE2_… handover notes in git history). The payload carries
an explicit schema banner so a later pin can be checked field by field.

Alignment pass (monitoring ticket): payload cap aligned DOWN to the
central cap 4096B and clock-skew tolerance 300s carried in the payload
header. taskType/outcome are emitted as closed WASL-side enumerations
(see OUTCOMES) whose literal values are pending ratification against
the schema file itself — recorded here as an explicit deviation for
research acceptance, never as silent conformance.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid

SCHEMA = "wasl-telemetry/1"
SCHEMA_VERSION = 1
# Central aggregator cap (monitoring alignment ticket): WASL aligns to it.
PAYLOAD_CAP_BYTES = 4096
CLOCK_SKEW_TOLERANCE_S = 300
# WASL-side closed enumerations pending ratification against the Phone
# schema file (absent locally at alignment time — deviation documented,
# conformance NOT VERIFIED):
TASK_TYPES = ("transfer", "sync", "git")
OUTCOMES = ("completed", "failed", "waiting", "interrupted",
            "storage_full", "conflict", "cancelled", "in_progress")


def outcome_of(state: str) -> str:
    if state == "Completed":
        return "completed"
    if state == "Failed":
        return "failed"
    if state.startswith("Waiting"):
        return "waiting"
    if state == "Interrupted":
        return "interrupted"
    if state == "StorageFull":
        return "storage_full"
    if state == "Conflict":
        return "conflict"
    if state == "Cancelled":
        return "cancelled"
    return "in_progress"
DEFAULT_TTL_HOURS = 24
DEFAULT_WINDOW_HOURS = 6
MAX_PENDING = 10
TOOLS = ("transfer", "sync", "git")
REP_POLICIES = ("when_available", "wifi_only", "charging_only")

_ERROR_CLASS = (
    (("destination_storage_full",), "storage_full"),
    (("destination_conflict", "conflict"), "conflict"),
    (("candidate_not_implemented",), "candidate_unavailable"),
    (("target_unavailable", "discovery_exhausted"), "peer_unavailable"),
    (("connection_lost", "segment_nack", "transport"), "transport_interrupted"),
    (("source_changed", "source_truncated"), "source_changed"),
    (("whole_file_verify_failed",), "verify_failed"),
)


def classify_error(reason: str | None) -> str:
    if not reason:
        return "none"
    for needles, label in _ERROR_CLASS:
        if any(n in reason for n in needles):
            return label
    if reason.startswith("hello_rejected") or "revoked" in reason:
        return "security_rejected"
    return "other"


def size_bucket(n: int) -> str:
    if n < 1024 * 1024:
        return "<1MiB"
    if n < 100 * 1024 * 1024:
        return "1-100MiB"
    if n < 1024 * 1024 * 1024:
        return "100MiB-1GiB"
    return ">1GiB"


def duration_bucket(seconds: float) -> str:
    if seconds < 10:
        return "<10s"
    if seconds < 60:
        return "10-60s"
    if seconds < 600:
        return "1-10m"
    return ">10m"


def chunk_bucket(segment_size: int) -> str:
    if segment_size <= 16384:
        return "<=16KiB"
    if segment_size <= 65536:
        return "64KiB"
    return ">64KiB"


def tool_effective(store, tool: str) -> bool:
    if store.get_setting("zero_cloud", "1") == "1":
        return False
    return store.get_setting(f"diag_{tool}", "1") == "1"


def any_tool_effective(store) -> bool:
    return any(tool_effective(store, t) for t in TOOLS)


def aggregate(store, now: float | None = None) -> dict:
    """Build the aggregated payload from existing activity sources."""
    now = time.time() if now is None else now
    window_hours = float(store.get_setting("telemetry_window_hours", "6") or 6)
    window_s = int(window_hours * 3600)
    window_id = int(now // window_s) if window_s > 0 else 0
    since = now - window_s
    records = []
    jobs = store.list_jobs()
    for job in jobs:
        if job["role"] == "telemetry":
            continue
        if job["state"] == "AbandonedSecurity":
            continue  # sensitive: never aggregated
        if float(job["updated_at"] or 0) < since:
            continue
        error_sig = classify_error(job.get("reason"))
        if job["state"] == "Failed" and error_sig == "none":
            error_sig = "other"
        task_ref = hashlib.sha256(job["job_id"].encode()).hexdigest()[:16]
        fp = hashlib.sha256(
            f"transfer|{task_ref}|{error_sig}|v{SCHEMA_VERSION}|{window_id}".encode()
        ).hexdigest()[:32]
        records.append({
            "tool": "transfer",
            "taskType": "transfer",
            "outcome": outcome_of(job["state"]),
            "task_ref": task_ref,
            "dedupe_fingerprint": fp,
            "job_kind": job["role"],
            "policy": job["policy"],
            "priority": job["priority"],
            "state_class": job["state"],
            "attempts": job["attempts"],
            "duration_bucket": duration_bucket(
                max(0.0, float(job["updated_at"] or 0) - float(job["created_at"] or 0))),
            "size_bucket": size_bucket(int(job["total_bytes"] or 0)),
            "chunk_bucket": chunk_bucket(int(job["segment_size"] or 0)),
            "error_signature": error_sig,
            "progress_bucket": (
                "complete" if job["total_bytes"] and job["done_bytes"] >= job["total_bytes"]
                else "partial" if job["done_bytes"] else "none"),
        })
    # Discovery/network counters only (counts by provider + result class).
    def _counter_rows(sql, params):
        return [dict(r) for r in store.conn.execute(sql, params).fetchall()]
    disc = _counter_rows(
        "SELECT provider, result, COUNT(*) n FROM discovery_attempts "
        "WHERE created_at>=? GROUP BY provider, result", (since,))
    net = _counter_rows(
        "SELECT provider, result, COUNT(*) n FROM network_log "
        "WHERE created_at>=? GROUP BY provider, result", (since,))
    transfer_on = tool_effective(store, "transfer")
    payload = {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "clock_skew_tolerance_s": CLOCK_SKEW_TOLERANCE_S,
        "window_id": window_id,
        "window_hours": window_hours,
        "generated_at": int(now),
        "queue_depth": len(store.schedulable_jobs("outbound")),
        "tools": {
            "transfer": {"records": records if transfer_on else []},
            "sync": {"records": []},
            "git": {"records": []},
        },
        "discovery_counters": (
            [{"provider": r["provider"], "result_class": _result_class(r["result"]),
              "count": r["n"]} for r in disc] if transfer_on else []),
        "network_counters": (
            [{"provider": r["provider"], "result_class": _result_class(r["result"]),
              "count": r["n"]} for r in net] if transfer_on else []),
    }
    return _truncate(payload)


def _result_class(result: str) -> str:
    r = result or ""
    if r.startswith("disabled"):
        return "disabled"
    if r.startswith("unavailable") or r.startswith("blocked"):
        return "unavailable"
    if "reachable" in r or r in ("connected", "eligible"):
        return "success"
    return "failed"


def _truncate(payload: dict) -> dict:
    raw = json.dumps(payload, sort_keys=True).encode()
    if len(raw) <= PAYLOAD_CAP_BYTES:
        payload["truncated"] = False
        payload["dropped_records"] = 0
        return payload
    records = payload["tools"]["transfer"]["records"]
    kept = []
    dropped = 0
    for rec in records:
        trial = dict(payload)
        trial_tools = {k: dict(v) for k, v in payload["tools"].items()}
        trial_tools["transfer"] = {"records": kept + [rec]}
        trial["tools"] = trial_tools
        if len(json.dumps(trial, sort_keys=True).encode()) <= PAYLOAD_CAP_BYTES:
            kept.append(rec)
        else:
            dropped += 1
    payload["tools"]["transfer"]["records"] = kept
    payload["truncated"] = True
    payload["dropped_records"] = dropped
    # The flag fields themselves add bytes: drop until truly within cap.
    while kept and len(json.dumps(payload, sort_keys=True).encode()) > PAYLOAD_CAP_BYTES:
        kept.pop()
        dropped += 1
        payload["dropped_records"] = dropped
    return payload


def payload_bytes(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True).encode()


def enqueue_export(store, payload: dict, now: float | None = None) -> dict | None:
    now = time.time() if now is None else now
    pending = [j for j in store.list_jobs(role="telemetry")
               if j["state"] in ("Queued", "Waiting", "Interrupted")]
    if len(pending) >= MAX_PENDING:
        store.log_event(None, "telemetry_dropped_full", f"pending={len(pending)}")
        return None
    ttl_h = float(store.get_setting("telemetry_ttl_hours", "24") or 24)
    policy = store.get_setting("telemetry_policy", "when_available")
    if policy not in REP_POLICIES:
        policy = "when_available"
    manifest = {
        "version": 1, "kind": "telemetry", "job_id": uuid.uuid4().hex,
        "created_at": now, "expires_at": now + ttl_h * 3600,
        "policy": policy, "payload": payload, "files": [],
    }
    job = store.create_job(
        job_id=manifest["job_id"], role="telemetry", peer_fp="",
        peer_device_id="aggregator", policy=policy, priority="low",
        manifest=manifest, segment_size=0, manual_approved=1)
    store.log_event(job["job_id"], "telemetry_enqueued",
                    f"bytes={len(payload_bytes(payload))} policy={policy}")
    return job


def pending_telemetry_jobs(store) -> list[dict]:
    return [j for j in store.list_jobs(role="telemetry")
            if j["state"] in ("Queued", "Waiting", "Interrupted")]
