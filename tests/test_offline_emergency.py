"""Acceptance gate OFF-1..OFF-10, literal texts from
docs/EMERGENCY_OFFLINE_PLAN.md / docs/BACKLOG.md (research-owned).

Every test drives two real daemon processes (simulated devices) and
asserts on persisted SQLite counters/state, not on in-memory promises.
Any failing OFF test means the emergency batch is incomplete.
"""
import json
import shutil
import subprocess
import sys
import time
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sim_harness import SimulatedPair, blake3_of, free_port  # noqa: E402


def acked_segments(sim: SimulatedPair, job_id: str) -> set[int]:
    rows = sim.a.db(
        "SELECT detail FROM job_events WHERE job_id=? AND event='segment_acked'",
        (job_id,))
    return {int(r["detail"].split(":")[1]) for r in rows}


def sent_counts(sim: SimulatedPair, job_id: str) -> Counter:
    rows = sim.a.db(
        "SELECT detail FROM job_events WHERE job_id=? AND event='segment_sent'",
        (job_id,))
    return Counter(int(r["detail"].split(":")[1]) for r in rows)


def wait_acked(sim: SimulatedPair, job_id: str, n: int, timeout=30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if len(acked_segments(sim, job_id)) >= n:
            return acked_segments(sim, job_id)
        time.sleep(0.1)
    raise AssertionError(f"only {acked_segments(sim, job_id)} acked, wanted >={n}")


class TestOff1CutMidTransfer(unittest.TestCase):
    def test_off1_lan_cut_mid_transfer_resumes_without_resending_verified(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b, size=16384, delay_ms=40)
            src = sim.write_src("big.bin", 384 * 1024, seed=11)
            job_id = sim.send(src)
            acked_before = wait_acked(sim, job_id, 5)
            tmp = sim.dest_dir() / "big.bin.wasl-part"
            self.assertTrue(tmp.is_file(), "temp file must exist mid-transfer")
            self.assertFalse((sim.dest_dir() / "big.bin").exists(),
                             "final file must not appear before atomic rename")
            # Cut the LAN segment: receiver device vanishes mid-transfer.
            sim.b.stop(kill=True)
            seen_states = set()
            deadline = time.time() + 30
            while time.time() < deadline:
                st = sim.a.job(job_id)["state"]
                seen_states.add(st)
                if st == "WaitingForDevice":
                    break
                time.sleep(0.2)
            self.assertIn("Interrupted", seen_states)
            self.assertFalse((sim.dest_dir() / "big.bin").exists())
            acked_before = acked_segments(sim, job_id)
            self.assertGreaterEqual(len(acked_before), 5)
            sim.b.start()
            job = sim.a.wait_job(job_id, {"Completed"}, timeout=120)
            self.assertEqual(job["done_bytes"], job["total_bytes"])
            dest = sim.dest_dir() / "big.bin"
            self.assertEqual(blake3_of(src), blake3_of(dest),
                             "final BLAKE3 must match the source")
            counts = sent_counts(sim, job_id)
            for seg in acked_before:
                self.assertEqual(counts[seg], 1,
                                 f"verified segment {seg} was resent ({counts[seg]}x)")
            self.assertLessEqual(sum(counts.values()), 24 + 2,
                                 f"too many transmissions: {sum(counts.values())}")


class TestOff2WhenAvailable(unittest.TestCase):
    def test_off2_target_powered_off_completes_when_it_returns_same_job(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            sim.b.stop()
            src = sim.write_src("later.bin", 96 * 1024, seed=3)
            job_id = sim.send(src, policy="when_available")
            job = sim.a.wait_job(job_id, {"WaitingForDevice"}, timeout=30)
            self.assertEqual(job["reason"], "target_unavailable")
            self.assertFalse((sim.dest_dir() / "later.bin").exists())
            sim.b.start()
            done = sim.a.wait_job(job_id, {"Completed"}, timeout=90)
            self.assertEqual(done["job_id"], job_id, "same job, no recreation")
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "later.bin"))
            kinds = {r["kind"] for r in sim.a.db("SELECT kind FROM notifications")}
            self.assertTrue(kinds & {"peer_available", "completed"}, kinds)


