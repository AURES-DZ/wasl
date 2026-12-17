"""F4 Quick Text/Link tests (SIMULATION, stdlib only, <5s)."""
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
import sys
import socket

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.quick import (
    MAX_QUICK_PAYLOAD,
    detect_quick_type,
    quick_receive_dir,
    write_quick_file,
    send_quick_payload,
    handle_quick_payload,
)
from core import transport as tx
from core.identity import create_identity, load_identity
from core.store import Store
from core.daemon import DeviceDaemon


def find_free_port():
    """Find a free port for testing."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestQuickUnit(unittest.TestCase):
    """Unit tests for quick payload encoding/decoding and helpers."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-quick-", dir="/tmp/opencode"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_max_payload_constant(self):
        self.assertEqual(MAX_QUICK_PAYLOAD, 1024)

    def test_detect_quick_type_url(self):
        self.assertEqual(detect_quick_type("https://example.com"), "url")
        self.assertEqual(detect_quick_type("http://example.com"), "url")
        self.assertEqual(detect_quick_type("HTTPS://EXAMPLE.COM"), "url")

    def test_detect_quick_type_text(self):
        self.assertEqual(detect_quick_type("hello world"), "text")
        self.assertEqual(detect_quick_type("not a url"), "text")
        self.assertEqual(detect_quick_type("ftp://example.com"), "text")  # not http/https

    def test_send_quick_payload_size_limit(self):
        """Test that payload size limit is enforced."""
        class MockConn:
            def __init__(self):
                self.sent = None
            def send(self, header, payload):
                self.sent = (header, payload)
            def recv(self):
                return {"type": "quick_ok", "saved_as": "test.txt", "type": "text"}, b""
        
        conn = MockConn()
        # Should work for valid size
        send_quick_payload(conn, "x" * MAX_QUICK_PAYLOAD)
        self.assertEqual(len(conn.sent[1]), MAX_QUICK_PAYLOAD)
        
        # Should fail for oversized
        with self.assertRaises(ValueError):
            send_quick_payload(conn, "x" * (MAX_QUICK_PAYLOAD + 1))

    def test_quick_receive_dir(self):
        quick_dir = quick_receive_dir(self.dir)
        self.assertTrue(quick_dir.exists())
        self.assertEqual(quick_dir, self.dir / "quick")

    def test_write_quick_file_text(self):
        quick_dir = quick_receive_dir(self.dir)
        path = write_quick_file(quick_dir, "hello world", "text")
        self.assertTrue(path.exists())
        self.assertTrue(path.name.endswith(".txt"))
        self.assertEqual(path.read_text(encoding="utf-8"), "hello world")

    def test_write_quick_file_url(self):
        quick_dir = quick_receive_dir(self.dir)
        path = write_quick_file(quick_dir, "https://example.com", "url")
        self.assertTrue(path.exists())
        self.assertTrue(path.name.endswith(".url"))
        self.assertEqual(path.read_text(encoding="utf-8"), "https://example.com")

    def test_handle_quick_payload_invalid_utf8(self):
        """Server handler rejects invalid UTF-8."""
        class MockConn:
            def __init__(self):
                self.replies = []
            def send(self, header, payload=b""):
                self.replies.append((header, payload))
            def recv(self):
                return {}, b""
        
        store = Store(self.dir / "store", keystore_backend="file", simulation=True)
        conn = MockConn()
        
        # Invalid UTF-8
        result = handle_quick_payload(conn, b"\xff\xfe", self.dir, store, "peer123")
        self.assertFalse(result["ok"])
        self.assertIn("invalid_utf8", result["error"].lower())
        store.close()


