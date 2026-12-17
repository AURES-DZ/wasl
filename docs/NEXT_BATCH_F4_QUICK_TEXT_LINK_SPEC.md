# NEXT_BATCH_F4_QUICK_TEXT_LINK_SPEC

**Project:** WASL
**Batch:** F4 Quick Text/Link Send
**Phase Gate:** Implements lightweight payload transfer over mTLS/TCP (≤1KB, zero-copy)
**Priority:** HIGH — next feature after P2A-PV validation, enables user-facing transfer
**Dependencies:** F3 keystores (identity), transport layer (mTLS/TCP), F2/F2b discovery, P2A-PV validated pipeline
**Disk Gate:** Light work only (stdlib, no downloads)

---

## 1. Problem Statement

**Current State:**
- Transport: mTLS/TCP baseline works for file transfer (large payloads, streaming)
- Discovery: mDNS query (F2) + advertisement (F2b) complete
- Identity: Ed25519 keys generated/stored (F3 keystores in progress)
- **Missing:** Lightweight "quick send" for text/links (≤1KB) — distinct from file transfer
  - Different UX: instant, no progress UI, no resume needed
  - Different protocol: single frame, zero-copy, fire-and-forget with ACK
  - Use cases: share URL, copy-paste text, contact info, small JSON

**Required State:** Quick payload transfer feature that:
- Sends text/links ≤1KB over existing mTLS/TCP connection
- Uses new `QUICK_PAYLOAD` frame type (distinct from file transfer frames)
- Zero-copy: writes directly to TLS socket, no intermediate buffers
- Fire-and-forget with single ACK (no chunking, no resume)
- Integrates with discovery (F2/F2b) and identity (F3)
- CLI: `wasl send-text "hello"` / `wasl send-link https://example.com`
- Honest: `NOT VERIFIED` for physical Android until P2-A cells measured

---

## 2. Acceptance Criteria (Literal, Testable)

### F4-1 Protocol Frame
- [ ] **F4-1.1** `core/frames.py` — new `QuickPayloadFrame`:
  ```python
  @dataclass
  class QuickPayloadFrame:
      frame_type: FrameType = FrameType.QUICK_PAYLOAD  # 0x04
      payload_type: PayloadType  # TEXT=0x01, LINK=0x02, JSON=0x03
      payload: bytes  # ≤1024 bytes, UTF-8 for text/link
      ttl_ms: int = 5000  # max time to live
      requires_ack: bool = True
  ```
- [ ] **F4-1.2** Frame encoding: `type(1) | payload_type(1) | ttl_ms(4) | flags(1) | len(2) | payload`
- [ ] **F4-1.3** Max payload: 1024 bytes (enforced at send, rejected at receive)
- [ ] **F4-1.4** ACK frame: `QUICK_ACK` with original frame hash (SHA-256 truncated to 8 bytes)

### F4-2 Send Path (Zero-Copy)
- [ ] **F4-2.1** `core/quick_send.py` — `send_quick_payload(peer, payload_type, data, timeout=5.0)`:
  - Resolves peer via discovery (F2/F2b) → gets endpoint + fingerprint
  - Opens mTLS connection (reuses transport pool)
  - Writes frame directly to socket: `sock.write(frame.encode())` — no `bytearray` copy
  - Waits for ACK with deadline (`asyncio.wait_for(ack_fut, timeout)`)
  - Returns `{sent: bool, ack_latency_ms: int, peer_id: str}`
- [ ] **F4-2.2** Connection pooling: Reuses existing mTLS connections (transport layer)
- [ ] **F4-2.3** Identity verification: Verifies peer fingerprint before send (pinning)
- [ ] **F4-2.4** Timeout handling: Cancels write on timeout, returns `{sent: false, error: "timeout"}`

