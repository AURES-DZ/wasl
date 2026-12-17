# NEXT_BATCH_PHASE3_PHYSICAL_CAMPAIGN_SPEC

**Project:** WASL
**Batch:** Phase 3 Physical Campaign Execution — Orchestrates Real Device Measurements for P2E, P2D, P2B
**Phase Gate:** Executes physical measurement campaigns after PH2-IV GO decision; produces MEASURED cells for P2-B ADR
**Priority:** CRITICAL — unblocks P2-B transport decision (deferred since Phase 1)
**Dependencies:** PH2-IV GO certificate, all 20 Phase 2 specs IMPLEMENTED/TESTED/READY, physical device access (ADB/SSH/WinRM)
**Disk Gate:** Light orchestration only (stdlib + paramiko + adb-shell)

---

## 1. Problem Statement

**Current State:**
- PH2-IV Integration Validation delivers GO certificate for physical campaign
- All 20 Phase 2 component specs delivered and (will be) implemented
- P2-B transport decision **deferred since Phase 1** — requires MEASURED physical cells across:
  - Android: 3 cells (Pixel 8, Galaxy S24×2 battery states, Xiaomi 14 contrast)
  - Desktop: 2 cells (Windows 11, Ubuntu 24.04)
  - Network scenarios: LAN, two-network, UDP-blocked, CGNAT
- **Missing:** Campaign orchestrator that:
  - Provisions physical devices (Android via ADB/Shizuku, Desktop via SSH/WinRM)
  - Enrolls cells per `PHASE2_MEASUREMENT_RUNBOOK.md` (LAB-AND-01..06, LAB-DESK-01..02)
  - Executes measurement matrix M1..M5 per `PHASE2_MEASUREMENT_PROTOTYPE_SPEC.md`
  - Collects RA-3 validated records with tcpdump captures (CORE-7 evidence)
  - Computes medians, runs Mann-Whitney U tests, produces P2-B ADR update
  - Handles device failures, retries, partial results
  - All operations audited, reproducible, SIMULATION mode for CI

**Required State:** Physical campaign executor that:
- Reads PH2-IV GO certificate, validates prerequisites
- Discovers/enrolls physical devices (ADB for Android, SSH/WinRM for Desktop)
- Runs measurement campaigns per runbook (M3→M1→M2→M4 order, identity pinned first)
- Captures network traffic (tcpdump) for independent CORE-7 evidence
- Produces MEASURED records (not NOT VERIFIED) with raw data + medians
- Statistical analysis: IQR tables, Mann-Whitney U, PASS/FAIL/CONDITIONAL matrix
- Updates `PHASE2_TRANSPORT_ADR.md` with measured evidence
- Publishes P2-B decision with transport selection rationale
- SIMULATION mode: mocks device connections, produces synthetic MEASURED records for CI

---

## 2. Acceptance Criteria (Literal, Testable)

### PH3-1 Campaign Orchestrator Core
- [ ] **PH3-1.1** `scripts/physical_campaign.py` — main orchestrator:
  ```python
  class PhysicalCampaign:
      def __init__(self, config: CampaignConfig):
          self.config = config
          self.devices: dict[str, PhysicalDevice] = {}
          self.results: list[MeasureRecord] = []
      
      async def discover_devices(self) -> list[PhysicalDevice]:
          """Find Android (ADB) and Desktop (SSH/WinRM) devices."""
          # Android: `adb devices -l` → filter authorized, get props (model, SDK, battery)
          # Desktop: SSH/WinRM inventory from config hosts
          # Return PhysicalDevice with: id, type, model, os, transport_caps, enrollment_template
      
      async def enroll_cells(self, devices: list[PhysicalDevice]) -> list[CellEnrollment]:
          """Enroll each device per lab-enrollment/ templates."""
          # Match device to template (LAB-AND-01..06, LAB-DESK-01..02)
          # Run p2a_enroll.py with device-specific params
          # Verify enrollment: identity pinned, certs installed, transport candidates available
      
      async def run_measurements(self, enrollments: list[CellEnrollment]) -> list[MeasureRecord]:
          """Execute measurement matrix per runbook order: M3→M1→M2→M4."""
          # For each cell: run M3 (identity pinned), M1 (baseline), M2 (crypto), M4 (throughput)
          # For M5 (relay): requires P2F relay deployed
          # Each measurement: 3 runs, capture tcpdump, collect raw + median
          # Handle failures: retry once, mark partial, continue other cells
      
      async def analyze_results(self, records: list[MeasureRecord]) -> CampaignAnalysis:
          """Statistical analysis for P2-B ADR."""
          # Group by candidate (mtls-tcp, quinn, iroh, relay-tcp, relay-udp)
          # Group by scenario (LAN, two-network, UDP-blocked, CGNAT)
          # Compute: median, IQR, min, max per candidate/scenario
          # Mann-Whitney U test for pairwise candidate comparison
          # Decision matrix: PASS/FAIL/CONDITIONAL per P2B-1.1..1.5 criteria
      
      def generate_adr_update(self, analysis: CampaignAnalysis) -> str:
          """Produce updated PHASE2_TRANSPORT_ADR.md with measured evidence."""
          # Evidence tables with MEASURED values (not estimates)
          # Statistical test results
          # Final transport selection with rationale
          # Relay policy triad with measured defaults
  ```
