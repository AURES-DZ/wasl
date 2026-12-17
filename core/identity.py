"""Device identity, certificates, QR pairing payloads (proposal §5).

Identity model:
- One Ed25519 keypair per device (signing + TLS identity). The private
  key lives in the OS keystore (Android Keystore, Windows DPAPI, Linux libsecret)
  or 0600 files as fallback (F3). On real platforms it must move to the
  OS keystore/TPM — this implementation provides the abstraction.
- A self-signed certificate (CN = device_id) binds the key to mutual
  TLS. The fingerprint peers pin at pairing time is
  SHA-256(cert DER), shown grouped like Syncthing-style fingerprints.
- QR payload: signed, expiring, non-secret JSON (device_id, name,
  fingerprint, public key, addresses, nonce) base64url-encoded behind
  a `WASL1:` prefix. Rendering it as a QR image is a platform-UI duty;
  the payload format and verification are implemented and tested here.
- Trust is a peer-table state, not a UI courtesy: unknown / limited /
  trusted / revoked. Revocation is a real state change with an audit
  event; a revoked fingerprint is rejected on every later connection.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import stat
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.x509.oid import NameOID

from .keystore import KeyStore, FileKeyStore, create_keystore, migrate_from_file


def fingerprint_of_der(der: bytes) -> str:
    return hashlib.sha256(der).hexdigest()


def group_fingerprint(fp_hex: str) -> str:
    return "-".join(fp_hex[i:i + 4] for i in range(0, len(fp_hex), 4))


@dataclass
class DeviceIdentity:
    data_dir: Path
    device_id: str
    name: str
    private_key: ed25519.Ed25519PrivateKey
    certificate: x509.Certificate
    keystore: Optional[KeyStore] = None

    @property
    def public_key(self):
        return self.private_key.public_key()

    @property
    def public_key_b64(self) -> str:
        der = self.public_key.public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo)
        return base64.b64encode(der).decode()

    @property
    def fingerprint(self) -> str:
        der = self.certificate.public_bytes(serialization.Encoding.DER)
        return fingerprint_of_der(der)

    def sign(self, data: bytes) -> bytes:
        return self.private_key.sign(data)

    def cert_pem_path(self) -> Path:
        return self.data_dir / "identity.cert.pem"

    def key_pem_path(self) -> Path:
        return self.data_dir / "identity.key.pem"

    def _serialize_private_key(self) -> bytes:
        return self.private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption())

    def _serialize_cert(self) -> bytes:
        return self.certificate.public_bytes(serialization.Encoding.PEM)

    def persist_keys(self) -> None:
        """Persist private key and certificate to keystore."""
        if self.keystore:
            self.keystore.store_identity_key(self._serialize_private_key(), self._serialize_cert())
        else:
            # Fallback to file (legacy)
            _write_private(self.data_dir / "identity.key.pem", self._serialize_private_key())
            (self.data_dir / "identity.cert.pem").write_bytes(self._serialize_cert())


def _self_signed_cert(private_key, device_id: str, name: str):
    now = datetime.now(timezone.utc)
    subject = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, device_id),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "WASL"),
    ])
    builder = (x509.CertificateBuilder()
               .subject_name(subject)
               .issuer_name(subject)
               .public_key(private_key.public_key())
               .serial_number(secrets.randbits(96) | 1)
               .not_valid_before(now - timedelta(days=1))
               .not_valid_after(now + timedelta(days=3650)))
    try:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
    except Exception:
        pass
    return builder.sign(private_key, None)  # Ed25519: algorithm must be None


def create_identity(
    data_dir: str | Path,
    name: str,
    keystore_backend: str = "auto",
    simulation: bool = True,
) -> DeviceIdentity:
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(data_dir, 0o700)
    if (data_dir / "identity.key.pem").exists() or (data_dir / "identity.json").exists():
        raise FileExistsError(f"identity already exists in {data_dir}")

    private_key = ed25519.Ed25519PrivateKey.generate()
    device_id = "wasl-" + uuid.uuid4().hex[:16]
    cert = _self_signed_cert(private_key, device_id, name)

    # Create keystore and persist keys
    keystore = create_keystore(keystore_backend, data_dir, simulation=simulation)
    pk_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption())
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    keystore.store_identity_key(pk_pem, cert_pem)

    meta = {"device_id": device_id, "name": name, "created_at": time.time()}
    (data_dir / "identity.json").write_text(json.dumps(meta), encoding="utf-8")
    return DeviceIdentity(data_dir, device_id, name, private_key, cert, keystore=keystore)


def load_identity(
    data_dir: str | Path,
    keystore_backend: str = "auto",
    simulation: bool = True,
) -> DeviceIdentity:
    data_dir = Path(data_dir)
    meta_path = data_dir / "identity.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"identity.json not found in {data_dir}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    # Try keystore first
    keystore = create_keystore(keystore_backend, data_dir, simulation=simulation)
    identity_keys = keystore.load_identity_key()

    if identity_keys is not None:
        pk_pem, cert_pem = identity_keys
        private_key = serialization.load_pem_private_key(pk_pem, password=None)
        cert = x509.load_pem_x509_certificate(cert_pem)
        return DeviceIdentity(data_dir, meta["device_id"], meta["name"],
                              private_key, cert, keystore=keystore)

    # Fallback to file (legacy) — SEC-2: tighten permissions BEFORE reading
    key_path = data_dir / "identity.key.pem"
    cert_path = data_dir / "identity.cert.pem"
    if key_path.exists():
        try:
            os.chmod(key_path, 0o600)
        except OSError as exc:
            raise PermissionError("identity_key_chmod_failed") from exc
    if not key_path.exists() or not cert_path.exists():
        raise FileNotFoundError("identity key or cert not found in keystore or files")

    key_pem = key_path.read_bytes()
    private_key = serialization.load_pem_private_key(key_pem, password=None)
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())

    # Attempt migration to keystore if not file backend
    if keystore.name != "file":
        migrated = migrate_from_file(data_dir, keystore)
        if migrated:
            # Reload from keystore after migration
            identity_keys = keystore.load_identity_key()
            if identity_keys:
                pk_pem, cert_pem = identity_keys
                private_key = serialization.load_pem_private_key(pk_pem, password=None)
                cert = x509.load_pem_x509_certificate(cert_pem)
                return DeviceIdentity(data_dir, meta["device_id"], meta["name"],
                                      private_key, cert, keystore=keystore)

    return DeviceIdentity(data_dir, meta["device_id"], meta["name"],
                          private_key, cert, keystore=keystore)


def public_key_from_b64(b64: str):
    der = base64.b64decode(b64)
    return serialization.load_der_public_key(der)


def verify_signature(pubkey_b64: str, data: bytes, signature: bytes) -> bool:
    try:
        public_key_from_b64(pubkey_b64).verify(signature, data)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- QR pairing

def _canonical(payload_no_sig: dict) -> bytes:
    return json.dumps(payload_no_sig, sort_keys=True,
                      separators=(",", ":")).encode()


def make_qr_payload(identity: DeviceIdentity, addresses: list[str],
                    ttl_seconds: int = 600) -> str:
    """Return the QR text (`WASL1:...`). Contains no secrets."""
    payload = {
        "v": 1,
        "type": "wasl-pairing",
        "device_id": identity.device_id,
        "name": identity.name,
        "fingerprint": identity.fingerprint,
        "pubkey": identity.public_key_b64,
        "addrs": list(addresses),
        "nonce": secrets.token_hex(16),
        "expires_at": int(time.time()) + ttl_seconds,
    }
    payload["sig"] = base64.b64encode(
        identity.sign(_canonical(payload))).decode()
    raw = json.dumps(payload, separators=(",", ":")).encode()
    return "WASL1:" + base64.urlsafe_b64encode(raw).decode()


def parse_and_verify_qr(text: str, now: float | None = None) -> dict:
    """Verify a QR payload's signature and expiry. Raises ValueError."""
    now = time.time() if now is None else now
    text = text.strip()
    if not text.startswith("WASL1:"):
        raise ValueError("not a WASL1 pairing payload")
    try:
        raw = base64.urlsafe_b64decode(text[len("WASL1:"):])
        payload = json.loads(raw.decode())
    except Exception as exc:
        raise ValueError(f"undecodable pairing payload: {exc}") from exc
    if payload.get("type") != "wasl-pairing" or payload.get("v") != 1:
        raise ValueError("unsupported pairing payload")
    if int(payload.get("expires_at", 0)) < now:
        raise ValueError("pairing payload expired")
    sig = payload.pop("sig", None)
    if not sig:
        raise ValueError("pairing payload missing signature")
    if not verify_signature(payload["pubkey"], _canonical(payload),
                            base64.b64decode(sig)):
        raise ValueError("pairing payload signature invalid")
    payload["sig_ok"] = True
    return payload


def signed_hello(identity: DeviceIdentity, nonce_hex: str) -> dict:
    """Challenge-response hello proving possession of the paired key."""
    msg = f"WASL-HELLO {identity.device_id} {identity.fingerprint} {nonce_hex}".encode()
    return {
        "device_id": identity.device_id,
        "name": identity.name,
        "fingerprint": identity.fingerprint,
        "pubkey": identity.public_key_b64,
        "sig": base64.b64encode(identity.sign(msg)).decode(),
        "msg": msg.decode(),
    }


def verify_hello(hello: dict, nonce_hex: str) -> bool:
    expected = (f"WASL-HELLO {hello.get('device_id','')} "
                f"{hello.get('fingerprint','')} {nonce_hex}")
    if hello.get("msg") != expected:
        return False
    try:
        sig = base64.b64decode(hello.get("sig", ""))
    except Exception:
        return False
    return verify_signature(hello.get("pubkey", ""), expected.encode(), sig)
