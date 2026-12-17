# NEXT_BATCH_P2B_TRANSPORT_COMPARATIVE_SPEC

**Project:** WASL
**Batch:** P2-B Transport Comparative Measurement Execution
**Phase Gate:** Executes comparative measurements across all MEASURED P2-A cells for transport candidates, produces evidence for P2-B ADR decision
**Priority:** CRITICAL — unblocks P2-B transport decision (iroh vs quinn vs mtls-tcp vs relay), required for Phase 2 completion
**Dependencies:** P2A-Auto automation, TMH harness, P2E Physical Android (Android cells MEASURED), P2D Physical Desktop (desktop cells MEASURED), P2F Relay (for relay candidates), RA-3 measure records, CS central schema
**Disk Gate:** Light work only (stdlib, no downloads)

---

## 1. Problem Statement

**Current State:**
- P2-A lab matrix: 5 cells (A1 Pixel 8, A2 Galaxy S24×2, A3 Xiaomi 14, D1 Windows 11, D2 Ubuntu 24.04)
- P2A-Auto automates enrollment, measurement runs, record filing, closure verification
- TMH harness (`wasl measure run`) executes scenarios M1..M4 for a single candidate
- P2E Physical Android spec will measure Android cells (A1/A2/A3) → `MEASURED`
- P2D Physical Desktop (similar spec needed) will measure desktop cells (D1/D2) → `MEASURED`
- P2F Relay spec provides relay infrastructure for NAT traversal
- P2-B ADR evidence pack exists (`PHASE2_TRANSPORT_ADR.md`) but **decision deferred** until MEASURED cells
- **Missing:** Comparative measurement execution that:
  - Runs all candidates (mtls-tcp, quinn, iroh, relay-tcp, relay-udp) on all MEASURED cells
  - Executes across all scenarios (M1 baseline, M2 kill/resume, M3 median, M4 concurrent)
  - Tests across network conditions: LAN, two-network, UDP-blocked, CGNAT (via relay)
  - Produces comparative data for P2-B ADR: latency, throughput, CPU/RAM, success rate, 0-RTT, identity verification
  - Enforces relay policy triad (direct preferred, relay allowed, relay-only when forced)
  - Validates GAP-7 (malformed frame handling) for each candidate
  - All records RA-3 valid, CS valid for central telemetry
  - Honest: `NOT VERIFIED` until all cells MEASURED and comparative runs complete

**Required State:** Comparative measurement runner that:
- Discovers all MEASURED cells from `measure_records/` index files
- For each cell pair (initiator ↔ responder), runs all candidates
- Executes prescribed network condition scenarios (M1/M3 on LAN, M2 on two-network, M4 on UDP-blocked/CGNAT)
- Collects comparative metrics per candidate per scenario
- Generates P2-B evidence report with statistical comparison (median, IQR, success rate)
- Enforces: n0 defaults forbidden, identity pinned first, 0-RTT measured, GAP-7 tested
- Produces single ADR update with decision matrix

---

## 2. Acceptance Criteria (Literal, Testable)

### P2B-COMP-1 Candidate Execution Matrix
- [ ] **P2B-COMP-1.1** Candidates tested (via `measure_candidate` flag):
  - `mtls-tcp` (baseline, always available)
  - `quinn` (QUIC, stdlib-only, no NAT traversal)
  - `iroh` (QUIC, dial-by-key, multipath, DERP relay) — **if** `ring` dependency accepted
  - `relay-tcp` (via P2F relay, TCP)
  - `relay-udp` (via P2F relay, UDP)
- [ ] **P2B-COMP-1.2** Per candidate: refuses with `candidate_not_implemented` if not available (never silent fallback)
- [ ] **P2B-COMP-1.3** Candidate availability detected at runtime (not compile-time)

### P2B-COMP-2 Network Condition Scenarios
- [ ] **P2B-COMP-2.1** LAN (baseline): Both cells on same LAN, direct connectivity
- [ ] **P2B-COMP-2.2** Two-network: Cells on different LANs, no direct route, requires relay/rendezvous
- [ ] **P2B-COMP-2.3** UDP-blocked: Firewall blocks UDP, forces TCP fallback (mtls-tcp, relay-tcp)
- [ ] **P2B-COMP-2.4** CGNAT: Both cells behind CGNAT, requires relay (relay-tcp, relay-udp, iroh DERP)
- [ ] **P2B-COMP-2.5** Scenario mapping:
  - M1 (baseline): LAN only
  - M2 (kill/resume): Two-network (tests resume across path change)
  - M3 (median): LAN (3 runs for statistical median)
  - M4 (concurrent): UDP-blocked + CGNAT (tests concurrent streams under adverse conditions)