class TestOff3KillApp(unittest.TestCase):
    def test_off3_kill_app_mid_transfer_visible_and_resumes_on_reopen(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b, size=16384, delay_ms=40)
            src = sim.write_src("killme.bin", 384 * 1024, seed=9)
            job_id = sim.send(src)
            acked_before = wait_acked(sim, job_id, 5)
            sim.a.stop(kill=True)  # SIGKILL: force-kill the sending app
            sim.a.start()
            first = sim.a.status()
            recovered = first["recovered_on_boot"]
            self.assertIn(job_id, recovered["interrupted_on_boot"])
            visible = [j for j in first["jobs"] if j["job_id"] == job_id]
            self.assertTrue(visible, "job must be visible immediately on reopen")
            self.assertGreater(visible[0]["done_bytes"], 0)
            acked_before = acked_segments(sim, job_id)
            done = sim.a.wait_job(job_id, {"Completed"}, timeout=120)
            self.assertEqual(done["done_bytes"], done["total_bytes"])
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "killme.bin"))
            counts = sent_counts(sim, job_id)
            for seg in acked_before:
                self.assertEqual(counts[seg], 1,
                                 f"verified segment {seg} resent after kill")


    def test_off3b_kill_receiver_mid_transfer_recovers_inbound(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b, size=16384, delay_ms=40)
            src = sim.write_src("recvkill.bin", 384 * 1024, seed=13)
            job_id = sim.send(src)
            acked_before = wait_acked(sim, job_id, 5)
            sim.b.stop(kill=True)  # receiver killed while writing chunks
            deadline = time.time() + 30
            seen = set()
            while time.time() < deadline:
                st = sim.a.job(job_id)["state"]
                seen.add(st)
                if st in ("WaitingForDevice", "Interrupted") and acked_before:
                    # give the sender a moment to settle into Interrupted
                    if st == "WaitingForDevice":
                        break
                time.sleep(0.2)
            self.assertTrue(seen & {"Interrupted", "WaitingForDevice"}, seen)
            acked_before = acked_segments(sim, job_id)
            self.assertGreaterEqual(len(acked_before), 5)
            self.assertFalse((sim.dest_dir() / "recvkill.bin").exists())
            sim.b.start()
            st = sim.b.status()
            self.assertIn(job_id, st["recovered_on_boot"]["interrupted_on_boot"],
                          "receiver inbound job must be recovered at boot")
            sim.a.wait_job(job_id, {"Completed"}, timeout=120)
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "recvkill.bin"))
            counts = sent_counts(sim, job_id)
            for seg in acked_before:
                self.assertEqual(counts[seg], 1,
                                 f"verified segment {seg} resent after receiver kill")


class TestOff4Restart(unittest.TestCase):
    def test_off4_pending_jobs_survive_restart_desktop_simulated(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.b.stop()
            src = sim.write_src("restart.bin", 64 * 1024, seed=4)
            job_id = sim.send(src, policy="when_available")
            sim.a.wait_job(job_id, {"WaitingForDevice"}, timeout=30)
            sim.a.stop(kill=True)
            sim.a.start()
            st = sim.a.status()
            job = [j for j in st["jobs"] if j["job_id"] == job_id]
            self.assertTrue(job, "pending job lost across restart")
            self.assertEqual(job[0]["policy"], "when_available")
            self.assertGreaterEqual(st["recovered_on_boot"]["schedulable"], 1)
            sim.b.start()
            sim.a.wait_job(job_id, {"Completed"}, timeout=90)
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "restart.bin"))

    def test_off4_android_physical_reboot_NOT_VERIFIED(self):
        self.skipTest(
            "OFF-4 Android part NOT VERIFIED: no physical Android device/OEM "
            "exists in this environment (plan G-1 requires a named matrix). "
            "Desktop process-restart recovery is proven by the sibling test; "
            "Android reboot/BOOT_COMPLETED/SAF behaviour remains OPEN.")


class TestOff5NoInternet(unittest.TestCase):
    def test_off5_no_internet_at_all_lan_only_network_namespace(self):
        if shutil.which("unshare") is None:
            self.skipTest("unshare not available; cannot isolate network")
        child = Path(__file__).resolve().parent / "off5_netns_child.py"
        proc = subprocess.run(
            ["unshare", "-n", sys.executable, "-X", "faulthandler", str(child)],
            cwd=str(Path(__file__).resolve().parent.parent),
            capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0,
                         f"OFF-5 child failed:\n{proc.stdout}\n{proc.stderr}")
        self.assertIn("external unreachable confirmed", proc.stdout)
        self.assertIn("OFF5 PASS", proc.stdout)  # Connected (LAN), BLAKE3 ok


