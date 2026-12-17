# NEXT_BATCH_P2D_PHYSICAL_DESKTOP_SPEC

**Project:** WASL
**Batch:** P2-D Physical Desktop Verification Campaign
**Phase Gate:** Executes P2-A measurement scenarios on physical desktop devices (D1/D2 cells)
**Priority:** HIGH — converts `NOT VERIFIED` → `MEASURED` for desktop P2-A cells, required for P2-B comparative
**Dependencies:** P2A-Auto enrollment, TMH harness, F3 keystore (DPAPI/libsecret), F2/F2b discovery
**Disk Gate:** Light work only (stdlib + platform tools, no new Python deps)

---

## 1. Problem Statement

**Current State:**
- P2-A lab matrix defines 2 desktop cells: D1 Windows 11, D2 Ubuntu 24.04
- RA-1 enrollment templates exist: `docs/lab-enrollment/LAB-DESK-01..02`
- P2A-Auto automates enrollment (`p2a_enroll.py`) and measurement runs (`p2a_run.py`)
- TMH harness (`wasl measure run`) executes scenarios M1..M4
- P2E Physical Android spec will measure Android cells (A1/A2/A3) → `MEASURED`
- **Missing:** Physical campaign orchestrator for desktop that:
  - Provisions real desktop machines (verifies OS/version match template)
  - Installs WASL binary, configures identity in OS keystore (Windows DPAPI, Linux libsecret)
  - Verifies mDNS advertisement (F2b) and discovery (F2)
  - Runs measurement scenarios M3→M1→M2→M4 ×3 runs per cell
  - Collects metrics: CPU/RAM, thermal, network counters
  - Handles desktop-specific challenges: firewall, user session, background execution
  - Produces RA-3 valid measure records with `verdict="MEASURED"`
  - Honest: Cells remain `NOT VERIFIED` until all 12 runs validated

**Required State:** Physical desktop campaign runner that:
- Uses `p2a_enroll.py --device-id <hostname>` for real enrollment (not `--simulation`)
- Uses `p2a_run.py` with real TMH harness (not mock)
- Configures identity in Windows DPAPI (D1) or Linux libsecret (D2)
- Manages firewall rules for measurement ports
- Collects desktop-specific metrics (CPU, RAM, thermal, network)
- Retries on transient failures (SSH disconnect, firewall, permission)
- Reports progress per cell/scenario/run
- Enforces closure: 12 validated runs = `MEASURED`

---

## 2. Acceptance Criteria (Literal, Testable)

### P2D-1 Device Provisioning & Verification
- [ ] **P2D-1.1** `scripts/p2d_provision.py` — provisions desktop cell per RA-1 template:
  ```bash
  p2d_provision.py --template LAB-DESK-01 --device-id <hostname> --binary dist/wasl-<version>-<platform> --out enrolled_cell.json
  ```
- [ ] **P2D-1.2** Template matching via SSH/local:
  - Windows: `systeminfo` / `wmic os get Caption,Version,BuildNumber` matches template `os_build`
  - Linux: `lsb_release -a` / `/etc/os-release` matches template `os_build`
  - Architecture: `uname -m` / `wmic os get OSArchitecture` matches template `arch`
  - Fails if mismatch: `device_mismatch: expected Ubuntu 24.04, got Ubuntu 22.04`
- [ ] **P2D-1.3** Binary installation & configuration:
  - Copies WASL binary to `~/.wasl/bin/wasl` (Linux) or `%USERPROFILE%\.wasl\bin\wasl.exe` (Windows)
  - Adds to PATH via shell profile / user environment
  - Creates config directory `~/.wasl/config` / `%USERPROFILE%\.wasl\config`
- [ ] **P2D-1.4** Identity configuration (F3 keystore):
  - **Windows (D1):** Generates Ed25519 key pair, stores private key via DPAPI (`CryptProtectData`), alias `wasl_identity`
  - **Linux (D2):** Generates Ed25519 key pair, stores private key via `secret-tool store --label="wasl_identity"`, retrieves via `secret-tool lookup label wasl_identity`
  - Retrieves fingerprint via `wasl identity fingerprint`
  - Stores in enrolled cell metadata
