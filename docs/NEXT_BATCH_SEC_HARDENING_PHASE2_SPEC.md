# NEXT_BATCH_SEC_HARDENING_PHASE2_SPEC

**Project:** WASL
**Batch:** Security Hardening Phase 2 — Runtime Protections & Certificate Validation
**Phase Gate:** Builds on SEC-1/SEC-2 (identity/storage key protection), adds runtime transport security
**Priority:** HIGH — closes runtime attack surface before physical deployment
**Dependencies:** SEC-1/SEC-2 (eb7ba05), F3 Keystore (identity in OS keystore), transport layer (mtls-tcp), CS schema
**Disk Gate:** Light work only (stdlib + cryptography)

---

## 1. Problem Statement

**Current State:**
- SEC-1: Server fingerprint pinned before any hello send/sign in transfer+pairing
- SEC-2: chmod 0600 before reading identity/storage keys, fail-closed on permission mismatch
- F3 Keystore: Identity keys moving to OS keystore (Android Keystore, Windows DPAPI, Linux libsecret)
- Transport: mTLS/TCP with certificate verification, QUIC candidates (quinn/iroh) as shells
- **Missing runtime protections:**
  - Certificate pinning validation (beyond fingerprint check)
  - Replay attack prevention (nonce/timestamp validation)
  - Rate limiting on transport endpoints
  - Secure memory handling (zeroize secrets after use)
  - Audit logging for security-relevant events
  - Certificate revocation checking (OCSP/CRL stubs)
  - Session key rotation for long-lived connections

**Required State:** Runtime security hardening that:
- Validates peer certificate chain against pinned CA + fingerprint (SEC-1 enhanced)
- Implements nonce-based replay protection on all framed messages
- Enforces per-peer rate limits (configurable, default conservative)
- Zeroizes private keys and session secrets in memory after use
- Emits structured audit events for security-relevant operations
- Provides OCSP/CRL verification stubs (stdlib, no network in SIMULATION)
- Rotates session keys after configurable byte/time thresholds
- All protections: SIMULATION-mode testable, stdlib + cryptography only

---

## 2. Acceptance Criteria (Literal, Testable)

### SEC2-1 Certificate Pinning & Chain Validation
- [ ] **SEC2-1.1** `core/cert_pinning.py` — enhanced certificate validation:
  ```python
  def validate_peer_certificate(peer_cert: x509.Certificate,
                                 pinned_fingerprint: str,
                                 trusted_ca: x509.Certificate) -> tuple[bool, str]:
      """Verify cert matches pinned fingerprint AND chains to trusted CA."""
      # 1. Compute SHA-256 of peer_cert DER, compare to pinned_fingerprint
      # 2. Build chain from peer_cert to trusted_ca (if CA provided)
      # 3. Verify validity period (notBefore/notAfter)
      # 4. Verify key usage includes keyEncipherment/digitalSignature
      # 5. Return (True, "") or (False, "reason")
  ```
- [ ] **SEC2-1.2** Integration in transport handshake:
  - Before any application data sent, `validate_peer_certificate` called
  - On failure: close connection, emit audit event, return `SecurityError`
  - Fingerprint sourced from F3 keystore (identity) or config (server)
- [ ] **SEC2-1.3** Tests: Valid chain + matching fingerprint → PASS; Valid chain + wrong fingerprint → FAIL; Expired cert → FAIL; Self-signed no CA → FAIL (unless explicitly trusted)

### SEC2-2 Replay Attack Prevention
- [ ] **SEC2-2.1** `core/replay_protection.py` — nonce manager:
  ```python
  class NonceManager:
      def __init__(self, window_size: int = 64):
          self.window = bitarray(window_size)  # sliding window bitmap
          self.latest = 0
      
      def check_and_mark(self, nonce: int) -> bool:
          """Return True if nonce is fresh, False if replay detected."""
          if nonce <= self.latest - window_size:
              return False  # Too old
          if nonce <= self.latest and self.window[nonce % window_size]:
              return False  # Already seen
          # Mark as seen
          self.window[nonce % window_size] = 1
          if nonce > self.latest:
              self.latest = nonce
          return True
  ```
