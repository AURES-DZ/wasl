# NEXT_BATCH_TRANSPORT_SECURITY_VALIDATION_SPEC

**Project:** WASL
**Batch:** Transport Security Validation & Performance Benchmarking — Formal Verification of Transport Security Chain + Automated Performance Regression Detection
**Phase Gate:** Validates end-to-end transport security (Identity → Keystore → Transport → Discovery → Telemetry) and establishes performance baselines for P2-B decision
**Priority:** HIGH — closes security/performance verification gap before P2-B comparative measurement
**Dependencies:** F3 Platform Keystores, SEC Hardening Phase 2, Transport Stack (mTLS/TCP + QUIC candidates), Central Telemetry Loop, P2B Transport Comparative (measurement harness)
**Disk Gate:** Moderate (verification tools + benchmarking artifacts)

---

## 1. Problem Statement

**Current State:**
- F3 Platform Keystores: Platform-native identity storage (DPAPI/libsecret/Android Keystore)
- SEC Hardening Phase 2: Cert pinning, replay protection, rate limiting, secure memory, audit, revocation, key rotation
- Transport Stack: mTLS/TCP (primary), QUIC candidates (quinn/iroh) behind `measure_candidate` flag
- Central Telemetry: Client → Gateway → Collector → Dashboard (complete loop)
- P2B Transport Comparative: Measurement harness for comparative benchmarking
- **Missing:** Formal validation that the **entire security chain holds** under adversarial conditions, and **automated performance benchmarking** with regression detection for transport candidates

**Required State:** Transport Security Validation that:
- **Formal Verification:** Proves security properties of the transport chain (identity binding, cert validation, key isolation, forward secrecy, replay resistance)
- **Fuzzing:** Protocol-level fuzzing of mTLS/TCP and QUIC handshakes (malformed packets, state machine violations)
- **Performance Benchmarking:** Automated latency/throughput/handshake/cpu/memory baselines for each transport candidate
- **Regression Detection:** CI-integrated performance regression detection (statistical, not threshold-based)
- **Security Test Vectors:** Standardized test vectors for each transport candidate (interoperability, edge cases)
- **Reporting:** Machine-readable validation reports (SARIF for security, JSON for performance) consumed by PH3 campaign

---

## 2. Acceptance Criteria (Literal, Testable)

### TSV-1 Formal Security Verification
- [ ] **TSV-1.1** `validation/formal.py` — security property verification:
  ```python
  class TransportSecurityVerifier:
      async def verify_identity_binding(self) -> VerificationResult:
          \"\"\"Verify: Identity private key never leaves keystore (F3).\"\"\"
          # 1. Generate identity in keystore
          # 2. Attempt to extract raw private key (should fail)
          # 3. Verify all signing ops go through keystore API
          # 4. Verify public key derivation matches stored cert
      
      async def verify_cert_validation_chain(self) -> VerificationResult:
          \"\"\"Verify: Full cert chain validation (root → intermediate → leaf).\"\"\"
          # 1. Valid chain: accepts
          # 2. Expired leaf: rejects
          # 3. Expired intermediate: rejects
          # 4. Wrong root CA: rejects
          # 5. Missing EKU clientAuth/serverAuth: rejects
          # 6. Revoked cert (CRL/OCSP stub): rejects
      
      async def verify_forward_secrecy(self) -> VerificationResult:
          \"\"\"Verify: Session keys not derivable from long-term keys.\"\"\"
          # 1. Capture handshake (mTLS/TCP, QUIC)
          # 2. Compromise long-term identity key
          # 3. Attempt to derive past session keys (should fail)
      
      async def verify_replay_resistance(self) -> VerificationResult:
          \"\"\"Verify: Replay protection (SEC2 nonces/timestamps).\"\"\"
          # 1. Capture valid handshake
          # 2. Replay ClientHello → should reject (nonce reuse)
          # 3. Replay ServerHello → should reject
          # 4. Replay application data → should reject (sequence numbers)
      
      async def verify_key_isolation(self) -> VerificationResult:
          \"\"\"Verify: Transport keys isolated from identity keys.\"\"\"
          # 1. Transport session keys derived from ephemeral DH
          # 2. Identity key only used for auth (signing handshake)
          # 3. No key material sharing between sessions
  ```
- [ ] **TSV-1.2** Uses `cryptography` hazmat for verification, no custom crypto
- [ ] **TSV-1.3** Tests: All 5 verification properties pass for mTLS/TCP; QUIC candidates when flag enabled
- [ ] **TSV-1.4** Output: SARIF 2.1.0 format for security findings