- [ ] **P2D-1.5** Firewall configuration:
  - **Windows:** `netsh advfirewall firewall add rule name="WASL Transport" dir=in action=allow protocol=TCP localport=<port>`
  - **Linux:** `ufw allow <port>/tcp` or `firewall-cmd --add-port=<port>/tcp`
  - Verifies port reachable from peer
- [ ] **P2D-1.6** mDNS verification:
  - Starts `wasl mdns-advertise` as background service (systemd/user service / Windows service)
  - Runs `wasl mdns-query` from another device/host
  - Confirms TXT record: `fp=<fingerprint>`, `p=<port>`, `v=<version>`

### P2D-2 Measurement Execution on Device
- [ ] **P2D-2.1** `scripts/p2d_measure.py` — runs single scenario on enrolled device:
  ```bash
  p2d_measure.py --cell enrolled_cell.json --scenario M1 --run 1 --peer <peer_cell.json> --out record.json
  ```
- [ ] **P2D-2.2** Background execution management:
  - **Linux:** Runs via `systemd-run --user --scope` or `nohup` with PID tracking
  - **Windows:** Runs via `Start-Process -NoNewWindow` with job object for cleanup
  - Ensures process survives SSH disconnect (nohup/detached)
- [ ] **P2D-2.3** Metrics collection (per RA-3):
  - CPU: `pidstat -p <pid> 1` (Linux) / `Get-Process -Id <pid> | Select-Object CPU` (Windows) → avg %
  - RAM: `pidstat -r -p <pid> 1` / `Get-Process -Id <pid> | Select-Object WorkingSet` → peak MB
  - Thermal: `sensors` / `Get-WmiObject MSAcpi_ThermalZoneTemperature` (if available)
  - Network: Transport layer counters (bytes sent/received, retransmits from `wasl measure run` output)
- [ ] **P2D-2.4** M2 Kill/Resume proof:
  - Sends `SIGUSR1` (Linux) / `CTRL_BREAK_EVENT` (Windows) to WASL process at 50% bytes
  - Captures `done_bytes_at_kill` and `total_bytes` from app logs
  - Validates `done_bytes_at_kill < total_bytes` (RA-3 gate)

### P2D-3 Campaign Orchestration
- [ ] **P2D-3.1** `scripts/p2d_campaign.py` — runs full P2-D desktop campaign:
  ```bash
  p2d_campaign.py --cells-dir enrolled_cells/ --output measure_records/ --binary dist/wasl-...
  ```
- [ ] **P2D-3.2** Execution order per cell: M3 (baseline) → M1 → M2 → M4
- [ ] **P2D-3.3** Per scenario: 3 runs (run=1,2,3) for median
- [ ] **P2D-3.4** Peer pairing: Uses enrolled cell fingerprints for identity pinning
- [ ] **P2D-3.5** Parallel execution: Max 2 cells concurrently (resource constraints)
- [ ] **P2D-3.6** Progress dashboard: Live stdout showing cell/scenario/run/status
- [ ] **P2D-3.7** Failure handling:
  - SSH disconnect → retry once, then mark cell FAILED
  - Firewall blocked → log, attempt auto-fix, skip cell if persists
  - Binary crash → capture core dump / event log, retry once
  - Validation failure → retry run once, then mark FAILED

### P2D-4 Record Production & Closure
- [ ] **P2D-4.1** Record naming: `measure_records/<cell_id>/<scenario>_run<run>_mtls-tcp_<timestamp>.json`
- [ ] **P2D-4.2** Record content: RA-3 valid + desktop-specific fields:
  ```json
  {
    "measure_record": { ...RA-3 fields... },
    "desktop": {
      "cpu_avg_pct": 8,
      "ram_peak_mb": 32,
      "thermal_max_c": 55,
      "firewall_rule_added": true
    },
    "verdict": "MEASURED",
    "reason": "physical_measurement"
  }
  ```