### F4-3 Receive Path
- [ ] **F4-3.1** `core/quick_receive.py` — handler registered in transport:
  - Parses `QUICK_PAYLOAD` frame
  - Validates payload size ≤1024 bytes
  - Validates UTF-8 for TEXT/LINK types
  - Emits `QuickPayloadReceived` event to application layer
  - Sends `QUICK_ACK` immediately (before app processing)
- [ ] **F4-3.2** Event: `QuickPayloadReceived(peer_id, payload_type, payload_bytes, timestamp_ms)`
- [ ] **F4-3.3** Duplicate detection: Track last 100 frame hashes per peer, drop duplicates

### F4-4 CLI Integration
- [ ] **F4-4.1** `cli/send_text.py` — `wasl send-text <text> [--peer <id>] [--timeout 5]`
- [ ] **F4-4.2** `cli/send_link.py` — `wasl send-link <url> [--peer <id>] [--title <str>]`
- [ ] **F4-4.3** Peer selection: If `--peer` omitted, shows discovered peers (F2/F2b), prompts
- [ ] **F4-4.4** Output: JSON by default, `--quiet` for script use
  ```json
  {"ok": true, "peer_id": "abc123", "ack_latency_ms": 12, "frame_hash": "deadbeef"}
  ```

### F4-5 Android Integration (A17)
- [ ] **F4-5.1** Nearby Connections payload: Uses `Payload.Type.BYTES` for quick frames
- [ ] **F4-5.2** Wi-Fi Direct payload: Same frame format over WFD socket
- [ ] **F4-5.3** Android app: "Quick Share" tile / shortcut for instant send
- [ ] **F4-5.4** SIMULATION mock: `core/quick_send_mock.py` for CI

### F4-6 Tests (SIMULATION, stdlib, <5s)
- [ ] **F4-6.1** `tests/test_quick_frames.py`: encode/decode, size limits, ACK matching
- [ ] **F4-6.2** `tests/test_quick_send.py`: send→receive→ack, timeout, duplicate drop
- [ ] **F4-6.3** `tests/test_quick_cli.py`: CLI args, peer selection, JSON output
- [ ] **F4-6.4** `tests/test_quick_android_mock.py`: A17 transport mock integration
- [ ] **F4-6.5** All tests stdlib only, deterministic, <5s each

### F4-7 Gates (Unchanged)
- [ ] Central conformance / live transport: `NOT VERIFIED`
- [ ] P2-A physical cells: `NOT VERIFIED`
- [ ] Android: `NOT VERIFIED`
- [ ] P2-B: Deferred

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `core/frames.py` | **MODIFY** | Add `QuickPayloadFrame`, `QuickAckFrame`, `FrameType.QUICK_PAYLOAD=0x04` |
| `core/quick_send.py` | **CREATE** | Zero-copy send path |
| `core/quick_receive.py` | **CREATE** | Receive handler + event |
| `core/quick_send_mock.py` | **CREATE** | SIMULATION mock |
| `cli/send_text.py` | **CREATE** | `wasl send-text` |
| `cli/send_link.py` | **CREATE** | `wasl send-link` |
| `core/transport.py` | **MODIFY** | Register quick receive handler |
| `tests/test_quick_frames.py` | **CREATE** | Frame tests |
| `tests/test_quick_send.py` | **CREATE** | Send/receive tests |
| `tests/test_quick_cli.py` | **CREATE** | CLI tests |
| `tests/test_quick_android_mock.py` | **CREATE** | Android mock tests |