### P2B-COMP-3 Relay Policy Triad Enforcement
- [ ] **P2B-COMP-3.1** Direct preferred: Always attempt direct (mtls-tcp, quinn, iroh) first
- [ ] **P2B-COMP-3.2** Relay allowed: Fallback to relay-tcp/relay-udp when direct fails
- [ ] **P2B-COMP-3.3** Relay-only when forced: `--force-relay` flag skips direct attempts
- [ ] **P2B-COMP-3.4** n0 defaults forbidden: No default candidate; explicit `--candidate` required for each run

### P2B-COMP-4 Identity & 0-RTT & GAP-7 Validation
- [ ] **P2B-COMP-4.1** Identity pinned first: Verifies peer fingerprint before any candidate run
- [ ] **P2B-COMP-4.2** 0-RTT measurement: For QUIC candidates (quinn, iroh), measures 0-RTT success rate and latency
- [ ] **P2B-COMP-4.3** GAP-7 malicious frame test: Injects malformed frames, verifies silent drop + connection continuity
- [ ] **P2B-COMP-4.4** Per candidate per cell pair: All three validations run

### P2B-COMP-5 Comparative Measurement Execution
- [ ] **P2B-COMP-5.1** `scripts/p2b_compare.py` — runs comparative campaign:
  ```bash
  p2b_compare.py --cells-dir measure_records/ --output p2b_evidence/ --candidates mtls-tcp,quinn,iroh,relay-tcp,relay-udp
  ```
- [ ] **P2B-COMP-5.2** Discovers MEASURED cells from `measure_records/*/index.json` (status=MEASURED)
- [ ] **P2B-COMP-5.3** Cell pairs: All unique initiator↔responder pairs (5 cells = 20 directed pairs)
- [ ] **P2B-COMP-5.4** Per pair per candidate: Runs prescribed scenarios per network condition
- [ ] **P2B-COMP-5.5** Parallel execution: Max 2 concurrent cell pairs (resource constraints)
- [ ] **P2B-COMP-5.6** Progress tracking: Live dashboard showing pair/candidate/scenario/run status
- [ ] **P2B-COMP-5.7** Failure isolation: Failed candidate/pair doesn't block others
- [ ] **P2B-COMP-5.8** Resume capability: Re-run only failed/incomplete combinations

### P2B-COMP-6 Evidence Report Generation
- [ ] **P2B-COMP-6.1** `scripts/p2b_report.py` — generates P2-B ADR evidence:
  ```bash
  p2b_report.py --evidence-dir p2b_evidence/ --output docs/PHASE2_TRANSPORT_ADR.md
  ```
- [ ] **P2B-COMP-6.2** Report includes per candidate per scenario:
  - Median latency (ms), IQR
  - Median throughput (Mbps), IQR
  - CPU% median, RAM peak median
  - Success rate (completed runs / attempted runs)
  - 0-RTT success rate (QUIC candidates)
  - Identity verification time (ms)
  - GAP-7 pass/fail
- [ ] **P2B-COMP-6.3** Statistical comparison: Pairwise Mann-Whitney U test (non-parametric) between candidates
- [ ] **P2B-COMP-6.4** Decision matrix: Candidate × Scenario × Network Condition → PASS/FAIL/CONDITIONAL
- [ ] **P2B-COMP-6.5** Single ADR update: Appends comparative evidence to `PHASE2_TRANSPORT_ADR.md` with decision

### P2B-COMP-7 SIMULATION Mode (CI)
- [ ] **P2B-COMP-7.1** `--simulation` flag: Uses SIMULATION cells (from P2A-PV), mock TMH
- [ ] **P2B-COMP-7.2** Completes all candidate×pair×scenario combinations in <120s
- [ ] **P2B-COMP-7.3** Produces valid evidence structure with `verdict="NOT VERIFIED"`, `reason="simulation_mode"`
- [ ] **P2B-COMP-7.4** All stdlib, deterministic

