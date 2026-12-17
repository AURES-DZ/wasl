# NEXT_BATCH_TRANSPORT_MEASUREMENT_HARNESS_SPEC

**Project:** WASL
**Batch:** Transport Measurement Harness (P2-A Measurement Execution)
**Phase Gate:** Enables actual P2-A cell measurements (M1..M4 scenarios) — required before P2-B decision
**Priority:** HIGH — unblocks P2-A physical measurements, feeds RA-3 unified measure records
**Dependencies:** F3 keystores (identity), F2/F2b mDNS (discovery), transport layer (mTLS/TCP), RA-3 measure record unification
**Disk Gate:** Light work only (stdlib, no downloads)

---

## 1. Problem Statement

**Current State:** 
- P2-A lab matrix defined (`PHASE2_LAB_MEASUREMENT_MATRIX.md`: cells A1/A2/A3/D1/D2, scenarios M1..M4)
- Measure record infrastructure exists: `scripts/p2a_record.py` (CLI), `core/daemon.py` handler, RA-3 unification spec
- Transport layer: mTLS/TCP baseline + QUIC shells (deferred)
- Discovery: mDNS query (F2) + advertisement (F2b spec)
- **Missing:** Actual measurement harness that runs transfer scenarios and produces measure records

**Required State:** Measurement harness that:
- Runs on physical devices (Android via A17, Windows/Linux native)
- Executes M1..M4 scenarios over mTLS/TCP (baseline) and candidate transports (behind flag)
- Produces measure records compliant with RA-3 unified validation
- Integrates with daemon for counter merging (`scripts/p2a_record.py` → `core/daemon.py` → store)
- Works in SIMULATION mode for CI (stdlib mock transport)
- Honest about `NOT VERIFIED` until physical cells measured

---

## 2. Acceptance Criteria (Literal, Testable)

### TMH-1 Measurement Scenarios (per Matrix)
- [ ] **TMH-1.1** M1 (Baseline Transfer): 100 MiB file, single run, measures:
  - `duration_s`, `bytes_total`, `segments_sent_total`, `segments_verified`, `resent_verified`
  - `discovery_s`, `resume_first_chunk_s`, `resume_complete_s`
  - `cpu_pct`, `cpu_source`, `ram_peak`, `ram_source` (RA-3 completeness)
- [ ] **TMH-1.2** M2 (Kill/Resume): 1 GiB file, kill at ~50%, resume, measures:
  - All M1 fields + `kill_proof{done_bytes_at_kill, total_bytes}` (RA-3 M2 gate: int, done<total)
- [ ] **TMH-1.3** M3 (Baseline Re-run): Same as M1, repeated for median (3 runs)
- [ ] **TMH-1.4** M4 (Concurrent): 2× 100 MiB parallel, measures aggregate + per-stream

### TMH-2 Harness Architecture
- [ ] **TMH-2.1** `core/measurement_harness.py` — main entry point:
  ```python
  class MeasurementHarness:
      def __init__(self, cell_id: str, scenario: str, run: int, candidate: str, settings: Settings)
      async def run() -> MeasureRecord  # Returns validated record
      async def _run_m1() -> dict
      async def _run_m2() -> dict
      async def _run_m3() -> dict
      async def _run_m4() -> dict
  ```
- [ ] **TMH-2.2** Scenario runner uses existing transport/discovery:
  - Discovers peer via mDNS (F2/F2b) or LAN scan
  - Connects via mTLS/TCP (baseline) or candidate (quinn/iroh behind `measure_candidate` flag)
  - Transfers test payload (generated, not real files)
  - Collects metrics via `psutil` (stdlib fallback) or platform APIs

### TMH-3 Metrics Collection (stdlib + optional psutil)
- [ ] **TMH-3.1** Time: `time.perf_counter()` for durations
- [ ] **TMH-3.2** Bytes: Count segments sent/verified/resent at transport layer
- [ ] **TMH-3.3** Discovery: Wall time from query start to peer address resolved
- [ ] **TMH-3.4** Resume: Time from kill to first chunk / complete
- [ ] **TMH-3.5** CPU/RAM (M1/M4): 
  - Primary: `psutil.Process().cpu_percent()` / `memory_info().rss` (if psutil available)
  - Fallback: `/proc/self/stat` (Linux), `GetProcessMemoryInfo` (Windows), `ActivityManager` (Android)
  - Record `cpu_source`/`ram_source` = `"psutil"` | `"procfs"` | `"windows"` | `"android"` | `"estimate"`
