# NEXT_BATCH_PHYSICAL_DEVICE_PROVISIONING_SPEC

**Project:** WASL
**Batch:** Physical Device Provisioning & ADB Test Harness — Automates Android/Device Setup for P2-A/P2E Measurement Cells
**Phase Gate:** Enables physical P2-A cells (A1/A2/A3) and P2E campaign to run on real hardware
**Priority:** HIGH — unblocks P2-A MEASURED cells and P2-B transport decision
**Dependencies:** A17 Android 17 Transport (Nearby/Wi-Fi Direct), P2A-Auto Measurement Automation, PH3 Physical Campaign, android-device skill capabilities
**Disk Gate:** Light work only (stdlib + adb shell commands)

---

## 1. Problem Statement

**Current State:**
- P2-A lab measurement matrix defined (`PHASE2_LAB_MEASUREMENT_MATRIX.md`): A1 Pixel 8, A2 Galaxy S24×2 battery, A3 Xiaomi 14, D1 Windows 11, D2 Ubuntu 24.04
- P2A-Auto Measurement Automation spec delivered — orchestrates enrollment, runs, filing
- PH3 Physical Campaign spec delivered — discovers devices (ADB/SSH/WinRM), enrolls cells, runs matrix
- A17 Android 17 Transport spec delivered — Nearby Connections + Wi-Fi Direct for Android 17+
- **Missing:** Automated device provisioning that:
  - Detects connected Android devices via ADB
  - Verifies Android version, OEM, architecture, root/Shizuku status
  - Installs WASL APK (debug/release) with correct permissions
  - Configures `ACCESS_LOCAL_NETWORK`, `NEARBY_WIFI_DEVICES`, `BLUETOOTH_*` permissions
  - Elevates to Shizuku for privileged operations (tcpdump, network config)
  - Runs pre-flight checks (battery, thermal, storage, network)
  - Executes measurement harness (`wasl measure run`) on device
  - Collects logs, pcaps, MeasureRecord artifacts
  - Handles device disconnect/reconnect gracefully
  - SIMULATION mode for CI without physical devices

**Required State:** Physical Device Provisioning that:
- `provision.py` — main entry point, discovers devices, provisions per cell template
- `adb_manager.py` — ADB operations (install, shell, forward, pull, logcat)
- `shizuku.py` — Shizuku elevation, privileged command execution
- `device_profiler.py` — profiles device (model, SDK, arch, caps, battery, thermal)
- `permission_manager.py` — grants/verifies Android 17+ permissions
- `apk_installer.py` — installs WASL APK (debug/release), handles splits
- `preflight.py` — battery≥80%, thermal normal, storage≥1GB, network reachable
- `measurement_runner_device.py` — runs `wasl measure run` on device, collects artifacts
- `artifact_collector.py` — pulls pcaps, logs, MeasureRecord JSON from device
- `device_pool.py` — manages multiple devices, assigns to cells, handles failures
- SIMULATION: mock ADB, mock device profiles, synthetic artifacts
- CLI: `wasl device provision/discover/profile/run/collect/status`

---

## 2. Acceptance Criteria (Literal, Testable)

### PDP-1 Device Discovery & Profiling
- [ ] **PDP-1.1** `provisioning/device_profiler.py` — `DeviceProfiler`:
  ```python
  class DeviceProfiler:
      async def profile(self, serial: str) -> DeviceProfile:
          \"\"\"Return DeviceProfile for ADB serial.\"\"\"
          # adb shell getprop (ro.product.model, ro.build.version.sdk, ro.product.cpu.abi)
          # adb shell dumpsys battery (level, temperature, health)
          # adb shell df /data (available space)
          # adb shell pm list packages | grep wasl
          # adb shell shizuku --version (if available)
          # Returns: DeviceProfile(model, sdk_int, arch, battery_pct, temp_c, storage_gb, has_shizuku, wasl_installed, wasl_version, transport_caps[])
  ```
- [ ] **PDP-1.2** Transport caps detection: `mdns`, `nearby`, `wifi_direct`, `ble`, `tcp`, `quic`
- [ ] **PDP-1.3** Shizuku detection: version, elevated status, available commands
- [ ] **PDP-1.4** Tests: Profile known device (OnePlus CPH2585, SDK 34), mock device in SIM

