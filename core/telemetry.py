"""Diagnostics telemetry sender (REP-1..3): derived, aggregated, scheduled.

Derived ONLY from existing activity sources (jobs, job_events,
discovery_attempts, network_log) — no second log. Aggregated fields
only: task type/policy, attempt counts, duration/size BUCKETS,
classified failure signatures, provider/result counters, queue depth,
version and collection window. Excluded by construction: file names or
paths (manifests are never read here), contents, peer identities or
addresses, chunk hashes, and security-sensitive jobs/events
(AbandonedSecurity jobs, security-reason jobs such as hello_rejected/
revoked, security-result counter rows, and trust_events are never
aggregated — not as records, not as counters, not as signatures).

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
central cap 4096B. Emission fix per research verdict: taskType/outcome
use the CENTRAL literal enumerations (below) via the documented
conversion map from internal WASL states; no clock-skew field is
emitted — instead the 300s constraint is enforced on each record's
startedAt at emission (clamped to generated_at+300, window-filtered)
and checkable via validate_payload(). Full schema conformance remains
NOT VERIFIED until a live transport proof against the aggregator.

F1 batch (research RA-2): emit_v1_reports() flattens terminal records
to central v1 reports at the export boundary ONLY (internal envelope
and the socket transport are unchanged): exactly the central allowlist
fields, startedAt in MILLISECONDS with the same 300s skew constraint,
durationMs = job lifetime (created_at->updated_at, documented here as
lifetime, NOT wire-transfer duration; true duration is a P2-A physical
measurement), and a persistent per-store seq (telemetry_seq setting).
StorageFull/Conflict are resting states (space/user decision), never
emitted as reports; aggregate() counts them in the internal header
(pending_storage_full/pending_conflict) instead. Full conformance
remains NOT VERIFIED until a live gateway transport proof.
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
# Central literal enumerations (research verdict): emission uses exactly
# these values. Conversion map from internal WASL states (outcome_of):
#   Completed -> ok | Failed -> fail (timeout when reason says timeout)
# Non-terminal jobs (Waiting/Interrupted/StorageFull/Conflict/...) have
# no central outcome yet and are NOT emitted as records — queue_depth in
# the header still conveys pending work. WASL transfer activity is the
# device runtime tool: taskType "runtime".
TASK_TYPES = ("build", "test", "deploy", "runtime", "sync", "other")
OUTCOMES = ("ok", "fail", "timeout")
CLOCK_SKEW_TOLERANCE_MS = CLOCK_SKEW_TOLERANCE_S * 1000
DURATION_MS_MAX = 86_400_000
# Central v1 flat-report allowlist (RA-2): a report carries exactly
# these fields, no more. version derives from the single product
# version source (core.__version__), major.minor only ("0.1").
from core import __version__ as _CORE_VERSION  # noqa: E402

PRODUCT_VERSION = ".".join(str(_CORE_VERSION).split(".")[:2])
V1_FIELDS = ("v", "toolId", "projectId", "taskType", "startedAt",
             "durationMs", "outcome", "errorCode", "errorSignature",
             "queueDepth", "version", "seq")
V1_FIELD_SET = frozenset(V1_FIELDS)

# Optional central schema validation (CS conformance self-check)
try:
    from core.central_schema import validate_payload as _central_validate_payload
    from core.central_schema import compute_fingerprint as _central_compute_fingerprint
except Exception:
    _central_validate_payload = None
    _central_compute_fingerprint = None


def outcome_of(state: str, reason: str | None = None) -> str | None:
    """Central outcome for a terminal WASL job state, else None (not emitted)."""
    if state == "Completed":
        return "ok"
    if state == "Failed":
        return "timeout" if reason and "timeout" in reason else "fail"
    return None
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


def is_security_reason(reason: str | None) -> bool:
    """Sensitive security rejections are excluded from telemetry entirely
    (REP-1): never as a record, never as a counter, never as a signature."""
    if not reason:
        return False
    return ("revoked" in reason or reason.startswith("hello_rejected")
            or "key_changed" in reason or "cert_fingerprint" in reason)


def classify_error(reason: str | None) -> str:
    if not reason:
        return "none"
    # Security first: a revoked/hello-rejected reason must never be
    # relabelled by an earlier transport needle (e.g. segment_nack:revoked).
    if is_security_reason(reason):
        return "security_rejected"
    for needles, label in _ERROR_CLASS:
        if any(n in reason for n in needles):
            return label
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
    # Resting states counted in the internal header only (F1 ruling):
    # never emitted as records/reports (no central outcome exists).
    pending_storage_full = 0
    pending_conflict = 0
    jobs = store.list_jobs()
    for job in jobs:
        if job["role"] == "telemetry":
            continue
        if job["state"] == "AbandonedSecurity":
            continue  # sensitive: never aggregated
        if is_security_reason(job.get("reason")):
            continue  # security-rejected: excluded as record AND signature
        # Resting-state counters are a CURRENT snapshot (like
        # queue_depth), not window-clipped (binding defect 2): a job
        # resting longer than the window is still pending a decision.
        # Security exclusion above remains the only pre-count filter.
        if job["state"] == "StorageFull":
            pending_storage_full += 1
            continue
        if job["state"] == "Conflict":
            pending_conflict += 1
            continue
        if float(job["updated_at"] or 0) < since:
            continue
        outcome = outcome_of(job["state"], job.get("reason"))
        if outcome is None:
            continue  # non-terminal: no central outcome exists yet
        error_sig = classify_error(job.get("reason"))
        if job["state"] == "Failed" and error_sig == "none":
            error_sig = "other"
        task_ref = hashlib.sha256(job["job_id"].encode()).hexdigest()[:16]
        fp = hashlib.sha256(
            f"transfer|{task_ref}|{error_sig}|v{SCHEMA_VERSION}|{window_id}".encode()
        ).hexdigest()[:32]
        # startedAt skew constraint enforced at emission: a sender clock
        # ahead of generated_at is clamped to generated_at+300s.
        started_at = int(min(float(job["created_at"] or now),
                             now + CLOCK_SKEW_TOLERANCE_S))
        # Job-lifetime duration (created -> last update), clamped to the
        # central v1 range. NOT a wire-transfer duration.
        duration_ms = int(max(
            0.0, float(job["updated_at"] or 0) - float(job["created_at"] or 0)) * 1000)
        duration_ms = min(duration_ms, DURATION_MS_MAX)
        records.append({
            "tool": "transfer",
            "taskType": "runtime",
            "outcome": outcome,
            "startedAt": started_at,
            "task_ref": task_ref,
            "dedupe_fingerprint": fp,
            "job_kind": job["role"],
            "policy": job["policy"],
            "priority": job["priority"],
            "state_class": job["state"],
            "attempts": job["attempts"],
            "duration_ms": duration_ms,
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
        "window_id": window_id,
        "window_hours": window_hours,
        "generated_at": int(now),
        "queue_depth": len(store.schedulable_jobs("outbound")),
        "pending_storage_full": pending_storage_full,
        "pending_conflict": pending_conflict,
        "tools": {
            "transfer": {"records": records if transfer_on else []},
            "sync": {"records": []},
            "git": {"records": []},
        },
        "discovery_counters": (
            [{"provider": r["provider"], "result_class": _result_class(r["result"]),
              "count": r["n"]} for r in disc
             if not _is_security_result(r["result"])] if transfer_on else []),
        "network_counters": (
            [{"provider": r["provider"], "result_class": _result_class(r["result"]),
              "count": r["n"]} for r in net
             if not _is_security_result(r["result"])] if transfer_on else []),
    }
    return _truncate(payload)


def _is_security_result(result: str) -> bool:
    r = result or ""
    return "revoked" in r or "security" in r or r.startswith("hello_rejected")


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


def validate_payload(payload: dict) -> list[str]:
    """Schema-side checks an aggregator/reviewer can apply verbatim:
    cap, central taskType/outcome enumerations, and the 300s startedAt
    skew constraint (startedAt <= generated_at+300 and within window)."""
    errors = []
    if len(payload_bytes(payload)) > PAYLOAD_CAP_BYTES:
        errors.append("payload_over_cap")
    if "clock_skew_tolerance_s" in payload:
        errors.append("skew_field_present")
    generated_at = int(payload.get("generated_at") or 0)
    window_s = int(float(payload.get("window_hours") or 6) * 3600)
    for rec in payload.get("tools", {}).get("transfer", {}).get("records", []):
        if rec.get("taskType") not in TASK_TYPES:
            errors.append(f"bad_taskType:{rec.get('taskType')}")
        if rec.get("outcome") not in OUTCOMES:
            errors.append(f"bad_outcome:{rec.get('outcome')}")
        started = rec.get("startedAt")
        if not isinstance(started, int):
            errors.append("startedAt_not_int")
        elif started > generated_at + CLOCK_SKEW_TOLERANCE_S:
            errors.append("startedAt_future_skew")
        elif started < generated_at - window_s - CLOCK_SKEW_TOLERANCE_S:
            errors.append("startedAt_before_window")
    if "v1_reports" in payload:
        errors.extend(validate_v1_reports(payload.get("v1_reports"),
                                          generated_at=generated_at))
    return errors


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def emit_v1_reports(payload: dict, store=None) -> list[dict]:
    """Flatten terminal internal records to central v1 reports (RA-2).

    Pure conversion from the internal envelope, with ONE store
    interaction: seq allocation. When a store is given, seq continues
    from the persistent telemetry_seq high-water mark and the new mark
    is written back, so seq is strictly increasing per store and
    survives reopen. Without a store, seq starts at 1 for this call
    (validation/preview use only). startedAt is emitted in
    milliseconds (internal seconds value x1000, already skew-clamped
    at aggregation; clamped again here at the boundary)."""
    generated_at = int(payload.get("generated_at") or 0)
    queue_depth = int(payload.get("queue_depth") or 0)
    seq = 0
    if store is not None:
        # Fail closed (binding defect 1 on d538649): a corrupt or
        # negative high-water mark must never silently restart seq at
        # 1 (duplicating a previous batch) or emit seq<1. Nothing is
        # emitted and the mark is not overwritten on this path.
        raw_seq = store.get_setting("telemetry_seq", "0")
        try:
            seq = int(raw_seq)
        except (TypeError, ValueError):
            raise ValueError("telemetry_seq_corrupt_unparseable") from None
        if seq < 0:
            raise ValueError("telemetry_seq_corrupt_negative")
    reports = []
    for rec in payload.get("tools", {}).get("transfer", {}).get("records", []):
        seq += 1
        error_sig = str(rec.get("error_signature") or "none")[:64]
        started_s = rec.get("startedAt")
        if isinstance(started_s, (int, float)) and not isinstance(started_s, bool):
            started_ms = int(started_s) * 1000
        else:
            started_ms = generated_at * 1000
        if generated_at:
            started_ms = min(started_ms,
                             generated_at * 1000 + CLOCK_SKEW_TOLERANCE_MS)
        duration_ms = rec.get("duration_ms")
        if not _is_int(duration_ms):
            duration_ms = 0

        # Compute central schema fingerprint for errorSignature
        # When error_signature is "none" (no real error), use empty string for errorCode
        # so fingerprint is computed without error component
        task_type = rec.get("taskType", "runtime")
        if error_sig == "none":
            error_code_for_fp = None
        else:
            error_code_for_fp = error_sig

        if _central_compute_fingerprint is not None and error_code_for_fp:
            fp = _central_compute_fingerprint("wasl", task_type, error_code_for_fp, PRODUCT_VERSION)
        elif error_code_for_fp:
            # Fallback: use error_code directly as fingerprint (legacy behavior)
            fp = error_code_for_fp
        else:
            fp = ""

        reports.append({
            "v": 1,
            "toolId": "wasl",
            "projectId": "wasl",
            "taskType": task_type,
            "startedAt": started_ms,
            "durationMs": max(0, min(duration_ms, DURATION_MS_MAX)),
            "outcome": rec.get("outcome"),
            "errorCode": error_sig if error_code_for_fp else "",
            "errorSignature": fp,
            "queueDepth": queue_depth,
            "version": PRODUCT_VERSION,
            "seq": seq,
        })
    if store is not None and reports:
        store.set_setting("telemetry_seq", str(seq))
    return reports


def validate_v1_reports(reports, generated_at=None) -> list[str]:
    """Central v1 checks: exactly the allowlist fields (required, no
    unknown), central enumerations, per-report cap 4096, startedAt
    skew <=300000ms vs generated_at, durationMs in 0..86400000, and
    strictly increasing seq (duplicate/regressing rejected).

    Additionally runs central schema conformance validation (CS) as
    optional self-check when core.central_schema is available."""
    errors = []
    prev_seq = 0
    for i, rep in enumerate(reports or []):
        tag = f"report[{i}]"
        if not isinstance(rep, dict):
            errors.append(f"{tag}_not_object")
            continue
        for missing in sorted(V1_FIELD_SET - set(rep)):
            errors.append(f"{tag}_missing:{missing}")

        # Optional central schema validation (CS conformance)
        if _central_validate_payload is not None:
            ok, err = _central_validate_payload(rep)
            if not ok:
                errors.append(f"{tag}_central_schema:{err}")
        for unknown in sorted(set(rep) - V1_FIELD_SET):
            errors.append(f"{tag}_unknown:{unknown}")
        if len(json.dumps(rep, sort_keys=True).encode()) > PAYLOAD_CAP_BYTES:
            errors.append(f"{tag}_over_cap")
        if rep.get("v") != 1:
            errors.append(f"{tag}_bad_v")
        if rep.get("toolId") != "wasl":
            errors.append(f"{tag}_bad_toolId")
        if rep.get("projectId") != "wasl":
            errors.append(f"{tag}_bad_projectId")
        if rep.get("taskType") not in TASK_TYPES:
            errors.append(f"{tag}_bad_taskType:{rep.get('taskType')}")
        if rep.get("outcome") not in OUTCOMES:
            errors.append(f"{tag}_bad_outcome:{rep.get('outcome')}")
        started = rep.get("startedAt")
        if not _is_int(started):
            errors.append(f"{tag}_startedAt_not_int")
        elif started < 0:
            errors.append(f"{tag}_startedAt_negative")
        elif (generated_at is not None
              and started > int(generated_at) * 1000 + CLOCK_SKEW_TOLERANCE_MS):
            errors.append(f"{tag}_startedAt_future_skew")
        duration = rep.get("durationMs")
        if not _is_int(duration) or duration < 0 or duration > DURATION_MS_MAX:
            errors.append(f"{tag}_durationMs_out_of_range")
        for field in ("errorCode", "errorSignature"):
            val = rep.get(field)
            if not isinstance(val, str) or len(val) > 64:
                errors.append(f"{tag}_{field}_invalid")
        queue_depth = rep.get("queueDepth")
        if not _is_int(queue_depth) or queue_depth < 0:
            errors.append(f"{tag}_queueDepth_invalid")
        if not isinstance(rep.get("version"), str) or not rep.get("version"):
            errors.append(f"{tag}_version_invalid")
        seq = rep.get("seq")
        if not _is_int(seq) or seq < 1:
            errors.append(f"{tag}_seq_invalid")
        elif seq <= prev_seq:
            errors.append(f"{tag}_seq_duplicate_or_regressing")
        else:
            prev_seq = seq
    return errors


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