- [ ] **TMH-3.6** Battery/Temp (Android): `BatteryManager` / `ThermalManager` via A17 transport
- [ ] **TMH-3.7** Kill proof (M2): Inject `SIGUSR1` / `KeyboardInterrupt` at 50% bytes, capture state

### TMH-4 Record Production & Validation
- [ ] **TMH-4.1** Produces record dict with all RA-3 fields
- [ ] **TMH-4.2** Calls `core.measure_record.validate_measure_record()` before output
- [ ] **TMH-4.3** On validation failure → logs error, returns `{"ok": False, "error": ..., "field": ...}`
- [ ] **TMH-4.4** On success → returns record for CLI/daemon to apply defaults + merge counters

### TMH-5 CLI Integration
- [ ] **TMH-5.1** `wasl measure run --cell A1 --scenario M1 --run 1 --candidate mtls-tcp`
- [ ] **TMH-5.2** Outputs JSON to stdout (validated record) or `--out file.json`
- [ ] **TMH-5.3** `--db path --job-id N` merges daemon counters via `scripts/p2a_record.py`
- [ ] **TMH-5.4** `--simulation` flag: uses mock transport, no network, instant completion

### TMH-6 Daemon Integration (Control Plane)
- [ ] **TMH-6.1** Daemon command `measure_start` → spawns harness, returns job_id
- [ ] **TMH-6.2** Daemon command `measure_status` → returns progress
- [ ] **TMH-6.3** Daemon command `measure_record` → merges counters, validates, stores (existing)
- [ ] **TMH-6.4** Job tracked in store with status: `running` | `completed` | `failed`

### TMH-7 SIMULATION Mode (CI)
- [ ] **TMH-7.1** Mock transport: instant connect, deterministic byte counts, no network
- [ ] **TMH-7.2** Mock discovery: returns localhost peer instantly
- [ ] **TMH-7.3** Mock metrics: fixed values, `cpu_source="simulation"`, `ram_source="simulation"`
- [ ] **TMH-7.4** All SIMULATION tests <5s, stdlib only, zero deps

### TMH-8 Tests (SIMULATION, stdlib, <5s)
- [ ] **TMH-8.1** `tests/test_measurement_harness.py`:
  - M1/M2/M3/M4 scenarios produce valid records (RA-3 validation passes)
  - M2 kill_proof: done_bytes < total_bytes, both int
  - M1/M4: cpu_pct, cpu_source, ram_peak, ram_source present
  - SIMULATION mode: all scenarios complete, deterministic output
  - Invalid scenario/candidate/run → proper error
- [ ] **TMH-8.2** Cross-test with `test_measure_record_shared.py`: same record passes both validations
- [ ] **TMH-8.3** CLI test: `wasl measure run --simulation` → valid JSON output

### TMH-9 Gates (Unchanged)
- [ ] Central conformance / live transport: `NOT VERIFIED`
- [ ] P2-A physical cells: `NOT VERIFIED` (this harness enables them)
- [ ] Android: `NOT VERIFIED`
- [ ] P2-B: Deferred

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `core/measurement_harness.py` | **CREATE** | Main harness with scenario runners |
| `core/measurement_mock.py` | **CREATE** | SIMULATION mock transport/discovery/metrics |
| `core/cli.py` | **MODIFY** | Add `measure run` command |
| `core/daemon.py` | **MODIFY** | Add `measure_start`, `measure_status` commands |
| `scripts/p2a_record.py` | **MODIFY** | Import harness for `--simulation` or use for counter merge |
| `tests/test_measurement_harness.py` | **CREATE** | SIMULATION tests |

