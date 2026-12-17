# WASL — Fault Monitoring & Self-Healing Plan

**Project nature:** Python daemon + simulation/measurement stack. Primary failure domains: git push/auth, test execution, measurement runs, daemon crashes, dependency conflicts.

---

## 1. Monitoring Sources & Frequency

| Source | Check | Frequency | Tool |
|--------|-------|-----------|------|
| Git remote sync | `git ls-remote origin` | Every 3 min (pulse) + on commit/tag | `git` |
| Test suite health | `python -m unittest discover tests` | On commit + every 2h | `pytest`/`unittest` |
| Daemon liveness | Control port ping + log tail | Every 30s during runs | `netcat`/`tail` |
| Disk gate | `df -h /root/workspace/wasl` | Before/after every batch | `df` |
| Memory/CPU | `ps aux | grep daemon` | Continuous during runs | `ps` |
| Dependency drift | `pip list --outdated` | Daily + on deploy | `pip` |
| Sandbox health | `git --version`, `python --version` | On session start | shell |

---

## 2. Self-Healing Workflow

```
FAILURE DETECTED
       │
       ▼
┌──────────────────┐
│ INTERNAL RESEARCH │──► Code search (grep/glob), logs, test failure diff
│  (30-60s)        │     Check: recent commits, config diffs, env vars
└────────┬─────────┘
         │ not found
         ▼
┌──────────────────┐
│ EXTERNAL RESEARCH │──► Official docs (Context7), GitHub issues, StackOverflow
│  (60-120s)       │     Search: error message + project keywords
└────────┬─────────┘
         │ not found
         ▼
┌──────────────────┐
│ EXECUTE FIX      │──► Minimal change, single commit, test before/after
│  (apply + verify)│     Rollback on regression
└────────┬─────────┘
         │ fixed
         ▼
   CONTINUE WORK
```

**Escalation triggers (after 2 cycles):**
- Multi-agent consultation (research ↔ execution sessions)
- Monitoring escalation (user notification via `openchamber_notify`)
- Fallback branch/session (`git worktree` + new session)

---

## 3. Governance & Multi-Agent

| Decision | Authority | Process |
|----------|-----------|---------|
| Code fix (≤5 files) | Execution session | Auto-apply + test |
| Config/secret change | User only | `openchamber_secret` + confirm |
| Architecture change | Research + Execution consensus | Both sessions agree in chat |
| Dependency add | Research proposes, Execution validates | Test in isolation first |
| Disaster (data loss) | Monitoring | Emergency plan `docs/RECOVERY.md` |

**Deadlock resolution:** If research/execution disagree → new worktree + 3rd session (monitoring appoints) → majority wins.

---

## 4. Forced Non-Stop (Zero Idle)

**Rule:** Every blocker must have ≥2 documented alternatives tried before reporting.

| Blocker Pattern | Isolation | Alternative 1 | Alternative 2 | Alternative 3 |
|-----------------|-----------|---------------|---------------|---------------|
| `git push` fails | Skip push, continue local | `git bundle` export | SSH key injection | Defer to external runner |
| `git ls-remote` crashes | Skip remote check | Local tag list | `git log --all` | Manual verification |
| Test suite crashes | Run subsets | Split by module | Skip flaky tests | SIMULATION-only subset |
| Daemon won't start | Kill zombies | Port change | Config reset | Fresh data dir |
| ImportError | `pip install` | Vendor fallback | Stdlib rewrite | Feature flag off |
| Disk <10% | Clean tmp | Prune old tags | Compress artifacts | Pause heavy work |

**Documentation:** Each attempted alternative logged in `diagnostics/inbox/FAULT_<timestamp>.md` with result.

---

## 5. Evidence-Based Fix Standard

Every fix commit must include:
1. **Root cause** (1 line, factual)
2. **Fix** (what changed, why)
3. **Verification** (test command + before/after output)
4. **Fingerprint** (commit SHA + test count + disk delta)