### PDP-2 ADB Manager & Shizuku Elevation
- [ ] **PDP-2.1** `provisioning/adb_manager.py` — `ADBManager`:
  ```python
  class ADBManager:
      async def install_apk(self, serial: str, apk_path: str, flags: list[str] = ["-r", "-g"]) -> bool:
          \"\"\"Install APK with -r (replace) -g (grant permissions).\"\"\"
      async def shell(self, serial: str, cmd: str, timeout: float = 30.0) -> ShellResult:
          \"\"\"Execute shell command, return stdout/stderr/exit_code.\"\"\"
      async def forward(self, serial: str, local: str, remote: str) -> bool:
          \"\"\"adb forward tcp:local tcp:remote.\"\"\"
      async def pull(self, serial: str, remote: str, local: str) -> bool:
          \"\"\"Pull file from device.\"\"\"
      async def push(self, serial: str, local: str, remote: str) -> bool:
          \"\"\"Push file to device.\"\"\"
      async def logcat(self, serial: str, filters: list[str] = ["*:W"]) -> AsyncIterator[str]:
          \"\"\"Stream logcat lines.\"\"\"
  ```
- [ ] **PDP-2.2** `provisioning/shizuku.py` — `ShizukuManager`:
  ```python
  class ShizukuManager:
      async def is_available(self, serial: str) -> bool:
          \"\"\"Check if Shizuku is installed and running.\"\"\"
      async def elevate(self, serial: str) -> bool:
          \"\"\"Request elevation via Shizuku (starts shizuku server).\"\"\"
      async def exec_su(self, serial: str, cmd: str) -> ShellResult:
          \"\"\"Execute command with Shizuku privileges (tcpdump, ip, iptables).\"\"\"
      async def start_tcpdump(self, serial: str, iface: str, output: str, filter: str = "") -> int:
          \"\"\"Start tcpdump via Shizuku, return PID.\"\"\"
      async def stop_tcpdump(self, serial: str, pid: int) -> bool:
          \"\"\"Stop tcpdump process.\"\"\"
  ```
- [ ] **PDP-2.3** Shizuku commands: `tcpdump`, `ip`, `iptables`, `dumpsys`, `settings`
- [ ] **PDP-2.4** Tests: ADB install/shell/forward/pull/push, Shizuku elevation, tcpdump start/stop

### PDP-3 Permission Management (Android 17+)
- [ ] **PDP-3.1** `provisioning/permission_manager.py` — `PermissionManager`:
  ```python
  class PermissionManager:
      REQUIRED_PERMISSIONS = [
          "android.permission.ACCESS_LOCAL_NETWORK",      # SDK 37+ mandatory for mDNS/raw sockets
          "android.permission.NEARBY_WIFI_DEVICES",       # Nearby Connections
          "android.permission.BLUETOOTH_CONNECT",         # BLE/Wi-Fi Direct
          "android.permission.BLUETOOTH_SCAN",
          "android.permission.BLUETOOTH_ADVERTISE",
          "android.permission.CHANGE_WIFI_STATE",         # Wi-Fi Direct
          "android.permission.ACCESS_WIFI_STATE",
          "android.permission.INTERNET",
          "android.permission.FOREGROUND_SERVICE",
          "android.permission.FOREGROUND_SERVICE_DATA_SYNC",
      ]
      async def grant_all(self, serial: str) -> PermissionResult:
          \"\"\"Grant all required permissions via adb shell pm grant.\"\"\"
      async def verify_all(self, serial: str) -> PermissionResult:
          \"\"\"Verify all permissions granted.\"\"\"
      async def grant_special(self, serial: str, perm: str) -> bool:
          \"\"\"Grant special permissions (e.g., MANAGE_EXTERNAL_STORAGE).\"\"\"
  ```
- [ ] **PDP-3.2** Handles SDK 37+ `ACCESS_LOCAL_NETWORK` (mandatory for local network access)
- [ ] **PDP-3.3** Handles Nearby Connections permissions (Google Play Services dependent)
- [ ] **PDP-3.4** Tests: Permission grant/verify for SDK 34 and 37+ mock devices

### PDP-4 APK Installation & Verification
- [ ] **PDP-4.1** `provisioning/apk_installer.py` — `APKInstaller`:
  ```python
  class APKInstaller:
      async def install(self, serial: str, apk_path: str, variant: str = "debug") -> InstallResult:
          \"\"\"Install APK, verify signature, launch once.\"\"\"
          # adb install -r -g
          # Verify package signature matches expected
          # Launch main activity, verify no crash
          # Return InstallResult(success, version_code, version_name, signature_hash)
      async def uninstall(self, serial: str, package: str = "com.wasl") -> bool:
          \"\"\"Uninstall WASL package.\"\"\"
      async def get_version(self, serial: str) -> Optional[str]:
          \"\"\"Get installed version name.\"\"\"
  ```