### Harness Structure
```python
# core/measurement_harness.py
from __future__ import annotations
import asyncio
import time
import uuid
from dataclasses import dataclass
from typing import Optional

from .measure_record import validate_measure_record, apply_measure_defaults
from .transport import TransportFactory
from .discovery import DiscoveryManager
from .store import Settings

@dataclass
class MeasureConfig:
    cell: str
    scenario: str  # M1, M2, M3, M4
    run: int       # 1, 2, 3
    candidate: str # off, mtls-tcp, quinn, iroh
    simulation: bool = False

class MeasurementHarness:
    def __init__(self, config: MeasureConfig, settings: Settings):
        self.config = config
        self.settings = settings
        self.transport_factory = TransportFactory(settings)
        self.discovery = DiscoveryManager(settings)
        self.job_id = str(uuid.uuid4())[:8]
    
    async def run(self) -> dict:
        if self.config.simulation:
            from .measurement_mock import MockHarness
            return await MockHarness(self.config).run()
        
        # Discover peer
        peer = await self.discovery.find_peer(self.config.cell)
        
        # Create transport
        transport = self.transport_factory.create(self.config.candidate)
        
        # Run scenario
        if self.config.scenario == "M1":
            metrics = await self._run_m1(transport, peer)
        elif self.config.scenario == "M2":
            metrics = await self._run_m2(transport, peer)
        elif self.config.scenario == "M3":
            metrics = await self._run_m3(transport, peer)
        elif self.config.scenario == "M4":
            metrics = await self._run_m4(transport, peer)
        else:
            raise ValueError(f"Unknown scenario: {self.config.scenario}")
        
        # Build record
        record = self._build_record(metrics)
        
        # Validate via RA-3 shared module
        ok, err, field = validate_measure_record(record)
        if not ok:
            return {"ok": False, "error": err, "field": field}
        
        return {"ok": True, "measure_record": record}
    
    def _build_record(self, metrics: dict) -> dict:
        return {
            "cell": self.config.cell,
            "scenario": self.config.scenario,
            "run": self.config.run,
            "candidate": self.config.candidate,
            "wasl_commit": self._get_commit(),
            **metrics,
        }
```

### Mock Harness (SIMULATION)
```python
# core/measurement_mock.py
class MockHarness:
    SCENARIO_DEFAULTS = {
        "M1": {"duration_s": 2.5, "bytes_total": 104_857_600, "segments_sent_total": 1024,
               "segments_verified": 1024, "resent_verified": 0, "discovery_s": 0.1,
               "cpu_pct": 12.5, "cpu_source": "simulation", "ram_peak": 45_000_000,
               "ram_source": "simulation", "pct_start": 80, "pct_end": 79,
               "segment_delay_ms": 2},
        "M2": {"duration_s": 15.0, "bytes_total": 1_073_741_824, "segments_sent_total": 10240,
               "segments_verified": 10240, "resent_verified": 5, "discovery_s": 0.1,
               "kill_proof": {"done_bytes_at_kill": 536_870_912, "total_bytes": 1_073_741_824}},
        "M3": {"duration_s": 2.4, "bytes_total": 104_857_600, "segments_sent_total": 1024,
               "segments_verified": 1024, "resent_verified": 0, "discovery_s": 0.1},
        "M4": {"duration_s": 3.1, "bytes_total": 209_715_200, "segments_sent_total": 2048,
               "segments_verified": 2048, "resent_verified": 0, "discovery_s": 0.1,
               "cpu_pct": 22.0, "cpu_source": "simulation", "ram_peak": 68_000_000,
               "ram_source": "simulation"},
    }
    
    async def run(self) -> dict:
        await asyncio.sleep(0.01)  # Simulate work
        metrics = self.SCENARIO_DEFAULTS[self.config.scenario].copy()
        metrics["model"] = "SIMULATION"
        metrics["oem"] = "WASL"
        metrics["os_build"] = "sim"
        metrics["verdict"] = "NOT VERIFIED"
        metrics["reason"] = "simulation_mode"
        return {"ok": True, "measure_record": metrics}
```

---

## 4. Security Considerations

- **No secrets in metrics:** Only performance data, no keys, paths, or content
- **Kill injection:** Uses `SIGUSR1` (not SIGKILL) for clean state capture
- **Resource limits:** Harness respects `ulimit` / job object limits
- **Network exposure:** Uses existing mTLS/TCP transport (SEC-1/2 verified)

---

## 5. Disk Gate Compliance

- Zero downloads, zero new deps (stdlib + optional `psutil` for metrics)
- `psutil` is optional — fallback to platform-specific stdlib methods
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create `core/measurement_harness.py` with scenario runners
2. Create `core/measurement_mock.py` for SIMULATION mode
3. Add `measure run` command to `core/cli.py`
4. Add `measure_start`/`measure_status` to `core/daemon.py`
5. Wire into `scripts/p2a_record.py` for counter merge
6. Write `tests/test_measurement_harness.py` (SIMULATION)
7. Run full test suite (49+ new tests)
8. Measure disk before/after
9. Report: `cycle:WASLExec:completed:transport-measurement-harness`

**Blockers for Physical Verification:**
- Requires physical devices (P2-A cells A1/A2/A3/D1/D2)
- Requires F3 keystores (identity), F2/F2b (discovery), transport
- All physical cells remain `NOT VERIFIED` until measured

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:transport-measurement-harness-spec-delivered
```

---

*Generated by continuous improvement policy cycle 11 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*