class TestQuickIntegration(unittest.TestCase):
    """Integration tests: two daemons, send quick payload."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="wasl-test-quick-int-", dir="/tmp/opencode"))
        self.dir_a = self.base / "devA"
        self.dir_b = self.base / "devB"
        
        # Use dynamic ports to avoid conflicts
        self.port_a = find_free_port()
        self.port_b = find_free_port()
        self.ctrl_a = find_free_port()
        self.ctrl_b = find_free_port()
        self.disc_a = find_free_port()
        self.disc_b = find_free_port()

        # Create identities
        self.id_a = create_identity(self.dir_a, "DevA", keystore_backend="file", simulation=True)
        self.id_b = create_identity(self.dir_b, "DevB", keystore_backend="file", simulation=True)

        # Pair them (A trusts B, B trusts A)
        store_a = Store(self.dir_a, keystore_backend="file", simulation=True)
        store_b = Store(self.dir_b, keystore_backend="file", simulation=True)
        store_a.upsert_peer(self.id_b.fingerprint, self.id_b.device_id, self.id_b.name,
                            self.id_b.public_key_b64, self.id_b.fingerprint,
                            trust_level="trusted", last_addr=f"127.0.0.1:{self.port_b}")
        store_b.upsert_peer(self.id_a.fingerprint, self.id_a.device_id, self.id_a.name,
                            self.id_a.public_key_b64, self.id_a.fingerprint,
                            trust_level="trusted", last_addr=f"127.0.0.1:{self.port_a}")
        store_a.close()
        store_b.close()

        # Start daemons
        self.daemon_a = DeviceDaemon(
            str(self.dir_a), self.port_a, self.ctrl_a, self.disc_a,
            keystore_backend="file", simulation=True)
        self.daemon_b = DeviceDaemon(
            str(self.dir_b), self.port_b, self.ctrl_b, self.disc_b,
            keystore_backend="file", simulation=True)
        self.daemon_a.start()
        self.daemon_b.start()
        time.sleep(0.5)  # let daemons start

    def tearDown(self):
        self.daemon_a.stop()
        self.daemon_b.stop()
        time.sleep(0.3)
        shutil.rmtree(self.base, ignore_errors=True)

    def _control_call(self, port: int, cmd: str, args: dict) -> dict:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as sock:
            req = json.dumps({"cmd": cmd, "args": args}) + "\n"
            sock.sendall(req.encode())
            sock.settimeout(2)
            data = b""
            while b"\n" not in data:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                data += chunk
            return json.loads(data.decode().splitlines()[0])

    def test_send_quick_text(self):
        """Send text from A to B, verify file created on B."""
        result = self._control_call(self.ctrl_a, "send_quick", {
            "peer_fp": self.id_b.fingerprint,
            "content": "hello from A",
            "qtype": "text"
        })
        self.assertTrue(result.get("ok"), f"send failed: {result}")
        self.assertEqual(result.get("type"), "text")
        self.assertIn("saved_as", result)

        # Verify file on B
        quick_dir = self.dir_b / "received" / "quick"
        files = list(quick_dir.glob("*.txt"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_text(encoding="utf-8"), "hello from A")

    def test_send_quick_link(self):
        """Send link from A to B, verify .url file created."""
        result = self._control_call(self.ctrl_a, "send_quick", {
            "peer_fp": self.id_b.fingerprint,
            "content": "https://example.com/path",
            "qtype": "link"
        })
        self.assertTrue(result.get("ok"), f"send failed: {result}")
        self.assertEqual(result.get("type"), "url")

        quick_dir = self.dir_b / "received" / "quick"
        files = list(quick_dir.glob("*.url"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_text(encoding="utf-8"), "https://example.com/path")

    def test_send_quick_json(self):
        """Send JSON from A to B, verify .txt file created (JSON is text)."""
        json_text = '{"key": "value", "num": 42}'
        result = self._control_call(self.ctrl_a, "send_quick", {
            "peer_fp": self.id_b.fingerprint,
            "content": json_text,
            "qtype": "json"
        })
        self.assertTrue(result.get("ok"), f"send failed: {result}")
        # JSON is detected as text (not URL)
        self.assertEqual(result.get("type"), "text")

        quick_dir = self.dir_b / "received" / "quick"
        files = list(quick_dir.glob("*.txt"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_text(encoding="utf-8"), json_text)

    def test_send_quick_unpaired_peer_rejected(self):
        """Send to unpaired peer should fail."""
        # Create a third unpaired identity
        dir_c = self.base / "devC"
        id_c = create_identity(dir_c, "DevC", keystore_backend="file", simulation=True)

        result = self._control_call(self.ctrl_a, "send_quick", {
            "peer_fp": id_c.fingerprint,
            "content": "should fail",
            "qtype": "text"
        })
        self.assertFalse(result.get("ok"))
        self.assertIn("unknown_peer", result.get("error", ""))

    def test_send_quick_oversized_payload_rejected(self):
        """Payload >1024 bytes should be rejected before transport."""
        oversized = "x" * (MAX_QUICK_PAYLOAD + 1)
        result = self._control_call(self.ctrl_a, "send_quick", {
            "peer_fp": self.id_b.fingerprint,
            "content": oversized,
            "qtype": "text"
        })
        self.assertFalse(result.get("ok"))
        self.assertIn("exceeds", result.get("error", ""))


class TestQuickCLI(unittest.TestCase):
    """CLI tests for send-text, send-link, send-json."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="wasl-test-quick-cli-", dir="/tmp/opencode"))
        self.dir_a = self.base / "devA"
        self.dir_b = self.base / "devB"
        
        self.port_a = find_free_port()
        self.port_b = find_free_port()
        self.ctrl_a = find_free_port()
        self.ctrl_b = find_free_port()
        self.disc_a = find_free_port()
        self.disc_b = find_free_port()

        self.id_a = create_identity(self.dir_a, "DevA", keystore_backend="file", simulation=True)
        self.id_b = create_identity(self.dir_b, "DevB", keystore_backend="file", simulation=True)

        store_a = Store(self.dir_a, keystore_backend="file", simulation=True)
        store_b = Store(self.dir_b, keystore_backend="file", simulation=True)
        store_a.upsert_peer(self.id_b.fingerprint, self.id_b.device_id, self.id_b.name,
                            self.id_b.public_key_b64, self.id_b.fingerprint,
                            trust_level="trusted", last_addr=f"127.0.0.1:{self.port_b}")
        store_b.upsert_peer(self.id_a.fingerprint, self.id_a.device_id, self.id_a.name,
                            self.id_a.public_key_b64, self.id_a.fingerprint,
                            trust_level="trusted", last_addr=f"127.0.0.1:{self.port_a}")
        store_a.close()
        store_b.close()

        self.daemon_a = DeviceDaemon(
            str(self.dir_a), self.port_a, self.ctrl_a, self.disc_a,
            keystore_backend="file", simulation=True)
        self.daemon_b = DeviceDaemon(
            str(self.dir_b), self.port_b, self.ctrl_b, self.disc_b,
            keystore_backend="file", simulation=True)
        self.daemon_a.start()
        self.daemon_b.start()
        time.sleep(0.5)

    def tearDown(self):
        self.daemon_a.stop()
        self.daemon_b.stop()
        time.sleep(0.3)
        shutil.rmtree(self.base, ignore_errors=True)

    def _cli(self, args: list) -> dict:
        import subprocess
        env = os.environ.copy()
        env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
        cmd = [sys.executable, "-m", "core.cli", "--control", f"127.0.0.1:{self.ctrl_a}"] + args
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=5, env=env)
        # Debug output
        if result.returncode != 0 or not result.stdout.strip():
            print(f"CLI cmd: {' '.join(cmd)}")
            print(f"CLI stdout: {repr(result.stdout)}")
            print(f"CLI stderr: {repr(result.stderr)}")
            print(f"CLI rc: {result.returncode}")
        # Parse the full JSON output (it may be multi-line)
        try:
            return json.loads(result.stdout.strip())
        except json.JSONDecodeError:
            # Fallback: try last line
            try:
                return json.loads(result.stdout.strip().splitlines()[-1])
            except json.JSONDecodeError:
                return {"ok": False, "error": "json_decode_failed", "stdout": result.stdout, "stderr": result.stderr}

    def test_cli_send_text(self):
        result = self._cli(["send-text", "--peer-fp", self.id_b.fingerprint, "cli text test"])
        self.assertTrue(result.get("ok"), f"cli failed: {result}")

        quick_dir = self.dir_b / "received" / "quick"
        files = list(quick_dir.glob("*.txt"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_text(encoding="utf-8"), "cli text test")

    def test_cli_send_link(self):
        result = self._cli(["send-link", "--peer-fp", self.id_b.fingerprint, "https://cli.test/link"])
        self.assertTrue(result.get("ok"), f"cli failed: {result}")

        quick_dir = self.dir_b / "received" / "quick"
        files = list(quick_dir.glob("*.url"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_text(encoding="utf-8"), "https://cli.test/link")

    def test_cli_send_json(self):
        result = self._cli(["send-json", "--peer-fp", self.id_b.fingerprint, '{"cli": true}'])
        self.assertTrue(result.get("ok"), f"cli failed: {result}")

        quick_dir = self.dir_b / "received" / "quick"
        files = list(quick_dir.glob("*.txt"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_text(encoding="utf-8"), '{"cli": true}')

    def test_cli_send_json_invalid(self):
        result = self._cli(["send-json", "--peer-fp", self.id_b.fingerprint, "not json"])
        self.assertFalse(result.get("ok"))
        self.assertIn("invalid_json", result.get("error", ""))


if __name__ == "__main__":
    unittest.main()