class TestOff6ZeroCloud(unittest.TestCase):
    def test_off6_zero_cloud_no_external_connection_and_lan_works(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            external = "198.51.100.23:443"  # TEST-NET-2, must never be dialed
            for dev in (sim.a, sim.b):
                dev.call("set_zero_cloud", {"enabled": True})
                dev.call("set_relay", {
                    "policy": "self_only", "rendezvous_enabled": "1",
                    "rendezvous_addr": external, "relay_enabled": "1",
                    "relay_addr": external, "relay_self_hosted": "1"})
            src = sim.write_src("zerocloud.bin", 96 * 1024, seed=6)
            job_id = sim.send(src)
            sim.a.wait_job(job_id, {"Completed"}, timeout=90)
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "zerocloud.bin"))
            netlog = sim.a.call("network_log", {})["network_log"]
            hosts = {r["host"] for r in netlog}
            self.assertNotIn("198.51.100.23", hosts)
            self.assertTrue(hosts <= {"127.0.0.1"}, hosts)
            providers = {r["provider"] for r in netlog}
            self.assertFalse(providers & {"rendezvous", "relay"}, providers)
            # Successful Cached/LAN resolution never reaches later providers,
            # so the zero-cloud evidence here is negative network evidence:
            self.assertEqual(sim.a.status()["zero_cloud"], "1")
            attempts = sim.a.call("discovery_log", {"job_id": job_id})["discovery_log"]
            self.assertTrue(attempts)
            self.assertTrue(all(r["provider"] in ("cached", "lan")
                                for r in attempts), attempts)


class TestOff7StorageFull(unittest.TestCase):
    def test_off7_storage_full_rejected_before_start_no_partial_final(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            src = sim.write_src("toobig.bin", 128 * 1024, seed=8)
            sim.b.call("set_sim_free", {"bytes": 1000})
            job_id = sim.send(src)
            job = sim.a.wait_job(job_id, {"StorageFull"}, timeout=60)
            detail = json.loads(job["state_detail"])
            self.assertEqual(detail["available"], 1000)
            self.assertGreaterEqual(detail["needed"], 128 * 1024)
            self.assertFalse((sim.dest_dir() / "toobig.bin").exists(),
                             "no final file may appear when storage is full")
            self.assertEqual(sent_counts(sim, job_id).total()
                             if hasattr(sent_counts(sim, job_id), "total") else
                             sum(sent_counts(sim, job_id).values()), 0,
                             "no segment may be sent when rejected up front")
            self.assertEqual(job["ui"]["label_en"], "Storage Full")
            # Free the (simulated) space: the SAME job then completes.
            sim.b.call("set_sim_free", {"bytes": None})
            sim.a.wait_job(job_id, {"Completed"}, timeout=90)
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "toobig.bin"))