### TSV-2 Protocol Fuzzing
- [ ] **TSV-2.1** `validation/fuzzer.py` — protocol fuzzer:
  ```python
  class TransportFuzzer:
      def __init__(self, target: TransportTarget):  # mtls_tcp | quinn | iroh
          self.target = target
          self.corpus: list[FuzzInput] = []
      
      async def fuzz_handshake(self, iterations: int = 10000) -> FuzzReport:
          \"\"\"Fuzz handshake state machine.\"\"\"
          # Mutations: truncate, extend, reorder, corrupt fields, duplicate messages
          # Target: ClientHello, ServerHello, Certificate, CertificateVerify, Finished
          # QUIC: Initial, Handshake, 1-RTT packets
      
      async def fuzz_record_layer(self, iterations: int = 5000) -> FuzzReport:
          \"\"\"Fuzz record layer (TLS records / QUIC frames).\"\"\"
          # Mutations: bad length, wrong type, corrupted MAC, bad sequence
      
      async def fuzz_application_data(self, iterations: int = 5000) -> FuzzReport:
          \"\"\"Fuzz application protocol (WASL wire protocol).\"\"\"
          # Mutations: bad frame header, oversized payload, truncated, wrong message ID
  ```
- [ ] **TSV-2.2** Coverage-guided: Tracks code paths hit (via `coverage` module or `llvm-cov`)
- [ ] **TSV-2.3** Crash detection: Any panic, assertion failure, timeout → finding
- [ ] **TSV-2.4** Corpus persistence: Saves interesting inputs for regression
- [ ] **TSV-2.5** Tests: Fuzzer finds known vulnerabilities (injected test bugs), produces SARIF

### TSV-3 Performance Benchmarking
- [ ] **TSV-3.1** `benchmark/runner.py` — benchmark orchestrator:
  ```python
  class BenchmarkRunner:
      SCENARIOS = [
          \"lan_localhost\",      # Loopback, no network stack
          \"lan_ethernet\",       # Same switch, 1Gbps
          \"lan_wifi\",           # Same AP, 802.11ac
          \"wan_simulated\",      # tc qdisc: 50ms RTT, 1% loss
          \"wan_high_latency\",   # tc qdisc: 200ms RTT, 0.5% loss
          \"wan_lossy\",          # tc qdisc: 100ms RTT, 5% loss
      ]
      CANDIDATES = [\"mtls-tcp\", \"quinn\", \"iroh\"]  # quinn/iroh only with flag
      RUNS_PER_CELL = 10
      
      async def run_benchmark(self, candidate: str, scenario: str) -> BenchmarkResult:
          \"\"\"Run single benchmark cell.\"\"\"
          # 1. Setup network conditions (tc qdisc on Linux, traffic shaping on Windows)
          # 2. Start server (listener)
          # 3. Run client: connect, handshake, transfer 10MiB, disconnect
          # 4. Measure: handshake_ms, latency_p50/p95/p99, throughput_mbps, cpu_pct, mem_mb
          # 5. Repeat RUNS_PER_CELL times
          # 6. Return aggregate (median, IQR, min, max)
      
      async def run_full_matrix(self) -> BenchmarkMatrix:
          \"\"\"Run all candidate × scenario combinations.\"\"\"
  ```
- [ ] **TSV-3.2** Metrics collected per run:
  - `handshake_ms`: Time from TCP SYN / QUIC Initial to application ready
  - `latency_p50/p95/p99`: RTT of application ping-pong (1000 iterations)
  - `throughput_mbps`: Sustained throughput (10MiB transfer, 30s max)
  - `cpu_pct`: Process CPU % during transfer (both ends)
  - `mem_mb`: Peak RSS during transfer
  - `battery_delta_mah`: (Android only) Battery drain during run
- [ ] **TSV-3.3** Network condition simulation: `tc qdisc netem` (Linux), `netsh` (Windows)
- [ ] **TSV-3.4** Output: JSON benchmark matrix + RA-3 MeasureRecord per run
- [ ] **TSV-3.5** Tests: Benchmark runs in SIMULATION (mock network, synthetic metrics)

### TSV-4 Regression Detection
- [ ] **TSV-4.1** `benchmark/regression.py` — statistical regression detection:
  ```python
  class RegressionDetector:
      def detect(self, baseline: BenchmarkMatrix, current: BenchmarkMatrix) -> RegressionReport:
          \"\"\"Statistical regression detection (no hard thresholds).\"\"\"
          # For each candidate × scenario × metric:
          # 1. Mann-Whitney U test (baseline vs current, n=10 each)
          # 2. Cliff's delta effect size
          # 3. Regression if: p < 0.01 AND |delta| > 0.33 (medium effect)
          # 4. Improvement if: p < 0.01 AND delta < -0.33
          # 5. Inconclusive otherwise
  ```
