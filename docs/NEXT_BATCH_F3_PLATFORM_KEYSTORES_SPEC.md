# NEXT_BATCH_F3_PLATFORM_KEYSTORES_SPEC

**Project:** WASL
**Batch:** F3 — Platform Keystores (Android Keystore / Windows DPAPI / Linux libsecret)
**Phase Gate:** Closes CORE-5 (device/storage keys in OS keystore, not 0600 files)
**Priority:** HIGH — blocks production readiness
**Dependencies:** F2 mDNS complete; SEC-1/SEC-2 hardening delivered (`eb7ba05`)
**Disk Gate:** Light work only (stdlib, no downloads) until >10% stable measured

---

## 1. Problem Statement

Current implementation stores identity keys (`identity.key.pem`, `identity.cert.pem`) and storage encryption key (`storage.key`) as 0600 files in the app data directory (`core/identity.py:124-127`, `core/store.py:188-198`). This is marked as simulation-only and does not satisfy CORE-5 "system keystore only" for production.

**Threat Model (from SEC review):**
- T1: Malicious app reads key files from shared storage / backup
- T2: Extracted keys enable offline decryption of manifests and traffic
- GAP-4: Keys in 0600 files, not OS keystore (CORE-5 partial)

---

## 2. Acceptance Criteria (Literal, Testable)

### F3-1 Android Keystore (Hardware-backed preferred)
- [ ] **F3-1.1** `identity.key.pem` (Ed25519 private) generated/stored in Android Keystore with `setUserAuthenticationRequired(true)` and `setInvalidatedByBiometricEnrollment(true)`
- [ ] **F3-1.2** `identity.cert.pem` (X.509) stored as Certificate entry in same Keystore alias
- [ ] **F3-1.3** `storage.key` (ChaCha20Poly1305 256-bit) stored as SecretKey entry in Keystore
- [ ] **F3-1.4** Fallback to software-backed Keystore if hardware unavailable; log warning
- [ ] **F3-1.5** Key deletion on app uninstall verified (Keystore entries removed)
- [ ] **F3-1.6** Zero 0600 key files written to app data dir on Android

### F3-2 Windows DPAPI (Data Protection API)
- [ ] **F3-2.1** Keys encrypted with `CryptProtectData` (CRYPTPROTECT_LOCAL_MACHINE for machine scope, CURRENT_USER for user scope)
- [ ] **F3-2.2** Encrypted blobs stored in `%LOCALAPPDATA%\WASL\keys\` with `.dpapi` extension
- [ ] **F3-2.3** Decryption via `CryptUnprotectData` at runtime; no plaintext keys on disk
- [ ] **F3-2.4** Fallback to 0600 files only if DPAPI unavailable; log warning

### F3-3 Linux libsecret (Secret Service API)
- [ ] **F3-3.1** Keys stored via `libsecret`/`gio` in user's keyring (GNOME Keyring, KWallet, etc.)
- [ ] **F3-3.2** Attributes: `application=wasl`, `type=identity-key|storage-key`, `version=1`
- [ ] **F3-3.3** Retrieval via `secret_password_lookup_sync` at runtime
- [ ] **F3-3.4** Fallback to 0600 files if no Secret Service available; log warning

### F3-4 Cross-Platform Abstraction
- [ ] **F3-4.1** `core/keystore.py` module with unified interface:
  ```python
  class KeyStore:
      def store_identity_key(self, private_key: bytes, cert: bytes) -> None
      def load_identity_key(self) -> tuple[bytes, bytes] | None
      def store_storage_key(self, key: bytes) -> None
      def load_storage_key(self) -> bytes | None
      def delete_all(self) -> None
  ```
- [ ] **F3-4.2** Platform detection at startup; select backend automatically
- [ ] **F3-4.3** Migration path: on first run with new backend, import existing 0600 keys then delete them
- [ ] **F3-4.4** Settings flag `keystore_backend` ∈ `auto|android|dpapi|libsecret|file` for testing

### F3-5 Tests (SIMULATION mode, stdlib only where possible)
- [ ] **F3-5.1** Unit tests for abstraction layer (mock backends)
- [ ] **F3-5.2** Android: Integration test requires physical device — mark `NOT VERIFIED` in SIM
- [ ] **F3-5.3** Windows/Linux: Mock DPAPI/libsecret in SIM; verify no plaintext files created
- [ ] **F3-5.4** Migration test: existing 0600 keys → keystore → 0600 deleted
- [ ] **F3-5.5** All tests <5s, stdlib only, zero deps/downloads

### F3-6 Gates (Unchanged)
- [ ] Central conformance / live transport: `NOT VERIFIED`
- [ ] P2-A physical cells: `NOT VERIFIED`
- [ ] Android: `NOT VERIFIED`
- [ ] P2-B: Deferred

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `core/keystore.py` | **CREATE** | Unified abstraction + platform backends |
| `core/identity.py` | **MODIFY** | Use KeyStore for key persistence |
| `core/store.py` | **MODIFY** | Use KeyStore for storage.key |
| `core/store.py` | **MODIFY** | Add `keystore_backend` setting with numeric hardening |
| `tests/test_keystore.py` | **CREATE** | Unit + migration tests (SIMULATION) |

### Android Implementation (requires `jnius` or Plyer for Keystore access)
- Since this is Python, use `jnius` via `pyjnius` (stdlib alternative: subprocess to `keystore_cli` if available, but limited)
- **Decision:** For SIM, mock the Android backend. Real implementation deferred to WASLExec with physical device.

### Windows Implementation
- Use `ctypes` to call `CryptProtectData`/`CryptUnprotectData` from `crypt32.dll` — stdlib only!

### Linux Implementation
- Use `subprocess` to call `secret-tool` (CLI for libsecret) or `dbus` via `gi.repository` if available
- **Decision:** For SIM, mock. Real implementation uses `secret-tool` (usually pre-installed).

---

## 4. Security Hardening (from SEC-1/SEC-2)

- **SEC-1:** Pin server fingerprint before any hello send/sign — already in `eb7ba05`
- **SEC-2:** `chmod 0600` before reading key files or fail-closed — **replaced by keystore**; fail-closed if keystore unavailable and `keystore_backend != file`

---

## 5. Disk Gate Compliance

- Zero downloads, zero new dependencies (stdlib: `ctypes`, `subprocess`, `os`, `platform`)
- Before/after disk measurement required by execution seat
- Current disk: ~163 GB free (27% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec + `core/keystore.py` skeleton with platform detection and mock backends for SIM.

**Execution Tasks:**
1. Implement `core/keystore.py` with 4 backends (Android mock, Windows DPAPI, Linux libsecret, file fallback)
2. Wire into `identity.py` and `store.py`
3. Add `keystore_backend` setting with validation
4. Write `tests/test_keystore.py` (mock-based, SIMULATION)
5. Run full test suite (75+ tests)
6. Measure disk before/after
7. Report: `cycle:WASLExec:completed:F3-keystores`

**Blockers for Physical Verification:**
- Android Keystore: Requires physical Android device (P2-A cell A1/A2/A3)
- Windows DPAPI: Requires Windows host (P2-A cell D1)
- Linux libsecret: Requires Linux with Secret Service (P2-A cell D2)

All physical verification remains `NOT VERIFIED` until P2-A cells measured.

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:F3-platform-keystores-spec-delivered
```

---

*Generated by continuous improvement policy cycle 2 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*