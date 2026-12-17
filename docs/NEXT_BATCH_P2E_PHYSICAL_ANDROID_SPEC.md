# NEXT_BATCH_P2E_PHYSICAL_ANDROID_SPEC

**Project:** WASL
**Batch:** P2-E Physical Android Verification Campaign
**Phase Gate:** Executes P2-A measurement scenarios on physical Android devices (A1/A2/A3 cells)
**Priority:** HIGH — converts `NOT VERIFIED` → `MEASURED` for Android P2-A cells, feeds P2-B decision
**Dependencies:** Android App Build (signed APK), P2A-Auto enrollment, TMH harness, A17 transport, F3 keystore, F2/F2b discovery, F4 quick share
**Disk Gate:** Light work only (stdlib + ADB, no new Python deps)

---

## 1. Problem Statement

**Current State:**
- P2-A lab matrix defines 3 Android cells: A1 Pixel 8, A2 Galaxy S24×2 (charging/uncharging), A3 Xiaomi 14
- RA-1 enrollment templates exist: `docs/lab-enrollment/LAB-AND-01..06`
- Android App Build spec produces signed `wasl-transport.apk` with A17 transport + F3 keystore + F4 quick share
- P2A-Auto automates enrollment (`p2a_enroll.py` via ADB) and measurement runs (`p2a_run.py`)
- TMH harness (`wasl measure run`) executes scenarios M1..M4
- P2A-PV validates pipeline in SIMULATION
- **Missing:** Physical campaign orchestration that:
  - Provisions real Android devices via ADB (verifies model/OS/SDK match template)
  - Installs signed WASL app, grants permissions (`ACCESS_LOCAL_NETWORK`, Nearby, Bluetooth)
  - Configures identity in Android Keystore (F3)
  - Verifies mDNS advertisement (F2b) and discovery (F2)
  - Runs measurement scenarios M3→M1→M2→M4 ×3 runs per cell
  - Collects metrics: CPU/RAM (via `adb shell dumpsys`), battery, thermal, network counters
  - Handles Android-specific challenges: Doze mode, background restrictions, permission dialogs
  - Produces RA-3 valid measure records with `verdict="MEASURED"` (not SIMULATION)
  - Honest: Cells remain `NOT VERIFIED` until all 12 runs validated

**Required State:** Physical Android campaign runner that:
- Uses `p2a_enroll.py --device-id <adb_serial>` for real enrollment (not `--simulation`)
- Uses `p2a_run.py` with real TMH harness (not mock)
- Handles Android 17+ permission model (`ACCESS_LOCAL_NETWORK` mandatory)
- Manages device wake locks for measurement duration
- Collects Android-specific metrics (battery, thermal, CPU freq)
- Retries on transient failures (ADB disconnect, permission denial)
- Reports progress per cell/scenario/run
- Enforces closure: 12 validated runs = `MEASURED`

---

## 2. Acceptance Criteria (Literal, Testable)

### P2E-1 Device Provisioning & Verification
- [ ] **P2E-1.1** `scripts/p2e_provision.py` — provisions Android cell per RA-1 template:
  ```bash
  p2e_provision.py --template LAB-AND-01 --device-id <adb_serial> --apk dist/android/wasl-transport-release-<version>.apk --out enrolled_cell.json
  ```
- [ ] **P2E-1.2** Template matching via ADB:
  - `ro.product.model` matches template `model`
  - `ro.product.brand` matches template `oem`
  - `ro.build.version.sdk` ≥ 37 (Android 17+)
  - `ro.build.fingerprint` matches template `os_build` (or prefix)
  - Fails if mismatch: `device_mismatch: expected Pixel 8, got Pixel 7`
- [ ] **P2E-1.3** App installation & permissions:
  - `adb install -r <apk>`
  - `adb shell pm grant com.wasl.transport android.permission.ACCESS_LOCAL_NETWORK`
  - `adb shell pm grant com.wasl.transport android.permission.NEARBY_WIFI_DEVICES`
  - `adb shell pm grant com.wasl.transport android.permission.BLUETOOTH_CONNECT`
  - `adb shell pm grant com.wasl.transport android.permission.BLUETOOTH_ADVERTISE`
  - `adb shell pm grant com.wasl.transport android.permission.POST_NOTIFICATIONS`
- [ ] **P2E-1.4** Identity configuration:
  - Launches `IdentitySetup` activity via ADB intent
  - Waits for Keystore generation (Ed25519, alias `wasl_identity`)
  - Retrieves fingerprint via `IdentityExport` activity
  - Stores in enrolled cell metadata