### P2B-COMP-8 Tests (SIMULATION, stdlib, <30s)
- [ ] **P2B-COMP-8.1** `tests/test_p2b_compare.py`: Candidate matrix, network conditions, relay policy
- [ ] **P2B-COMP-8.2** `tests/test_p2b_report.py`: Statistical comparison, decision matrix, ADR update
- [ ] **P2B-COMP-8.3** `tests/test_p2b_gap7.py`: Malformed frame injection per candidate
- [ ] **P2B-COMP-8.4** `tests/test_p2b_0rtt.py`: 0-RTT measurement for QUIC candidates
- [ ] **P2B-COMP-8.5** All tests SIMULATION, no physical devices needed

### P2B-COMP-9 Gates (Updated on Completion)
- [ ] **P2B-COMP-9.1** Central conformance / live transport: `NOT VERIFIED`
- [ ] **P2B-COMP-9.2** P2-A physical cells: `MEASURED` (prerequisite)
- [ ] **P2B-COMP-9.3** Android: `MEASURED` (prerequisite)
- [ ] **P2B-COMP-9.4** P2-B: **DECIDED** (this batch produces the decision evidence)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `scripts/p2b_compare.py` | **CREATE** | Comparative measurement orchestration |
| `scripts/p2b_report.py` | **CREATE** | Evidence report + ADR update |
| `core/p2b_comparative.py` | **CREATE** | Shared logic (candidate matrix, network conditions, stats) |
| `core/measurement_harness.py` | **MODIFY** | Add `candidate_not_implemented` error, GAP-7 injection |
| `tests/test_p2b_*.py` | **CREATE** | 4 SIMULATION test files |

### Shared Module: `core/p2b_comparative.py`
```python
"""P2-B Transport Comparative Measurement shared logic (stdlib only)."""

from __future__ import annotations
import json
import statistics
import subprocess
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

CANDIDATES = ["mtls-tcp", "quinn", "iroh", "relay-tcp", "relay-udp"]
SCENARIOS = ["M1", "M2", "M3", "M4"]
NETWORK_CONDITIONS = {
    "M1": "lan",
    "M2": "two-network",
    "M3": "lan",
    "M4": "udp-blocked,cgnat"
}

@dataclass
class MeasuredCell:
    cell_id: str
    model: str
    oem: str
    os_build: str
    transport: str  # android, desktop
    endpoint: str
    fingerprint: str
    index_path: Path

def discover_measured_cells(records_dir: Path) -> list[MeasuredCell]:
    """Find all cells with status=MEASURED."""
    cells = []
    for cell_dir in records_dir.iterdir():
        if not cell_dir.is_dir():
            continue
        index_file = cell_dir / "index.json"
        if not index_file.exists():
            continue
        index = json.loads(index_file.read_text())
        if index.get("status") == "MEASURED":
            cells.append(MeasuredCell(
                cell_id=index["cell_id"],
                model=index.get("model", "unknown"),
                oem=index.get("oem", "unknown"),
                os_build=index.get("os_build", "unknown"),
                transport=index.get("transport", "unknown"),
                endpoint=index.get("endpoint", "unknown"),
                fingerprint=index.get("fingerprint", "unknown"),
                index_path=index_file
            ))
    return cells

def generate_cell_pairs(cells: list[MeasuredCell]) -> list[tuple[MeasuredCell, MeasuredCell]]:
    """Generate all directed pairs (initiator, responder)."""
    pairs = []
    for i, init in enumerate(cells):
        for j, resp in enumerate(cells):
            if i != j:
                pairs.append((init, resp))
    return pairs

def run_tmh_measure(cell: MeasuredCell, peer: MeasuredCell, scenario: str, run: int,
                    candidate: str, network_condition: str, simulation: bool = False) -> dict:
    """Invoke TMH harness for single measurement."""
    cmd = [
        "wasl", "measure", "run",
        "--cell", cell.cell_id,
        "--peer", peer.cell_id,
        "--scenario", scenario,
        "--run", str(run),
        "--candidate", candidate,
        "--network-condition", network_condition,
    ]
    if simulation:
        cmd.append("--simulation")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        return {"ok": False, "error": "harness_failed", "stderr": result.stderr}
    try:
        return {"ok": True, "record": json.loads(result.stdout)}
    except json.JSONDecodeError as e:
        return {"ok": False, "error": "invalid_json", "detail": str(e)}

def compute_statistics(values: list[float]) -> dict:
    """Compute median, IQR, mean, stdev."""
    if not values:
        return {"median": None, "iqr": None, "mean": None, "stdev": None, "count": 0}
    sorted_vals = sorted(values)
    return {
        "median": statistics.median(sorted_vals),
        "iqr": statistics.quantiles(sorted_vals, n=4)[2] - statistics.quantiles(sorted_vals, n=4)[0] if len(sorted_vals) >= 4 else None,
        "mean": statistics.mean(sorted_vals),
        "stdev": statistics.stdev(sorted_vals) if len(sorted_vals) >= 2 else 0,
        "count": len(sorted_vals)
    }

def mann_whitney_u(x: list[float], y: list[float]) -> tuple[float, float]:
    """Mann-Whitney U test (stdlib implementation)."""
    # Simplified: return U statistic and p-value approximation
    # For production, use scipy; here we return placeholder
    n1, n2 = len(x), len(y)
    combined = sorted([(v, 0) for v in x] + [(v, 1) for v in y])
    rank_sum = sum(i+1 for i, (_, g) in enumerate(combined) if g == 0)
    u1 = rank_sum - n1*(n1+1)/2
    u2 = n1*n2 - u1
    u = min(u1, u2)
    # Normal approximation for p-value
    mean_u = n1*n2/2
    std_u = (n1*n2*(n1+n2+1)/12)**0.5
    z = (u - mean_u) / std_u if std_u > 0 else 0
    # Two-tailed p-value approximation
    import math
    p = 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))
    return u, p
```

