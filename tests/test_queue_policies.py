"""Unit evidence for plan step 1: SQLite WAL store, policy gates,
priority ordering, encrypted-at-rest manifest (G-3 plaintext scan)."""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.store import Store, policy_eligibility  # noqa: E402


def fake_manifest(job_id, name="f.bin", size=100, seg=50):
    segs = [{"idx": i, "offset": i * seg, "length": seg, "blake3": "0" * 64}
            for i in range(size // seg)]
    return {"version": 1, "kind": "files", "job_id": job_id,
            "files": [{"rel_path": name, "src_path": "/nonexistent/" + name,
                       "size": size, "whole_blake3": "1" * 64, "segments": segs}]}


class TestPolicies(unittest.TestCase):
    def setUp(self):
        self.env = {"network_kind": "lan", "charging": "1",
                    "night_start": "22:00", "night_end": "07:00"}
        self.day = datetime(2026, 12, 15, 12, 0)
        self.night = datetime(2026, 12, 15, 23, 30)

    def job(self, policy, approved=1):
        return {"policy": policy, "manual_approved": approved}

    def test_immediately_and_when_available_always_eligible(self):
        for p in ("immediately", "when_available"):
            self.assertEqual(policy_eligibility(self.job(p), self.env, self.day),
                             (True, "eligible"))

    def test_wifi_only(self):
        env = dict(self.env, network_kind="cellular")
        ok, why = policy_eligibility(self.job("wifi_only"), env, self.day)
        self.assertFalse(ok); self.assertEqual(why, "wifi_only_network_unavailable")
        for kind in ("wifi", "lan"):
            ok, _ = policy_eligibility(self.job("wifi_only"),
                                       dict(env, network_kind=kind), self.day)
            self.assertTrue(ok)

    def test_charging_only(self):
        ok, why = policy_eligibility(self.job("charging_only"),
                                     dict(self.env, charging="0"), self.day)
        self.assertFalse(ok); self.assertEqual(why, "charging_required")
        ok, _ = policy_eligibility(self.job("charging_only"), self.env, self.day)
        self.assertTrue(ok)

    def test_night_sync_window_wraps_midnight(self):
        ok, why = policy_eligibility(self.job("night_sync"), self.env, self.day)
        self.assertFalse(ok); self.assertEqual(why, "outside_night_window")
        for t in (self.night, datetime(2026, 12, 15, 3, 0),
                  datetime(2026, 12, 15, 22, 0), datetime(2026, 12, 15, 6, 59)):
            ok, _ = policy_eligibility(self.job("night_sync"), self.env, t)
            self.assertTrue(ok, t)
        ok, _ = policy_eligibility(self.job("night_sync"), self.env,
                                   datetime(2026, 12, 15, 7, 0))
        self.assertFalse(ok)

    def test_manual_approval(self):
        ok, why = policy_eligibility(self.job("manual_approval", approved=0),
                                     self.env, self.day)
        self.assertFalse(ok); self.assertEqual(why, "manual_approval_required")
        ok, _ = policy_eligibility(self.job("manual_approval", approved=1),
                                   self.env, self.day)
        self.assertTrue(ok)


class TestStore(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir="/tmp/opencode")
        self.store = Store(os.path.join(self.dir, "dev"))

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_wal_mode(self):
        mode = self.store.conn.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(mode.lower(), "wal")

    def test_priority_ordering(self):
        for jid, prio in (("low1", "low"), ("urg1", "urgent"), ("norm1", "normal")):
            self.store.create_job(job_id=jid, role="outbound", peer_fp="fp",
                                  peer_device_id="dev", policy="when_available",
                                  priority=prio, manifest=fake_manifest(jid),
                                  segment_size=50, manual_approved=1)
        order = [j["job_id"] for j in self.store.schedulable_jobs("outbound")]
        self.assertEqual(order, ["urg1", "norm1", "low1"])

    def test_manifest_encrypted_at_rest_plaintext_scan(self):
        sentinel = "SENTINEL_VAULT_FILENAME_9f27c1.bin"
        m = fake_manifest("scan1", name=sentinel)
        self.store.create_job(job_id="scan1", role="outbound", peer_fp="fp",
                              peer_device_id="dev", policy="when_available",
                              priority="normal", manifest=m, segment_size=50,
                              manual_approved=1)
        self.store.wal_checkpoint_truncate()
        blob = b""
        for p in self.store.data_dir.glob("wasl.db*"):
            blob += Path(p).read_bytes()
        self.assertNotIn(sentinel.encode(), blob)
        self.assertNotIn(b"/nonexistent/" + sentinel.encode(), blob)
        # ...while the owner can still decrypt it exactly.
        job = self.store.get_job("scan1")
        loaded = self.store.load_manifest(job["manifest_hash"])
        self.assertEqual(loaded["files"][0]["rel_path"], sentinel)

    def test_recover_on_boot_keeps_progress(self):
        self.store.create_job(job_id="r1", role="outbound", peer_fp="fp",
                              peer_device_id="dev", policy="when_available",
                              priority="normal", manifest=fake_manifest("r1"),
                              segment_size=50, manual_approved=1)
        self.store.mark_chunk_verified("r1", 0, 0)
        self.store.update_job("r1", state="Transferring")
        summary = self.store.recover_on_boot()
        self.assertIn("r1", summary["interrupted_on_boot"])
        job = self.store.get_job("r1")
        self.assertEqual(job["state"], "Interrupted")
        self.assertEqual(job["done_bytes"], 50)
        self.assertEqual(self.store.verified_segments("r1", 0), {0})


if __name__ == "__main__":
    unittest.main()