- [ ] **P2E-1.5** mDNS verification:
  - Starts `MdnsAdvertisementService` via ADB
  - Runs `MdnsQueryClient` from another device/host
  - Confirms TXT record: `fp=<fingerprint>`, `p=<port>`, `v=<version>`

### P2E-2 Measurement Execution on Device
- [ ] **P2E-2.1** `scripts/p2e_measure.py` — runs single scenario on enrolled device:
  ```bash
  p2e_measure.py --cell enrolled_cell.json --scenario M1 --run 1 --peer <peer_cell.json> --out record.json
  ```
- [ ] **P2E-2.2** Wake lock management:
  - Acquires `PARTIAL_WAKE_LOCK` via `adb shell am start-foreground-service`
  - Releases after measurement completes
  - Prevents Doze mode during measurement
- [ ] **P2E-2.3** Metrics collection (per RA-3):
  - CPU: `adb shell dumpsys cpuinfo` → parse `%` for WASL process
  - RAM: `adb shell dumpsys meminfo com.wasl.transport` → `PSS` peak
  - Battery: `adb shell dumpsys batterystats` → delta during run
  - Thermal: `adb shell cat /sys/class/thermal/thermal_zone*/temp` (if accessible)
  - Network: Transport layer counters (bytes sent/received, retransmits)
- [ ] **P2E-2.4** M2 Kill/Resume proof:
  - Sends `SIGUSR1` to WASL process at 50% bytes via `adb shell kill -USR1 <pid>`
  - Captures `done_bytes_at_kill` and `total_bytes` from app logs
  - Validates `done_bytes_at_kill < total_bytes` (RA-3 gate)

### P2E-3 Campaign Orchestration
- [ ] **P2E-3.1** `scripts/p2e_campaign.py` — runs full P2-E Android campaign:
  ```bash
  p2e_campaign.py --cells-dir enrolled_cells/ --output measure_records/ --apk dist/android/...
  ```
- [ ] **P2E-3.2** Execution order per cell: M3 (baseline) → M1 → M2 → M4
- [ ] **P2E-3.3** Per scenario: 3 runs (run=1,2,3) for median
- [ ] **P2E-3.4** Peer pairing: Uses enrolled cell fingerprints for identity pinning
- [ ] **P2E-3.5** Parallel execution: Max 2 cells concurrently (ADB serialization)
- [ ] **P2E-3.6** Progress dashboard: Live stdout showing cell/scenario/run/status
- [ ] **P2E-3.7** Failure handling:
  - ADB disconnect → retry once, then mark cell FAILED
  - Permission denied → log, skip cell (manual intervention needed)
  - App crash → capture tombstone, retry once
  - Validation failure → retry run once, then mark FAILED

### P2E-4 Record Production & Closure
- [ ] **P2E-4.1** Record naming: `measure_records/<cell_id>/<scenario>_run<run>_mtls-tcp_<timestamp>.json`
- [ ] **P2E-4.2** Record content: RA-3 valid + Android-specific fields:
  ```json
  {
    "measure_record": { ...RA-3 fields... },
    "android": {
      "battery_delta_pct": 2,
      "thermal_max_c": 42,
      "cpu_avg_pct": 15,
      "ram_peak_mb": 45,
      "wake_lock_held_s": 120
    },
    "verdict": "MEASURED",
    "reason": "physical_measurement"
  }
  ```
- [ ] **P2E-4.3** Index update: Same as P2A-Auto, status `MEASURED` when 12 runs validated
- [ ] **P2E-4.4** Summary report: `p2e_summary.py` — markdown table with median metrics per cell/scenario

### P2E-5 SIMULATION Mode (CI Validation)
- [ ] **P2E-5.1** `--simulation` flag on all scripts: Uses mock ADB, mock device, SIMULATION TMH
- [ ] **P2E-5.2** Completes 3-cell campaign in <60s
- [ ] **P2E-5.3** Produces records with `verdict="NOT VERIFIED"`, `reason="simulation_mode"`
- [ ] **P2E-5.4** Validates entire provisioning→measurement→filing pipeline

### P2E-6 Tests (SIMULATION, stdlib, <10s)
- [ ] **P2E-6.1** `tests/test_p2e_provision.py`: Template matching, permission grants, identity setup
- [ ] **P2E-6.2** `tests/test_p2e_measure.py`: Wake lock, metrics collection, M2 kill proof
- [ ] **P2E-6.3** `tests/test_p2e_campaign.py`: Multi-cell, parallel, failure handling, closure
- [ ] **P2E-6.4** `tests/test_p2e_summary.py`: Median computation, markdown output
- [ ] **P2E-6.5** All tests use mock ADB (no real device needed)

