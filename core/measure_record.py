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
            return False, f"measure_record_measure_{sub_key}_not_object", sub_key

    candidate = record.get("candidate")
    if candidate is not None and candidate not in VALID_CANDIDATES:
        return False, "measure_record_invalid_measure_candidate", str(candidate)

    scenario = record.get("scenario")
    if scenario is not None and scenario not in VALID_SCENARIOS:
        return False, "measure_record_invalid_measure_scenario", str(scenario)

    run_no = record.get("run")
    if run_no is not None and run_no not in VALID_RUNS:
        return False, "measure_record_invalid_measure_run", str(run_no)

    # RA-3 Completeness Gates
    if scenario == "M2":
        kp = record.get("kill_proof")
        if not isinstance(kp, dict):
            return False, "measure_record_incomplete_measure_fields", "kill_proof"
        done_b, total_b = kp.get("done_bytes_at_kill"), kp.get("total_bytes")
        if not (isinstance(done_b, int) and not isinstance(done_b, bool)
                and isinstance(total_b, int) and not isinstance(total_b, bool)
                and done_b >= 0 and done_b < total_b):
            return False, "measure_record_incomplete_measure_fields", "kill_proof"

    if scenario in ("M1", "M4"):
        for f in ("cpu_pct", "cpu_source", "ram_peak", "ram_source"):
            v = record.get(f)
            if f in ("cpu_source", "ram_source"):
                if not isinstance(v, str) or not v.strip():
                    return False, "measure_record_incomplete_measure_fields", f
            elif not isinstance(v, (int, float)) or isinstance(v, bool):
                return False, "measure_record_incomplete_measure_fields", f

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