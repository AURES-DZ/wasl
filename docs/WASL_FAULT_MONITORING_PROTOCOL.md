# WASL Fault Monitoring & Self-Correction Protocol

**Project:** WASL (local-first secure device transfer/sync)
**Version:** 1.0
**Authority:** Full execution within fixed gates (signing/data deletion/secrets/cost = user decision only)
**Status:** ACTIVE — applies to all WASL sessions (Research ↔ Execution)

---

## 1. Monitoring — Real Fault Sources & Check Frequency

| Fault Source | Detection Method | Check Frequency | Escalation Threshold |
|--------------|------------------|-----------------|----------------------|
| **Test Failures** | `pytest` exit code ≠ 0, test count regression | Every commit (CI), every 3-min pulse (local) | 1 failure → immediate isolation |
| **Build Failures** | `cargo build` / `gradle build` / `python -m py_compile` exit code | Every commit, on-demand | 1 failure → immediate isolation |
| **Runtime Crashes** | Daemon panic, unhandled exception in logs, segfault | Continuous (log tail), 3-min pulse | 1 crash → immediate isolation |
| **Transport Failures** | mTLS handshake failure, QUIC connection timeout, relay fallback | Per transfer attempt, aggregated in telemetry | >5% failure rate → investigation |
| **Discovery Failures** | mDNS query timeout, Wi-Fi Direct peer not found, provider order fallback | Per discovery cycle, 3-min pulse | >10% fallback rate → investigation |
| **Keystore Failures** | Key generation/load/sign failure, permission denied, migration failure | Per identity operation, 3-min pulse | 1 failure → immediate isolation |
| **Storage/DB Errors** | SQLite `disk I/O error`, `database locked`, corruption, WAL checkpoint failure | Per DB operation, 3-min pulse | 1 error → immediate isolation |
| **Telemetry Emission Failures** | Central schema validation failure, MCP gateway unreachable, batch flush timeout | Per emit attempt, aggregated | >1% failure rate → investigation |
| **Policy Violations** | Job stuck in non-schedulable state, policy eligibility false positive/negative | Scheduler tick (10s), 3-min pulse | 1 stuck job >5min → investigation |
| **Security Events** | Cert validation failure, replay attack detected, rate limit exceeded, unauthorized IPC | Per event, real-time | 1 event → immediate isolation |
| **Resource Exhaustion** | Disk <5GiB, memory >90%, CPU >95% sustained, file descriptor leak | 3-min pulse (diagnostics) | Threshold breach → immediate action |
| **External Dependency Drift** | `cargo audit` / `pip-audit` / `npm audit` findings, deprecated API usage | Daily (scheduled), on dependency update | HIGH/CRITICAL finding → immediate isolation |

### Monitoring Channels
- **Internal:** `diagnostics/inbox/DIAG_WASL_*.md` (3-min pulse), `tests/` exit codes, daemon logs (`/var/log/wasl/` or `%LOCALAPPDATA%\wasl\logs`)
- **External:** GitHub Actions CI status, cargo audit, Python safety, Android lint
- **Cross-Session:** `openchamber` session communication (Research ↔ Execution consultation)

---

## 2. Self-Correction — Research → External → Execute

### Phase 1: Internal Research (Mandatory First)
```bash
# 1. Reproduce in SIMULATION (zero external deps)
wasl-daemon simulate <scenario>  # or pytest -xvs test_<fault>.py

# 2. Root cause via static analysis
grep -rn "<error_pattern>" core/ daemon/ tests/
git log --oneline -20 -- <affected_files>
git diff HEAD~1 -- <affected_files>

# 3. Verify against acceptance criteria
# Check spec: docs/NEXT_BATCH_<SPEC>.md → acceptance criteria section
# Run specific test: pytest tests/test_<module>.py::<test_name> -xvs
```

### Phase 2: External Research (Only If Internal Insufficient)
| Domain | Authoritative Sources | Search Pattern |
|--------|----------------------|----------------|
| **Rust/Cargo** | docs.rs, rust-lang.org, crate README | `site:docs.rs <crate> <error>` |
| **Python** | docs.python.org, PyPI, library docs | `site:docs.python.org <module> <error>` |
| **Android** | developer.android.com, AOSP source | `site:developer.android.com <API> <error>` |
| **Transport/TLS** | RFCs (rfc-editor.org), rustls/quinn/iroh docs | `site:github.com <crate> <error>` |
| **SQLite** | sqlite.org, WAL mode docs | `site:sqlite.org <error>` |
| **mDNS/DNS-SD** | RFC 6762/6763, mdns-sd crate docs | `site:github.com mdns-sd <error>` |

**External Research Protocol:**
1. Search official docs first (not StackOverflow, not blogs)
2. Verify version compatibility (WASL pins: Rust 1.80+, Python 3.12+, Android SDK 34+)
3. Document finding with source URL and date
4. Test fix in SIMULATION before applying