- [ ] **PH3-1.2** `core/physical_device.py` — device abstraction:
  ```python
  @dataclass
  class PhysicalDevice:
      device_id: str
      device_type: Literal["android", "desktop"]
      model: str
      os_version: str
      transport_caps: list[str]  # ["mtls-tcp", "quinn", "iroh", "nearby", "wifi-direct"]
      enrollment_template: str   # "LAB-AND-01" etc.
      connection: DeviceConnection  # ADB or SSH/WinRM
  
  class DeviceConnection(ABC):
      @abstractmethod
      async def execute(self, cmd: str, timeout: float = 30.0) -> CommandResult: ...
      @abstractmethod
      async def push_file(self, local: Path, remote: Path) -> bool: ...
      @abstractmethod
      async def pull_file(self, remote: Path, local: Path) -> bool: ...
      @abstractmethod
      async def start_tcpdump(self, interface: str, output: Path) -> Process: ...
      @abstractmethod
      async def stop_tcpdump(self, process: Process) -> bool: ...
  ```
- [ ] **PH3-1.3** `core/adb_connection.py` — Android ADB/Shizuku connection:
  - `adb shell`, `adb push/pull`, `adb forward` for port forwarding
  - Shizuku elevation for privileged commands (tcpdump, network config)
  - Battery/thermal monitoring during runs
  - Handles device disconnect/reconnect
- [ ] **PH3-1.4** `core/ssh_connection.py` / `core/winrm_connection.py` — Desktop connections:
  - SSH with key auth, WinRM with cert auth
  - tcpdump/Windump capture
  - PowerShell/Bash command execution
- [ ] **PH3-1.5** Tests: Device discovery, enrollment, connection resilience, tcpdump capture

### PH3-2 Measurement Execution Engine
- [ ] **PH3-2.1** `core/measurement_runner.py` — executes single measurement:
  ```python
  async def run_measurement(cell: CellEnrollment, scenario: str, candidate: str, 
                           run_number: int) -> MeasureRecord:
      """Run one measurement, capture tcpdump, return RA-3 record."""
      # 1. Start tcpdump on both ends (if possible)
      # 2. Configure transport candidate (set measure_candidate flag)
      # 3. Run wasl measure run --scenario <scenario> --candidate <candidate>
      # 4. Collect: latency, throughput, handshake_time, cpu, memory, battery_delta
      # 5. Stop tcpdump, save .pcap
      # 6. Build MeasureRecord (RA-3 validated) with raw data + tcpdump path
  ```
- [ ] **PH3-2.2** Runbook compliance: M3→M1→M2→M4 order per cell, identity pinned first
- [ ] **PH3-2.3** 3 runs per measurement, median + raw stored
- [ ] **PH3-2.4** Failure handling: retry once, mark `partial=true`, continue
- [ ] **PH3-2.5** Tests: Measurement execution, tcpdump capture, RA-3 record validation, retry logic

### PH3-3 Statistical Analysis & P2-B ADR Generation
- [ ] **PH3-3.1** `core/campaign_analysis.py` — statistical analysis:
  ```python
  def analyze_campaign(records: list[MeasureRecord]) -> CampaignAnalysis:
      # Pivot: candidate × scenario → list of 3-run medians
      # Descriptive: median, IQR, min, max, n
      # Inferential: Mann-Whitney U (scipy.stats.mannwhitneyu) pairwise
      # Effect size: Cliff's delta
      # Decision: per P2B-1.1..1.5 literal criteria
  ```