### P2E-7 Gates (Updated on Physical Success)
- [ ] **P2E-7.1** Central conformance / live transport: `NOT VERIFIED`
- [ ] **P2E-7.2** P2-A physical cells: `NOT VERIFIED` → **`MEASURED`** (when A1/A2/A3 all complete)
- [ ] **P2E-7.3** Android: `NOT VERIFIED` → **`MEASURED`** (when Android cells complete)
- [ ] **P2E-7.4** P2-B: Deferred (unblocked when P2-A cells MEASURED)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `scripts/p2e_provision.py` | **CREATE** | Real Android device provisioning |
| `scripts/p2e_measure.py` | **CREATE** | Single scenario measurement on device |
| `scripts/p2e_campaign.py` | **CREATE** | Full Android campaign orchestration |
| `scripts/p2e_summary.py` | **CREATE** | Summary report generation |
| `core/p2e_android.py` | **CREATE** | Shared Android-specific logic |
| `tests/test_p2e_*.py` | **CREATE** | 4 SIMULATION test files |

### Shared Module: `core/p2e_android.py`
```python
"""P2-E Android physical measurement shared logic (stdlib + ADB)."""

from __future__ import annotations
import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

@dataclass
class AndroidDevice:
    serial: str
    model: str
    brand: str
    sdk_int: int
    os_build: str
    battery_pct: int

def adb_shell(serial: str, cmd: str, timeout: int = 30) -> tuple[int, str, str]:
    """Run adb shell command on device."""
    full_cmd = ["adb", "-s", serial, "shell", cmd]
    result = subprocess.run(full_cmd, capture_output=True, text=True, timeout=timeout)
    return result.returncode, result.stdout, result.stderr

def verify_device_template(serial: str, template: dict) -> tuple[bool, str]:
    """Verify device matches RA-1 template."""
    # Model
    code, out, _ = adb_shell(serial, "getprop ro.product.model")
    if code != 0 or out.strip() != template["model"]:
        return False, f"model_mismatch: expected {template['model']}, got {out.strip()}"
    # Brand/OEM
    code, out, _ = adb_shell(serial, "getprop ro.product.brand")
    if code != 0 or out.strip() != template["oem"]:
        return False, f"oem_mismatch: expected {template['oem']}, got {out.strip()}"
    # SDK
    code, out, _ = adb_shell(serial, "getprop ro.build.version.sdk")
    if code != 0 or int(out.strip()) < 37:
        return False, f"sdk_too_low: need 37+, got {out.strip()}"
    # OS Build (prefix match)
    code, out, _ = adb_shell(serial, "getprop ro.build.fingerprint")
    if code != 0 or not out.strip().startswith(template["os_build"].split("/")[0]):
        return False, f"os_build_mismatch: expected {template['os_build']}, got {out.strip()}"
    return True, ""

def install_and_grant_permissions(serial: str, apk_path: Path) -> bool:
    """Install APK and grant all required permissions."""
    # Install
    result = subprocess.run(["adb", "-s", serial, "install", "-r", str(apk_path)],
                          capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        return False
    # Permissions
    perms = [
        "android.permission.ACCESS_LOCAL_NETWORK",
        "android.permission.NEARBY_WIFI_DEVICES",
        "android.permission.BLUETOOTH_CONNECT",
        "android.permission.BLUETOOTH_ADVERTISE",
        "android.permission.POST_NOTIFICATIONS",
    ]
    for perm in perms:
        code, _, _ = adb_shell(serial, f"pm grant com.wasl.transport {perm}")
        if code != 0:
            print(f"Warning: Failed to grant {perm}")
    return True

def setup_identity(serial: str) -> Optional[str]:
    """Launch identity setup, return fingerprint."""
    # Start IdentitySetup activity
    code, _, _ = adb_shell(serial,
        "am start -n com.wasl.transport/.IdentitySetup --ez generate_true")
    if code != 0:
        return None
    time.sleep(3)  # Wait for Keystore generation
    # Export fingerprint via IdentityExport activity
    code, out, _ = adb_shell(serial,
        "am start -n com.wasl.transport/.IdentityExport -W")
    if code != 0:
        return None
    # Parse fingerprint from output
    for line in out.splitlines():
        if "fingerprint:" in line:
            return line.split("fingerprint:")[1].strip()
    return None

def start_mdns_advertisement(serial: str) -> bool:
    """Start mDNS advertisement foreground service."""
    code, _, _ = adb_shell(serial,
        "am start-foreground-service -n com.wasl.transport/.MdnsAdvertisementService")
    return code == 0

def acquire_wake_lock(serial: str) -> bool:
    """Acquire partial wake lock via foreground service."""
    code, _, _ = adb_shell(serial,
        "am start-foreground-service -n com.wasl.transport/.MeasurementWakeLockService")
    return code == 0

def release_wake_lock(serial: str) -> bool:
    """Release wake lock."""
    code, _, _ = adb_shell(serial,
        "am stopservice -n com.wasl.transport/.MeasurementWakeLockService")
    return code == 0

def collect_metrics(serial: str, package: str = "com.wasl.transport") -> dict:
    """Collect CPU, RAM, battery, thermal metrics."""
    metrics = {}
    # CPU
    code, out, _ = adb_shell(serial, f"dumpsys cpuinfo | grep {package}")
    if code == 0 and out.strip():
        # Parse: "  15% 12345/com.wasl.transport: 10% user + 5% kernel"
        parts = out.strip().split()
        if parts:
            metrics["cpu_pct"] = int(parts[0].rstrip("%"))
    # RAM
    code, out, _ = adb_shell(serial, f"dumpsys meminfo {package}")
    if code == 0:
        for line in out.splitlines():
            if "TOTAL" in line and "PSS" in line:
                parts = line.split()
                for i, p in enumerate(parts):
                    if p == "PSS:" and i+1 < len(parts):
                        metrics["ram_peak_kb"] = int(parts[i+1])
                        metrics["ram_peak_mb"] = metrics["ram_peak_kb"] // 1024
    # Battery
    code, out, _ = adb_shell(serial, "dumpsys batterystats --charged")
    if code == 0:
        # Parse battery level from output
        pass
    # Thermal (best effort)
    code, out, _ = adb_shell(serial, "cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null")
    if code == 0 and out.strip().isdigit():
        metrics["thermal_c"] = int(out.strip()) // 1000
    return metrics

def send_kill_signal(serial: str, package: str = "com.wasl.transport") -> bool:
    """Send SIGUSR1 to WASL process."""
    code, out, _ = adb_shell(serial, f"pidof {package}")
    if code != 0 or not out.strip():
        return False
    pid = out.strip().split()[0]
    code, _, _ = adb_shell(serial, f"kill -USR1 {pid}")
    return code == 0
```