class TestOff8Revocation(unittest.TestCase):
    def _scan_db_bytes(self, sim: SimulatedPair) -> bytes:
        blob = b""
        for p in sorted(sim.a.data_dir.glob("wasl.db*")):
            blob += p.read_bytes()
        return blob

    def test_off8_revoke_while_waiting_secure_drop_and_no_delivery(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            b_fp = sim.b.fingerprint
            sim.b.stop()
            sentinel = "OFF8_SENTINEL_7c41.bin"
            src = sim.write_src(sentinel, 64 * 1024, seed=2)
            job_id = sim.send(src, policy="when_available")
            job = sim.a.wait_job(job_id, {"WaitingForDevice"}, timeout=30)
            manifest_hash = job["manifest_hash"]
            # G-3: even while the job exists, its file name is not plaintext.
            self.assertNotIn(sentinel.encode(), self._scan_db_bytes(sim))
            r = sim.a.call("revoke", {"peer_fp": b_fp})
            self.assertTrue(r.get("ok"), r)
            self.assertIn(job_id, r["jobs_abandoned"])
            job = sim.a.job(job_id)
            self.assertEqual(job["state"], "AbandonedSecurity")
            self.assertEqual(job["reason"], "peer_revoked")
            self.assertEqual(sim.a.db(
                "SELECT COUNT(*) n FROM chunks WHERE job_id=?", (job_id,))[0]["n"], 0)
            self.assertEqual(sim.a.db(
                "SELECT COUNT(*) n FROM manifests WHERE manifest_hash=?",
                (manifest_hash,))[0]["n"], 0)
            events = sim.a.db(
                "SELECT event FROM trust_events WHERE peer_fp=?", (b_fp,))
            self.assertIn("trust_revoked", {e["event"] for e in events})
            self.assertNotIn(sentinel.encode(), self._scan_db_bytes(sim))
            sim.b.start()
            deadline = time.time() + 3
            while time.time() < deadline:
                self.assertFalse((sim.dest_dir() / sentinel).exists(),
                                 "revoked peer must never receive the file")
                time.sleep(0.3)
            again = sim.a.call("send", {
                "peer_fp": b_fp, "paths": [str(src)],
                "dest_dir": str(sim.dest_dir()), "policy": "when_available"})
            self.assertFalse(again.get("ok"))
            self.assertEqual(again.get("error"), "peer_revoked")

    def test_off8b_receiver_revoke_mid_transfer_deletes_temp(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b, size=16384, delay_ms=40)
            src = sim.write_src("partial.bin", 384 * 1024, seed=12)
            job_id = sim.send(src)
            tmp = sim.dest_dir() / "partial.bin.wasl-part"
            deadline = time.time() + 30
            while not tmp.is_file() and time.time() < deadline:
                time.sleep(0.15)
            self.assertTrue(tmp.is_file(), "inbound temp must exist mid-transfer")
            r = sim.b.call("revoke", {"peer_fp": sim.a.fingerprint})
            self.assertTrue(r.get("ok"), r)
            self.assertFalse(tmp.exists(), "receiver temp must be deleted on revoke")
            self.assertFalse((sim.dest_dir() / "partial.bin").exists())
            sim.a.wait_job(job_id, {"AbandonedSecurity"}, timeout=60)
            events = sim.b.db("SELECT event FROM trust_events")
            self.assertIn("trust_revoked", {e["event"] for e in events})


class TestOff9Conflict(unittest.TestCase):
    def test_off9_destination_changed_during_outage_no_overwrite_keep_both(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            sim.b.stop()
            src = sim.write_src("hello.txt", 4096, seed=1)
            job_id = sim.send(src)
            sim.a.wait_job(job_id, {"WaitingForDevice"}, timeout=30)
            incoming = sim.dest_dir()
            incoming.mkdir(parents=True, exist_ok=True)
            local_version = b"changed while away - local version\n"
            (incoming / "hello.txt").write_bytes(local_version)
            sim.b.start()
            job = sim.a.wait_job(job_id, {"Conflict"}, timeout=60)
            self.assertEqual(job["ui"]["label_en"], "Conflict — decision needed")
            self.assertEqual((incoming / "hello.txt").read_bytes(), local_version,
                             "destination must not be overwritten silently")
            r = sim.a.call("resolve_conflict",
                           {"job_id": job_id, "choice": "keep_both"})
            self.assertTrue(r.get("ok"), r)
            sim.a.wait_job(job_id, {"Completed"}, timeout=90)
            self.assertEqual((incoming / "hello.txt").read_bytes(), local_version,
                             "original preserved after keep_both")
            copied = incoming / f"hello (WASL copy from {sim.a.fingerprint[:8]}).txt"
            self.assertTrue(copied.is_file(), f"keep-both copy missing: {list(incoming.iterdir())}")
            self.assertEqual(blake3_of(src), blake3_of(copied))
            events = {e["event"] for e in sim.a.db(
                "SELECT event FROM job_events WHERE job_id=?", (job_id,))}
            self.assertIn("conflict_resolved", events)


    def test_off9b_destination_appears_during_transfer_conflict_not_overwrite(self):
        """GAP-1: a differing file appearing mid-transfer must stop the
        rename at the finish gate, never be silently replaced."""
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b, size=16384, delay_ms=40)
            src = sim.write_src("race.bin", 384 * 1024, seed=17)
            job_id = sim.send(src)
            wait_acked(sim, job_id, 5)
            planted = b"appeared during transfer - must survive\n"
            dest = sim.dest_dir() / "race.bin"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(planted)
            job = sim.a.wait_job(job_id, {"Conflict"}, timeout=120)
            self.assertEqual(job["reason"], "destination_conflict_during_transfer")
            self.assertEqual(dest.read_bytes(), planted,
                             "mid-transfer appearance must not be overwritten")
            r = sim.a.call("resolve_conflict",
                           {"job_id": job_id, "choice": "keep_both"})
            self.assertTrue(r.get("ok"), r)
            sim.a.wait_job(job_id, {"Completed"}, timeout=120)
            self.assertEqual(dest.read_bytes(), planted)
            copied = sim.dest_dir() / f"race (WASL copy from {sim.a.fingerprint[:8]}).bin"
            self.assertTrue(copied.is_file(), list(sim.dest_dir().iterdir()))
            self.assertEqual(blake3_of(src), blake3_of(copied))


    def test_off9c_late_dedup_when_identical_appears_during_transfer(self):
        """GAP-1 other branch: identical content appearing mid-transfer
        is classified dedup at the finish gate, not conflict."""
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b, size=16384, delay_ms=40)
            src = sim.write_src("late.bin", 384 * 1024, seed=19)
            job_id = sim.send(src)
            wait_acked(sim, job_id, 5)
            dest = sim.dest_dir() / "late.bin"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(src.read_bytes())  # identical content lands
            sim.a.wait_job(job_id, {"Completed"}, timeout=120)
            self.assertEqual(blake3_of(src), blake3_of(dest))
            self.assertFalse((sim.dest_dir() / "late.bin.wasl-part").exists(),
                             "late-dedup temp must be cleaned at finish")
            events = {e["event"] for e in sim.a.db(
                "SELECT event FROM job_events WHERE job_id=?", (job_id,))}
            # receiver-side late dedup is recorded on B's inbound job
            b_events = {e["event"] for e in sim.b.db(
                "SELECT event FROM job_events WHERE job_id=?", (job_id,))}
            self.assertIn("late_dedup_at_finish", b_events)