- [ ] **PDP-4.2** Supports APK splits (base + config.arch + config.locale)
- [ ] **PDP-4.3** Signature verification against expected release/debug keystore
- [ ] **PDP-4.4** Tests: Install debug/release APK, verify signature, version extraction

### PDP-5 Pre-Flight Checks
- [ ] **PDP-5.1** `provisioning/preflight.py` — `PreflightCheck`:
  ```python
  class PreflightCheck:
      MIN_BATTERY_PCT = 80
      MAX_TEMP_C = 40
      MIN_STORAGE_GB = 1.0
      REQUIRED_NETWORK = ["wifi", "mobile"]  # at least one
      
      async def check(self, serial: str, profile: DeviceProfile) -> PreflightResult:
          \"\"\"Run all pre-flight checks.\"\"\"
          # Battery ≥ 80%
          # Temperature ≤ 40°C
          # Storage ≥ 1 GB free
          # Network: Wi-Fi connected OR mobile data
          # Shizuku available (for privileged measurements)
          # WASL installed and version matches expected
          # Returns PreflightResult(passed, failures[], warnings[])
  ```
- [ ] **PDP-5.2** Blocks measurement run if critical checks fail
- [ ] **PDP-5.3** Tests: Pass/fail scenarios for each check

### PDP-6 Device-Side Measurement Runner
- [ ] **PDP-6.1** `provisioning/measurement_runner_device.py` — `DeviceMeasurementRunner`:
  ```python
  class DeviceMeasurementRunner:
      async def run_measurement(self, serial: str, scenario: str, candidate: str, run_id: int) -> MeasurementResult:
          \"\"\"Execute single measurement on device.\"\"\"
          # 1. Start tcpdump via Shizuku (both ends if possible)
          # 2. Run: adb shell am start-foreground-service -n com.wasl/.MeasureService --es scenario $scenario --es candidate $candidate --ei run_id $run_id
          # 3. Wait for completion (max 120s per measurement)
          # 4. Stop tcpdump
          # 5. Pull MeasureRecord JSON + pcap from device
          # 6. Return MeasurementResult(latency_ms, throughput_mbps, handshake_ms, cpu_pct, mem_mb, battery_delta, pcap_path, record_path)
  ```
- [ ] **PDP-6.2** Uses `wasl measure run` CLI on device (via foreground service)
- [ ] **PDP-6.3** Captures dual pcaps (device + peer) via Shizuku tcpdump
- [ ] **PDP-6.4** Collects: latency, throughput, handshake_time, cpu%, memory, battery_delta
- [ ] **PDP-6.5** Tests: Mock measurement run in SIM, artifact collection

### PDP-7 Artifact Collection & Filing
- [ ] **PDP-7.1** `provisioning/artifact_collector.py` — `ArtifactCollector`:
  ```python
  class ArtifactCollector:
      async def collect(self, serial: str, run_id: int, cell_id: str) -> ArtifactBundle:
          \"\"\"Pull all artifacts for a measurement run.\"\"\"
          # adb pull /sdcard/wasl/measurements/run_<id>/measure_record.json
          # adb pull /sdcard/wasl/measurements/run_<id>/device.pcap
          # adb pull /sdcard/wasl/logs/measure_<id>.log
          # Verify MeasureRecord against RA-3 schema
          # Return ArtifactBundle(record, pcap_path, log_path, verified)
  ```
- [ ] **PDP-7.2** Verifies MeasureRecord using RA-3 validator (`core/measure_record.py`)
- [ ] **PDP-7.3** Files artifacts per `PHASE2_MEASUREMENT_RUNBOOK.md` naming convention
- [ ] **PDP-7.4** Tests: Collection, verification, filing structure

### PDP-8 Device Pool & Cell Assignment
- [ ] **PDP-8.1** `provisioning/device_pool.py` — `DevicePool`:
  ```python
  class DevicePool:
      def __init__(self, config: ProvisioningConfig):
          self.config = config
          self.devices: dict[str, DeviceState] = {}
      
      async def discover(self) -> list[DeviceProfile]:
          \"\"\"Discover all connected ADB devices, profile each.\"\"\"
      
      def assign_to_cell(self, cell_id: str, template: LabEnrollmentTemplate) -> Optional[str]:
          \"\"\"Assign best-matching device to cell (model, SDK, caps).\"\"\"
          # Match cell template (A1=Pixel 8, A2=Galaxy S24, A3=Xiaomi 14)
          # Prefer device with Shizuku, required transport caps
      
      async def run_cell(self, cell_id: str, serial: str, matrix: MeasurementMatrix) -> CellResult:
          \"\"\"Run full measurement matrix for a cell (M3→M1→M2→M4, 3 runs each).\"\"\"
  ```