- [ ] **TSV-4.2** Baseline storage: `benchmarks/baseline_<commit>.json` (committed to repo)
- [ ] **TSV-4.3** CI integration: Runs on every PR, fails on regression (configurable)
- [ ] **TSV-4.4** Notification: Emits telemetry event (central schema: `taskType=test`, `outcome=fail` on regression)
- [ ] **TSV-4.5** Tests: Detects injected regressions (slowdown, throughput drop)

### TSV-5 Security Test Vectors
- [ ] **TSV-5.1** `validation/vectors/` — standardized test vectors:
  ```
  vectors/
  ├── mtls_tcp/
  │   ├── valid_handshake.pcap
  │   ├── expired_cert.pcap
  │   ├── wrong_ca.pcap
  │   ├── client_auth_failure.pcap
  │   ├── replay_clienthello.pcap
  │   └── corrupt_finished.pcap
  ├── quinn/
  │   ├── valid_handshake.pcap
  │   ├── version_negotiation.pcap
  │   ├── retry_packet.pcap
  │   └── key_update.pcap
  └── iroh/
      ├── valid_handshake.pcap
      ├── ticket_resumption.pcap
      └── multipath.pcap
  ```
- [ ] **TSV-5.2** `validation/vector_runner.py` — executes test vectors:
  ```python
  class VectorRunner:
      async def run_vectors(self, candidate: str) -> VectorReport:
          \"\"\"Run all test vectors for candidate.\"\"\"
          # For each .pcap: replay to implementation, verify expected outcome
          # Outcome: accept / reject / timeout / crash
  ```
- [ ] **TSV-5.3** Interoperability: Vectors generated from reference implementations (openssl, quinn, iroh)
- [ ] **TSV-5.4** Tests: All vectors produce expected outcomes

### TSV-6 Reporting & Integration
- [ ] **TSV-6.1** `validation/reporter.py` — unified reporting:
  ```python
  class ValidationReporter:
      def generate_report(self, 
                          formal: VerificationResult,
                          fuzz: FuzzReport,
                          bench: BenchmarkMatrix,
                          regression: RegressionReport,
                          vectors: VectorReport) -> ValidationReport:
          \"\"\"Generate unified validation report.\"\"\"
          # Schema: validation_report_v1.json
          # Includes: commit, timestamp, platform, config, all results
          # Security findings: SARIF
          # Performance: JSON matrix + regression flags
  ```
- [ ] **TSV-6.2** PH3 Campaign integration: `physical_campaign.py` consumes validation report
- [ ] **TSV-6.3** Central Telemetry: Emits validation results as telemetry (taskType=test)
- [ ] **TSV-6.4** Artifacts: All pcaps, logs, raw metrics stored per runbook
- [ ] **TSV-6.5** Tests: Report schema validation, PH3 consumption, telemetry emission

### TSV-7 SIMULATION Mode (CI, <120s)
- [ ] **TSV-7.1** `--simulation` flag: No network, mock transport, synthetic metrics
- [ ] **TSV-7.2** Mock formal verification: Returns pre-computed results
- [ ] **TSV-7.3** Mock fuzzing: Runs 100 iterations (not 10000), finds injected bugs
- [ ] **TSV-7.4** Mock benchmarking: Generates synthetic metrics with realistic distributions
- [ ] **TSV-7.5** Mock regression: Compares against embedded baseline
- [ ] **TSV-7.6** Mock vectors: Uses embedded pcaps
- [ ] **TSV-7.7** Full flow: formal → fuzz → benchmark → regression → vectors → report
- [ ] **TSV-7.8** Tests: All TSV-1 through TSV-6 in SIMULATION