- [ ] **PH3-3.2** `core/adr_generator.py` — updates `PHASE2_TRANSPORT_ADR.md`:
  - Replaces "NOT VERIFIED"/estimates with MEASURED tables
  - Adds statistical test results appendix
  - Decision section: selected transport + relay policy + rationale
  - Git commit with message: `feat: P2-B ADR update with MEASURED evidence from campaign <id>`
- [ ] **PH3-3.3** Tests: Analysis on synthetic data, ADR generation format, decision logic

### PH3-4 Campaign Config & CLI
- [ ] **PH3-4.1** `config/campaign.yaml` — campaign configuration:
  ```yaml
  campaign:
    id: "wasl-p2-campaign-20261217"
    ph2iv_certificate: "phase2_readiness_report.md"
    devices:
      android:
        - serial: "emulator-5554"  # or ADB serial
          template: "LAB-AND-01"   # Pixel 8
          shizuku: true
        - serial: "R5CR1234567"
          template: "LAB-AND-02"   # Galaxy S24 charged
          shizuku: true
        - serial: "R5CR7654321"
          template: "LAB-AND-03"   # Galaxy S24 low battery
          shizuku: true
        - serial: "R5CR1111111"
          template: "LAB-AND-04"   # Xiaomi 14
          shizuku: true
      desktop:
        - host: "192.168.1.100"
          user: "wasl"
          template: "LAB-DESK-01"  # Windows 11
          auth: "ssh_key"
        - host: "192.168.1.101"
          user: "wasl"
          template: "LAB-DESK-02"  # Ubuntu 24.04
          auth: "ssh_key"
    scenarios: ["LAN", "two-network", "UDP-blocked", "CGNAT"]
    candidates: ["mtls-tcp", "quinn", "iroh", "relay-tcp", "relay-udp"]
    relay_endpoint: "relay.wasl.local:4433"  # for M5
    output_dir: "measure_records/campaign-<id>"
    tcpdump: true
    simulation: false
  ```
- [ ] **PH3-4.2** `cli/campaign.py` — campaign commands:
  ```bash
  wasl campaign discover --config config/campaign.yaml
  wasl campaign enroll --config config/campaign.yaml
  wasl campaign run --config config/campaign.yaml [--cell <id>] [--scenario <s>]
  wasl campaign analyze --input measure_records/campaign-<id> --output PHASE2_TRANSPORT_ADR.md
  wasl campaign status --campaign-id <id>
  ```
- [ ] **PH3-4.3** Tests: Config parsing, CLI commands, dry-run mode

### PH3-5 SIMULATION Mode (CI, <180s)
- [ ] **PH3-5.1** `--simulation` flag: Mocks all device connections
- [ ] **PH3-5.2** Generates synthetic MEASURED records with realistic distributions
- [ ] **PH3-5.3** Produces mock tcpdump .pcap files (empty or minimal)
- [ ] **PH3-5.4** Runs full campaign flow: discover → enroll → measure → analyze → ADR
- [ ] **PH3-5.5** Validates PH2-IV GO certificate exists (or mocks it)
- [ ] **PH3-5.6** Tests: Full SIMULATION campaign, synthetic data quality, ADR output format