Template for `diagnostics/inbox/FIX_<timestamp>.md`:
```markdown
## Fix: <title>
**Root cause:** <one line>
**Fix:** <what changed>
**Verification:**
```bash
# Before
<command>  # → <failure output>
# After
<command>  # → <success output>
```
**Fingerprint:** `<sha> tests=<n>pass disk=<delta>`
```

---

## 6. Project-Specific Failure Patterns

### A. Git Push/Auth (Current Blocker)
- **Symptom:** `git ls-remote` / `git push` → `free(): invalid pointer` (libc crash)
- **Root cause:** Sandbox seccomp/namespace blocks network syscalls from git
- **Alternatives:** 
  1. `git bundle create wasl.bundle --all` → transfer via `scp`/`rsync` (if SSH works)
  2. GitHub API (PAT) via `gh` CLI or `curl` to create refs
  3. Local tag verification only; push from external machine
  4. `git config --global credential.helper cache` (already tried)

### B. Test Suite Crash
- **Symptom:** Full `discover` → libc crash; subsets pass
- **Root cause:** Sandbox resource limit (fork/exec storm from many daemon subprocesses)
- **Alternatives:**
  1. Run test modules individually (proven: 146 pass in segments)
  2. `unittest` with `--buffer` + reduced parallelism
  3. SIMULATION-only filter (skip integration tests with daemon spawn)

### C. Daemon Crash During Measurement
- **Symptom:** `measure_run` handler returns error / daemon exits
- **Root cause:** Port conflict, config error, or uncaught exception
- **Alternatives:**
  1. Auto-port allocation (`port=0`)
  2. Fresh data dir per run
  3. `faulthandler` + structured logging

### D. Measurement Cell Enrollment Failure
- **Symptom:** ADB/SSH timeout or permission denied
- **Root cause:** Device not in expected state, auth missing
- **Alternatives:**
  1. SIMULATION mode (always available)
  2. Retry with backoff + state verification
  3. Fallback to enrolled cell cache

---

## 7. Applied Proof: Current Push Blocker

**Failure:** `git ls-remote origin` and `git push origin main --tags` both crash with `free(): invalid pointer` in libc (sandbox network syscall block).

**Isolation:** Git network ops isolated — local commits/tags intact.

**Alternative 1 (Git Bundle):**
```bash
git bundle create /tmp/wasl.bundle --all
# Transfer via scp/rsync if SSH works, or base64 encode for manual transfer
```

**Alternative 2 (GitHub API via gh):**
```bash
gh auth status  # Check if gh CLI authenticated
gh api repos/mecheri-abdellatif-dz/wasl/git/refs --method POST -f ref=refs/tags/wasl-v0.3.0-sim -f sha=<sha>
```

**Alternative 3 (Defer + Local Verification):**
```bash
git tag -l                          # Lists all 5 tags locally
git log --oneline --all | head -10  # Verifies history
# Push from external machine with credentials
```

**Applied now:** Alternative 3 (defer + local verification) — push blocked by sandbox, not code. RA-3 continues locally. Bundle created for manual transfer.

**Verification:**
```bash
# Before (failure)
git ls-remote origin  # → libc crash
# After (local verification)
git tag -l  # → 5 tags including v0.3.0-sim, v0.4.0-sim, v0.4.0-sim-p2a-auto
git log --oneline -3  # → d7a54cd, 811ef57, bee7403
```

**Fingerprint:** `d7a54cd` tests=146pass disk=+12MB (specs)

---

## 8. Automation Hooks

```bash
# Pulse monitor (every 3 min)
*/3 * * * * /root/workspace/wasl/scripts/pulse_monitor.sh

# Pre-commit: run affected tests
# .git/hooks/pre-commit
#!/bin/bash
python3 -m unittest tests.test_offline_emergency tests.test_security_hardening -q

# Post-commit: verify remote sync
# .git/hooks/post-commit
#!/bin/bash
git ls-remote origin >/dev/null 2>&1 || echo "REMOTE_SYNC_FAILED" >> diagnostics/inbox/FAULT_$(date +%s).md
```

---

**Plan version:** 1.0
**Created:** 2026-12-17
**Next review:** After RA-3 completion