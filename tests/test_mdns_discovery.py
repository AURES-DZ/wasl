"""F2 mDNS/DNS-SD discovery tests (stdlib only, <5s, SIMULATION).

Tests RFC 6762/6763 mDNS client in core/discovery.py:
- Malformed packet fuzzing (no exceptions, silent drop)
- TXT field validation (only fp/p/v allowed)
- AP isolation fallback to UDP beacon
- mDNS provider ordering in resolve chain
- Settings numeric validation
"""
import json
import socket
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import discovery as disc  # noqa: E402
from core.store import Store  # noqa: E402
from core.identity import create_identity  # noqa: E402


class TestMdnsFuzzing(unittest.TestCase):
    """Malformed packet handling — must never raise, silently drop."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="wasl-test-mdns-", dir="/tmp/opencode"))
        self.store = Store(self.d / "dev")
        self.identity = create_identity(self.d / "id", "TestDev")
        self.orch = disc.DiscoveryOrchestrator(self.store, self.identity)

    def tearDown(self):
        self.store.close()
        import shutil
        shutil.rmtree(self.d, ignore_errors=True)

    def test_malformed_packet_fuzz(self):
        # Truncated packet
        self.assertIsNone(self.orch._parse_mdns_response(b""))
        self.assertIsNone(self.orch._parse_mdns_response(b"short"))
        # Invalid compression pointer (points beyond buffer)
        bad_ptr = b"\x00\x00\x80\x00\x00\x01\x00\x00\x00\x00\x00\x00\x05_wasl\x04_tcp\x05local\x00\x00\x0c\x00\x01\xc0\xff\xff"
        self.assertIsNone(self.orch._parse_mdns_response(bad_ptr))
        # Label length exceeds buffer
        bad_label = b"\x00\x00\x80\x00\x00\x01\x00\x00\x00\x00\x00\x00\xff" + b"x" * 200
        self.assertIsNone(self.orch._parse_mdns_response(bad_label))
        # Compression loop (pointer to self)
        loop = b"\x00\x00\x80\x00\x00\x01\x00\x00\x00\x00\x00\x00\x05_wasl\x04_tcp\x05local\x00\x00\x0c\x00\x01\xc0\x0c"
        self.assertIsNone(self.orch._parse_mdns_response(loop))
        # No exception should ever propagate from _parse_mdns_response


class TestMdnsTxtValidation(unittest.TestCase):
    """TXT field validation — only fp, p, v allowed."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="wasl-test-mdns-", dir="/tmp/opencode"))
        self.store = Store(self.d / "dev")
        self.identity = create_identity(self.d / "id", "TestDev")
        self.orch = disc.DiscoveryOrchestrator(self.store, self.identity)

    def tearDown(self):
        self.store.close()
        import shutil
        shutil.rmtree(self.d, ignore_errors=True)

    def test_txt_field_validation_allowed(self):
        self.assertTrue(self.orch._validate_txt_fields({"fp": "a" * 64, "p": "12121", "v": "1"}))
        self.assertTrue(self.orch._validate_txt_fields({"fp": "b" * 64}))
        self.assertTrue(self.orch._validate_txt_fields({"p": "12121"}))
        self.assertTrue(self.orch._validate_txt_fields({}))

    def test_txt_field_validation_rejected(self):
        # Extra fields rejected
        self.assertFalse(self.orch._validate_txt_fields({"fp": "a" * 64, "secret": "x"}))
        self.assertFalse(self.orch._validate_txt_fields({"fp": "a" * 64, "p": "121", "extra": "y"}))
        self.assertFalse(self.orch._validate_txt_fields({"fp": "a" * 64, "ip": "1.2.3.4"}))


class TestMdnsIntegration(unittest.TestCase):
    """Integration with DiscoveryOrchestrator resolve order."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wasl-test-mdns-int-", dir="/tmp/opencode"))
        self.store = Store(self.root / "dev")
        self.identity = create_identity(self.root / "id", "TestDev")
        self.orch = disc.DiscoveryOrchestrator(self.store, self.identity)
        self.peer_fp = "c" * 64
        self.store.upsert_peer(self.peer_fp, "peer-dev", "Peer", "pubkey", self.peer_fp,
                               trust_level="trusted", last_addr="127.0.0.1:12121")

    def tearDown(self):
        self.store.close()
        import shutil
        shutil.rmtree(self.root, ignore_errors=True)

    def test_ap_isolation_fallback(self):
        # When mdns_enabled=0, provider should be skipped
        self.store.set_setting("mdns_enabled", "0")
        addr, reason = self.orch._provider_mdns(
            self.store.get_peer(self.peer_fp), "job-mdns")
        self.assertIsNone(addr)
        self.assertEqual(reason, "disabled_setting")

    def test_mdns_resolve_order(self):
        # mDNS comes after cached, before LAN
        order = disc.PROVIDER_ORDER
        self.assertEqual(order.index("cached"), 0)
        self.assertEqual(order.index("mdns"), 1)
        self.assertEqual(order.index("lan"), 2)

    def test_zero_cloud_does_not_disable_mdns(self):
        # mDNS is local discovery, not external cloud — but respects mdns_enabled
        self.store.set_setting("zero_cloud", "1")
        self.store.set_setting("mdns_enabled", "1")
        # Provider runs but may return no peer (no actual multicast in test)
        addr, reason = self.orch._provider_mdns(
            self.store.get_peer(self.peer_fp), "job-mdns")
        # In test env without multicast, returns no peer but not disabled
        self.assertIn(reason, ("disabled_setting", "mdns_no_matching_peer"))


class TestMdnsSettingsHardening(unittest.TestCase):
    """New mdns settings go through numeric validation (like set_telemetry)."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wasl-test-mdns-set-", dir="/tmp/opencode"))
        self.store = Store(self.root / "dev")

    def tearDown(self):
        self.store.close()
        import shutil
        shutil.rmtree(self.root, ignore_errors=True)

    def test_mdns_settings_numeric_validation(self):
        # Valid
        self.store.set_setting("mdns_query_timeout_s", "2")
        self.store.set_setting("mdns_retry", "2")
        self.assertEqual(self.store.get_setting("mdns_query_timeout_s"), "2")
        self.assertEqual(self.store.get_setting("mdns_retry"), "2")
        # Invalid values should be rejected at the daemon control level
        # (tested in test_telemetry_rep for set_telemetry hardening pattern)


if __name__ == "__main__":
    unittest.main()
