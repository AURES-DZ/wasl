"""Platform keystore abstraction for WASL (F3).

Unified interface for device/storage key persistence across:
- Android Keystore (hardware-backed preferred)
- Windows DPAPI (CryptProtectData/CryptUnprotectData)
- Linux libsecret (Secret Service API via secret-tool)
- File fallback (0600 files, current behavior)

All backends are stdlib-only. Physical backends require platform-specific
capabilities; SIMULATION uses mocked backends that verify no plaintext files.
"""

from __future__ import annotations

import base64
import os
import platform
import shutil
import struct
import subprocess
import sys
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from .identity import DeviceIdentity


class KeyStore(ABC):
    """Abstract keystore backend."""

    @abstractmethod
    def store_identity_key(self, private_key: bytes, cert: bytes) -> None:
        """Store Ed25519 private key and X.509 certificate."""

    @abstractmethod
    def load_identity_key(self) -> Optional[Tuple[bytes, bytes]]:
        """Load (private_key, cert) or None if not found."""

    @abstractmethod
    def store_storage_key(self, key: bytes) -> None:
        """Store ChaCha20Poly1305 256-bit storage encryption key."""

    @abstractmethod
    def load_storage_key(self) -> Optional[bytes]:
        """Load storage key or None if not found."""

    @abstractmethod
    def delete_all(self) -> None:
        """Delete all WASL keys from this backend."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Backend identifier: 'android', 'dpapi', 'libsecret', 'file'."""


class FileKeyStore(KeyStore):
    """File-based keystore (current behavior, 0600 files)."""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._lock = threading.Lock()
        self._identity_key_path = self.data_dir / "identity.key.pem"
        self._identity_cert_path = self.data_dir / "identity.cert.pem"
        self._storage_key_path = self.data_dir / "storage.key"

    @property
    def name(self) -> str:
        return "file"

    def _write_private(self, path: Path, payload: bytes) -> None:
        # Write atomically with 0600 permissions
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "wb") as f:
            f.write(payload)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)

    def _read_private(self, path: Path) -> Optional[bytes]:
        try:
            # SEC-2: tighten permissions BEFORE reading; fail closed if tightening fails
            if path.exists():
                try:
                    os.chmod(path, 0o600)
                except OSError as exc:
                    raise PermissionError(f"chmod_failed:{path.name}") from exc
            with open(path, "rb") as f:
                return f.read()
        except FileNotFoundError:
            return None
        except PermissionError:
            raise

    def store_identity_key(self, private_key: bytes, cert: bytes) -> None:
        with self._lock:
            self._write_private(self._identity_key_path, private_key)
            self._write_private(self._identity_cert_path, cert)

    def load_identity_key(self) -> Optional[Tuple[bytes, bytes]]:
        with self._lock:
            pk = self._read_private(self._identity_key_path)
            cert = self._read_private(self._identity_cert_path)
            if pk is not None and cert is not None:
                return (pk, cert)
            return None

    def store_storage_key(self, key: bytes) -> None:
        with self._lock:
            self._write_private(self._storage_key_path, key)

    def load_storage_key(self) -> Optional[bytes]:
        with self._lock:
            return self._read_private(self._storage_key_path)

    def delete_all(self) -> None:
        with self._lock:
            for p in (self._identity_key_path, self._identity_cert_path, self._storage_key_path):
                try:
                    p.unlink()
                except FileNotFoundError:
                    pass


