# NEXT_BATCH_SEC12_VERIFICATION_SPEC

**Project:** WASL
**Batch:** SEC-1/SEC-2 Hardening Verification (Independent Research Review)
**Phase Gate:** Validates SEC-1/SEC-2 batch `eb7ba05` against `SEC12_AND_P2A_PREP_SPEC.md` acceptance criteria — required before P2-A physical cells can be trusted
**Priority:** HIGH — unblocks P2-A measurement integrity, currently "awaiting research seat review"
**Dependencies:** SEC-1/SEC-2 batch `eb7ba05` delivered, `SEC12_AND_P2A_PREP_SPEC.md` exists
**Disk Gate:** Light work only (stdlib, no downloads)

---

## 1. Problem Statement

**Current State:** SEC-1/SEC-2 hardening batch `eb7ba05` delivered with:
- **SEC-1:** Pin server fingerprint before any hello send/sign in transfer + pairing
- **SEC-2:** chmod 0600 before reading identity/storage keys or fail-closed

**But:** Research verification is **pending** — explicitly noted as "awaiting research seat review" in work state. No independent static verification has been performed against the acceptance criteria in `SEC12_AND_P2A_PREP_SPEC.md`.

**Required State:** Complete independent research verification that:
- Validates SEC-1 implementation literally against acceptance criteria
- Validates SEC-2 implementation literally against acceptance criteria
- Checks for any bypasses, TOCTOU, or incomplete coverage
- Produces a verification report with pass/fail per criterion
- All verification is static (code/tests/results/diff) — no reruns claimed as own

---

## 2. Acceptance Criteria from `SEC12_AND_P2A_PREP_SPEC.md` (Literal)

### SEC-1: Fingerprint Pinning Before Hello/Sign
- [ ] **SEC1-1** Transfer path: `core/transport.py` — `connect()` pins fingerprint **before** any bytes sent
- [ ] **SEC1-2** Transfer path: `core/transport.py` — `listen()` pins fingerprint **before** any bytes received
- [ ] **SEC1-3** Pairing path: `core/identity.py` — QR pairing verifies fingerprint **before** any sign operation
- [ ] **SEC1-4** Pinning uses SHA-256 of peer certificate (DER)
- [ ] **SEC1-5** Pinning fails closed: connection aborted if fingerprint mismatch
- [ ] **SEC1-6** No code path sends hello/data/signs before pin verification
- [ ] **SEC1-7** Tests cover: valid pin, mismatched pin, missing pin, pin before hello

### SEC-2: Key File Permissions (0600) Before Read
- [ ] **SEC2-1** Identity keys: `core/identity.py` — `chmod 0600` **before** reading private key, fail-closed if not 0600
- [ ] **SEC2-2** Storage keys: `core/store.py` — `chmod 0600` **before** reading encryption key, fail-closed if not 0600
- [ ] **SEC2-3** Pairing keys: `core/identity.py` — `chmod 0600` before reading pairing secret
- [ ] **SEC2-4** Fail-closed: raise `PermissionError` (or custom) if mode != 0o600
- [ ] **SEC2-5** No key material read without prior permission check
- [ ] **SEC2-6** Tests cover: correct 0600, too permissive (0644), too restrictive (0400), missing file

---

## 3. Verification Methodology (Static Only)

### 3.1 Code Review (Static Analysis)
- Read `core/transport.py` `connect()` / `listen()` — trace pinning before I/O
- Read `core/identity.py` pairing flow — trace pinning before sign
- Read `core/identity.py` key loading — trace `chmod 0600` before read
- Read `core/store.py` key loading — trace `chmod 0600` before read
- Search for any `send`/`write`/`sign` before pin/permission check

### 3.2 Test Coverage Review
- Read `tests/test_transport_security.py` (or similar) — verify SEC-1 test cases
- Read `tests/test_identity_security.py` (or similar) — verify SEC-2 test cases
- Check for: valid pin, mismatched pin, missing pin, pin-before-hello, correct 0600, wrong perms

### 3.3 Diff Review (vs `eb7ba05`)
- `git show eb7ba05 --stat` — list changed files
- `git show eb7ba05` — review each hunk for SEC-1/SEC-2 changes
- Verify no unrelated changes mixed in

### 3.4 Gap Analysis
- Compare implementation against `SEC12_AND_P2A_PREP_SPEC.md` criteria
- List any criteria not covered by code or tests
- List any code paths that bypass the checks

---

## 4. Deliverable: Verification Report

**Output:** `research/outbox/SEC12_VERIFICATION_REPORT_20261217.md`

**Format:**
```markdown
# SEC-1/SEC-2 Verification Report

**Batch:** eb7ba05
**Spec:** SEC12_AND_P2A_PREP_SPEC.md
**Verifier:** WASLRes (static review)
**Date:** 2026-12-17

## SEC-1 Fingerprint Pinning

| Criterion | Status | Evidence (file:line) | Notes |
|-----------|--------|----------------------|-------|
| SEC1-1    | PASS/FAIL | transport.py:XXX | |
| SEC1-2    | PASS/FAIL | transport.py:XXX | |
| SEC1-3    | PASS/FAIL | identity.py:XXX | |
| SEC1-4    | PASS/FAIL | transport.py:XXX | |
| SEC1-5    | PASS/FAIL | transport.py:XXX | |
| SEC1-6    | PASS/FAIL | transport.py:XXX | |
| SEC1-7    | PASS/FAIL | tests/... | |

## SEC-2 Key Permissions (0600)

| Criterion | Status | Evidence (file:line) | Notes |
|-----------|--------|----------------------|-------|
| SEC2-1    | PASS/FAIL | identity.py:XXX | |
| SEC2-2    | PASS/FAIL | store.py:XXX | |
| SEC2-3    | PASS/FAIL | identity.py:XXX | |
| SEC2-4    | PASS/FAIL | identity.py:XXX | |
| SEC2-5    | PASS/FAIL | identity.py:XXX | |
| SEC2-6    | PASS/FAIL | tests/... | |

## Overall
- **SEC-1:** PASS / FAIL (with blocking issues)
- **SEC-2:** PASS / FAIL (with blocking issues)
- **Blocking issues:** [list if any]
- **Recommendations:** [if any]
```

---

## 5. Tests (SIMULATION, stdlib, <5s)
- [ ] **SEC12-V-1** Verification script `scripts/verify_sec12.py` (stdlib) that:
  - Parses `SEC12_AND_P2A_PREP_SPEC.md` criteria (or uses embedded checklist)
  - Scans `core/transport.py`, `core/identity.py`, `core/store.py` for patterns
  - Reports PASS/FAIL per criterion with file:line evidence
  - Zero deps, <5s runtime
- [ ] **SEC12-V-2** Test coverage check: ensures test files exist for each criterion

---

## 6. Handoff to WASLExec (Not Required — Research Task)

**This is a RESEARCH verification task** — not an implementation task for WASLExec.

**Research Tasks:**
1. Perform static verification per Section 3
2. Produce verification report per Section 4
3. If gaps found → create improvement items for WASLExec
4. If all PASS → update `VERIFICATION_M3_WIP.md` with "SEC-1/SEC-2 verified"
5. Report: `research:wasl:1:1:sec12-verification-complete`

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:sec12-verification-spec-delivered
```

---

*Generated by continuous improvement policy cycle 10 — WASLRes (rotation mode)*
*Research verification task — no WASLExec handoff needed*