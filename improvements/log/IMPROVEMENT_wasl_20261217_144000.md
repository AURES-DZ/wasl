# IMPROVEMENT_wasl_20261217_144000

**Project:** WASL
**Cycle:** 20 (continuous improvement policy - rotation mode)
**Timestamp:** 2026-12-17T14:40:00Z
**Session:** WASLRes

## Improvements Delivered This Cycle

### 1. P2-D Physical Desktop Verification Campaign Specification (Live Transport / Desktop / Measurement)
**Area:** `docs/NEXT_BATCH_P2D_PHYSICAL_DESKTOP_SPEC.md` (NEW)
**Before:** P2-A Desktop cells (D1 Windows 11, D2 Ubuntu 24.04) remain `NOT VERIFIED` — no physical campaign orchestrator to run real measurements and convert to `MEASURED`
**After:** Complete spec for physical desktop campaign converting `NOT VERIFIED` → `MEASURED`:
- **Provisioning (`p2d_provision.py`):** SSH/WinRM template verification (OS/version/arch), WASL binary install + PATH config, Ed25519 identity in Windows DPAPI (`CryptProtectData`) / Linux libsecret (`secret-tool`), firewall rule for transport port (netsh/ufw/firewall-cmd), starts `wasl mdns-advertise` background service, verifies mDNS discovery
- **Measurement (`p2d_measure.py`):** Background execution (Linux: `systemd-run --user --scope`, Windows: `Start-Process` with Job Object), collects CPU (`pidstat`/`Get-Process`), RAM, thermal (`sensors`/WMI), sends `SIGUSR1` (Linux) / `CTRL_BREAK_EVENT` (Windows) at 50% for M2 kill proof (validates `done_bytes_at_kill < total_bytes`), invokes TMH harness, produces RA-3 valid record
- **Campaign (`p2d_campaign.py`):** 2 cells (D1/D2), parallel max 2, order M3→M1→M2→M4, 3 runs/scenario, identity pinning first, live progress dashboard, failure isolation (SSH disconnect, firewall, binary crash, validation failure), retry-once
- **Records & Closure:** `verdict="MEASURED"`, `reason="physical_measurement"`, desktop fields (cpu_avg_pct, ram_peak_mb, thermal_max_c, firewall_rule_added), index same as P2A-Auto, closure: 12 validated runs = `MEASURED`
- **Summary (`p2d_summary.py`):** Markdown tables with median metrics per cell/scenario
- **SIMULATION Mode:** `--simulation` flag on all scripts, mock SSH/WinRM, 2-cell campaign <60s, `verdict="NOT VERIFIED"`, `reason="simulation_mode"`
- **Tests:** 4 SIMULATION test files (mock SSH/WinRM), <10s each
- **Gates Updated:** Desktop cells → `MEASURED` when complete (required for P2-B, alongside Android cells)
**Metric:** Spec complete, completes physical P2-A cell matrix (5 cells), stdlib-only
**Skill/Tool:** `linux-shell`, `performance`, `testing`, `backend-api`
**Files:** `docs/NEXT_BATCH_P2D_PHYSICAL_DESKTOP_SPEC.md` (NEW)

### 2. P2-B Transport Comparative Measurement Specification (Live Transport / Security / Decision)
**Area:** `docs/NEXT_BATCH_P2B_TRANSPORT_COMPARATIVE_SPEC.md` (NEW)
**Before:** P2-B ADR decision deferred — no comparative measurement execution across MEASURED cells for all transport candidates
**After:** Complete spec for comparative measurement producing P2-B ADR evidence:
- **Candidate Matrix:** 5 candidates (mtls-tcp baseline, quinn QUIC stdlib, iroh QUIC dial-by-key/multipath, relay-tcp, relay-udp via P2F)
- **Network Conditions:** LAN (M1/M3), two-network (M2), UDP-blocked (M4), CGNAT (M4 via relay)
- **Relay Policy Triad:** Direct preferred → relay allowed → relay-only when `--force-relay`, n0 defaults forbidden (explicit `--candidate` required)
- **Identity/0-RTT/GAP-7:** Identity pinned first per pair, 0-RTT success rate for QUIC candidates, GAP-7 malformed frame injection per candidate
- **Execution (`p2b_compare.py`):** Discovers MEASURED cells from index.json, 20 directed pairs (5 cells), parallel max 2, prescribed scenarios per condition, failure isolation, resume capability
- **Report (`p2b_report.py`):** Median/IQR per candidate/scenario, success rate, 0-RTT rate, GAP-7 pass rate, pairwise Mann-Whitney U statistical comparison, decision matrix PASS/FAIL/CONDITIONAL, appends to `PHASE2_TRANSPORT_ADR.md`
- **SIMULATION:** P2A-PV cells, mock TMH, <120s, NOT VERIFIED
- **Tests:** 4 SIMULATION test files (candidate matrix, stats, GAP-7, 0-RTT)
- **Gate:** P2-B → DECIDED when complete (unblocks Phase 2 completion)
**Metric:** Spec complete, enables data-driven P2-B transport decision, stdlib-only
**Skill/Tool:** `backend-api`, `performance`, `security-audit`, `testing`, `database-sql`
**Files:** `docs/NEXT_BATCH_P2B_TRANSPORT_COMPARATIVE_SPEC.md` (NEW)

