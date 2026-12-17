"""Build a sanitized P2-A measurement record (stdlib only, no downloads).

Merges daemon-known counters read-only from a WASL SQLite store for a
completed job and applies the RA-3 shared validation/sanitization.
Emits JSON to stdout or --out.
This tool performs NO measurement itself and claims no cell verdict
beyond the operator-supplied --verdict (default NOT VERIFIED).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.measure_record import (
    validate_measure_record,
    apply_measure_defaults,
    VALID_CANDIDATES,
    VALID_SCENARIOS,
    VALID_RUNS,
)


class RecordRejected(Exception):
    def __init__(self, field, kind):
        super().__init__(f"{kind}:{field}")
        self.field = field
        self.kind = kind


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
    """Build and validate a measure record using shared validation."""
    ok, error, field = validate_measure_record(fields)
    if not ok:
        raise RecordRejected(field or "<record>", error)

    candidate = fields.get("candidate", "mtls-tcp")
    record = apply_measure_defaults(fields, candidate, counters)
    return record


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="p2a_record")
    ap.add_argument("--cell", required=True)
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--run", type=int, default=1)
    ap.add_argument("--candidate", default="mtls-tcp")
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
        print(json.dumps({"ok": False, "error": exc.kind, "field": exc.field}))
        return 2
    text = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())