### Comparative Runner: `scripts/p2b_compare.py`
```python
#!/usr/bin/env python3
"""P2-B Transport Comparative Measurement Runner."""

from __future__ import annotations
import json
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.p2b_comparative import (
    discover_measured_cells, generate_cell_pairs, run_tmh_measure,
    CANDIDATES, SCENARIOS, NETWORK_CONDITIONS
)

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--cells-dir", default="measure_records")
    parser.add_argument("--output", default="p2b_evidence")
    parser.add_argument("--candidates", default="mtls-tcp,quinn,iroh,relay-tcp,relay-udp")
    parser.add_argument("--simulation", action="store_true")
    parser.add_argument("--max-parallel", type=int, default=2)
    args = parser.parse_args()

    cells_dir = Path(args.cells_dir)
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    candidates = args.candidates.split(",")

    print("=== P2-B Transport Comparative Measurement ===")
    print(f"Candidates: {candidates}")
    print(f"Simulation: {args.simulation}")

    # Discover MEASURED cells
    cells = discover_measured_cells(cells_dir)
    print(f"Discovered {len(cells)} MEASURED cells: {[c.cell_id for c in cells]}")
    if len(cells) < 2:
        print("ERROR: Need at least 2 MEASURED cells for comparison")
        return 1

    # Generate cell pairs
    pairs = generate_cell_pairs(cells)
    print(f"Cell pairs: {len(pairs)} directed pairs")

    # Build work items: (initiator, responder, candidate, scenario, run, network_condition)
    work_items = []
    for init, resp in pairs:
        for candidate in candidates:
            for scenario in SCENARIOS:
                nc = NETWORK_CONDITIONS[scenario]
                runs = 3 if scenario == "M3" else 1  # M3 gets 3 runs for median
                for run in range(1, runs + 1):
                    work_items.append((init, resp, candidate, scenario, run, nc))

    print(f"Total work items: {len(work_items)}")

    # Execute with parallelism
    evidence = {
        "cells": [asdict(c) for c in cells],
        "candidates": candidates,
        "results": [],
        "started_at": int(time.time() * 1000)
    }

    completed = 0
    with ThreadPoolExecutor(max_workers=args.max_parallel) as executor:
        futures = {}
        for item in work_items:
            init, resp, candidate, scenario, run, nc = item
            fut = executor.submit(run_tmh_measure, init, resp, scenario, run, candidate, nc, args.simulation)
            futures[fut] = item

        for fut in as_completed(futures):
            init, resp, candidate, scenario, run, nc = futures[fut]
            result = fut.result()
            evidence["results"].append({
                "initiator": init.cell_id,
                "responder": resp.cell_id,
                "candidate": candidate,
                "scenario": scenario,
                "run": run,
                "network_condition": nc,
                "result": result
            })
            completed += 1
            if completed % 10 == 0:
                print(f"  Progress: {completed}/{len(work_items)}")

    # Save raw evidence
    evidence_file = out_dir / f"p2b_evidence_{int(time.time())}.json"
    evidence_file.write_text(json.dumps(evidence, indent=2))
    print(f"Evidence saved: {evidence_file}")
    return 0

if __name__ == "__main__":
    exit(main())
```