### PH3-6 Gates
- [ ] **PH3-6.1** Device discovery: **IMPLEMENTED** (ADB + SSH/WinRM)
- [ ] **PH3-6.2** Cell enrollment: **IMPLEMENTED** (per runbook templates)
- [ ] **PH3-6.3** Measurement execution: **IMPLEMENTED** (M3→M1→M2→M4, 3 runs, tcpdump)
- [ ] **PH3-6.4** Statistical analysis: **IMPLEMENTED** (median, IQR, Mann-Whitney U, Cliff's delta)
- [ ] **PH3-6.5** P2-B ADR update: **IMPLEMENTED** (MEASURED evidence, decision rationale)
- [ ] **PH3-6.6** SIMULATION campaign: **PASSING** (full flow, synthetic data)
- [ ] **PH3-6.7** Physical campaign: **READY** (awaits device provisioning)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `scripts/physical_campaign.py` | **CREATE** | Main orchestrator class |
| `core/physical_device.py` | **CREATE** | Device abstraction + connection interfaces |
| `core/adb_connection.py` | **CREATE** | Android ADB/Shizuku connection |
| `core/ssh_connection.py` | **CREATE** | Desktop SSH connection |
| `core/winrm_connection.py` | **CREATE** | Desktop WinRM connection |
| `core/measurement_runner.py` | **CREATE** | Single measurement execution |
| `core/campaign_analysis.py` | **CREATE** | Statistical analysis |
| `core/adr_generator.py` | **CREATE** | ADR markdown generation |
| `cli/campaign.py` | **CREATE** | Campaign CLI commands |
| `config/campaign.yaml.template` | **CREATE** | Template config |
| `tests/test_physical_campaign.py` | **CREATE** | Integration test (SIMULATION) |
| `tests/test_adb_connection.py` | **CREATE** | ADB connection tests |
| `tests/test_ssh_connection.py` | **CREATE** | SSH connection tests |
| `tests/test_measurement_runner.py` | **CREATE** | Measurement execution tests |
| `tests/test_campaign_analysis.py` | **CREATE** | Statistical analysis tests |
| `tests/test_adr_generator.py` | **CREATE** | ADR generation tests |
| `tests/test_campaign_cli.py` | **CREATE** | CLI tests |

### Dependencies
- `paramiko` (SSH) — stdlib alternative: `subprocess` + `ssh` command
- `python-winrm` (WinRM) — stdlib alternative: `subprocess` + `winrs`/`psexec`
- `scipy` (Mann-Whitney U) — stdlib alternative: implement MWU manually (small samples)
- `adb` CLI — system dependency, mocked in SIMULATION
- `tcpdump` / `Windump` — system dependency, mocked in SIMULATION
- **Policy:** Use stdlib + subprocess for connections; implement MWU manually to avoid scipy dep

### Campaign Config Keys (add to `core/settings.py`)
```python
PH3_DEFAULTS = {
    "campaign.tcpdump_enabled": True,
    "campaign.measurement_runs": 3,
    "campaign.retry_attempts": 1,
    "campaign.run_order": ["M3", "M1", "M2", "M4", "M5"],
    "campaign.tcpdump_interface_auto": True,
    "campaign.simulation_synthetic_data": True,
    "campaign.adb_timeout_s": 30.0,
    "campaign.ssh_timeout_s": 30.0,
}
```

---

## 4. Security Considerations

- **No secrets in config:** Campaign config references key paths, not keys themselves
- **ADB/SSH/WinRM:** Uses existing authenticated connections (user manages auth)
- **tcpdump:** Requires root/Administrator — documented prerequisite, not automatic
- **Device data:** Only collects measurement metrics, no personal data
- **ADR output:** Contains only aggregated statistics, no raw device identifiers
- **SIMULATION:** Zero external access, fully self-contained

---

## 5. Disk Gate Compliance

- New Python deps: `paramiko` (optional, subprocess fallback), `python-winrm` (optional), `scipy` (avoided — manual MWU)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor
- tcpdump captures: ~10-50 MB per measurement, cleaned after analysis (configurable retention)

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create 9 core modules (physical_device, adb_connection, ssh_connection, winrm_connection, measurement_runner, campaign_analysis, adr_generator, physical_campaign, campaign CLI)
2. Create campaign config template
3. Write 7 SIMULATION test files
4. Run full SIMULATION campaign (discover → enroll → measure → analyze → ADR)
5. Verify ADR output format matches `PHASE2_TRANSPORT_ADR.md` structure
6. Measure disk before/after
7. Report: `cycle:WASLExec:completed:phase3-physical-campaign`

**Verification:**
- All PH3-1 through PH3-5 acceptance criteria literally verified
- SIMULATION campaign completes end-to-end, produces valid ADR update
- ADR update replaces "NOT VERIFIED" with MEASURED tables + statistical tests
- Decision matrix follows P2B-1.1..1.5 literal criteria
- tcpdump capture attempted (mocked in SIMULATION)
- Physical campaign ready when devices provisioned

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:23:23:phase3-physical-campaign-spec-delivered
```

---

*Generated by continuous improvement policy cycle 25 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*