### Frame Definitions
```python
# core/frames.py additions
class FrameType(IntEnum):
    # ... existing ...
    QUICK_PAYLOAD = 0x04
    QUICK_ACK = 0x05

class PayloadType(IntEnum):
    TEXT = 0x01
    LINK = 0x02
    JSON = 0x03

@dataclass
class QuickPayloadFrame:
    frame_type: FrameType = FrameType.QUICK_PAYLOAD
    payload_type: PayloadType
    payload: bytes
    ttl_ms: int = 5000
    requires_ack: bool = True

    def encode(self) -> bytes:
        flags = (1 if self.requires_ack else 0) << 0
        header = struct.pack("!BBIBH",
            self.frame_type,
            self.payload_type,
            self.ttl_ms,
            flags,
            len(self.payload)
        )
        return header + self.payload

    @classmethod
    def decode(cls, data: bytes) -> "QuickPayloadFrame":
        frame_type, payload_type, ttl_ms, flags, plen = struct.unpack("!BBIBH", data[:10])
        payload = data[10:10+plen]
        return cls(
            frame_type=FrameType(frame_type),
            payload_type=PayloadType(payload_type),
            payload=payload,
            ttl_ms=ttl_ms,
            requires_ack=bool(flags & 1)
        )

    def frame_hash(self) -> bytes:
        return hashlib.sha256(self.encode()).digest()[:8]

@dataclass
class QuickAckFrame:
    frame_type: FrameType = FrameType.QUICK_ACK
    original_hash: bytes  # 8 bytes
```

### Zero-Copy Send
```python
# core/quick_send.py
async def send_quick_payload(peer_id: str, payload_type: PayloadType,
                             data: str | bytes, timeout: float = 5.0) -> dict:
    # Resolve peer
    endpoints = await discovery.lookup_peer(peer_id)
    if not endpoints:
        return {"sent": False, "error": "peer_not_found"}

    # Get mTLS connection (from transport pool)
    conn = await transport.get_connection(endpoints[0], peer_fingerprint)
    if not conn:
        return {"sent": False, "error": "connection_failed"}

    # Build frame
    if isinstance(data, str):
        data = data.encode("utf-8")
    if len(data) > 1024:
        return {"sent": False, "error": "payload_too_large"}

    frame = QuickPayloadFrame(payload_type=payload_type, payload=data)
    frame_bytes = frame.encode()
    expected_hash = frame.frame_hash()

    # Zero-copy write
    writer = conn.writer
    writer.write(frame_bytes)
    await writer.drain()

    # Wait for ACK
    try:
        ack_hash = await asyncio.wait_for(conn.quick_ack_queue.get(), timeout=timeout)
        if ack_hash != expected_hash:
            return {"sent": False, "error": "ack_mismatch"}
        return {"sent": True, "ack_latency_ms": 0, "peer_id": peer_id,
                "frame_hash": expected_hash.hex()}
    except asyncio.TimeoutError:
        return {"sent": False, "error": "timeout"}
```

---

## 4. Security Considerations

- **Payload size limit:** 1024 bytes enforced at send and receive — prevents DoS
- **UTF-8 validation:** TEXT/LINK payloads validated as UTF-8 — prevents encoding attacks
- **Identity pinning:** Verifies peer fingerprint before send — MITM prevention
- **Duplicate suppression:** Tracks recent frame hashes — replay protection
- **No persistence:** Quick payloads never written to disk — ephemeral only
- **Rate limiting:** Transport layer enforces per-peer rate limits

---

## 5. Disk Gate Compliance

- Zero downloads, zero new deps (stdlib only: `struct`, `hashlib`, `asyncio`)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Add `QuickPayloadFrame`, `QuickAckFrame` to `core/frames.py`
2. Create `core/quick_send.py` (zero-copy send)
3. Create `core/quick_receive.py` (handler + event)
4. Create `core/quick_send_mock.py` (SIMULATION)
5. Create `cli/send_text.py`, `cli/send_link.py`
6. Register handler in `core/transport.py`
7. Write SIMULATION tests (4 test files)
8. Run full test suite (49+ new tests)
9. Measure disk before/after
10. Report: `cycle:WASLExec:completed:f4-quick-text-link`

**Blockers for Physical Verification:**
- Requires F3 keystores (identity in OS keystore)
- Requires P2-A physical cells measured (transport validated)
- Requires A17 Android transport (Nearby/Wi-Fi Direct)
- All physical verification remains `NOT VERIFIED` until dependencies met

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:f4-quick-text-link-spec-delivered
```

---

*Generated by continuous improvement policy cycle 15 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*