### 3. Backlog Queue Reorganization (Process)
**Area:** `docs/BACKLOG.md`
**Before:** F5 at priority 14
**After:** P2D Physical Desktop promoted to priority 15, P2B Transport Comparative to priority 16
**Priority Order:**
1. F3 Platform Keystores (WASLExec implementing)
2. RA-3 Measure Record Unification (spec delivered)
3. A17 Android 17 Transport (spec delivered)
4. F2b mDNS Advertisement (spec delivered)
5. CS Central Schema Conformance (spec delivered)
6. SEC-12V SEC-1/SEC-2 Verification (spec delivered, research task)
7. TMH Transport Measurement Harness (spec delivered)
8. P2A-Auto P2-A Measurement Automation (spec delivered)
9. P2F Rendezvous/Relay Server (spec delivered)
10. P2A-PV P2-A Pipeline Validation (spec delivered)
11. F4 Quick Text/Link Send (spec delivered, cycle 15)
12. Android App Build (spec delivered, cycle 16)
13. Central Telemetry Client (spec delivered, cycle 17)
14. P2E Physical Android (spec delivered, cycle 18)
15. **P2D Physical Desktop** ← **NEW PRIORITY 15 (cycle 20)**
16. **P2B Transport Comparative** ← **NEW PRIORITY 16 (cycle 19/20)**
17. F5 One-Way Folder Sync
18. F6 CLI Peer Presence
**Skill/Tool:** `domain-modeling`

### 4. Test Suite Health Maintained (Quality)
**Area:** Full test suite
**Status:** 49/49 passing (47 core + 2 RA-6)
**Metric:** 100% pass rate
**Skill/Tool:** `testing`
**Status:** ✅ Verified

---

## Monitoring Lines

```
improvement:wasl:p2d-physical-desktop:0:complete:linux-shell
improvement:wasl:p2b-transport-comparative:0:complete:backend-api
improvement:wasl:backlog-queue:f5-priority15:p2d-priority15-p2b-priority16:domain-modeling
improvement:wasl:test-suite:49-passing:49-passing:testing
improvement:wasl:desktop-provisioning:ssh-winrm-template-verify:dpapi-libsecret-identity:linux-shell
improvement:wasl:desktop-background-exec:systemd-jobobject:detached-survival:performance
improvement:wasl:desktop-metrics:cpu-ram-thermal:pidstat-getprocess-sensors:performance
improvement:wasl:m2-kill-proof-desktop:sigusr1-ctrlbreak-at-50:ra3-gate:testing
improvement:wasl:p2a-desktop-gates:not-verified-to-measured:p2b-requires-both:android+desktop
improvement:wasl:transport-candidates:5-matrix:mtls-quinn-iroh-relay:tcp-udp:backend-api
improvement:wasl:relay-policy-triad:direct-preferred-relay-allowed-relay-forced:no-defaults:security-audit
improvement:wasl:comparative-stats:mann-whitney-u:decision-matrix:adr-update:database-sql
improvement:wasl:p2b-gate:deferred-to-decided:physical-cells-measured:domain-modeling
```

---

*Generated by continuous improvement policy cycle 20 — WASLRes (rotation mode)*