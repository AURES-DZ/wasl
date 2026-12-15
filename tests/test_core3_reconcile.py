"""CORE-3 evidence: power loss around Atomic rename recovered via journal.

Simulates a kill after the rename journal is prepared but before the
rename completes (and the corrupt-temp variant), then runs the same
reconcile_rename_journals() the daemon runs at every boot.
"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.identity import create_identity  # noqa: E402
from core.store import Store  # noqa: E402
from core.transfer import (TMP_SUFFIX, ReceiverEngine, build_manifest,  # noqa: E402
                           reconcile_rename_journals)


class TestRenameJournalReconcile(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir="/tmp/opencode"))
        self.sender = create_identity(self.dir / "sender", "Sender")
        self.receiver_id = create_identity(self.dir / "receiver", "Receiver")
        self.recv_root = self.dir / "recv"
        self.recv_root.mkdir()
        self.store = Store(self.dir / "receiver")
        self.receiver = ReceiverEngine(self.receiver_id, self.store,
                                       str(self.recv_root))
        src_dir = self.dir / "src"
        src_dir.mkdir()
        (src_dir / "good.bin").write_bytes(b"good-content-" * 10)
        (src_dir / "bad.bin").write_bytes(b"bad-content-" * 10)
        self.manifest = build_manifest(self.sender, [src_dir],
                                       str(self.recv_root),
                                       self.receiver_id.fingerprint, 4096)
        self.job = self.store.create_job(
            job_id=self.manifest["job_id"], role="inbound",
            peer_fp=self.sender.fingerprint,
            peer_device_id=self.sender.device_id,
            policy="immediately", priority="normal",
            manifest=self.manifest, segment_size=4096, manual_approved=1)

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _file_idx(self, name):
        return [f["rel_path"] for f in self.manifest["files"]].index(name)

    def test_power_loss_before_rename_is_redone_idempotently(self):
        fi = self._file_idx("good.bin")
        content = (self.dir / "src" / "good.bin").read_bytes()
        tmp = self.recv_root / ("good.bin" + TMP_SUFFIX)
        tmp.write_bytes(content)
        self.store.journal_put(self.job["job_id"], fi, "good.bin",
                               "good.bin" + TMP_SUFFIX, "prepared")
        summary = reconcile_rename_journals(self.store, self.receiver)
        self.assertEqual(summary["redone"], 1, summary)
        final = self.recv_root / "good.bin"
        self.assertEqual(final.read_bytes(), content)
        self.assertFalse(tmp.exists())
        self.assertEqual(self.store.journal_open(), [])
        # Idempotent: a second boot reconcile changes nothing.
        summary2 = reconcile_rename_journals(self.store, self.receiver)
        self.assertEqual(summary2["reconciled"], 0)
        self.assertEqual(final.read_bytes(), content)

    def test_reconcile_conflict_when_final_appeared_differing(self):
        """GAP-1 at boot: a differing final appeared before the journaled
        rename could run -> Conflict, final preserved, temp kept."""
        fi = self._file_idx("good.bin")
        content = (self.dir / "src" / "good.bin").read_bytes()
        tmp = self.recv_root / ("good.bin" + TMP_SUFFIX)
        tmp.write_bytes(content)
        final = self.recv_root / "good.bin"
        final.write_bytes(b"appeared before reboot - local version")
        self.store.journal_put(self.job["job_id"], fi, "good.bin",
                               "good.bin" + TMP_SUFFIX, "prepared")
        summary = reconcile_rename_journals(self.store, self.receiver)
        self.assertEqual(summary["failed"], 1, summary)
        self.assertEqual(final.read_bytes(),
                         b"appeared before reboot - local version")
        self.assertTrue(tmp.exists(), "temp kept for keep_both resolution")
        job = self.store.get_job(self.job["job_id"])
        self.assertEqual(job["state"], "Conflict")
        self.assertEqual(self.store.journal_open(), [])

    def test_corrupt_temp_at_rename_never_produces_final(self):
        fi = self._file_idx("bad.bin")
        tmp = self.recv_root / ("bad.bin" + TMP_SUFFIX)
        tmp.write_bytes(b"corrupted bytes that do not hash")
        self.store.journal_put(self.job["job_id"], fi, "bad.bin",
                               "bad.bin" + TMP_SUFFIX, "prepared")
        summary = reconcile_rename_journals(self.store, self.receiver)
        self.assertEqual(summary["failed"], 1, summary)
        self.assertFalse((self.recv_root / "bad.bin").exists(),
                         "no final file may appear from a corrupt temp")
        self.assertFalse(tmp.exists(), "corrupt temp is discarded for clean resend")
        job = self.store.get_job(self.job["job_id"])
        self.assertEqual(job["state"], "Interrupted")
        self.assertEqual(self.store.verified_segments(self.job["job_id"], fi), set())


if __name__ == "__main__":
    unittest.main()