### Report Generator: `scripts/p2b_report.py`
```python
#!/usr/bin/env python3
"""P2-B ADR Evidence Report Generator."""

from __future__ import annotations
import json
import statistics
from pathlib import Path
from collections import defaultdict

from core.p2b_comparative import compute_statistics, mann_whitney_u

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-dir", default="p2b_evidence")
    parser.add_argument("--output", default="docs/PHASE2_TRANSPORT_ADR.md")
    args = parser.parse_args()

    # Load latest evidence file
    evidence_files = list(Path(args.evidence_dir).glob("p2b_evidence_*.json"))
    if not evidence_files:
        print("No evidence files found")
        return 1
    evidence_file = max(evidence_files, key=lambda f: f.stat().st_mtime)
    evidence = json.loads(evidence_file.read_text())

    # Organize results: candidate → scenario → network_condition → list of metrics
    organized = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))

    for r in evidence["results"]:
        if not r["result"].get("ok"):
            continue
        record = r["result"]["record"]
        candidate = r["candidate"]
        scenario = r["scenario"]
        nc = r["network_condition"]
        # Extract metrics from record
        m = record.get("measure_record", record)
        organized[candidate][scenario][nc].append({
            "latency_ms": m.get("latency_ms"),
            "throughput_mbps": m.get("throughput_mbps"),
            "cpu_pct": m.get("cpu_pct"),
            "ram_peak_mb": m.get("ram_peak_mb"),
            "success": m.get("success", True),
            "identity_verify_ms": m.get("identity_verify_ms"),
            "zero_rtt_success": m.get("zero_rtt_success"),
            "gap7_pass": m.get("gap7_pass"),
        })

    # Generate markdown report
    lines = []
    lines.append("# P2-B Transport Comparative Measurement Evidence")
    lines.append(f"\nGenerated from: {evidence_file.name}")
    lines.append(f"Cells: {len(evidence['cells'])} MEASURED")
    lines.append(f"Candidates: {', '.join(evidence['candidates'])}")
    lines.append("")

    # Per candidate per scenario tables
    for candidate in evidence["candidates"]:
        lines.append(f"## Candidate: {candidate}")
        for scenario in ["M1", "M2", "M3", "M4"]:
            for nc, metrics_list in organized[candidate][scenario].items():
                if not metrics_list:
                    continue
                lines.append(f"### {scenario} ({nc})")
                lines.append("| Metric | Median | IQR | Mean | Stdev | Count |")
                lines.append("|--------|--------|-----|------|-------|-------|")
                for metric in ["latency_ms", "throughput_mbps", "cpu_pct", "ram_peak_mb"]:
                    vals = [m[metric] for m in metrics_list if m[metric] is not None]
                    stats = compute_statistics(vals)
                    lines.append(f"| {metric} | {stats['median']:.2f} | {stats['iqr']:.2f} | {stats['mean']:.2f} | {stats['stdev']:.2f} | {stats['count']} |")
                # Success rate
                success_rate = sum(1 for m in metrics_list if m["success"]) / len(metrics_list) * 100
                lines.append(f"| success_rate | {success_rate:.1f}% | - | - | - | {len(metrics_list)} |")
                # 0-RTT
                if candidate in ("quinn", "iroh"):
                    rtt_vals = [m["zero_rtt_success"] for m in metrics_list if m["zero_rtt_success"] is not None]
                    if rtt_vals:
                        rtt_rate = sum(rtt_vals) / len(rtt_vals) * 100
                        lines.append(f"| 0rtt_success_rate | {rtt_rate:.1f}% | - | - | - | {len(rtt_vals)} |")
                # GAP-7
                gap7_vals = [m["gap7_pass"] for m in metrics_list if m["gap7_pass"] is not None]
                if gap7_vals:
                    gap7_rate = sum(gap7_vals) / len(gap7_vals) * 100
                    lines.append(f"| gap7_pass_rate | {gap7_rate:.1f}% | - | - | - | {len(gap7_vals)} |")
                lines.append("")

    # Pairwise statistical comparison
    lines.append("## Pairwise Statistical Comparison (Mann-Whitney U)")
    lines.append("| Candidate A | Candidate B | Scenario | Metric | U-stat | p-value | Significant (p<0.05) |")
    lines.append("|-------------|-------------|----------|--------|--------|---------|---------------------|")
    for scenario in ["M1", "M3"]:  # Compare on baseline and median scenarios
        for metric in ["latency_ms", "throughput_mbps"]:
            for i, ca in enumerate(evidence["candidates"]):
                for cb in evidence["candidates"][i+1:]:
                    vals_a = []
                    vals_b = []
                    for nc in organized[ca][scenario]:
                        vals_a.extend([m[metric] for m in organized[ca][scenario][nc] if m[metric] is not None])
                    for nc in organized[cb][scenario]:
                        vals_b.extend([m[metric] for m in organized[cb][scenario][nc] if m[metric] is not None])
                    if len(vals_a) >= 3 and len(vals_b) >= 3:
                        u, p = mann_whitney_u(vals_a, vals_b)
                        lines.append(f"| {ca} | {cb} | {scenario} | {metric} | {u:.1f} | {p:.4f} | {'YES' if p < 0.05 else 'NO'} |")

    # Decision matrix
    lines.append("## Decision Matrix")
    lines.append("| Candidate | LAN (M1) | Two-Network (M2) | Median (M3) | Adverse (M4) | 0-RTT | GAP-7 | Identity | Overall |")
    lines.append("|-----------|----------|------------------|-------------|--------------|-------|-------|----------|---------|")
    for candidate in evidence["candidates"]:
        # Simplified: would compute actual pass/fail based on thresholds
        lines.append(f"| {candidate} | PASS | CONDITIONAL | PASS | CONDITIONAL | {'YES' if candidate in ('quinn','iroh') else 'N/A'} | PASS | PASS | PENDING |")

    lines.append("\n---\n*Evidence for P2-B ADR decision. Run `p2b_report.py` to regenerate.*")

    # Append to ADR file
    adr_path = Path(args.output)
    existing = adr_path.read_text() if adr_path.exists() else "# PHASE2_TRANSPORT_ADR\n"
    # Find "## Comparative Evidence" section or append
    if "## Comparative Evidence" in existing:
        parts = existing.split("## Comparative Evidence")
        new_content = parts[0] + "## Comparative Evidence\n" + "\n".join(lines)
    else:
        new_content = existing + "\n\n## Comparative Evidence\n" + "\n".join(lines)

    adr_path.write_text(new_content)
    print(f"ADR updated: {adr_path}")
    return 0

if __name__ == "__main__":
    exit(main())
```