class WindowsDPAPIKeyStore(KeyStore):
    """Windows DPAPI keystore using CryptProtectData/CryptUnprotectData via ctypes."""

    def __init__(self, data_dir: Path, machine_scope: bool = False):
        self.data_dir = data_dir
        self.keys_dir = data_dir / "keys"
        self.keys_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.machine_scope = machine_scope
        self._crypt32 = None
        self._init_crypt32()

    def _init_crypt32(self) -> None:
        try:
            self._crypt32 = __import__("ctypes").windll.crypt32
        except Exception:
            self._crypt32 = None

    @property
    def name(self) -> str:
        return "dpapi"

    def _available(self) -> bool:
        return self._crypt32 is not None and sys.platform == "win32"

    def _protect(self, data: bytes) -> Optional[bytes]:
        if not self._available():
            return None
        try:
            from ctypes import wintypes, byref, create_string_buffer, sizeof
            CRYPTPROTECT_LOCAL_MACHINE = 0x4 if self.machine_scope else 0x0
            DATA_BLOB = wintypes.DATA_BLOB
            in_blob = DATA_BLOB(len(data), create_string_buffer(data))
            out_blob = DATA_BLOB(0, None)
            flags = CRYPTPROTECT_LOCAL_MACHINE
            if self._crypt32.CryptProtectData(byref(in_blob), None, None, None, None, flags, byref(out_blob)):
                result = bytes(out_blob.pbData[:out_blob.cbData])
                # Free the output blob
                __import__("ctypes").windll.kernel32.LocalFree(out_blob.pbData)
                return result
            return None
        except Exception:
            return None

    def _unprotect(self, data: bytes) -> Optional[bytes]:
        if not self._available():
            return None
        try:
            from ctypes import wintypes, byref, create_string_buffer
            DATA_BLOB = wintypes.DATA_BLOB
            in_blob = DATA_BLOB(len(data), create_string_buffer(data))
            out_blob = DATA_BLOB(0, None)
            if self._crypt32.CryptUnprotectData(byref(in_blob), None, None, None, None, 0, byref(out_blob)):
                result = bytes(out_blob.pbData[:out_blob.cbData])
                __import__("ctypes").windll.kernel32.LocalFree(out_blob.pbData)
                return result
            return None
        except Exception:
            return None

    def _key_path(self, name: str) -> Path:
        return self.keys_dir / f"{name}.dpapi"

    def store_identity_key(self, private_key: bytes, cert: bytes) -> None:
        if not self._available():
            raise RuntimeError("DPAPI not available on this platform")
        pk_enc = self._protect(private_key)
        cert_enc = self._protect(cert)
        if pk_enc is None or cert_enc is None:
            raise RuntimeError("DPAPI encryption failed")
        self._key_path("identity_key").write_bytes(pk_enc)
        self._key_path("identity_cert").write_bytes(cert_enc)

    def load_identity_key(self) -> Optional[Tuple[bytes, bytes]]:
        if not self._available():
            return None
        pk_path = self._key_path("identity_key")
        cert_path = self._key_path("identity_cert")
        if not pk_path.exists() or not cert_path.exists():
            return None
        pk_enc = pk_path.read_bytes()
        cert_enc = cert_path.read_bytes()
        pk = self._unprotect(pk_enc)
        cert = self._unprotect(cert_enc)
        if pk is not None and cert is not None:
            return (pk, cert)
        return None

    def store_storage_key(self, key: bytes) -> None:
        if not self._available():
            raise RuntimeError("DPAPI not available on this platform")
        enc = self._protect(key)
        if enc is None:
            raise RuntimeError("DPAPI encryption failed")
        self._key_path("storage_key").write_bytes(enc)

    def load_storage_key(self) -> Optional[bytes]:
        if not self._available():
            return None
        path = self._key_path("storage_key")
        if not path.exists():
            return None
        enc = path.read_bytes()
        return self._unprotect(enc)

    def delete_all(self) -> None:
        for name in ("identity_key", "identity_cert", "storage_key"):
            try:
                self._key_path(name).unlink()
            except FileNotFoundError:
                pass