- [ ] **SEC2-2.2** Integration in frame processing:
  - Each framed message includes 64-bit nonce (monotonic per session)
  - `NonceManager` per peer session (initiator + responder separate)
  - On replay detected: drop frame, emit audit event, increment counter
  - Nonce space: 64-bit, wraps after 2^64 (practically never)
- [ ] **SEC2-2.3** Tests: Sequential nonces → PASS; Duplicate nonce → FAIL (replay detected); Out-of-order within window → PASS; Out-of-order beyond window → FAIL

### SEC2-3 Rate Limiting
- [ ] **SEC2-3.1** `core/rate_limiter.py` — token bucket per peer:
  ```python
  class TokenBucket:
      def __init__(self, rate: float, burst: int):
          self.rate = rate      # tokens per second
          self.burst = burst    # max tokens
          self.tokens = burst
          self.last = time.monotonic()
      
      def take(self, tokens: int = 1) -> bool:
          now = time.monotonic()
          self.tokens = min(self.burst, self.tokens + (now - self.last) * self.rate)
          self.last = now
          if self.tokens >= tokens:
              self.tokens -= tokens
              return True
          return False
  ```
- [ ] **SEC2-3.2** Default limits (configurable via settings):
  - New connection attempts: 10/minute per peer IP
  - Frame processing: 1000 frames/second per session
  - Authentication attempts: 5/minute per peer fingerprint
  - Discovery queries: 30/minute per peer
- [ ] **SEC2-3.3** On limit exceeded: Drop frame/connection, emit audit event, exponential backoff
- [ ] **SEC2-3.4** Tests: Under limit → PASS; Exceed burst → FAIL; Sustained rate at limit → PASS; Exceed sustained → FAIL

### SEC2-4 Secure Memory Handling
- [ ] **SEC2-4.1** `core/secure_memory.py` — zeroize utilities:
  ```python
  def zeroize_bytes(data: bytearray) -> None:
      """Overwrite bytearray with zeros (best effort in Python)."""
      for i in range(len(data)):
          data[i] = 0
  
  class SecretBytes:
      """Wrapper that zeroizes on deletion."""
      def __init__(self, data: bytes):
          self._data = bytearray(data)
      def __enter__(self): return self._data
      def __exit__(self, *args): zeroize_bytes(self._data)
      def __del__(self): zeroize_bytes(self._data)
  ```
- [ ] **SEC2-4.2** Apply to all secret material:
  - Private keys (identity, storage, session)
  - Pre-master secrets, session keys
  - Nonces, ephemeral key material
  - Use `SecretBytes` context manager in transport, identity, pairing
- [ ] **SEC2-4.3** Note: Python GC non-deterministic; `SecretBytes` best effort; document limitation
- [ ] **SEC2-4.4** Tests: `SecretBytes` context manager zeroizes on exit; `__del__` zeroizes (best effort)

### SEC2-5 Audit Logging
- [ ] **SEC2-5.1** `core/audit_log.py` — structured security audit events:
  ```python
  from enum import Enum
  import json, time
  from dataclasses import dataclass, asdict
  
  class AuditEventType(Enum):
      CONNECTION_ATTEMPT = "connection_attempt"
      CERT_VALIDATION = "cert_validation"
      REPLAY_DETECTED = "replay_detected"
      RATE_LIMIT_EXCEEDED = "rate_limit_exceeded"
      AUTH_SUCCESS = "auth_success"
      AUTH_FAILURE = "auth_failure"
      KEY_GENERATED = "key_generated"
      KEY_ACCESSED = "key_accessed"
      SESSION_ESTABLISHED = "session_established"
      SESSION_TERMINATED = "session_terminated"
  
  @dataclass
  class AuditEvent:
      timestamp_ms: int
      event_type: str
      peer_fingerprint: str = ""
      local_fingerprint: str = ""
      details: dict = field(default_factory=dict)
      outcome: str = "success"  # success | failure | blocked
  
  def emit_audit(event: AuditEvent) -> None:
      """Write to audit log (JSONL, rotating, 0600 perms)."""
      log_path = Path(settings.get("audit.log_path", "~/.wasl/audit.log"))
      log_path.parent.mkdir(0o700, exist_ok=True)
      with open(log_path, "a", opener=lambda p, f: os.open(p, f, 0o600)) as f:
          f.write(json.dumps(asdict(event)) + "\n")
  ```