- [ ] **P2D-4.3** Index update: Same as P2A-Auto, status `MEASURED` when 12 runs validated
- [ ] **P2D-4.4** Summary report: `p2d_summary.py` — markdown table with median metrics per cell/scenario

### P2D-5 SIMULATION Mode (CI Validation)
- [ ] **P2D-5.1** `--simulation` flag on all scripts: Uses mock SSH/local, SIMULATION TMH
- [ ] **P2D-5.2** Completes 2-cell campaign in <60s
- [ ] **P2D-5.3** Produces records with `verdict="NOT VERIFIED"`, `reason="simulation_mode"`
- [ ] **P2D-5.4** Validates entire provisioning→measurement→filing pipeline

### P2D-6 Tests (SIMULATION, stdlib, <10s)
- [ ] **P2D-6.1** `tests/test_p2d_provision.py`: Template matching, binary install, identity setup (DPAPI/libsecret mock), firewall, mDNS
- [ ] **P2D-6.2** `tests/test_p2d_measure.py`: Background execution, metrics collection, M2 kill proof
- [ ] **P2D-6.3** `tests/test_p2d_campaign.py`: Multi-cell, parallel, failure handling, closure
- [ ] **P2D-6.4** `tests/test_p2d_summary.py`: Median computation, markdown output
- [ ] **P2D-6.5** All tests use mock SSH/local (no real devices needed)

### P2D-7 Gates (Updated on Physical Success)
- [ ] **P2D-7.1** Central conformance / live transport: `NOT VERIFIED`
- [ ] **P2D-7.2** P2-A physical cells: `NOT VERIFIED` → **`MEASURED`** (when D1/D2 complete)
- [ ] **P2D-7.3** Desktop: `NOT VERIFIED` → **`MEASURED`** (when desktop cells complete)
- [ ] **P2D-7.4** P2-B: Deferred (unblocked when P2-A cells MEASURED — requires both Android AND desktop)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `scripts/p2d_provision.py` | **CREATE** | Real desktop device provisioning |
| `scripts/p2d_measure.py` | **CREATE** | Single scenario measurement on device |
| `scripts/p2d_campaign.py` | **CREATE** | Full desktop campaign orchestration |
| `scripts/p2d_summary.py` | **CREATE** | Summary report generation |
| `core/p2d_desktop.py` | **CREATE** | Shared desktop-specific logic |
| `tests/test_p2d_*.py` | **CREATE** | 4 SIMULATION test files |