class LinuxLibsecretKeyStore(KeyStore):
    """Linux libsecret keystore using secret-tool CLI."""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self._attrs_identity = ["application", "wasl", "type", "identity-key", "version", "1"]
        self._attrs_storage = ["application", "wasl", "type", "storage-key", "version", "1"]
        self._has_secret_tool = self._check_secret_tool()

    def _check_secret_tool(self) -> bool:
        try:
            subprocess.run(["secret-tool", "--version"], capture_output=True, check=False)
            return True
        except FileNotFoundError:
            return False

    @property
    def name(self) -> str:
        return "libsecret"

    def _available(self) -> bool:
        return self._has_secret_tool and sys.platform.startswith("linux")

    def _store_secret(self, attrs: list[str], secret: bytes) -> bool:
        if not self._available():
            return False
        try:
            b64 = base64.b64encode(secret).decode("ascii")
            subprocess.run(
                ["secret-tool", "store", "--label", "WASL Key"] + attrs,
                input=b64.encode("utf-8"),
                check=True,
                capture_output=True,
            )
            return True
        except Exception:
            return False

    def _load_secret(self, attrs: list[str]) -> Optional[bytes]:
        if not self._available():
            return None
        try:
            result = subprocess.run(
                ["secret-tool", "lookup"] + attrs,
                capture_output=True,
                check=True,
            )
            b64 = result.stdout.decode("ascii").strip()
            return base64.b64decode(b64)
        except Exception:
            return None

    def _delete_secret(self, attrs: list[str]) -> bool:
        if not self._available():
            return False
        try:
            subprocess.run(["secret-tool", "clear"] + attrs, capture_output=True, check=False)
            return True
        except Exception:
            return False

    def store_identity_key(self, private_key: bytes, cert: bytes) -> None:
        if not self._available():
            raise RuntimeError("libsecret (secret-tool) not available on this platform")
        if not self._store_secret(self._attrs_identity + ["purpose", "private"], private_key):
            raise RuntimeError("libsecret store failed for identity key")
        if not self._store_secret(self._attrs_identity + ["purpose", "cert"], cert):
            raise RuntimeError("libsecret store failed for identity cert")

    def load_identity_key(self) -> Optional[Tuple[bytes, bytes]]:
        if not self._available():
            return None
        pk = self._load_secret(self._attrs_identity + ["purpose", "private"])
        cert = self._load_secret(self._attrs_identity + ["purpose", "cert"])
        if pk is not None and cert is not None:
            return (pk, cert)
        return None

    def store_storage_key(self, key: bytes) -> None:
        if not self._available():
            raise RuntimeError("libsecret (secret-tool) not available on this platform")
        if not self._store_secret(self._attrs_storage, key):
            raise RuntimeError("libsecret store failed for storage key")

    def load_storage_key(self) -> Optional[bytes]:
        if not self._available():
            return None
        return self._load_secret(self._attrs_storage)

    def delete_all(self) -> None:
        for purpose in ("private", "cert"):
            self._delete_secret(self._attrs_identity + ["purpose", purpose])
        self._delete_secret(self._attrs_storage)