class TestOff10WaitingThenResume(unittest.TestCase):
    def test_off10_rendezvous_relay_disabled_explicit_waiting_then_resume(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            sim.b.stop()
            src = sim.write_src("patient.bin", 64 * 1024, seed=10)
            job_id = sim.send(src)
            # Phase 1: Zero-Cloud on -> both external providers disabled
            # without any network attempt, job waits explicitly.
            sim.a.wait_job(job_id, {"WaitingForDevice"}, timeout=30)
            def latest_attempts():
                rows = sim.a.call("discovery_log", {"job_id": job_id})["discovery_log"]
                latest = {}
                order = []
                for row in rows:
                    if row["provider"] not in latest:
                        order.append(row["provider"])
                    latest[row["provider"]] = row["result"]
                return order, latest
            deadline = time.time() + 30
            while time.time() < deadline:
                order, seen = latest_attempts()
                if seen.get("rendezvous") == "disabled_zero_cloud":
                    break
                time.sleep(0.3)
            self.assertEqual(order[:7], ["cached", "mdns", "lan", "wifi_direct", "ble",
                                         "bluetooth", "rendezvous"])
            self.assertEqual(seen["rendezvous"], "disabled_zero_cloud")
            self.assertEqual(seen["relay"], "disabled_zero_cloud")
            self.assertEqual(seen["wifi_direct"], "unavailable_no_adapter_on_this_platform")
            self.assertNotEqual(sim.a.job(job_id)["state"], "Failed")
            # Phase 2: Zero-Cloud off but Rendezvous+Relay disabled by config
            # -> still explicit Waiting with the ordered fall-through logged.
            sim.a.call("set_zero_cloud", {"enabled": False})
            sim.a.call("set_relay", {"policy": "forbidden",
                                     "rendezvous_enabled": "0",
                                     "relay_enabled": "0"})
            deadline = time.time() + 30
            while time.time() < deadline:
                order, seen = latest_attempts()
                if seen.get("relay") == "disabled_policy_forbidden":
                    break
                time.sleep(0.3)
            self.assertEqual(seen["rendezvous"], "disabled_not_enabled")
            self.assertEqual(seen["relay"], "disabled_policy_forbidden")
            self.assertEqual(sim.a.job(job_id)["state"], "WaitingForDevice")
            # Poison the cached address; a path (LAN beacons) returns -> resume.
            sim.a.call("set_peer_addr", {"peer_fp": sim.b.fingerprint,
                                         "addr": f"127.0.0.1:{free_port()}"})
            sim.b.start()
            done = sim.a.wait_job(job_id, {"Completed"}, timeout=90)
            self.assertEqual(done["job_id"], job_id)
            attempts = sim.a.call("discovery_log", {"job_id": job_id})["discovery_log"]
            self.assertTrue(any(r["provider"] == "lan" and r["result"] == "lan_reachable"
                                for r in attempts), attempts)
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "patient.bin"))


