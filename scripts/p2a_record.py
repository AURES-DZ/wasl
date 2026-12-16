"""Build a sanitized P2-A measurement record (stdlib only, no downloads).

Merges daemon-known counters read-only from a WASL SQLite store for a
completed job and applies the prototype-spec §4 allowlist/sanitization
independently of the daemon handler. Emits JSON to stdout or --out.
This tool performs NO measurement itself and claims no cell verdict
beyond the operator-supplied --verdict (default NOT VERIFIED).
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ALLOWLIST = {
    "cell", "model", "oem", "os_build", "wasl_commit", "scenario", "run",
    "candidate", "candidate_implemented", "transport_baseline", "network",
    "verdict", "reason", "duration_s", "bytes_total", "segments_sent_total",
    "segments_verified", "resent_verified", "resume_first_chunk_s",
    "resume_complete_s", "discovery_s", "kill_proof", "cpu_pct",
    "cpu_source", "ram_peak", "ram_source", "pct_start", "pct_end",
    "pct_per_gib", "mah_per_gib", "temp_start_c", "temp_end_c",
    "segment_delay_ms",
}
NETWORK_FIELDS = {"ap", "band", "rtt_ms", "nat_case"}
FORBIDDEN_PARTS = ("path", "secret", "serial", "fingerprint", "password",
                   "private_key")
CANDIDATES = ("off", "mtls-tcp", "quinn", "iroh")


class RecordRejected(Exception):
    def __init__(self, field, kind):
        super().__init__(f"{kind}:{field}")
        self.field = field
        self.kind = kind


def scan_forbidden(node):
    """Return offending field name (never its content) or None."""
    if isinstance(node, dict):
        for k, v in node.items():
            lk = str(k).lower()
            if lk in ("src", "dest", "peer_fp", "address", "ip", "content",
                      "token", "api_key", "dest_dir", "filename",
                      "file_name", "file_path") \
                    or any(p in lk for p in FORBIDDEN_PARTS):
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
        if re.fullmatch(r"[0-9a-f]{64}", node.strip()) \
                or "PRIVATE KEY" in node or "private_key" in node:
            return "<value>"
    return None


def counters_from_db(db_path: str, job_id: str) -> dict:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        job = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if job is None:
            raise RecordRejected(job_id, "job_not_found")
        verified_rows = conn.execute(
            "SELECT file_idx, seg_idx FROM chunks WHERE job_id=? AND state='verified'",
            (job_id,)).fetchall()
        sent = Counter()
        for ev in conn.execute(
                "SELECT detail FROM job_events WHERE job_id=? AND event='segment_sent'",
                (job_id,)).fetchall():
            sent[ev["detail"]] += 1
        resent = sum(1 for r in verified_rows
                     if sent.get(f"{r['file_idx']}:{r['seg_idx']}", 0) > 1)
        return {
            "bytes_total": job["total_bytes"],
            "segments_sent_total": sum(sent.values()),
            "segments_verified": len(verified_rows),
            "resent_verified": resent,
        }
    finally:
        conn.close()


def build_record(fields: dict, counters: dict | None = None) -> dict:
    bad = scan_forbidden(fields)
    if bad:
        raise RecordRejected(bad, "forbidden_field")
    for k in fields:
        if k not in ALLOWLIST:
            raise RecordRejected(str(k), "unknown_field")
    scenario = fields.get("scenario")
    if scenario is not None and scenario not in ("M1", "M2", "M3", "M4"):
        raise RecordRejected("scenario", "invalid_scenario")
    candidate = fields.get("candidate", "mtls-tcp")
    if candidate not in CANDIDATES:
        raise RecordRejected("candidate", "invalid_candidate")
    run = fields.get("run")
    if run is not None and not (isinstance(run, int) and 1 <= run <= 3):
        raise RecordRejected("run", "invalid_run")
    record = {k: v for k, v in fields.items()}
    network = record.get("network")
    if isinstance(network, dict):
        for k in network:
            if k not in NETWORK_FIELDS:
                raise RecordRejected(str(k), "unknown_field")
    kill_proof = record.get("kill_proof")
    if isinstance(kill_proof, dict):
        for k in kill_proof:
            if k not in ("done_bytes_at_kill", "total_bytes"):
                raise RecordRejected(str(k), "unknown_field")
    # RA-3/F1 section-4 completeness (same gate as the daemon handler):
    # M2 requires kill_proof integers with done<total; M1/M4 require
    # cpu_pct/cpu_source/ram_peak/ram_source. Incomplete records are
    # rejected as incomplete_measure_fields, never emitted.
    if scenario == "M2":
        if not isinstance(kill_proof, dict):
            raise RecordRejected("kill_proof", "incomplete_measure_fields")
        done_b = kill_proof.get("done_bytes_at_kill")
        total_b = kill_proof.get("total_bytes")
        if not (isinstance(done_b, int) and not isinstance(done_b, bool)
                and isinstance(total_b, int) and not isinstance(total_b, bool)
                and done_b >= 0 and done_b < total_b):
            raise RecordRejected("kill_proof", "incomplete_measure_fields")
    if scenario in ("M1", "M4"):
        for f in ("cpu_pct", "cpu_source", "ram_peak", "ram_source"):
            v = record.get(f)
            if f in ("cpu_source", "ram_source"):
                if not isinstance(v, str) or not v.strip():
                    raise RecordRejected(f, "incomplete_measure_fields")
            elif not isinstance(v, (int, float)) or isinstance(v, bool):
                raise RecordRejected(f, "incomplete_measure_fields")
    record["candidate"] = candidate
    record["candidate_implemented"] = (candidate == "mtls-tcp")
    record["transport_baseline"] = "mTLS/TCP"
    record.setdefault("verdict", "NOT VERIFIED")
    if counters:
        record.update(counters)
    return record


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="p2a_record")
    ap.add_argument("--cell", required=True)
    ap.add_argument("--scenario", required=True, choices=["M1", "M2", "M3", "M4"])
    ap.add_argument("--run", type=int, default=1)
    ap.add_argument("--candidate", default="mtls-tcp", choices=list(CANDIDATES))
    ap.add_argument("--model", default="")
    ap.add_argument("--oem", default="")
    ap.add_argument("--os-build", dest="os_build", default="")
    ap.add_argument("--wasl-commit", dest="wasl_commit", default="")
    ap.add_argument("--db", default=None)
    ap.add_argument("--job-id", dest="job_id", default=None)
    ap.add_argument("--cpu-pct", dest="cpu_pct", type=float, default=None)
    ap.add_argument("--cpu-source", dest="cpu_source", default=None)
    ap.add_argument("--ram-peak", dest="ram_peak", type=float, default=None)
    ap.add_argument("--ram-source", dest="ram_source", default=None)
    ap.add_argument("--duration-s", dest="duration_s", type=float, default=None)
    ap.add_argument("--discovery-s", dest="discovery_s", type=float, default=None)
    ap.add_argument("--verdict", default="NOT VERIFIED")
    ap.add_argument("--extra-json", dest="extra_json", default=None,
                    help="operator JSON object merged before sanitization")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    fields = {
        "cell": args.cell, "model": args.model, "oem": args.oem,
        "os_build": args.os_build, "wasl_commit": args.wasl_commit,
        "scenario": args.scenario, "run": args.run,
        "candidate": args.candidate, "verdict": args.verdict,
    }
    for key in ("cpu_pct", "cpu_source", "ram_peak", "ram_source",
                "duration_s", "discovery_s"):
        if getattr(args, key) is not None:
            fields[key] = getattr(args, key)
    if args.extra_json:
        try:
            extra = json.loads(args.extra_json)
        except json.JSONDecodeError as exc:
            print(json.dumps({"ok": False, "error": "invalid_extra_json"}))
            return 2
        if not isinstance(extra, dict):
            print(json.dumps({"ok": False, "error": "extra_json_not_object"}))
            return 2
        fields.update(extra)
    counters = None
    if args.db and args.job_id:
        try:
            counters = counters_from_db(args.db, args.job_id)
        except RecordRejected as exc:
            print(json.dumps({"ok": False, "error": exc.kind, "field": exc.field}))
            return 2
    try:
        record = build_record(fields, counters)
    except RecordRejected as exc:
        print(json.dumps({"ok": False, "error": f"measure_record_{exc.kind}",
                          "field": exc.field}))
        return 2
    text = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