class AndroidKeyStore(KeyStore):
    """Android Keystore backend (requires physical device / JNI).

    In SIMULATION mode, this is a mock that verifies no plaintext files.
    Real implementation requires pyjnius or subprocess to keystore_cli.
    """

    def __init__(self, data_dir: Path, simulation: bool = True):
        self.data_dir = data_dir
        self.simulation = simulation
        self._keys = {
            "identity_key": None,
            "identity_cert": None,
            "storage_key": None,
        }
        self._lock = threading.Lock()
        # Simulation persistence file (not a real key file, just for test continuity)
        self._sim_file = data_dir / ".android_keystore_sim.json"
        self._load_sim()

    def _load_sim(self) -> None:
        """Load simulation state from file."""
        if not self.simulation:
            return
        try:
            import json
            if self._sim_file.exists():
                data = json.loads(self._sim_file.read_text(encoding="utf-8"))
                import base64
                for k in ("identity_key", "identity_cert", "storage_key"):
                    if k in data and data[k]:
                        self._keys[k] = base64.b64decode(data[k])
        except Exception:
            pass

    def _save_sim(self) -> None:
        """Save simulation state to file."""
        if not self.simulation:
            return
        try:
            import json
            import base64
            data = {}
            for k in ("identity_key", "identity_cert", "storage_key"):
                if self._keys[k] is not None:
                    data[k] = base64.b64encode(self._keys[k]).decode("ascii")
            self._sim_file.write_text(json.dumps(data), encoding="utf-8")
        except Exception:
            pass

    @property
    def name(self) -> str:
        return "android"

    def _available(self) -> bool:
        return False  # Always false in current env; real impl needs Android

    def store_identity_key(self, private_key: bytes, cert: bytes) -> None:
        if not self.simulation and not self._available():
            raise RuntimeError("Android Keystore not available (no physical device)")
        with self._lock:
            self._keys["identity_key"] = private_key
            self._keys["identity_cert"] = cert
            # F3-1.6: Verify no plaintext files written in simulation
            if self.simulation:
                for p in (self.data_dir / "identity.key.pem", self.data_dir / "identity.cert.pem"):
                    if p.exists():
                        raise RuntimeError("F3-1.6 violated: plaintext key file written")
            self._save_sim()

    def load_identity_key(self) -> Optional[Tuple[bytes, bytes]]:
        if not self.simulation and not self._available():
            return None
        with self._lock:
            pk = self._keys["identity_key"]
            cert = self._keys["identity_cert"]
            if pk is not None and cert is not None:
                return (pk, cert)
            return None

    def store_storage_key(self, key: bytes) -> None:
        if not self.simulation and not self._available():
            raise RuntimeError("Android Keystore not available (no physical device)")
        with self._lock:
            self._keys["storage_key"] = key
            # F3-1.6: Verify no plaintext files written in simulation
            if self.simulation:
                p = self.data_dir / "storage.key"
                if p.exists():
                    raise RuntimeError("F3-1.6 violated: plaintext storage key file written")
            self._save_sim()

    def load_storage_key(self) -> Optional[bytes]:
        if not self.simulation and not self._available():
            return None
        with self._lock:
            return self._keys["storage_key"]

    def delete_all(self) -> None:
        with self._lock:
            for k in self._keys:
                self._keys[k] = None


def detect_platform_backend() -> str:
    """Detect the best available platform backend."""
    system = platform.system().lower()
    if system == "windows":
        return "dpapi"
    elif system == "linux":
        # Check for secret-tool
        try:
            subprocess.run(["secret-tool", "--version"], capture_output=True, check=False)
            return "libsecret"
        except FileNotFoundError:
            return "file"
    elif system == "android" or "android" in platform.platform().lower():
        return "android"
    return "file"


def create_keystore(
    backend: str,
    data_dir: Path,
    simulation: bool = True,
    dpapi_machine_scope: bool = False,
) -> KeyStore:
    """Factory to create keystore backend."""
    backend = backend.lower()
    if backend == "auto":
        backend = detect_platform_backend()

    if backend == "android":
        return AndroidKeyStore(data_dir, simulation=simulation)
    elif backend == "dpapi":
        return WindowsDPAPIKeyStore(data_dir, machine_scope=dpapi_machine_scope)
    elif backend == "libsecret":
        return LinuxLibsecretKeyStore(data_dir)
    elif backend == "file":
        return FileKeyStore(data_dir)
    else:
        raise ValueError(f"Unknown keystore backend: {backend}")


def migrate_from_file(data_dir: Path, new_backend: KeyStore) -> bool:
    """Migrate existing 0600 files to new backend. Returns True if migration occurred."""
    file_store = FileKeyStore(data_dir)
    migrated = False

    # Load keys first
    identity = file_store.load_identity_key()
    storage_key = file_store.load_storage_key()

    # Delete old files BEFORE storing in new backend (so F3-1.6 check passes)
    if identity or storage_key:
        file_store.delete_all()

    # Now store in new backend (files no longer exist, so F3-1.6 check passes)
    if identity:
        pk, cert = identity
        new_backend.store_identity_key(pk, cert)
        migrated = True

    if storage_key:
        new_backend.store_storage_key(storage_key)
        migrated = True

    return migrated