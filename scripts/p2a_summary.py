#!/usr/bin/env python3
"""P2-A Summary Report Generator.

Generates markdown summary report from measurement records.

Usage:
    p2a_summary.py --records measure_records/ --out summary.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.p2a_automation import (
    EnrolledCell,
    generate_summary,
    get_index,
    SCENARIOS,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="P2-A Summary Report Generator")
    parser.add_argument("--records", required=True, help="Measurement records directory")
    parser.add_argument("--cells-dir", help="Enrolled cells directory (for metadata)")
    parser.add_argument("--out", required=True, help="Output markdown file")

    args = parser.parse_args()

    records_dir = Path(args.records)
    if not records_dir.exists():
        print(f"Error: Records directory not found: {records_dir}", file=sys.stderr)
        return 1

    # Load cells if provided
    cells = []
    if args.cells_dir:
        cells_dir = Path(args.cells_dir)
        if cells_dir.exists():
            for f in cells_dir.glob("*.json"):
                try:
                    cell = EnrolledCell.from_json(f.read_text(encoding="utf-8"))
                    cells.append(cell)
                except Exception as e:
                    print(f"Warning: Failed to load {f}: {e}", file=sys.stderr)

    # If no cells provided, discover from records
    if not cells:
        for cell_dir in records_dir.iterdir():
            if cell_dir.is_dir() and (cell_dir / "index.json").exists():
                index = get_index(cell_dir.name, records_dir)
                # Create minimal cell from index
                from core.p2a_automation import EnrolledCell
                cell = EnrolledCell(
                    cell_id=cell_dir.name,
                    model=index.get("model", "Unknown"),
                    oem=index.get("oem", "Unknown"),
                    os_build=index.get("os_build", "Unknown"),
                    transport=index.get("transport", "Unknown"),
                    endpoint=index.get("endpoint", "Unknown"),
                    wasl_version="Unknown",
                    enrolled_at=0,
                    metadata={}
                )
                cells.append(cell)

    # Generate summary
    summary = generate_summary(records_dir, cells)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(summary, encoding="utf-8")

    print(f"Summary written to: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())