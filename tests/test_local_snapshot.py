"""Light unit tests for scripts/local_snapshot.py (stdlib only)."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import local_snapshot  # noqa: E402


class TestLocalSnapshot(unittest.TestCase):
    def test_git_archive_creates_tarball(self):
        """Verify git archive produces a valid tarball with MANIFEST."""
        with tempfile.TemporaryDirectory(prefix="wasl-snap-test-", dir="/tmp/opencode") as tmpdir:
            tmpdir_path = Path(tmpdir)
            out_dir = tmpdir_path / "out"
            out_dir.mkdir()

            # Run the script
            result = subprocess.run(
                [sys.executable, "scripts/local_snapshot.py", "--out-dir", str(out_dir), "--repo", "."],
                cwd="/root/workspace/wasl",
                capture_output=True,
                text=True,
                check=True,
            )

            output = json.loads(result.stdout)
            self.assertTrue(output["ok"])
            self.assertIn("archive", output)
            self.assertIn("sha256", output)

            archive_path = Path(output["archive"])
            sha256_path = Path(output["sha256_file"])

            # Verify archive exists
            self.assertTrue(archive_path.exists())
            self.assertTrue(sha256_path.exists())

            # Verify SHA256 matches
            sha256 = hashlib.sha256()
            with open(archive_path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    sha256.update(chunk)
            self.assertEqual(sha256.hexdigest(), output["sha256"])

            # Verify .sha256 file format
            sha256_content = sha256_path.read_text().strip()
            self.assertIn(output["sha256"], sha256_content)
            self.assertIn(archive_path.name, sha256_content)

            # Verify MANIFEST inside archive
            import tarfile
            with tarfile.open(archive_path, "r:gz") as tf:
                members = tf.getnames()
                self.assertIn("MANIFEST", members)

                manifest_member = tf.getmember("MANIFEST")
                manifest_file = tf.extractfile(manifest_member)
                manifest = json.loads(manifest_file.read().decode("utf-8"))

                # Check required fields
                self.assertIn("commit", manifest)
                self.assertIn("commit_short", manifest)
                self.assertIn("created_at", manifest)
                self.assertIn("gates_not_verified", manifest)
                self.assertIn("contents", manifest)
                self.assertIsInstance(manifest["contents"], list)
                self.assertGreater(len(manifest["contents"]), 0)

                # Check gates include expected NOT VERIFIED items
                gates = manifest["gates_not_verified"]
                self.assertTrue(any("P2-A physical cells" in g for g in gates))
                self.assertTrue(any("Phone schema" in g for g in gates))
                self.assertTrue(any("Live transport" in g for g in gates))
                self.assertTrue(any("Android physical" in g for g in gates))
                self.assertTrue(any("P2-B transport decision" in g for g in gates))

    def test_disk_space_reported(self):
        """Verify disk space before/after is reported."""
        with tempfile.TemporaryDirectory(prefix="wasl-snap-test-", dir="/tmp/opencode") as tmpdir:
            tmpdir_path = Path(tmpdir)
            out_dir = tmpdir_path / "out"
            out_dir.mkdir()

            result = subprocess.run(
                [sys.executable, "scripts/local_snapshot.py", "--out-dir", str(out_dir), "--repo", "."],
                cwd="/root/workspace/wasl",
                capture_output=True,
                text=True,
                check=True,
            )

            output = json.loads(result.stdout)
            self.assertIn("disk_free_mb_before", output)
            self.assertIn("disk_free_mb_after", output)
            self.assertIsInstance(output["disk_free_mb_before"], int)
            self.assertIsInstance(output["disk_free_mb_after"], int)
            self.assertGreater(output["disk_free_mb_before"], 0)


if __name__ == "__main__":
    unittest.main()