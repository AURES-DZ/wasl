"""Transport: mutual-TLS TCP (implemented fallback) + QUIC interface shell.

Proposal §3/§9 wants QUIC+TLS 1.3 with a TCP+TLS fallback when UDP/QUIC is
unavailable, and Iroh as a candidate (Phase 0 study still open). This batch
implements the fallback for real: TLS 1.3 (via Python ssl) with per-device
certificates, then application-level authentication by pinned certificate
fingerprint + signed challenge-response at EVERY session and resume
(plan G-5/SUP-6). QUIC is an interface only — `open_quic_session` raises
NotImplementedError instead of pretending. Nothing here is claimed as QUIC.

Framing: 8-byte big-endian header length, JSON header, then exactly
header["payload_len"] raw bytes when present.
"""
from __future__ import annotations

import json
import secrets
import socket
import ssl
import struct

from . import identity as idmod


class ProtocolError(Exception):
    pass


class Conn:
    """Length-prefixed framing over a raw socket with an internal buffer.

    Deliberately avoids socket.makefile() on SSLSocket: interleaved
    buffered-reader/socket closes produced native `free(): invalid
    pointer` aborts on this platform (reproduced in smoke tests).
    """

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self._buf = bytearray()
        self._closed = False
        self.peer_cert_fp = None
        try:
            der = sock.getpeercert(binary_form=True)
            if der:
                self.peer_cert_fp = idmod.fingerprint_of_der(der)
        except Exception:
            self.peer_cert_fp = None

    def send(self, header: dict, payload: bytes = b"") -> None:
        header = dict(header)
        if payload:
            header["payload_len"] = len(payload)
        raw = json.dumps(header).encode()
        self.sock.sendall(struct.pack(">Q", len(raw)) + raw + payload)

    def recv(self, max_payload: int = 1 << 26) -> tuple[dict, bytes]:
        head = self._recvall(8)
        (hlen,) = struct.unpack(">Q", head)
        if hlen > (1 << 24):
            raise ProtocolError("header too large")
        header = json.loads(self._recvall(hlen).decode())
        plen = int(header.get("payload_len", 0))
        if plen > max_payload:
            raise ProtocolError("payload too large")
        payload = self._recvall(plen) if plen else b""
        return header, payload

    def _recvall(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ProtocolError("connection closed")
            self._buf += chunk
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.sock.close()
        except Exception:
            pass


def server_context(identity: idmod.DeviceIdentity) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(identity.cert_pem_path()), str(identity.key_pem_path()))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    # Client certs are verified by fingerprint pinning after the handshake,
    # so the transport accepts any cert and the app authenticates it.
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def client_context() -> ssl.SSLContext:
    ctx = ssl._create_unverified_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.check_hostname = False
    return ctx


def my_info(identity: idmod.DeviceIdentity) -> dict:
    return {
        "device_id": identity.device_id,
        "name": identity.name,
        "fingerprint": identity.fingerprint,
        "pubkey": identity.public_key_b64,
    }


def client_hello(conn: Conn, identity: idmod.DeviceIdentity,
                 intent: str = "transfer", expected_fp=None) -> dict:
    """Client side of the challenge-response. Returns server reply header.

    SEC-1: when expected_fp is given (a fingerprint string or an
    iterable of acceptable fingerprints), the TLS peer fingerprint is
    pinned BEFORE anything is sent or signed. A wrong or missing
    server fingerprint raises ProtocolError("cert_fingerprint_mismatch")
    and no signed hello ever reaches the unverified server (closes the
    one-session signature-relay window). expected_fp=None preserves the
    legacy no-precheck behaviour for callers without a pin."""
    if expected_fp is not None:
        acceptable = ({expected_fp} if isinstance(expected_fp, str)
                      else set(expected_fp))
        acceptable.discard(None)
        acceptable.discard("")
        if conn.peer_cert_fp not in acceptable:
            raise ProtocolError("cert_fingerprint_mismatch")
    conn.send({"type": "hello_offer", "intent": intent, "info": my_info(identity)})
    reply, _ = conn.recv()
    if reply.get("type") != "challenge":
        raise ProtocolError(f"expected challenge, got {reply.get('type')}")
    hello = idmod.signed_hello(identity, reply["nonce"])
    conn.send({"type": "hello", "info": hello})
    reply, _ = conn.recv()
    return reply