- [ ] **SEC2-5.2** Emit events at all security decision points:
  - Transport: connection attempt, cert validation, replay, rate limit, session establish/terminate
  - Identity: key generation, key access (read/write), pairing success/failure
  - Discovery: query sent/received, advertisement start/stop
  - Pairing: QR scan, verification, trust decision
- [ ] **SEC2-5.3** Log rotation: Max 10MB, 5 files, 0600 perms
- [ ] **SEC2-5.4** Tests: Events emitted with correct structure; log rotation works; perms 0600

### SEC2-6 Certificate Revocation Stubs
- [ ] **SEC2-6.1** `core/revocation.py` — OCSP/CRL verification stubs:
  ```python
  def check_revocation(cert: x509.Certificate, ca: x509.Certificate) -> tuple[bool, str]:
      """Stub for OCSP/CRL checking. Returns (True, "") in SIMULATION."""
      # SIMULATION: Always return True (not revoked)
      # Physical: Would implement OCSP request (stdlib http.client) or CRL fetch
      # For now: return True with "simulation_mode" reason
      return True, "simulation_mode"
  ```
- [ ] **SEC2-6.2** Called during certificate validation (SEC2-1)
- [ ] **SEC2-6.3** Configurable: `security.revocation_check` = "none" | "ocsp" | "crl" | "simulation"
- [ ] **SEC2-6.4** Tests: Stub returns True in SIMULATION; config respected

### SEC2-7 Session Key Rotation
- [ ] **SEC2-7.1** `core/key_rotation.py` — session key rotation:
  ```python
  class SessionKeyManager:
      def __init__(self, rotate_bytes: int = 1_000_000_000,  # 1GB
                   rotate_time_s: int = 3600):  # 1 hour
          self.rotate_bytes = rotate_bytes
          self.rotate_time_s = rotate_time_s
          self.bytes_sent = 0
          self.bytes_recv = 0
          self.started = time.monotonic()
      
      def should_rotate(self) -> bool:
          return (self.bytes_sent + self.bytes_recv >= self.rotate_bytes or
                  time.monotonic() - self.started >= self.rotate_time_s)
      
      def rotate(self, transport: "Transport") -> bool:
          """Initiate re-keying. Returns True if successful."""
          # Send KEY_ROTATE frame, derive new keys, switch atomically
          pass
  ```
- [ ] **SEC2-7.2** Integration: Check on each frame send/recv; trigger rotation when thresholds met
- [ ] **SEC2-7.3** Re-keying: Send KEY_ROTATE frame, both sides derive new keys from current + fresh entropy
- [ ] **SEC2-7.4** Tests: Rotation triggered at byte threshold; Rotation triggered at time threshold; Re-key succeeds

### SEC2-8 SIMULATION Mode Tests (stdlib + cryptography, <30s)
- [ ] **SEC2-8.1** `tests/test_sec2_cert_pinning.py`: Valid/invalid chains, fingerprint matching, expiry
- [ ] **SEC2-8.2** `tests/test_sec2_replay.py`: Nonce manager, window sliding, replay detection
- [ ] **SEC2-8.3** `tests/test_sec2_rate_limit.py`: Token bucket, burst, sustained, per-peer isolation
- [ ] **SEC2-8.4** `tests/test_sec2_secure_memory.py`: SecretBytes zeroize, context manager
- [ ] **SEC2-8.5** `tests/test_sec2_audit.py`: Event emission, JSONL format, rotation, perms
- [ ] **SEC2-8.6** `tests/test_sec2_revocation.py`: Stub behavior, config modes
- [ ] **SEC2-8.7** `tests/test_sec2_key_rotation.py`: Byte/time triggers, re-key handshake
- [ ] **SEC2-8.8** `tests/test_sec2_integration.py`: Full transport with all SEC2 protections enabled

