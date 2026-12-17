#!/usr/bin/env python3
"""P2-A Multi-Cell Campaign Orchestration.

Runs full P2-A measurement campaign across multiple enrolled cells.

Usage:
    p2a_orchestrate.py --cells-dir enrolled_cells/ --output measure_records/
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.p2a_automation import (
    EnrolledCell,
    run_full_suite,
    file_record,
    update_index,
    generate_summary,
    DEFAULT_CANDIDATE,
)


def run_cell_campaign(cell: EnrolledCell, output_dir: Path, candidate: str,
                      simulation: bool, max_retries: int = 1) -> dict:
    """Run full measurement suite for a single cell."""
    cell_output = output_dir / cell.cell_id
    cell_output.mkdir(parents=True, exist_ok=True)

    print(f"[{cell.cell_id}] Starting campaign...")
    start = time.time()
    results = run_full_suite(cell, candidate, simulation)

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
            print(f"  [{cell.cell_id}] ✓ {result['scenario']} run {result['run']}")
        else:
            all_ok = False
            # Retry once
            if max_retries > 0:
                print(f"  [{cell.cell_id}] ✗ {result.get('scenario','?')} run {result.get('run','?')}: {result['error']} (retrying...)")
                retry = run_full_suite(cell, candidate, simulation)
                # Find matching retry result
                for r in retry:
                    if r.get("scenario") == result.get("scenario") and r.get("run") == result.get("run"):
                        if r["ok"]:
                            record = r["measure_record"]
                            record_path = file_record(
                                cell.cell_id, r["scenario"], r["run"], r["candidate"],
                                record, output_dir
                            )
                            update_index(cell.cell_id, r["scenario"], r["run"],
                                         record_path, output_dir, True)
                            print(f"  [{cell.cell_id}] ✓ {r['scenario']} run {r['run']} (retry succeeded)")
                            all_ok = True
                            break
                if not all_ok:
                    print(f"  [{cell.cell_id}] ✗ {result.get('scenario','?')} run {result.get('run','?')}: retry failed")
            else:
                print(f"  [{cell.cell_id}] ✗ {result.get('scenario','?')} run {result.get('run','?')}: {result['error']}")

    elapsed = time.time() - start
    status = "MEASURED" if all_ok else "FAILED"
    print(f"[{cell.cell_id}] Campaign {status} in {elapsed:.1f}s")
    return {"cell_id": cell.cell_id, "status": status, "elapsed": elapsed, "all_ok": all_ok}


def main() -> int:
    parser = argparse.ArgumentParser(description="P2-A Multi-Cell Campaign Orchestration")
    parser.add_argument("--cells-dir", required=True, help="Directory containing enrolled cell JSON files")
    parser.add_argument("--output", default="measure_records", help="Output directory for records")
    parser.add_argument("--candidate", default=DEFAULT_CANDIDATE, help="Transport candidate to measure")
    parser.add_argument("--simulation", action="store_true", help="Run in SIMULATION mode")
    parser.add_argument("--max-parallel", type=int, default=2, help="Max concurrent cells")
    parser.add_argument("--resume", action="store_true", help="Resume from existing records")

    args = parser.parse_args()

    cells_dir = Path(args.cells_dir)
    if not cells_dir.exists():
        print(f"Error: Cells directory not found: {cells_dir}", file=sys.stderr)
        return 1

    # Load all enrolled cells
    cell_files = list(cells_dir.glob("*.json"))
    if not cell_files:
        print(f"Error: No enrolled cell files found in {cells_dir}", file=sys.stderr)
        return 1

    cells = []
    for f in cell_files:
        try:
            cell = EnrolledCell.from_json(f.read_text(encoding="utf-8"))
            cells.append(cell)
        except Exception as e:
            print(f"Warning: Failed to load {f}: {e}", file=sys.stderr)

    print(f"Loaded {len(cells)} enrolled cells:")
    for cell in cells:
        print(f"  {cell.cell_id}: {cell.model} ({cell.transport}) via {cell.endpoint}")

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Run campaigns with limited parallelism
    campaign_results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.max_parallel) as executor:
        futures = {
            executor.submit(run_cell_campaign, cell, output_dir, args.candidate, args.simulation): cell
            for cell in cells
        }
        for future in concurrent.futures.as_completed(futures):
            cell = futures[future]
            try:
                result = future.result()
                campaign_results.append(result)
            except Exception as e:
                print(f"[{cell.cell_id}] Campaign failed with exception: {e}", file=sys.stderr)
                campaign_results.append({"cell_id": cell.cell_id, "status": "ERROR", "error": str(e)})

    # Generate summary report
    summary = generate_summary(output_dir, cells)
    summary_path = output_dir / "SUMMARY.md"
    summary_path.write_text(summary, encoding="utf-8")
    print(f"\nSummary report: {summary_path}")

    # Print final status
    print("\n=== CAMPAIGN RESULTS ===")
    for result in campaign_results:
        print(f"  {result['cell_id']}: {result['status']} ({result.get('elapsed', 0):.1f}s)")

    measured = sum(1 for r in campaign_results if r.get("status") == "MEASURED")
    total = len(campaign_results)
    print(f"\nMeasured: {measured}/{total} cells")

    if measured == total:
        print("ALL CELLS MEASURED")
        return 0
    else:
        print("SOME CELLS FAILED OR INCOMPLETE")
        return 1


if __name__ == "__main__":
    sys.exit(main())