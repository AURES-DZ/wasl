"""Quick Text/Link payload send/receive (F4).

Lightweight payload path for text snippets, URLs, and small JSON (<=1KB)
that bypasses the full file transfer manifest/chunking machinery.
Reuses existing mTLS/TCP connection and ACK mechanism via existing
length-prefixed JSON framing (transport.py).
"""
from __future__ import annotations

import re
import time
import uuid
from pathlib import Path

from . import transport as tx
from .identity import DeviceIdentity
from .store import Store

# Protocol constants
MAX_QUICK_PAYLOAD = 1024  # bytes

# Content type detection
_URL_RE = re.compile(r"^https?://", re.IGNORECASE)


def detect_quick_type(payload: str) -> str:
    """Return 'url' if payload looks like a URL, else 'text'."""
    return "url" if _URL_RE.match(payload.strip()) else "text"


def quick_receive_dir(receive_root: Path) -> Path:
    """Get the quick receive directory: ~/WASL/quick/ under receive_root."""
    quick_dir = receive_root / "quick"
    quick_dir.mkdir(parents=True, exist_ok=True)
    return quick_dir


def write_quick_file(quick_dir: Path, content: str, qtype: str) -> Path:
    """Write quick payload to timestamped file. Returns the path."""
    timestamp = time.strftime("%Y%m%d-%H%M%S")
    unique = uuid.uuid4().hex[:8]
    ext = ".url" if qtype == "url" else ".txt"
    filename = f"{timestamp}_{unique}{ext}"
    path = quick_dir / filename
    path.write_text(content, encoding="utf-8")
    return path


def send_quick_payload(conn: tx.Conn, content: str) -> dict:
    """Send a quick payload (text or link) over an existing mTLS connection.

    Uses existing transport framing: JSON header + raw payload bytes.
    """
    if not isinstance(content, str):
        raise TypeError("content must be str")
    payload = content.encode("utf-8")
    if len(payload) > MAX_QUICK_PAYLOAD:
        raise ValueError(f"quick payload exceeds {MAX_QUICK_PAYLOAD} bytes")
    conn.send({"type": "quick_payload", "payload_len": len(payload)}, payload)
    reply, _ = conn.recv()
    return reply


def handle_quick_payload(
    conn: tx.Conn,
    payload_bytes: bytes,
    receive_root: Path,
    store: Store,
    peer_fp: str,
) -> dict:
    """Server-side handler for incoming QUICK_PAYLOAD frame.

    Expects payload_bytes to be raw UTF-8 text (already extracted by transport framing).
    """
    try:
        text = payload_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        reply = {"type": "quick_reject", "reason": f"invalid_utf8: {exc}"}
        conn.send(reply)
        return {"ok": False, "error": f"invalid_utf8: {exc}"}

    qtype = detect_quick_type(text)
    quick_dir = quick_receive_dir(receive_root)
    try:
        saved_path = write_quick_file(quick_dir, text, qtype)
    except OSError as exc:
        reply = {"type": "quick_reject", "reason": f"write_failed: {exc}"}
        conn.send(reply)
        return {"ok": False, "error": f"write_failed: {exc}"}

    # Emit notification/event
    store.notify(None, "quick_received",
                 f"Quick {qtype} received from {peer_fp[:12]}... saved as {saved_path.name}")

    reply = {"type": "quick_ok", "saved_as": saved_path.name, "qtype": qtype}
    conn.send(reply)
    return {"ok": True, "path": str(saved_path), "type": qtype}