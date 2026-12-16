"""Device identity, certificates, QR pairing payloads (proposal §5).

Identity model:
- One Ed25519 keypair per device (signing + TLS identity). The private
  key lives in the device data dir with mode 0600 in this simulation
  build. On real platforms it must move to the OS keystore/TPM
  (plan SUP-2) — that adapter is a documented shell, not claimed here.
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

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.x509.oid import NameOID


def _write_private(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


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


def create_identity(data_dir: str | Path, name: str) -> DeviceIdentity:
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(data_dir, 0o700)
    if (data_dir / "identity.key.pem").exists():
        raise FileExistsError(f"identity already exists in {data_dir}")
    private_key = ed25519.Ed25519PrivateKey.generate()
    device_id = "wasl-" + uuid.uuid4().hex[:16]
    cert = _self_signed_cert(private_key, device_id, name)
    _write_private(data_dir / "identity.key.pem", private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))
    (data_dir / "identity.cert.pem").write_bytes(
        cert.public_bytes(serialization.Encoding.PEM))
    meta = {"device_id": device_id, "name": name, "created_at": time.time()}
    (data_dir / "identity.json").write_text(json.dumps(meta), encoding="utf-8")
    return DeviceIdentity(data_dir, device_id, name, private_key, cert)


def load_identity(data_dir: str | Path) -> DeviceIdentity:
    data_dir = Path(data_dir)
    key_path = data_dir / "identity.key.pem"
    # SEC-2: tighten private-key permissions BEFORE reading it; fail
    # closed if tightening fails (never read a loosely-permissioned
    # key silently, never return an identity on this path). A 0644
    # key left by an older build is corrected to 0600 here.
    if key_path.exists():
        try:
            os.chmod(key_path, 0o600)
        except OSError as exc:
            raise PermissionError("identity_key_chmod_failed") from exc
    key_pem = key_path.read_bytes()
    private_key = serialization.load_pem_private_key(key_pem, password=None)
    cert = x509.load_pem_x509_certificate(
        (data_dir / "identity.cert.pem").read_bytes())
    meta = json.loads((data_dir / "identity.json").read_text(encoding="utf-8"))
    return DeviceIdentity(data_dir, meta["device_id"], meta["name"],
                          private_key, cert)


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
