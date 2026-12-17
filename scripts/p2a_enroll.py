#!/usr/bin/env python3
"""P2-A Cell Enrollment Script.

Enrolls a measurement cell per RA-1 template via ADB (Android), SSH (Desktop),
or SIMULATION mode.

Usage:
    p2a_enroll.py --template LAB-AND-01 --device-id <adb_serial> --out enrolled_cell.json
    p2a_enroll.py --template LAB-DESK-01 --host <ssh_host> --out enrolled_cell.json
    p2a_enroll.py --template SIM-HOST-01 --simulation --out enrolled_cell.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.p2a_automation import (
    enroll_android,
    enroll_desktop,
    enroll_simulation,
    EnrolledCell,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="P2-A Cell Enrollment")
    parser.add_argument("--template", required=True,
                        help="RA-1 template cell ID (e.g., LAB-AND-01, LAB-DESK-01, SIM-HOST-01)")
    parser.add_argument("--device-id", help="ADB serial for Android enrollment")
    parser.add_argument("--host", help="SSH host for desktop enrollment")
    parser.add_argument("--simulation", action="store_true", help="Run in SIMULATION mode")
    parser.add_argument("--out", required=True, help="Output enrolled cell JSON file")
    parser.add_argument("--templates-dir", default="docs/lab-enrollment",
                        help="Directory containing RA-1 templates")

    args = parser.parse_args()

    templates_dir = Path(args.templates_dir)
    template_path = templates_dir / f"{args.template}.json"

    if not template_path.exists():
        print(f"Error: Template not found: {template_path}", file=sys.stderr)
        return 1

    # Determine enrollment method
    if args.simulation:
        cell = enroll_simulation(template_path)
    elif args.device_id:
        cell = enroll_android(template_path, args.device_id, simulation=False)
    elif args.host:
        cell = enroll_desktop(template_path, args.host, simulation=False)
    else:
        print("Error: Must specify one of --device-id (Android), --host (Desktop), or --simulation", file=sys.stderr)
        return 1

    # Write enrolled cell
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(cell.to_json(), encoding="utf-8")

    print(f"Enrolled cell: {cell.cell_id}")
    print(f"  Model: {cell.model}")
    print(f"  OEM: {cell.oem}")
    print(f"  OS Build: {cell.os_build}")
    print(f"  Transport: {cell.transport}")
    print(f"  Endpoint: {cell.endpoint}")
    print(f"  Written to: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())