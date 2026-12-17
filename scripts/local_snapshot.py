#!/usr/bin/env python3
"""Create a local WASL preview archive (RA-6).

Produces: wasl-local-preview-<sha7>-NOTVERIFIED.tar.gz + .sha256 + MANIFEST inside.
No signing, no upload, no dependencies. stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def run_cmd(cmd: list[str], cwd: Path) -> str:
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def get_disk_free_mb(path: Path) -> int:
    st = os.statvfs(path)
    return (st.f_bavail * st.f_frsize) // (1024 * 1024)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="local_snapshot",
        description="Create a local WASL preview archive (NOT VERIFIED, no signing/upload)."
    )
    ap.add_argument("--out-dir", default=".", help="Output directory for archive (default: cwd)")
    ap.add_argument("--repo", default=".", help="Repository root (default: cwd)")
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    out_dir = Path(args.out_dir).resolve()

    # Get commit hash
    try:
        commit = run_cmd(["git", "rev-parse", "HEAD"], repo)
        commit_short = commit[:7]
    except subprocess.CalledProcessError:
        print("ERROR: Not a git repository or git not available", file=sys.stderr)
        return 1

    # Check for uncommitted changes
    try:
        status = run_cmd(["git", "status", "--porcelain"], repo)
        has_uncommitted = bool(status.strip())
    except subprocess.CalledProcessError:
        has_uncommitted = True

    # Disk space before
    disk_before_mb = get_disk_free_mb(repo)

    # Archive name
    archive_name = f"wasl-local-preview-{commit_short}-NOTVERIFIED.tar.gz"
    archive_path = out_dir / archive_name
    sha256_path = out_dir / f"{archive_name}.sha256"

    # Create archive using git archive (clean, tracked files only)
    with tempfile.TemporaryDirectory(prefix="wasl-snap-", dir="/tmp") as tmpdir:
        tmpdir_path = Path(tmpdir)
        tar_path = tmpdir_path / archive_name

        # First, get the list of files from git archive (without creating the tar yet)
        # We'll use git archive to stdout and pipe into tarfile
        git_archive_cmd = ["git", "archive", "--format=tar", "HEAD"]
        git_result = subprocess.run(git_archive_cmd, cwd=repo, capture_output=True, check=True)
        tar_data = git_result.stdout

        # Create MANIFEST
        manifest = {
            "commit": commit,
            "commit_short": commit_short,
            "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "repo_root": str(repo),
            "archive": archive_name,
            "has_uncommitted_changes": has_uncommitted,
            "disk_free_mb_before": disk_before_mb,
            "gates_not_verified": [
                "P2-A physical cells (LAB-AND-01..06, LAB-DESK-01/02) NOT VERIFIED",
                "Phone schema full conformance (TELEMETRY-AGGREGATOR.md) NOT VERIFIED",
                "Live transport proof (MCP gateway) NOT VERIFIED",
                "Android physical device tests NOT VERIFIED",
                "P2-B transport decision DEFERRED pending P2-A measurements",
            ],
            "contents": [],
        }

        # Parse the tar stream to get contents and rebuild with MANIFEST
        import io
        tar_stream = io.BytesIO(tar_data)
        with tarfile.open(fileobj=tar_stream, mode="r") as tf_in:
            # Create output tar.gz
            with tarfile.open(tar_path, "w:gz") as tf_out:
                # Copy all members from input
                for member in tf_in.getmembers():
                    if member.isfile():
                        f = tf_in.extractfile(member)
                        if f:
                            tf_out.addfile(member, f)
                            manifest["contents"].append({
                                "path": member.name,
                                "size": member.size,
                            })
                    else:
                        tf_out.addfile(member)
                # Add MANIFEST at root
                manifest_json = json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
                manifest_info = tarfile.TarInfo(name="MANIFEST")
                manifest_info.size = len(manifest_json)
                manifest_info.mtime = int(datetime.now(timezone.utc).timestamp())
                tf_out.addfile(manifest_info, io.BytesIO(manifest_json))

        # Copy final archive to output directory
        import shutil
        shutil.copy2(tar_path, archive_path)

    # Compute SHA256
    sha256 = hashlib.sha256()
    with open(archive_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha256.update(chunk)
    sha256_hex = sha256.hexdigest()

    # Write .sha256 file
    sha256_path.write_text(f"{sha256_hex}  {archive_name}\n", encoding="utf-8")

    # Disk space after
    disk_after_mb = get_disk_free_mb(repo)
    archive_size_mb = archive_path.stat().st_size // (1024 * 1024)

    # Report
    print(json.dumps({
        "ok": True,
        "archive": str(archive_path),
        "sha256": sha256_hex,
        "sha256_file": str(sha256_path),
        "commit": commit,
        "commit_short": commit_short,
        "size_mb": archive_size_mb,
        "disk_free_mb_before": disk_before_mb,
        "disk_free_mb_after": disk_after_mb,
        "gates_not_verified": manifest["gates_not_verified"],
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())