- [ ] **PDP-8.2** Reads `lab-enrollment/` templates for cell requirements
- [ ] **PDP-8.3** Matches devices to cells by model, SDK, transport caps
- [ ] **PDP-8.4** Runs matrix M3→M1→M2→M4 (identity pinned first) per runbook
- [ ] **PDP-8.5** Tests: Device discovery, cell assignment, matrix execution order

### PDP-9 SIMULATION Mode (CI, <60s)
- [ ] **PDP-9.1** `--simulation` flag: No ADB, mock device profiles
- [ ] **PDP-9.2** Mock devices: A1 (Pixel 8, SDK 34), A2 (Galaxy S24, SDK 34), A3 (Xiaomi 14, SDK 34), D1 (Win11), D2 (Ubuntu)
- [ ] **PDP-9.3** Mock Shizuku: returns elevated, tcpdump returns synthetic pcap
- [ ] **PDP-9.4** Mock APK install: returns success, version match
- [ ] **PDP-9.5** Mock measurement: generates RA-3 MeasureRecord + empty pcap
- [ ] **PDP-9.6** Full flow: discover → profile → provision → preflight → run → collect → file
- [ ] **PDP-9.7** Tests: All PDP-1 through PDP-8 in SIMULATION

### PDP-10 CLI & Integration
- [ ] **PDP-10.1** `cli/device.py` — CLI commands:
  ```bash
  wasl device discover                    # List ADB devices with profiles
  wasl device profile <serial>            # Detailed profile
  wasl device provision <serial> [--apk]  # Full provision (permissions, APK, preflight)
  wasl device run <serial> --scenario --candidate --run-id  # Single measurement
  wasl device collect <serial> --run-id   # Pull artifacts
  wasl device cell run <cell-id>          # Run full cell matrix
  wasl device pool status                 # Pool status, assignments
  wasl device simulate                    # Run SIMULATION flow
  ```
- [ ] **PDP-10.2** Integrates with P2A-Auto orchestrator (`p2a_auto/orchestrator.py`)
- [ ] **PDP-10.3** Integrates with PH3 campaign (`physical_campaign.py`)
- [ ] **PDP-10.4** Tests: All CLI commands in SIMULATION

### PDP-11 Gates
- [ ] **PDP-11.1** Device discovery: **IMPLEMENTED** (ADB, profiles model/SDK/caps)
- [ ] **PDP-11.2** ADB manager: **IMPLEMENTED** (install, shell, forward, pull, push, logcat)
- [ ] **PDP-11.3** Shizuku: **IMPLEMENTED** (elevate, su exec, tcpdump start/stop)
- [ ] **PDP-11.4** Permissions: **IMPLEMENTED** (Android 17+ ACCESS_LOCAL_NETWORK, Nearby, BT, Wi-Fi Direct)
- [ ] **PDP-11.5** APK install: **IMPLEMENTED** (signature verify, version, splits)
- [ ] **PDP-11.6** Pre-flight: **IMPLEMENTED** (battery≥80%, temp≤40°C, storage≥1GB, network, Shizuku, version)
- [ ] **PDP-11.7** Device measurement: **IMPLEMENTED** (foreground service, dual pcap, metrics)
- [ ] **PDP-11.8** Artifacts: **IMPLEMENTED** (pull, RA-3 verify, runbook filing)
- [ ] **PDP-11.9** Device pool: **IMPLEMENTED** (discover, assign to cell, run matrix M3→M1→M2→M4)
- [ ] **PDP-11.10** SIMULATION: **ALL PASSING** (<60s)
- [ ] **PDP-11.11** CLI: **IMPLEMENTED** (discover/profile/provision/run/collect/cell/pool/simulate)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `provisioning/device_profiler.py` | **CREATE** | Device profiling via ADB |
| `provisioning/adb_manager.py` | **CREATE** | ADB operations wrapper |
| `provisioning/shizuku.py` | **CREATE** | Shizuku elevation & privileged cmds |
| `provisioning/permission_manager.py` | **CREATE** | Android 17+ permission grants |
| `provisioning/apk_installer.py` | **CREATE** | APK install/verify |
| `provisioning/preflight.py` | **CREATE** | Pre-flight checks |
| `provisioning/measurement_runner_device.py` | **CREATE** | Device-side measurement execution |
| `provisioning/artifact_collector.py` | **CREATE** | Artifact pull & verification |
| `provisioning/device_pool.py` | **CREATE** | Device pool & cell assignment |
| `provisioning/config.py` | **CREATE** | Configuration schema |
| `provisioning/main.py` | **CREATE** | Entry point |
| `cli/device.py` | **CREATE** | CLI commands |
| `tests/test_provisioning_profiler.py` | **CREATE** | Profiler tests |
| `tests/test_provisioning_adb.py` | **CREATE** | ADB manager tests |
| `tests/test_provisioning_shizuku.py` | **CREATE** | Shizuku tests |
| `tests/test_provisioning_permissions.py` | **CREATE** | Permission tests |
| `tests/test_provisioning_apk.py` | **CREATE** | APK install tests |
| `tests/test_provisioning_preflight.py` | **CREATE** | Preflight tests |
| `tests/test_provisioning_runner.py` | **CREATE** | Measurement runner tests |
| `tests/test_provisioning_artifacts.py` | **CREATE** | Artifact collection tests |
| `tests/test_provisioning_pool.py` | **CREATE** | Device pool tests |
| `tests/test_provisioning_integration.py` | **CREATE** | Full SIMULATION flow |