### TSV-8 Gates
- [ ] **TSV-8.1** Formal verification: **IMPLEMENTED** (5 properties, SARIF output)
- [ ] **TSV-8.2** Protocol fuzzing: **IMPLEMENTED** (handshake, record, app data, coverage-guided)
- [ ] **TSV-8.3** Performance benchmarking: **IMPLEMENTED** (6 scenarios, 3 candidates, 10 runs, RA-3 records)
- [ ] **TSV-8.4** Regression detection: **IMPLEMENTED** (Mann-Whitney U + Cliff's delta, CI integration)
- [ ] **TSV-8.5** Security test vectors: **IMPLEMENTED** (standardized pcaps, vector runner)
- [ ] **TSV-8.6** Reporting: **IMPLEMENTED** (unified report, PH3 integration, telemetry)
- [ ] **TSV-8.7** SIMULATION: **ALL PASSING** (<120s)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `validation/formal.py` | **CREATE** | Formal security property verification |
| `validation/fuzzer.py` | **CREATE** | Protocol fuzzer (handshake, record, app data) |
| `validation/vector_runner.py` | **CREATE** | Test vector execution |
| `validation/reporter.py` | **CREATE** | Unified validation report generator |
| `validation/vectors/` | **CREATE** | Test vector pcaps (mtls_tcp, quinn, iroh) |
| `benchmark/runner.py` | **CREATE** | Benchmark orchestrator |
| `benchmark/regression.py` | **CREATE** | Statistical regression detection |
| `benchmark/network.py` | **CREATE** | Network condition simulation (tc/netsh) |
| `scripts/run_validation.py` | **CREATE** | Main entry point (formal → fuzz → bench → report) |
| `benchmarks/baseline_main.json` | **CREATE** | Committed baseline for regression |
| `schemas/validation_report_v1.json` | **CREATE** | Report JSON Schema |
| `tests/test_formal_verification.py` | **CREATE** | Formal verification tests |
| `tests/test_fuzzer.py` | **CREATE** | Fuzzer tests |
| `tests/test_benchmark.py` | **CREATE** | Benchmark tests |
| `tests/test_regression.py` | **CREATE** | Regression detection tests |
| `tests/test_vectors.py` | **CREATE** | Vector runner tests |
| `tests/test_validation_integration.py` | **CREATE** | Full SIMULATION flow |

### Dependencies
```python
VALIDATION_DEFAULTS = {
    "validation.formal_enabled": True,
    "validation.fuzz_iterations": 10000,
    "validation.fuzz_timeout_s": 300,
    "validation.coverage_enabled": True,
    "benchmark.runs_per_cell": 10,
    "benchmark.scenarios": ["lan_localhost", "lan_ethernet", "lan_wifi", "wan_simulated", "wan_high_latency", "wan_lossy"],
    "benchmark.candidates": ["mtls-tcp"],  # add quinn,iroh with measure_candidate
    "benchmark.network_simulation": True,
    "regression.p_threshold": 0.01,
    "regression.delta_threshold": 0.33,
    "regression.baseline_path": "benchmarks/baseline_main.json",
    "report.output_dir": "validation/reports",
    "report.emit_telemetry": True,
    "simulation": False,
}
```

### Network Simulation (Linux `tc`, Windows `netsh`)
```python
# Linux: tc qdisc add dev eth0 root netem delay 50ms loss 1%
# Windows: netsh interface ipv4 set subinterface "Ethernet" mtu=1500
#          (requires external tool like clumsy or tmnet for full netem)
```

---

## 4. Security Considerations

- **Fuzzing isolation:** Runs in separate process, resource limits (CPU, memory, time)
- **No secrets in vectors:** Test vectors use ephemeral certs/keys, no production material
- **Crash handling:** Fuzzer catches all exceptions, reports as findings, continues
- **Baseline integrity:** Baseline committed to repo, signed (git commit hash)
- **Telemetry security:** Validation results follow central schema security exclusion
- **SIMULATION:** Zero network access, fully deterministic

---

## 5. Disk Gate Compliance

- Test vectors: ~50 MB (pcaps)
- Baseline: ~1 MB JSON
- Fuzzing corpus: ~10-100 MB (cleaned after CI)
- Benchmark artifacts: ~10 MB per run (pcaps + metrics)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor
- **Policy:** Run in `/tmp/wasl-validation/`, clean after each run

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create 9 validation/benchmark modules (formal, fuzzer, vectors, reporter, runner, regression, network, runner script, schemas)
2. Create test vector pcaps for mTLS/TCP, quinn, iroh
3. Write 6 SIMULATION test files
4. Run full SIMULATION: formal → fuzz → benchmark → regression → vectors → report
5. Verify formal verification passes 5 properties, fuzzer finds injected bugs, benchmark produces RA-3 records, regression detects injected slowdown
6. Measure disk before/after
7. Report: `cycle:WASLExec:completed:transport-security-validation`

**Verification:**
- All TSV-1 through TSV-7 acceptance criteria literally verified
- Formal verification proves: identity binding, cert chain validation, forward secrecy, replay resistance, key isolation
- Fuzzer covers handshake, record layer, application data; coverage-guided; finds crashes
- Benchmark runs 6 scenarios × 3 candidates × 10 runs; collects handshake/latency/throughput/cpu/mem/battery
- Network simulation works (tc on Linux, netsh/clumsy on Windows)
- Regression detection uses Mann-Whitney U + Cliff's delta (p<0.01, |delta|>0.33)
- Test vectors execute and produce expected outcomes
- Unified report generated (SARIF + JSON), consumed by PH3, emitted to telemetry
- SIMULATION completes in <120s with synthetic but realistic results

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:28:28:transport-security-validation-spec-delivered
```

---

*Generated by continuous improvement policy cycle 30 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*