#!/usr/bin/env python3
"""P2-A Measurement Run Script.

Runs measurement scenarios for an enrolled cell.

Usage:
    p2a_run.py --cell enrolled_cell.json --scenario M1 --run 1 --candidate mtls-tcp
    p2a_run.py --cell enrolled_cell.json --full-suite  # Runs M3→M1→M2→M4 ×3 runs
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.p2a_automation import (
    EnrolledCell,
    run_measurement,
    run_full_suite,
    file_record,
    update_index,
    SCENARIOS,
    DEFAULT_CANDIDATE,
    RUNS_PER_SCENARIO,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="P2-A Measurement Run")
    parser.add_argument("--cell", required=True, help="Enrolled cell JSON file")
    parser.add_argument("--scenario", choices=SCENARIOS, help="Single scenario to run (M3, M1, M2, M4)")
    parser.add_argument("--run", type=int, choices=range(1, RUNS_PER_SCENARIO + 1),
                        help=f"Run number (1..{RUNS_PER_SCENARIO})")
    parser.add_argument("--candidate", default=DEFAULT_CANDIDATE, help="Transport candidate to measure")
    parser.add_argument("--full-suite", action="store_true",
                        help=f"Run full suite: {SCENARIOS} × {RUNS_PER_SCENARIO} runs")
    parser.add_argument("--simulation", action="store_true", help="Run in SIMULATION mode")
    parser.add_argument("--output-dir", default="measure_records", help="Output directory for records")
    parser.add_argument("--records-dir", default="measure_records", help="Alias for --output-dir")

    args = parser.parse_args()

    # Load enrolled cell
    cell_path = Path(args.cell)
    if not cell_path.exists():
        print(f"Error: Enrolled cell not found: {cell_path}", file=sys.stderr)
        return 1
    cell = EnrolledCell.from_json(cell_path.read_text(encoding="utf-8"))

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.full_suite:
        print(f"Running full measurement suite for {cell.cell_id}...")
        results = run_full_suite(cell, args.candidate, args.simulation)

        all_ok = True
        for result in results:
            if result["ok"]:
                record = result["measure_record"]
                record_path = file_record(
                    cell.cell_id, result["scenario"], result["run"], result["candidate"],
                    record, output_dir
                )
                update_index(cell.cell_id, result["scenario"], result["run"],
                             record_path, output_dir, True)
                print(f"  ✓ {result['scenario']} run {result['run']}: {record_path.name}")
            else:
                all_ok = False
                print(f"  ✗ {result.get('scenario', '?')} run {result.get('run', '?')}: {result['error']}")

        if all_ok:
            print(f"\nAll runs completed successfully.")
            return 0
        else:
            print(f"\nSome runs failed.")
            return 1

    else:
        # Single scenario run
        if not args.scenario or not args.run:
            print("Error: --scenario and --run required for single run (or use --full-suite)", file=sys.stderr)
            return 1

        result = run_measurement(cell, args.scenario, args.run, args.candidate, args.simulation)
        if result["ok"]:
            record = result["measure_record"]
            record_path = file_record(
                cell.cell_id, args.scenario, args.run, args.candidate,
                record, output_dir
            )
            update_index(cell.cell_id, args.scenario, args.run,
                         record_path, output_dir, True)
            print(f"Record written: {record_path}")
            return 0
        else:
            print(f"Run failed: {result['error']}", file=sys.stderr)
            return 1


if __name__ == "__main__":
    sys.exit(main())