### Shared Module: `core/p2d_desktop.py`
```python
"""P2-D Desktop physical measurement shared logic (stdlib only)."""

from __future__ import annotations
import json
import platform
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

@dataclass
class DesktopDevice:
    hostname: str
    os: str          # "windows" | "linux"
    os_version: str
    arch: str
    username: str
    transport: str   # "desktop"

def run_remote(hostname: str, cmd: str, username: Optional[str] = None, timeout: int = 60) -> tuple[int, str, str]:
    """Run command on remote desktop via SSH (Linux) or WinRM/PSRemoting (Windows)."""
    # For SIMULATION: use local subprocess
    # For physical: implement SSH/WinRM
    if platform.system() == "Windows":
        # PowerShell Remoting
        ps_cmd = f"Invoke-Command -ComputerName {hostname} -ScriptBlock {{ {cmd} }}"
        full_cmd = ["powershell", "-Command", ps_cmd]
    else:
        # SSH
        user_host = f"{username}@{hostname}" if username else hostname
        full_cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", user_host, cmd]
    result = subprocess.run(full_cmd, capture_output=True, text=True, timeout=timeout)
    return result.returncode, result.stdout, result.stderr

def verify_desktop_template(hostname: str, template: dict, username: Optional[str] = None) -> tuple[bool, str]:
    """Verify desktop matches RA-1 template."""
    if template["os"] == "windows":
        # Windows verification
        code, out, _ = run_remote(hostname, "systeminfo /FO CSV", username)
        if code != 0:
            return False, "systeminfo_failed"
        # Parse CSV for OS Name, Version, Build
        # Simplified check
        if template["os_build"].lower() not in out.lower():
            return False, f"os_mismatch: expected {template['os_build']}"
        # Arch
        code, out, _ = run_remote(hostname, "wmic os get OSArchitecture /value", username)
        if template["arch"].lower() not in out.lower():
            return False, f"arch_mismatch: expected {template['arch']}"
    else:
        # Linux verification
        code, out, _ = run_remote(hostname, "cat /etc/os-release", username)
        if code != 0:
            return False, "os_release_failed"
        if template["os_build"].lower() not in out.lower():
            return False, f"os_mismatch: expected {template['os_build']}"
        # Arch
        code, out, _ = run_remote(hostname, "uname -m", username)
        if template["arch"].lower() not in out.lower():
            return False, f"arch_mismatch: expected {template['arch']}"
    return True, ""

def install_binary(hostname: str, binary_path: Path, username: Optional[str] = None) -> bool:
    """Copy WASL binary to target machine and configure PATH."""
    # Implementation: scp / Copy-Item, then update shell profile / user env
    pass

def setup_identity_windows(hostname: str, username: Optional[str] = None) -> Optional[str]:
    """Generate Ed25519 key, store in DPAPI, return fingerprint."""
    # PowerShell script to:
    # 1. Generate key pair (using .NET ECDsa or external wasl binary)
    # 2. Protect private key with CryptProtectData (CurrentUser scope)
    # 3. Store in registry or file with DPAPI blob
    # 4. Run `wasl identity fingerprint` to get fingerprint
    pass

def setup_identity_linux(hostname: str, username: Optional[str] = None) -> Optional[str]:
    """Generate Ed25519 key, store via secret-tool, return fingerprint."""
    # SSH commands to:
    # 1. Generate key pair (wasl binary or openssl)
    # 2. `secret-tool store --label="wasl_identity" application=wasl identity=private_key`
    # 3. `wasl identity fingerprint` to get fingerprint
    pass

def configure_firewall(hostname: str, port: int, username: Optional[str] = None) -> bool:
    """Add firewall rule for WASL transport port."""
    if platform.system() == "Windows":
        cmd = f'netsh advfirewall firewall add rule name="WASL Transport" dir=in action=allow protocol=TCP localport={port}'
    else:
        # Try ufw, then firewall-cmd, then iptables
        cmd = f"ufw allow {port}/tcp || firewall-cmd --add-port={port}/tcp || iptables -A INPUT -p tcp --dport {port} -j ACCEPT"
    code, _, _ = run_remote(hostname, cmd, username)
    return code == 0

def start_mdns_advertisement(hostname: str, username: Optional[str] = None) -> bool:
    """Start mDNS advertisement as background service."""
    # Linux: systemd-run --user --scope wasl mdns-advertise
    # Windows: Start-Process wasl.exe -ArgumentList "mdns-advertise" -NoNewWindow
    pass

def collect_metrics(hostname: str, pid: int, username: Optional[str] = None) -> dict:
    """Collect CPU, RAM, thermal metrics for process."""
    metrics = {}
    if platform.system() == "Windows":
        # CPU
        code, out, _ = run_remote(hostname, f'Get-Process -Id {pid} | Select-Object -ExpandProperty CPU', username)
        if code == 0:
            metrics["cpu_pct"] = float(out.strip())
        # RAM
        code, out, _ = run_remote(hostname, f'Get-Process -Id {pid} | Select-Object -ExpandProperty WorkingSet', username)
        if code == 0:
            metrics["ram_peak_mb"] = int(out.strip()) // (1024*1024)
        # Thermal (best effort)
        code, out, _ = run_remote(hostname, 'Get-WmiObject MSAcpi_ThermalZoneTemperature | Select-Object -ExpandProperty CurrentTemperature', username)
        if code == 0 and out.strip().isdigit():
            metrics["thermal_c"] = (int(out.strip()) // 10 - 2731) // 10  # DeciKelvin to Celsius
    else:
        # Linux
        code, out, _ = run_remote(hostname, f"pidstat -p {pid} 1 1", username)
        if code == 0:
            for line in out.splitlines():
                if str(pid) in line and "Average" in line:
                    parts = line.split()
                    if len(parts) >= 8:
                        metrics["cpu_pct"] = float(parts[7])
        code, out, _ = run_remote(hostname, f"pidstat -r -p {pid} 1 1", username)
        if code == 0:
            for line in out.splitlines():
                if str(pid) in line and "Average" in line:
                    parts = line.split()
                    if len(parts) >= 14:
                        metrics["ram_peak_kb"] = int(parts[13])
                        metrics["ram_peak_mb"] = metrics["ram_peak_kb"] // 1024
        # Thermal
        code, out, _ = run_remote(hostname, "sensors -j 2>/dev/null || cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | head -1", username)
        if code == 0:
            try:
                import json as json_mod
                data = json_mod.loads(out)
                # Parse sensors JSON for CPU temp
            except:
                if out.strip().isdigit():
                    metrics["thermal_c"] = int(out.strip()) // 1000
    return metrics

def send_kill_signal(hostname: str, pid: int, username: Optional[str] = None) -> bool:
    """Send kill/resume signal (SIGUSR1 on Linux, CTRL_BREAK on Windows)."""
    if platform.system() == "Windows":
        # CTRL_BREAK_EVENT = 1, but need to attach to process group
        # Alternative: use wasl's own signal handling via named pipe / RPC
        cmd = f'wmic process where ProcessId={pid} CALL Terminate'  # fallback
    else:
        cmd = f"kill -USR1 {pid}"
    code, _, _ = run_remote(hostname, cmd, username)
    return code == 0
```