### SEC2-9 Gates
- [ ] **SEC2-9.1** SEC-1/SEC-2: Verified (SEC-12V completes)
- [ ] **SEC2-9.2** Runtime cert pinning: **IMPLEMENTED**
- [ ] **SEC2-9.3** Replay protection: **IMPLEMENTED**
- [ ] **SEC2-9.4** Rate limiting: **IMPLEMENTED**
- [ ] **SEC2-9.5** Secure memory: **IMPLEMENTED** (best effort)
- [ ] **SEC2-9.6** Audit logging: **IMPLEMENTED**
- [ ] **SEC2-9.7** Revocation stubs: **IMPLEMENTED**
- [ ] **SEC2-9.8** Key rotation: **IMPLEMENTED**
- [ ] **SEC2-9.9** All SIMULATION tests passing

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `core/cert_pinning.py` | **CREATE** | Enhanced certificate validation |
| `core/replay_protection.py` | **CREATE** | Nonce manager, sliding window |
| `core/rate_limiter.py` | **CREATE** | Token bucket per peer |
| `core/secure_memory.py` | **CREATE** | SecretBytes, zeroize utilities |
| `core/audit_log.py` | **CREATE** | Structured audit events, JSONL |
| `core/revocation.py` | **CREATE** | OCSP/CRL stubs |
| `core/key_rotation.py` | **CREATE** | Session key rotation manager |
| `core/transport.py` | **MODIFY** | Integrate all SEC2 protections |
| `core/identity.py` | **MODIFY** | Use SecretBytes, emit audit events |
| `core/store.py` | **MODIFY** | Use SecretBytes for key material |
| `core/settings.py` | **MODIFY** | SEC2 config keys |
| `tests/test_sec2_*.py` | **CREATE** | 8 SIMULATION test files |

### Config Keys (add to `core/settings.py`)
```python
SEC2_DEFAULTS = {
    "security.cert_pinning.enabled": True,
    "security.replay_protection.enabled": True,
    "security.replay_protection.window_size": 64,
    "security.rate_limiting.enabled": True,
    "security.rate_limiting.connection_rate": 10,      # per minute
    "security.rate_limiting.frame_rate": 1000,         # per second
    "security.rate_limiting.auth_rate": 5,             # per minute
    "security.rate_limiting.discovery_rate": 30,       # per minute
    "security.secure_memory.enabled": True,
    "security.audit_log.enabled": True,
    "security.audit_log.path": "~/.wasl/audit.log",
    "security.audit_log.max_size_mb": 10,
    "security.audit_log.max_files": 5,
    "security.revocation_check": "simulation",  # none | ocsp | crl | simulation
    "security.key_rotation.enabled": True,
    "security.key_rotation.rotate_bytes": 1_000_000_000,
    "security.key_rotation.rotate_time_s": 3600,
}
```

---

## 4. Security Considerations

- **Defense in depth:** Each protection independent; failure of one doesn't bypass others
- **Fail-closed:** Any validation failure → connection terminated, audit event emitted
- **No silent fallbacks:** Explicit config for each protection; disabled = logged warning
- **Audit trail:** All security decisions logged for forensic analysis
- **Memory safety:** Best-effort zeroize; document Python limitations
- **Revocation:** Stubs only in this phase; real OCSP/CRL in later phase
- **Key rotation:** Forward secrecy via re-keying; old keys zeroized

---

## 5. Disk Gate Compliance

- Dependencies: `cryptography` (already in deps), stdlib only otherwise
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create 7 new core modules (`cert_pinning.py`, `replay_protection.py`, `rate_limiter.py`, `secure_memory.py`, `audit_log.py`, `revocation.py`, `key_rotation.py`)
2. Modify `core/transport.py`, `core/identity.py`, `core/store.py`, `core/settings.py` for integration
3. Write 8 SIMULATION test files
4. Run full test suite (target: all passing, 49+ new tests)
5. Measure disk before/after
6. Report: `cycle:WASLExec:completed:sec-hardening-phase2`

**Verification:**
- All SEC2-1 through SEC2-8 acceptance criteria literally verified
- Integration test: Transport connection with all protections enabled
- Audit log inspection: Events for connection, cert validation, replay, rate limit
- Config toggle test: Each protection can be disabled independently

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:19:19:sec-hardening-phase2-spec-delivered
```

---

*Generated by continuous improvement policy cycle 21 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*