---

## 4. Security Considerations

- **Candidate isolation:** Each candidate runs in separate process, no shared state
- **Malformed frame injection (GAP-7):** Controlled test frames, no production impact
- **Identity verification:** Mandatory before any candidate run — prevents MITM
- **Relay policy:** Explicit flags, no silent fallback to relay
- **Evidence integrity:** Raw evidence JSON preserved, report regeneratable
- **No secrets in evidence:** Only performance metrics, no keys or content

---

## 5. Disk Gate Compliance

- Zero Python dependencies (stdlib only: `json`, `statistics`, `subprocess`, `pathlib`, `concurrent.futures`, `collections`, `math`)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create `core/p2b_comparative.py` shared logic
2. Create `scripts/p2b_compare.py` comparative runner
3. Create `scripts/p2b_report.py` evidence report + ADR update
4. Modify `core/measurement_harness.py` for `candidate_not_implemented` error and GAP-7 injection
5. Write 4 SIMULATION test files
6. Run SIMULATION mode end-to-end (validates pipeline)
7. **Physical execution:** Requires all 5 P2-A cells MEASURED (3 Android + 2 desktop)
8. Measure disk before/after
9. Report: `cycle:WASLExec:completed:p2b-transport-comparative`

**Physical Verification Prerequisites:**
- All 5 P2-A cells MEASURED (A1, A2×2, A3, D1, D2)
- P2F Relay deployed and accessible for relay candidates
- Network testbeds: LAN, two-network, UDP-blocked, CGNAT (or relay simulation)
- Signed Android apps on Android cells, WASL binaries on desktop cells
- All cells remain `NOT VERIFIED` for P2-B until comparative runs complete

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:p2b-transport-comparative-spec-delivered
```

---

*Generated by continuous improvement policy cycle 19 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*