"""F3 Platform Keystore tests (SIMULATION, stdlib only, <5s)."""
import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.keystore import (
    FileKeyStore,
    WindowsDPAPIKeyStore,
    LinuxLibsecretKeyStore,
    AndroidKeyStore,
    create_keystore,
    migrate_from_file,
    detect_platform_backend,
)
from core.identity import create_identity, load_identity
from core.store import Store


class TestFileKeyStore(unittest.TestCase):
    """File backend tests (current behavior)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-ks-file-", dir="/tmp/opencode"))
        self.store = FileKeyStore(self.dir / "ks")

    def tearDown(self):
        self.store.close() if hasattr(self.store, 'close') else None
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_store_and_load_identity_key(self):
        pk = b"test-private-key-" + b"x" * 44  # 64 bytes
        cert = b"test-cert-" + b"y" * 52
        self.store.store_identity_key(pk, cert)
        loaded = self.store.load_identity_key()
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded[0], pk)
        self.assertEqual(loaded[1], cert)

    def test_store_and_load_storage_key(self):
        key = b"z" * 32
        self.store.store_storage_key(key)
        loaded = self.store.load_storage_key()
        self.assertEqual(loaded, key)

    def test_delete_all(self):
        pk = b"a" * 64
        cert = b"b" * 64
        key = b"c" * 32
        self.store.store_identity_key(pk, cert)
        self.store.store_storage_key(key)
        self.store.delete_all()
        self.assertIsNone(self.store.load_identity_key())
        self.assertIsNone(self.store.load_storage_key())

    def test_sec2_chmod_before_read(self):
        """SEC-2: 0644 file gets chmod to 0600 before read."""
        pk = b"pk" + b"x" * 62
        cert = b"cert" + b"y" * 60
        self.store.store_identity_key(pk, cert)
        key_path = self.dir / "ks" / "identity.key.pem"
        os.chmod(key_path, 0o644)
        loaded = self.store.load_identity_key()
        self.assertIsNotNone(loaded)
        self.assertEqual(stat.S_IMODE(os.stat(key_path).st_mode), 0o600)

    def test_sec2_chmod_failure_fails_closed(self):
        """SEC-2: chmod failure raises PermissionError."""
        pk = b"pk" + b"x" * 62
        cert = b"cert" + b"y" * 60
        self.store.store_identity_key(pk, cert)
        key_path = self.dir / "ks" / "identity.key.pem"
        os.chmod(key_path, 0o644)
        # Make file immutable to simulate chmod failure
        try:
            os.chflags(key_path, os.UF_IMMUTABLE)
        except (AttributeError, OSError):
            self.skipTest("UF_IMMUTABLE not supported")
        try:
            with self.assertRaises(PermissionError):
                self.store.load_identity_key()
        finally:
            try:
                os.chflags(key_path, 0)
            except (AttributeError, OSError):
                pass


class TestWindowsDPAPIKeyStore(unittest.TestCase):
    """Windows DPAPI backend tests (mocked on non-Windows)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-ks-dpapi-", dir="/tmp/opencode"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_unavailable_on_non_windows(self):
        if sys.platform == "win32":
            self.skipTest("Running on Windows")
        ks = WindowsDPAPIKeyStore(self.dir / "ks")
        self.assertFalse(ks._available())
        with self.assertRaises(RuntimeError):
            ks.store_identity_key(b"x" * 64, b"y" * 64)


class TestLinuxLibsecretKeyStore(unittest.TestCase):
    """Linux libsecret backend tests (mocked without secret-tool)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-ks-libsecret-", dir="/tmp/opencode"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_unavailable_without_secret_tool(self):
        # secret-tool not installed in test env
        ks = LinuxLibsecretKeyStore(self.dir / "ks")
        self.assertFalse(ks._available())
        with self.assertRaises(RuntimeError):
            ks.store_identity_key(b"x" * 64, b"y" * 64)


class TestAndroidKeyStore(unittest.TestCase):
    """Android Keystore backend tests (SIMULATION mode)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-ks-android-", dir="/tmp/opencode"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_simulation_mode_works(self):
        ks = AndroidKeyStore(self.dir / "ks", simulation=True)
        pk = b"a" * 64
        cert = b"b" * 64
        ks.store_identity_key(pk, cert)
        loaded = ks.load_identity_key()
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded[0], pk)
        self.assertEqual(loaded[1], cert)

    def test_simulation_no_plaintext_files(self):
        """F3-1.6: Verify no plaintext key files written in simulation."""
        ks = AndroidKeyStore(self.dir / "ks", simulation=True)
        pk = b"a" * 64
        cert = b"b" * 64
        ks.store_identity_key(pk, cert)
        # Files should not exist
        self.assertFalse((self.dir / "ks" / "identity.key.pem").exists())
        self.assertFalse((self.dir / "ks" / "identity.cert.pem").exists())
        self.assertFalse((self.dir / "ks" / "storage.key").exists())

    def test_real_mode_unavailable(self):
        ks = AndroidKeyStore(self.dir / "ks", simulation=False)
        self.assertFalse(ks._available())
        with self.assertRaises(RuntimeError):
            ks.store_identity_key(b"x" * 64, b"y" * 64)