### Config Keys
```python
PROVISIONING_DEFAULTS = {
    "provisioning.apk_path": "",  # Path to WASL APK (debug/release)
    "provisioning.package_name": "com.wasl",
    "provisioning.signature_hash": "",  # Expected APK signature SHA256
    "provisioning.min_battery_pct": 80,
    "provisioning.max_temp_c": 40,
    "provisioning.min_storage_gb": 1.0,
    "provisioning.measurement_timeout_s": 120,
    "provisioning.artifact_dir": "/sdcard/wasl/measurements",
    "provisioning.log_dir": "/sdcard/wasl/logs",
    "provisioning.shizuku_package": "moe.shizuku.privileged.api",
    "provisioning.simulation": False,
}
```

### Lab Enrollment Template Matching
```python
# Reads from lab-enrollment/LAB-AND-01.md etc.
# Cell A1: model="Pixel 8", sdk_min=34, caps=["nearby", "wifi_direct", "mdns", "tcp"]
# Cell A2: model="Galaxy S24", sdk_min=34, caps=["nearby", "wifi_direct", "mdns", "tcp"], battery_states=["charging", "discharging"]
# Cell A3: model="Xiaomi 14", sdk_min=34, caps=["nearby", "wifi_direct", "mdns", "tcp"]
```

---

## 4. Security Considerations

- **ADB authentication:** Requires authorized ADB connection (user confirmed on device)
- **Shizuku elevation:** User must grant Shizuku root/ADB permissions on device
- **APK signature verification:** Verifies against expected hash before install
- **No credentials stored:** No passwords, tokens, or keys in provisioning config
- **Artifact handling:** pcaps may contain traffic — stored locally, not uploaded
- **SIMULATION:** Zero device access, fully self-contained

---

## 5. Disk Gate Compliance

- Dependencies: stdlib only (`asyncio`, `subprocess`, `json`, `pathlib`, `dataclasses`)
- Zero new Python dependencies
- APK file: ~10-50 MB (external, not in repo)
- pcaps: ~1-10 MB per measurement (temporary, cleaned after filing)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create 11 provisioning modules (profiler, adb, shizuku, permissions, apk, preflight, runner, artifacts, pool, config, main)
2. Create CLI commands (`cli/device.py`)
3. Write 11 SIMULATION test files
4. Run full SIMULATION: discover → profile → provision → preflight → run → collect → file
5. Verify Shizuku elevation, Android 17+ permissions, APK signature, preflight gates, artifact verification
6. Measure disk before/after
7. Report: `cycle:WASLExec:completed:physical-device-provisioning`

**Verification:**
- All PDP-1 through PDP-10 acceptance criteria literally verified
- Device discovery profiles OnePlus CPH2585 (SDK 34) correctly
- ADB install/shell/forward/pull/push/logcat all functional
- Shizuku elevation works, tcpdump start/stop via su
- Android 17+ permissions granted: ACCESS_LOCAL_NETWORK, NEARBY_WIFI_DEVICES, BT*, Wi-Fi Direct
- APK signature verified, version extracted
- Preflight blocks on battery<80%, temp>40°C, storage<1GB, no network, no Shizuku
- Device measurement runs foreground service, collects metrics, dual pcap
- Artifacts pulled, MeasureRecord verified against RA-3 schema, filed per runbook
- Device pool assigns devices to A1/A2/A3 cells by model/caps
- Matrix runs M3→M1→M2→M4 (3 runs each, identity pinned first)
- SIMULATION completes in <60s with mock devices
- All CLI commands functional

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:26:26:physical-device-provisioning-spec-delivered
```

---

*Generated by continuous improvement policy cycle 28 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*