---

## 4. Security Considerations

- **Remote access:** Requires SSH (Linux) or WinRM/PSRemoting (Windows) with key-based auth
- **Firewall modifications:** Only adds rule for WASL port, removes on cleanup
- **Keystore identity:** Ed25519 private key protected by OS keystore (DPAPI/libsecret) — never in plaintext
- **No elevated privileges:** Runs as standard user, no sudo/Administrator required
- **Binary verification:** SHA-256 check of WASL binary before install
- **Cleanup:** Removes firewall rules, stops services, removes binary on campaign failure

---

## 5. Disk Gate Compliance

- Zero Python dependencies (stdlib only: `subprocess`, `json`, `pathlib`, `dataclasses`, `platform`)
- SSH/WinRM are system tools, not Python dependencies
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create `core/p2d_desktop.py` shared desktop logic
2. Create `scripts/p2d_provision.py` (device verification, binary install, identity, firewall, mDNS)
3. Create `scripts/p2d_measure.py` (background execution, metrics, M2 kill, TMH invocation)
4. Create `scripts/p2d_campaign.py` (multi-cell orchestration, parallel, progress, failure handling)
5. Create `scripts/p2d_summary.py` (median report)
6. Write 4 SIMULATION test files (mock SSH/WinRM)
7. Test SIMULATION mode end-to-end
8. **Physical test:** Requires 2 desktop machines (Windows 11, Ubuntu 24.04)
9. Measure disk before/after
10. Report: `cycle:WASLExec:completed:p2d-physical-desktop`

**Physical Verification Requirements:**
- 2 physical desktop machines matching P2-A matrix (D1 Windows 11, D2 Ubuntu 24.04)
- SSH/WinRM access configured with key-based auth
- WASL binaries for both platforms (from build pipeline)
- Secondary device/host for peer pairing (can be Android cell)
- Network: LAN for baseline, separate networks for M2/M4 scenarios
- All cells remain `NOT VERIFIED` until 12 runs each validated

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:p2d-physical-desktop-spec-delivered
```

---

*Generated by continuous improvement policy cycle 20 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*