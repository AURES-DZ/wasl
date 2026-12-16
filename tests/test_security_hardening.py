"""SEC-1/SEC-2 guard tests (research spec docs/SEC12_AND_P2A_PREP_SPEC.md).

SEC-1: server fingerprint pinned BEFORE any signed hello in transfer
and pairing paths (wrong or missing fingerprint -> no signed hello
frame is ever sent). SEC-2: private-key files are chmod 0600 BEFORE
reading, fail-closed if tightening fails. Light/unit level plus real
daemon processes for the pairing path; all SIMULATION labelled.
"""
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import identity as idmod  # noqa: E402
from core import transport as tx  # noqa: E402
from core.store import Store  # noqa: E402
from core.transfer import SenderEngine  # noqa: E402
from sim_harness import Device  # noqa: E402


class FakeConn:
    """Duck-typed Conn recording every frame; recv replays queued replies."""

    def __init__(self, peer_cert_fp, replies=()):
        self.peer_cert_fp = peer_cert_fp
        self._replies = list(replies)
        self.sent = []

    def send(self, header, payload=b""):
        self.sent.append(header)

    def recv(self, *args, **kwargs):
        return self._replies.pop(0), b""

    def close(self):
        pass


class TestClientHelloPin(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-sec1-", dir="/tmp/opencode"))
        self.identity = idmod.create_identity(self.dir / "dev", "DevA")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_no_signed_hello_on_server_fp_mismatch(self):
        conn = FakeConn("0" * 64)
        with self.assertRaises(tx.ProtocolError):
            tx.client_hello(conn, self.identity,
                            expected_fp=self.identity.fingerprint)
        self.assertEqual(conn.sent, [], "nothing at all may be sent")

    def test_no_signed_hello_when_server_fp_missing(self):
        conn = FakeConn(None)
        with self.assertRaises(tx.ProtocolError):
            tx.client_hello(conn, self.identity,
                            expected_fp=self.identity.fingerprint)
        self.assertEqual(conn.sent, [])

    def test_correct_fp_hello_verifies(self):
        nonce = "ab" * 16
        conn = FakeConn(self.identity.fingerprint,
                        replies=[{"type": "challenge", "nonce": nonce},
                                 {"type": "hello_ok"}])
        reply = tx.client_hello(conn, self.identity,
                                expected_fp=self.identity.fingerprint)
        self.assertEqual(reply["type"], "hello_ok")
        self.assertEqual([f["type"] for f in conn.sent],
                         ["hello_offer", "hello"])
        self.assertTrue(idmod.verify_hello(conn.sent[1]["info"], nonce))


class TestSenderPinAbort(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-sec1s-", dir="/tmp/opencode"))
        self.identity = idmod.create_identity(self.dir / "ida", "SenderA")
        self.peer = idmod.create_identity(self.dir / "idb", "PeerB")
        self.store = Store(self.dir / "store")
        self.store.upsert_peer(self.peer.fingerprint, self.peer.device_id,
                               "PeerB", self.peer.public_key_b64,
                               self.peer.fingerprint, trust_level="trusted")
        self.src = self.dir / "src.bin"
        self.src.write_bytes(b"x" * 100)
        st = self.src.stat()
        manifest = {
            "version": 1, "kind": "files", "job_id": "j-sec1",
            "files": [{"rel_path": "src.bin", "src_path": str(self.src),
                       "size": 100, "mtime_ns": st.st_mtime_ns,
                       "whole_blake3": "1" * 64,
                       "segments": [{"idx": 0, "offset": 0, "length": 100,
                                     "blake3": "0" * 64}]}],
        }
        self.store.create_job(
            job_id="j-sec1", role="outbound", peer_fp=self.peer.fingerprint,
            peer_device_id=self.peer.device_id, policy="when_available",
            priority="normal", manifest=manifest, segment_size=100,
            manual_approved=1)

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _run_with_fake_server(self, server_fp):
        fake = FakeConn(server_fp)
        engine = SenderEngine(self.identity, self.store,
                              connector=lambda addr: fake)
        job = [j for j in self.store.list_jobs()
               if j["job_id"] == "j-sec1"][0]
        result = engine.run_job(job, "127.0.0.1:1", "direct")
        return result, fake

    def test_no_signed_hello_on_server_fp_mismatch(self):
        result, fake = self._run_with_fake_server("0" * 64)
        self.assertEqual(result["state"], "AbandonedSecurity")
        self.assertEqual(result["reason"], "cert_fingerprint_changed")
        self.assertEqual(fake.sent, [],
                         "server must receive no signed hello frame")
        stored = [j for j in self.store.list_jobs()
                  if j["job_id"] == "j-sec1"][0]
        self.assertEqual(stored["state"], "AbandonedSecurity")

    def test_no_signed_hello_when_server_fp_missing(self):
        result, fake = self._run_with_fake_server(None)
        self.assertEqual(result["state"], "AbandonedSecurity")
        self.assertEqual(result["reason"], "cert_fingerprint_changed")
        self.assertEqual(fake.sent, [])


class TestPairingPinAbort(unittest.TestCase):
    def test_pair_no_signed_hello_on_advertiser_mismatch(self):
        # A scans B's QR (fingerprint B) but the address points at
        # imposter C: A must refuse before any signed hello/pair_confirm.
        root = Path(tempfile.mkdtemp(prefix="wasl-test-sec1p-", dir="/tmp/opencode"))
        a = Device(root, "A")
        c = Device(root, "C")
        idmod.create_identity(a.data_dir, "DeviceA")
        idmod.create_identity(c.data_dir, "DeviceC")
        b_identity = idmod.create_identity(root / "idb", "DeviceB")
        try:
            a.start()
            c.start()
            qr = idmod.make_qr_payload(b_identity, [c.tls_addr])
            r = a.call("pair_scan", {"qr_text": qr, "confirm": True})
            self.assertFalse(r.get("ok"), r)
            self.assertEqual(r.get("error"), "advertiser_fingerprint_mismatch")
            peers_a = [p for p in a.status()["peers"]
                       if p["peer_fp"] == b_identity.fingerprint]
            self.assertTrue(peers_a, "pre-connect limited record may exist")
            self.assertNotEqual(peers_a[0]["trust_level"], "trusted")
            peers_c = [p for p in c.status()["peers"]
                       if p["peer_fp"] == a.fingerprint]
            self.assertEqual(peers_c, [],
                             "imposter must never record A as a peer")
        finally:
            a.stop(kill=True)
            c.stop(kill=True)
            shutil.rmtree(root, ignore_errors=True)


def _deny_chmod_for(suffix):
    real_chmod = os.chmod

    def deny(path, mode, *args, **kwargs):
        if str(path).endswith(suffix):
            raise OSError("denied by test")
        return real_chmod(path, mode, *args, **kwargs)

    return deny


class TestKeyPermissionsBeforeRead(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-sec2-", dir="/tmp/opencode"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _mode(self, path):
        return stat.S_IMODE(os.stat(path).st_mode)

    def test_identity_key_0644_corrected_before_read(self):
        created = idmod.create_identity(self.dir / "dev", "DevA")
        key_path = self.dir / "dev" / "identity.key.pem"
        os.chmod(key_path, 0o644)
        loaded = idmod.load_identity(self.dir / "dev")
        self.assertEqual(loaded.fingerprint, created.fingerprint)
        self.assertEqual(self._mode(key_path), 0o600)

    def test_identity_key_chmod_failure_fails_closed(self):
        idmod.create_identity(self.dir / "dev", "DevA")
        os.chmod(self.dir / "dev" / "identity.key.pem", 0o644)
        with mock.patch("os.chmod",
                        side_effect=_deny_chmod_for("identity.key.pem")):
            with self.assertRaises(PermissionError):
                idmod.load_identity(self.dir / "dev")

    def test_storage_key_0644_corrected_before_read(self):
        store = Store(self.dir / "dev")
        store.close()
        key_path = self.dir / "dev" / "storage.key"
        os.chmod(key_path, 0o644)
        store2 = Store(self.dir / "dev")
        try:
            self.assertEqual(self._mode(key_path), 0o600)
        finally:
            store2.close()

    def test_storage_key_chmod_failure_fails_closed(self):
        store = Store(self.dir / "dev")
        store.close()
        os.chmod(self.dir / "dev" / "storage.key", 0o644)
        with mock.patch("os.chmod",
                        side_effect=_deny_chmod_for("storage.key")):
            with self.assertRaises(PermissionError):
                Store(self.dir / "dev")


if __name__ == "__main__":
    unittest.main()