class TestSupplementaryGates(unittest.TestCase):
    """SUP items live-measured where this batch claims them (never as OFF)."""

    def test_sup_policy_gates_live(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            # Wi-Fi Only: cellular blocks, LAN allows.
            sim.a.call("set_env", {"network_kind": "cellular", "charging": "1"})
            j1 = sim.send(sim.write_src("wifi.bin", 16384, seed=21), policy="wifi_only")
            job = sim.a.wait_job(j1, {"Waiting"}, timeout=30)
            self.assertEqual(job["reason"], "wifi_only_network_unavailable")
            sim.a.call("set_env", {"network_kind": "lan"})
            sim.a.wait_job(j1, {"Completed"}, timeout=90)
            # Charging Only.
            sim.a.call("set_env", {"charging": "0"})
            j2 = sim.send(sim.write_src("charge.bin", 16384, seed=22), policy="charging_only")
            job = sim.a.wait_job(j2, {"Waiting"}, timeout=30)
            self.assertEqual(job["reason"], "charging_required")
            sim.a.call("set_env", {"charging": "1"})
            sim.a.wait_job(j2, {"Completed"}, timeout=90)
            # Manual Approval (sender side).
            j3 = sim.send(sim.write_src("manual.bin", 16384, seed=23),
                          policy="manual_approval")
            job = sim.a.wait_job(j3, {"WaitingForApproval"}, timeout=30)
            self.assertEqual(job["reason"], "manual_approval_required")
            sim.a.call("approve", {"job_id": j3})
            sim.a.wait_job(j3, {"Completed"}, timeout=90)
            # Night Sync: empty window blocks, wide window allows.
            now = time.localtime()
            cur = f"{now.tm_hour:02d}:{now.tm_min:02d}"
            sim.a.call("set_env", {"night_start": cur, "night_end": cur})
            j4 = sim.send(sim.write_src("night.bin", 16384, seed=24),
                          policy="night_sync")
            job = sim.a.wait_job(j4, {"Waiting"}, timeout=30)
            self.assertEqual(job["reason"], "outside_night_window")
            sim.a.call("set_env", {"night_start": "00:00", "night_end": "23:59"})
            sim.a.wait_job(j4, {"Completed"}, timeout=90)

    def test_sup_off6b_zero_cloud_exercised_without_cached_or_lan(self):
        """GAP-2 variant: with no Cached/LAN success available, the
        Zero-Cloud disablement itself is exercised and logged inside
        the OFF-6 scenario, with zero external network attempts."""
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            external = "198.51.100.23:443"
            for dev in (sim.a, sim.b):
                dev.call("set_zero_cloud", {"enabled": True})
                dev.call("set_relay", {
                    "policy": "self_only", "rendezvous_enabled": "1",
                    "rendezvous_addr": external, "relay_enabled": "1",
                    "relay_addr": external, "relay_self_hosted": "1"})
                dev.call("set_beacon_targets", {"targets": [], "lan_broadcast": "0"})
            sim.b.stop()
            sim.a.call("set_peer_addr", {"peer_fp": sim.b.fingerprint,
                                         "addr": f"127.0.0.1:{free_port()}"})
            src = sim.write_src("off6b.bin", 32 * 1024, seed=71)
            job_id = sim.send(src)
            sim.a.wait_job(job_id, {"WaitingForDevice"}, timeout=30)
            deadline = time.time() + 30
            latest = {}
            while time.time() < deadline:
                rows = sim.a.call("discovery_log", {"job_id": job_id})["discovery_log"]
                latest = {}
                for row in rows:
                    latest[row["provider"]] = row["result"]
                if latest.get("rendezvous") == "disabled_zero_cloud":
                    break
                time.sleep(0.3)
            self.assertEqual(latest.get("rendezvous"), "disabled_zero_cloud")
            self.assertEqual(latest.get("relay"), "disabled_zero_cloud")
            netlog = sim.a.call("network_log", {})["network_log"]
            self.assertNotIn("198.51.100.23", {r["host"] for r in netlog})
            self.assertFalse({r["provider"] for r in netlog} & {"rendezvous", "relay"})
            sim.a.call("set_peer_addr", {"peer_fp": sim.b.fingerprint,
                                         "addr": sim.b.tls_addr})
            sim.b.start()
            sim.a.wait_job(job_id, {"Completed"}, timeout=90)
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "off6b.bin"))

    def test_sup_gap7_malicious_frames_do_not_kill_receiver(self):
        """GAP-7 live: out-of-range indices, oversized payload and a
        planted symlink temp are refused without killing the receiver
        handler/daemon; a normal transfer still completes afterwards."""
        import socket as _socket
        from core import transport as tx
        from core.identity import load_identity
        from core.store import Store as _Store
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            sim.b.stop()
            src = sim.write_src("attack.bin", 64 * 1024, seed=83)
            job_id = sim.send(src)
            sim.a.wait_job(job_id, {"WaitingForDevice"}, timeout=30)
            sim.a.stop()
            store = _Store(sim.a.data_dir)
            try:
                manifest = store.load_manifest(store.get_job(job_id)["manifest_hash"])
            finally:
                store.close()
            sim.b.start()
            ident = load_identity(sim.a.data_dir)
            outside = sim.root / "outside.txt"
            outside.write_bytes(b"must-not-be-written-through")

            def attacker_session():
                raw = _socket.create_connection(
                    (sim.b.tls_addr.rsplit(":", 1)[0], sim.b.tls_port), timeout=10)
                conn = tx.Conn(tx.client_context().wrap_socket(
                    raw, server_hostname="localhost"))
                reply = tx.client_hello(conn, ident)
                assert reply.get("type") == "hello_ok", reply
                conn.send({"type": "session_init", "job_id": job_id,
                           "manifest": manifest, "resolution": {}})
                hdr, _ = conn.recv()
                assert hdr.get("type") == "session_state", hdr
                return conn

            conn = attacker_session()
            conn.send({"type": "segment", "file_idx": 999, "seg_idx": 0}, b"x" * 10)
            hdr, _ = conn.recv()
            self.assertEqual(hdr.get("reason"), "invalid_segment_index")
            conn.send({"type": "segment", "file_idx": 0, "seg_idx": 999}, b"x" * 10)
            hdr, _ = conn.recv()
            self.assertEqual(hdr.get("reason"), "invalid_segment_index")
            seg0 = manifest["files"][0]["segments"][0]
            conn.send({"type": "segment", "file_idx": 0, "seg_idx": 0}, b"short")
            hdr, _ = conn.recv()
            self.assertEqual(hdr.get("reason"), "hash_mismatch")
            # Oversized payload: receiver caps at declared segment size
            # and aborts this session (no crash of the daemon).
            try:
                conn.send({"type": "segment", "file_idx": 0, "seg_idx": 0},
                          b"z" * (seg0["length"] + 100))
                conn.recv()
                self.fail("oversized frame should abort the session")
            except Exception:
                pass
            conn.close()
            self.assertTrue(sim.b.call("ping").get("ok"),
                            "receiver daemon must survive malicious frames")
            # Planted symlink temp: a correctly-hashed segment must be
            # refused rather than written through the link.
            tmp = sim.dest_dir() / "attack.bin.wasl-part"
            tmp.parent.mkdir(parents=True, exist_ok=True)
            if tmp.exists() or tmp.is_symlink():
                tmp.unlink()
            tmp.symlink_to(outside)
            conn = attacker_session()
            payload = src.read_bytes()[seg0["offset"]:seg0["offset"] + seg0["length"]]
            conn.send({"type": "segment", "file_idx": 0, "seg_idx": 0}, payload)
            hdr, _ = conn.recv()
            self.assertEqual(hdr.get("reason"), "symlink_tmp_refused")
            conn.close()
            self.assertEqual(outside.read_bytes(), b"must-not-be-written-through")
            self.assertFalse((sim.dest_dir() / "attack.bin").exists())
            self.assertTrue(sim.b.call("ping").get("ok"))
            # A normal transfer to a different file still completes.
            sim.a.start()
            src2 = sim.write_src("normal2.bin", 32 * 1024, seed=89)
            j2 = sim.send(src2)
            sim.a.wait_job(j2, {"Completed"}, timeout=90)
            self.assertEqual(blake3_of(src2),
                             blake3_of(sim.dest_dir() / "normal2.bin"))

    def test_sup_pause_resume_preserves_verified_progress(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b, size=16384, delay_ms=40)
            src = sim.write_src("pause.bin", 384 * 1024, seed=61)
            job_id = sim.send(src)
            acked_before = wait_acked(sim, job_id, 3)
            r = sim.a.call("pause", {"job_id": job_id})
            self.assertTrue(r.get("ok"), r)
            job = sim.a.wait_job(job_id, {"Paused"}, timeout=30)
            self.assertLess(job["done_bytes"], job["total_bytes"])
            # Pause takes effect at the next segment boundary: the segment
            # already in flight when pause was requested may still land.
            # Wait until the ENGINE itself records the pause, then freeze.
            deadline = time.time() + 15
            events = set()
            while time.time() < deadline:
                events = {e["event"] for e in sim.a.db(
                    "SELECT event FROM job_events WHERE job_id=?", (job_id,))}
                if "paused" in events:
                    break
                time.sleep(0.1)
            self.assertIn("paused", events)
            done_at_pause = sim.a.job(job_id)["done_bytes"]
            sent_at_pause = sum(sent_counts(sim, job_id).values())
            self.assertLess(done_at_pause, job["total_bytes"])
            time.sleep(1.0)
            self.assertEqual(sim.a.job(job_id)["done_bytes"], done_at_pause,
                             "paused job must not progress once the engine paused it")
            self.assertEqual(sum(sent_counts(sim, job_id).values()), sent_at_pause,
                             "no segment may be SENT after the engine paused (GAP-9)")
            acked_before = acked_segments(sim, job_id)
            sim.a.call("resume", {"job_id": job_id})
            sim.a.wait_job(job_id, {"Completed"}, timeout=120)
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "pause.bin"))
            counts = sent_counts(sim, job_id)
            for seg in acked_before:
                self.assertEqual(counts[seg], 1,
                                 f"verified segment {seg} resent after pause/resume")

    def test_sup_limited_peer_needs_receiver_approval(self):
        with SimulatedPair(self) as sim:
            sim.b.start(); sim.a.start(); sim.configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            qr = sim.a.call("make_qr", {"addrs": [sim.a.tls_addr]})["qr"]
            r = sim.b.call("pair_scan", {"qr_text": qr, "confirm": False})
            self.assertTrue(r.get("ok"), r)
            self.assertEqual(r.get("trust"), "limited")
            src = sim.write_src("limited.bin", 64 * 1024, seed=31)
            job_id = sim.send(src)
            job = sim.a.wait_job(job_id, {"Waiting"}, timeout=60)
            self.assertEqual(job["reason"], "awaiting_receiver_approval")
            inbound = [j for j in sim.b.status()["jobs"] if j["role"] == "inbound"]
            self.assertTrue(inbound)
            self.assertEqual(inbound[0]["state"], "WaitingForApproval")
            sim.b.call("approve", {"job_id": inbound[0]["job_id"]})
            sim.a.wait_job(job_id, {"Completed"}, timeout=90)
            self.assertEqual(blake3_of(src),
                             blake3_of(sim.dest_dir() / "limited.bin"))

    def test_sup_dedup_second_send_transfers_zero_segments(self):
        with SimulatedPair(self) as sim:
            sim.start_both().pair().configure_beacons()
            sim.set_segment_defaults(sim.a, sim.b)
            src = sim.write_src("dup.bin", 64 * 1024, seed=41)
            j1 = sim.send(src)
            sim.a.wait_job(j1, {"Completed"}, timeout=90)
            j2 = sim.send(src)
            sim.a.wait_job(j2, {"Completed"}, timeout=90)
            self.assertEqual(sum(sent_counts(sim, j2).values()), 0,
                             "identical BLAKE3 at destination must be skipped")

    def test_sup_discovery_lan_route_when_cached_stale(self):
        with SimulatedPair(self) as sim:
            sim.b.start(); sim.a.start(); sim.configure_beacons()
            sim.pair()
            time.sleep(1.8)  # let LAN beacons land
            sim.a.call("set_peer_addr", {"peer_fp": sim.b.fingerprint,
                                         "addr": f"127.0.0.1:{free_port()}"})
            src = sim.write_src("lanroute.bin", 32 * 1024, seed=51)
            job_id = sim.send(src)
            sim.a.wait_job(job_id, {"Completed"}, timeout=90)
            attempts = sim.a.call("discovery_log", {"job_id": job_id})["discovery_log"]
            first_three = [(r["provider"], r["result"]) for r in attempts[:3]]
            self.assertEqual(first_three[0], ("cached", "cached_address_unreachable"))
            self.assertEqual(first_three[1], ("mdns", "mdns_no_matching_peer"))
            self.assertEqual(first_three[2], ("lan", "lan_reachable"))


if __name__ == "__main__":
    unittest.main()