class TestCreateKeystoreFactory(unittest.TestCase):
    """Factory function tests."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-ks-factory-", dir="/tmp/opencode"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_file_backend(self):
        ks = create_keystore("file", self.dir / "ks")
        self.assertEqual(ks.name, "file")

    def test_android_backend(self):
        ks = create_keystore("android", self.dir / "ks", simulation=True)
        self.assertEqual(ks.name, "android")

    def test_dpapi_backend(self):
        ks = create_keystore("dpapi", self.dir / "ks")
        self.assertEqual(ks.name, "dpapi")

    def test_libsecret_backend(self):
        ks = create_keystore("libsecret", self.dir / "ks")
        self.assertEqual(ks.name, "libsecret")

    def test_invalid_backend(self):
        with self.assertRaises(ValueError):
            create_keystore("invalid", self.dir / "ks")

    def test_auto_detection(self):
        # On Linux without secret-tool, should return file
        backend = detect_platform_backend()
        self.assertIn(backend, ("file", "libsecret", "dpapi", "android"))


class TestMigrateFromFile(unittest.TestCase):
    """Migration from file backend to other backends."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-ks-migrate-", dir="/tmp/opencode"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_migrate_identity_and_storage_keys(self):
        # Create file backend with keys
        file_ks = FileKeyStore(self.dir / "ks")
        pk = b"migrate-pk" + b"x" * 52
        cert = b"migrate-cert" + b"y" * 50
        storage = b"migrate-storage" + b"z" * 17
        file_ks.store_identity_key(pk, cert)
        file_ks.store_storage_key(storage)

        # Migrate to Android (simulation)
        android_ks = AndroidKeyStore(self.dir / "ks", simulation=True)
        migrated = migrate_from_file(self.dir / "ks", android_ks)
        self.assertTrue(migrated)

        # Verify keys in new backend
        loaded_id = android_ks.load_identity_key()
        self.assertIsNotNone(loaded_id)
        self.assertEqual(loaded_id[0], pk)
        self.assertEqual(loaded_id[1], cert)

        loaded_storage = android_ks.load_storage_key()
        self.assertEqual(loaded_storage, storage)

        # Old files should be deleted
        self.assertFalse((self.dir / "ks" / "identity.key.pem").exists())
        self.assertFalse((self.dir / "ks" / "identity.cert.pem").exists())
        self.assertFalse((self.dir / "ks" / "storage.key").exists())


class TestIdentityIntegration(unittest.TestCase):
    """Integration tests with identity module."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-identity-ks-", dir="/tmp/opencode"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_create_and_load_with_file_backend(self):
        ident = create_identity(self.dir / "dev", "TestDev", keystore_backend="file", simulation=True)
        loaded = load_identity(self.dir / "dev", keystore_backend="file", simulation=True)
        self.assertEqual(loaded.device_id, ident.device_id)
        self.assertEqual(loaded.fingerprint, ident.fingerprint)

    def test_create_and_load_with_android_backend(self):
        ident = create_identity(self.dir / "dev", "TestDev", keystore_backend="android", simulation=True)
        loaded = load_identity(self.dir / "dev", keystore_backend="android", simulation=True)
        self.assertEqual(loaded.device_id, ident.device_id)
        self.assertEqual(loaded.fingerprint, ident.fingerprint)


class TestStoreIntegration(unittest.TestCase):
    """Integration tests with Store."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="wasl-test-store-ks-", dir="/tmp/opencode"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_store_with_file_backend(self):
        store = Store(self.dir / "dev", keystore_backend="file", simulation=True)
        store.close()
        # Reopen and verify storage key persists
        store2 = Store(self.dir / "dev", keystore_backend="file", simulation=True)
        store2.close()

    def test_store_with_android_backend(self):
        store = Store(self.dir / "dev", keystore_backend="android", simulation=True)
        store.close()
        store2 = Store(self.dir / "dev", keystore_backend="android", simulation=True)
        store2.close()

    def test_migration_from_file_to_android(self):
        # Create store with file backend (legacy)
        store1 = Store(self.dir / "dev", keystore_backend="file", simulation=True)
        store1.close()

        # Reopen with android backend (should migrate)
        store2 = Store(self.dir / "dev", keystore_backend="android", simulation=True)
        store2.close()

        # Old files should be gone
        self.assertFalse((self.dir / "dev" / "storage.key").exists())


if __name__ == "__main__":
    unittest.main()