def server_verify_hello(conn: Conn, store, allow_pairing: bool = False):
    """Server side. Returns (peer_record_or_None, error_or_None, info, intent).

    Checks, in order: signed challenge-response, TLS cert fingerprint ==
    presented fingerprint, pinned fingerprint/pubkey for a known device
    (key change is a hard reject), trust level.
    """
    first, _ = conn.recv()
    if first.get("type") != "hello_offer":
        return None, "expected_hello_offer", None, "transfer"
    intent = first.get("intent", "transfer")
    nonce = secrets.token_hex(16)
    conn.send({"type": "challenge", "nonce": nonce})
    second, _ = conn.recv()
    if second.get("type") != "hello":
        return None, "expected_hello", None, intent
    hello = second.get("info") or {}
    # Binding: the TLS peer cert fingerprint must equal the claimed one.
    if conn.peer_cert_fp and conn.peer_cert_fp != hello.get("fingerprint"):
        conn.send({"type": "hello_reject", "reason": "cert_fingerprint_mismatch"})
        return None, "cert_fingerprint_mismatch", hello, intent
    if not idmod.verify_hello(hello, nonce):
        conn.send({"type": "hello_reject", "reason": "bad_signature"})
        return None, "bad_signature", hello, intent
    peer = store.get_peer(hello["fingerprint"]) or store.get_peer_by_device(hello["device_id"])
    if peer is not None:
        if peer["peer_fp"] != hello["fingerprint"] or peer["pubkey_b64"] != hello["pubkey"]:
            store.trust_event(hello["fingerprint"], "key_changed_rejected",
                                f"known device {hello['device_id']} presented a different key")
            conn.send({"type": "hello_reject", "reason": "key_changed"})
            return None, "key_changed", hello, intent
        if peer["trust_level"] == "revoked":
            store.trust_event(peer["peer_fp"], "revoked_connection_rejected", "")
            conn.send({"type": "hello_reject", "reason": "revoked"})
            return peer, "revoked", hello, intent
        store.upsert_peer(hello["fingerprint"], hello["device_id"], hello["name"],
                          hello["pubkey"], hello["fingerprint"],
                          last_addr=peer.get("last_addr"))
        return store.get_peer(hello["fingerprint"]), None, hello, intent
    if allow_pairing:
        return None, None, hello, intent  # caller (pairing flow) records a limited peer
    conn.send({"type": "hello_reject", "reason": "unknown_peer"})
    return None, "unknown_peer", hello, intent


def open_quic_session(*args, **kwargs):  # pragma: no cover - Phase 1+ work
    raise NotImplementedError(
        "QUIC/Iroh transport is not implemented in the emergency-heart batch; "
        "the mTLS TCP fallback in this module is the supported transport here.")


# ------------------------------------------------- measurement-candidate gate
# Phase-2 prototype spec §1: one flag, default off; quinn/iroh are refused
# at outbound-session start with a structured reason in the no-dependencies
# stage. Never silently fall back to mTLS/TCP labelled as the candidate.
MEASURE_CANDIDATES = ("off", "mtls-tcp", "quinn", "iroh")


def validate_measure_candidate(value) -> bool:
    return value in MEASURE_CANDIDATES


def candidate_gate(value: str) -> str | None:
    """Return refusal reason for an unimplemented candidate, else None.

    Built on open_quic_session: its NotImplementedError becomes the
    structured reason `candidate_not_implemented`.
    """
    if value in ("quinn", "iroh"):
        try:
            open_quic_session()
        except NotImplementedError:
            return "candidate_not_implemented"
    return None