### Phase 3: Execute Fix
```bash
# 1. Create backup branch
git checkout -b fix/<fault-id>-<timestamp>

# 2. Implement minimal fix (single commit per logical change)
# 3. Add verification test (before/after)
# 4. Run full test suite: pytest && cargo test
# 5. Run SIMULATION scenario: wasl-daemon simulate full
# 6. Measure disk before/after
# 7. Commit with conventional message: fix(<module>): <root cause> → <fix>
# 8. Push to private remote for WASLExec verification
```

---

## 3. Governance & Multi-Agent

### Mandatory Consultation (Research ↔ Execution)
| Trigger | Protocol |
|---------|----------|
| **Substantive fix** (changes behavior, not just test) | Research proposes fix + evidence → Execution reviews in own session → Both sign off before merge |
| **Architecture change** (new module, interface change, dependency) | Research writes ADR → Execution reviews implementation impact → Joint decision |
| **Security fix** | Research writes threat analysis → Execution implements → Independent review (Nemotron) → Both sign off |
| **P2-B transport decision** | Research provides evidence pack → Execution runs measurements → Joint ADR update |

### Escalation to Monitor
- **When:** Both sessions agree fix is correct but tests fail, or disagreement on root cause after 2 consultation rounds
- **How:** Research opens `monitor-escalation-<fault-id>.md` with: fault, evidence, proposed fixes, disagreement points
- **Monitor Action:** Reviews evidence, assigns tie-break model (Nemotron), documents decision

### Backup Branch/Session on Tie
- **When:** Escalation results in tie or monitor unavailable
- **Action:** Both sessions create independent fix branches (`fix/<fault-id>-research`, `fix/<fault-id>-execution`)
- **Resolution:** Monitor evaluates both on next pulse, merges winning approach

---

## 4. Forced Non-Stop — Blocker Isolation & Alternatives

### Blocker Classification
| Blocker Type | Isolation Action | Alternative Path |
|--------------|------------------|------------------|
| **Missing Hardware** (no Android device) | Mark cell `NOT VERIFIED`, document in `measure_records/` | Simulation cell (SIM-HOST-01), CI-only validation, defer physical measurement |
| **Missing External Tool** (no tcpdump, no MCP Phone Bridge) | Document gap, use self-log evidence | Alternative capture (internal logs, exercised-disable), note limitation |
| **Dependency Unavailable** (crate yanked, API changed) | Pin last working version, document | Fork crate, implement minimal shim, stdlib fallback |
| **Test Flakiness** | Quarantine test (`@pytest.mark.flaky`), document | Fix root cause in parallel, never disable assertion |
| **Spec Ambiguity** | Freeze current interpretation, document question | Research writes clarification → Execution implements per clarification |

### Mandatory Alternative Documentation
Every blocker **must** produce:
```markdown
# Blocker: <id>
## Failed Path: <what was attempted>
## Isolation: <how failed path is contained>
## Alternatives Tried:
1. <alt1> — <result> — <evidence>
2. <alt2> — <result> — <evidence>
## Selected Path: <chosen alternative>
## Residual Risk: <what remains unverified>
## Revisit Trigger: <when to retry failed path>
```

---

## 5. Evidence Requirements — Every Fix

| Evidence | Format | Location |
|----------|--------|----------|
| **Root Cause** | `root_cause: <one line>` in commit message + `docs/FAULT_<id>_ANALYSIS.md` | Commit + fault analysis doc |
| **Fix** | Minimal diff, single logical change | Git commit |
| **Verification Test** | New test case (before: FAIL, after: PASS) | `tests/test_<module>.py` or `tests/test_<fault>.py` |
| **Before/After Metrics** | Disk, memory, test count, latency, throughput | `diagnostics/inbox/DIAG_WASL_*.md` |
| **Impact Fingerprint** | `fingerprint: SHA-256(<changed_files>|<test_names>|<config_keys>)` | Commit footer + fault analysis doc |

---

## 6. Active Fault Tracking

| Fault ID | Source | Status | Owner | Evidence |
|----------|--------|--------|-------|----------|
| `FAULT-20261217-001` | SEC-1/SEC-2 verification pending | Research review queued | Research | `docs/NEXT_BATCH_SEC12_VERIFICATION_SPEC.md` |
| `FAULT-20261217-002` | No physical Android for P2-A cells | Alternatives documented | Research | `diagnostics/inbox/P2A_CELL_ALTERNATIVES_20261217.md` |
| `FAULT-20261217-003` | MCP Phone Bridge unavailable | Self-log fallback active | Both | `diagnostics/inbox/DIAG_WASL_20261217_153500.md` |
| `FAULT-20261217-004` | OFF-6 lacks external tcpdump | Self-log + exercised-disable | Research | `docs/VERIFICATION_M3_WIP.md:OFF-6` |

---

## 7. Protocol Activation

**This protocol is ACTIVE as of 2026-12-17.**
- All WASL sessions (Research, Execution, Monitor) must follow.
- Violations (silent waiting, undocumented blocker, fix without evidence) are protocol breaches.
- Protocol updates require Research↔Execution consultation + Monitor sign-off.

---

*Generated by WASLRes — rotation mode, protocol authority*