---

## 4. Security Considerations

- **ADB authentication:** Requires authorized ADB connection (user must approve on device)
- **Permission grants:** Only minimum required for A17 transport + mDNS + quick share
- **Keystore identity:** Ed25519 private key never leaves Android Keystore (hardware-backed)
- **No root required:** All operations via standard ADB shell (no `su`)
- **Temporary wake lock:** Only held during measurement, released immediately after
- **Data collection:** Only performance metrics, no user data or content

---

## 5. Disk Gate Compliance

- Zero Python dependencies (stdlib only: `subprocess`, `json`, `pathlib`, `dataclasses`)
- ADB is system tool, not Python dependency
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create `core/p2e_android.py` shared Android logic
2. Create `scripts/p2e_provision.py` (device verification, APK install, permissions, identity, mDNS)
3. Create `scripts/p2e_measure.py` (wake lock, metrics, M2 kill, TMH invocation)
4. Create `scripts/p2e_campaign.py` (multi-cell orchestration, parallel, progress, failure handling)
5. Create `scripts/p2e_summary.py` (median report)
6. Write 4 SIMULATION test files (mock ADB)
7. Test SIMULATION mode end-to-end
8. **Physical test:** Requires 3 Android 17+ devices (Pixel 8, Galaxy S24×2, Xiaomi 14)
9. Measure disk before/after
10. Report: `cycle:WASLExec:completed:p2e-physical-android`

**Physical Verification Requirements:**
- 3 physical Android devices matching P2-A matrix (A1, A2×2, A3)
- ADB access authorized on all devices
- Signed WASL APK from Android App Build batch
- Secondary device/host for peer pairing (can be desktop cell D1/D2)
- Network: LAN for baseline, separate networks for M2/M4 scenarios
- All cells remain `NOT VERIFIED` until 12 runs each validated

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:p2e-physical-android-spec-delivered
```

---

*Generated by continuous improvement policy cycle 18 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*