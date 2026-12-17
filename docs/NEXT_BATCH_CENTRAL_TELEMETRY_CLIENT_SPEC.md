# NEXT_BATCH_CENTRAL_TELEMETRY_CLIENT_SPEC

**Project:** WASL
**Batch:** Central Telemetry Client — Central Schema v1 Compliant Client with mTLS to MCP Gateway
**Phase Gate:** Completes the central telemetry loop (Client → Gateway → Collector); required for all physical campaigns
**Priority:** HIGH — unblocks central telemetry for Android App, Desktop App, Core Daemon, PH3 Campaign
**Dependencies:** Core Daemon (shared runtime), Central Schema v1 (from Phone aggregator), MCP Gateway Deployment (transport), SEC Hardening Phase 2 (cert pinning)
**Disk Gate:** Light (client library + tests)

---

## 1. Problem Statement

**Current State:**
- Central Schema v1 defined (fetched from GitHub `my-main:docs/TELEMETRY-AGGREGATOR.md`)
- MCP Gateway Deployment spec delivered — mTLS gateway terminating client connections
- Central Telemetry Collector spec delivered — MCP server collecting/storing/querying telemetry
- Core Daemon spec delivered — needs telemetry client integration
- Android App Build spec delivered — needs telemetry client integration
- Desktop App spec delivered — needs telemetry client integration
- **Missing:** **Central Telemetry Client** — a reusable library (Python + Rust) that:
  - Implements Central Schema v1 validation (payload ≤4096B, fingerprint, future skew ≤300s, security exclusion)
  - Sends reports via mTLS to MCP Gateway with client certificate authentication
  - Handles retry with exponential backoff, circuit breaker, batching
  - Provides async API for: `report()`, `flush()`, `status()`, `queue_depth()`
  - Works in SIMULATION mode (in-memory capture)
  - Used by: Core Daemon (Rust), Android App (via daemon IPC), Desktop App (via daemon IPC), PH3 Campaign (Python)

**Required State:** Central Telemetry Client that:
- **Python package:** `wasl.telemetry` — used by PH3 campaign, test scripts, validation tools
- **Rust crate:** `wasl-telemetry` — used by Core Daemon, Desktop App (Tauri backend)
- **Shared validation logic:** Single source of truth for Central Schema v1 (no duplication)
- **mTLS transport:** Client cert from keystore (F3), pinned server fingerprint (SEC2)
- **Batching:** Configurable batch size + flush interval
- **Retry:** Exponential backoff (base 1s, max 60s, jitter), max retries 5
- **Circuit Breaker:** 5 failures in 30s → open for 60s
- **Security Exclusion:** Never enqueue reports with `taskType=security`
- **SIMULATION:** In-memory queue, no network, deterministic

---

## 2. Acceptance Criteria (Literal, Testable)

### CTC-1 Central Schema v1 Validation (Shared)
- [ ] **CTC-1.1** `telemetry/central_schema.py` — validator:
  ```python
  CENTRAL_SCHEMA_V1 = {
      "type": "object",
      "required": ["v", "toolId", "taskType", "startedAt", "durationMs", "outcome"],
      "properties": {
          "v": {"const": 1},
          "toolId": {"type": "string", "pattern": "^[a-z0-9-]+$"},
          "projectId": {"type": "string", "pattern": "^[a-z0-9-]+$"},
          "sessionId": {"type": "string", "pattern": "^[a-z0-9-]+$"},
          "taskType": {"enum": ["build", "test", "deploy", "runtime", "sync", "other"]},
          "startedAt": {"type": "integer", "minimum": 0},  # epoch ms
          "durationMs": {"type": "integer", "minimum": 0},
          "outcome": {"enum": ["ok", "fail", "timeout"]},
          "errorCode": {"type": "string", "maxLength": 64},
          "errorSignature": {"type": "string", "maxLength": 128},
          "queueDepth": {"type": "integer", "minimum": 0},
          "version": {"type": "string", "maxLength": 32},
          "seq": {"type": "integer", "minimum": 0},
      },
      "maxProperties": 12,
      "additionalProperties": False
  }

  def validate_report(report: dict) -> ValidationResult:
      # 1. JSON Schema validation
      # 2. Payload size ≤ 4096 bytes (json.dumps)
      # 3. Fingerprint = SHA-256(toolId|taskType|errorCode|errorSignature|versionWindow)
      # 4. Future skew: startedAt ≤ now + 300000ms (5 min)
      # 5. Security exclusion: taskType != "security"
      # 6. seq monotonic per (toolId, projectId, sessionId)
  ```
- [ ] **CTC-1.2** `telemetry/central_schema.rs` — Rust port (exact same logic, shared test vectors)
- [ ] **CTC-1.3** Test vectors: `tests/central_schema_vectors.json` — valid/invalid reports for both implementations
- [ ] **CTC-1.4** Tests: Both validators produce identical results on all vectors

### CTC-2 Python Client (`wasl.telemetry`)
- [ ] **CTC-2.1** `telemetry/client.py` — `CentralTelemetryClient`:
  ```python
  class CentralTelemetryClient:
      def __init__(self, config: TelemetryConfig):
          self.config = config
          self.queue: asyncio.Queue[CentralReport] = asyncio.Queue(maxsize=config.queue_max)
          self.worker_task: Optional[asyncio.Task] = None
          self.circuit_breaker = CircuitBreaker(failure_threshold=5, window=30, recovery=60)

      async def start(self):
          self.worker_task = asyncio.create_task(self._worker())

      async def report(self, report: CentralReport) -> ReportResult:
          # 1. Validate locally (CTC-1)
          # 2. Security exclusion check
          # 3. Enqueue (non-blocking, drop if full with warning)
          # 4. Return {accepted: bool, fingerprint: str, queue_depth: int}

      async def flush(self) -> FlushResult:
          # Wait for queue to drain (max 30s)

      async def status(self) -> ClientStatus:
          # {queue_depth, last_sent, errors, circuit_state}

      async def _worker(self):
          while True:
              batch = await self._collect_batch()
              if not batch: continue
              await self._send_batch(batch)

      async def _send_batch(self, batch: list[CentralReport]):
          # mTLS POST to gateway /telemetry/batch
          # Retry with exponential backoff + jitter
          # Circuit breaker check before each attempt
          # On success: update last_sent, clear errors
          # On failure: re-queue (max 3 requeues), update errors
  ```
- [ ] **CTC-2.2** `TelemetryConfig`:
  ```python
  @dataclass
  class TelemetryConfig:
      enabled: bool = True
      gateway_url: str = "https://gateway.wasl.local:8443"
      client_cert_path: str  # from keystore (F3)
      client_key_path: str   # from keystore (F3)
      ca_cert_path: str      # gateway CA
      server_fingerprint_sha256: str  # SEC2 cert pinning
      batch_size: int = 10
      flush_interval_sec: int = 60
      max_retries: int = 5
      base_retry_sec: float = 1.0
      max_retry_sec: float = 60.0
      queue_max: int = 1000
      simulation: bool = False
  ```
- [ ] **CTC-2.3** mTLS: `aiohttp` with `ssl.SSLContext` — client cert + key, verify server cert + fingerprint
- [ ] **CTC-2.4** SIMULATION: `simulation=True` → captures in `self.sent_reports: list[CentralReport]`, no network
- [ ] **CTC-2.5** Tests: Validation, security exclusion, batching, retry, circuit breaker, SIMULATION, mTLS (mock)

### CTC-3 Rust Client (`wasl-telemetry` crate)
- [ ] **CTC-3.1** `telemetry/src/client.rs` — `CentralTelemetryClient`:
  ```rust
  pub struct CentralTelemetryClient {
      config: TelemetryConfig,
      queue: mpsc::Sender<CentralReport>,
      worker: JoinHandle<()>,
      circuit_breaker: CircuitBreaker,
      status: Arc<RwLock<ClientStatus>>,
  }
  impl CentralTelemetryClient {
      pub async fn new(config: TelemetryConfig) -> Result<Self> { ... }
      pub async fn report(&self, report: CentralReport) -> Result<ReportResult> { ... }
      pub async fn flush(&self) -> Result<FlushResult> { ... }
      pub async fn status(&self) -> ClientStatus { ... }
      async fn worker(&self) { ... }
      async fn send_batch(&self, batch: Vec<CentralReport>) -> Result<()> { ... }
  }
  ```
- [ ] **CTC-3.2** mTLS: `reqwest` with `rustls` — client cert from keystore (F3 trait), pinned fingerprint
- [ ] **CTC-3.3** SIMULATION: `cfg(feature = "simulation")` — in-memory capture
- [ ] **CTC-3.4** Feature flags:
  ```toml
  [features]
  default = ["mtls", "rustls"]
  simulation = []
  mtls = ["reqwest/rustls-tls", "rustls-pemfile"]
  ```
- [ ] **CTC-3.5** Tests: Validation, security exclusion, batching, retry, circuit breaker, SIMULATION, mTLS (mock)

### CTC-4 Shared Test Vectors & Cross-Validation
- [ ] **CTC-4.1** `tests/central_schema_vectors.json`:
  ```json
  {
    "valid": [
      {"v":1,"toolId":"wasl","taskType":"runtime","startedAt":1700000000000,"durationMs":100,"outcome":"ok","seq":1}
    ],
    "invalid": [
      {"v":1,"toolId":"wasl","taskType":"security","startedAt":1700000000000,"durationMs":100,"outcome":"ok"},  // security exclusion
      {"v":1,"toolId":"wasl","taskType":"runtime","startedAt":9999999999999,"durationMs":100,"outcome":"ok"},  // future skew
      {"v":2,"toolId":"wasl","taskType":"runtime","startedAt":1700000000000,"durationMs":100,"outcome":"ok"}   // wrong version
    ],
    "fingerprint_vectors": [
      {"input": {"toolId":"wasl","taskType":"runtime","errorCode":"","errorSignature":"","version":"0.1.0"}, "expected_fingerprint": "sha256..."}
    ]
  }
  ```
- [ ] **CTC-4.2** `tests/test_cross_validation.py` — runs both Python and Rust validators on all vectors, asserts identical results
- [ ] **CTC-4.3** CI: Cross-validation runs on every PR

### CTC-5 Integration Points
- [ ] **CTC-5.1** Core Daemon: `TelemetryClient` in `daemon/src/telemetry.rs` uses `wasl-telemetry` crate
- [ ] **CTC-5.2** Android App: IPC method `telemetry.send` → daemon's `TelemetryClient.report()`
- [ ] **CTC-5.3** Desktop App: IPC method `telemetry.send` → daemon's `TelemetryClient.report()`
- [ ] **CTC-5.4** PH3 Campaign: `physical_campaign.py` uses `wasl.telemetry.CentralTelemetryClient`
- [ ] **CTC-5.5** Validation Tools: `validation/reporter.py` uses `wasl.telemetry` for telemetry emission

### CTC-6 Gates
- [ ] **CTC-6.1** Python client: **IMPLEMENTED** (validation, mTLS, batching, retry, circuit breaker, SIMULATION)
- [ ] **CTC-6.2** Rust client: **IMPLEMENTED** (same features, feature flags, SIMULATION)
- [ ] **CTC-6.3** Shared validation: **IMPLEMENTED** (identical logic, cross-validated)
- [ ] **CTC-6.4** Security exclusion: **IMPLEMENTED** (taskType=security never enqueued)
- [ ] **CTC-6.5** Cert pinning: **IMPLEMENTED** (SHA-256 fingerprint verified on each connection)
- [ ] **CTC-6.6** SIMULATION: **ALL PASSING** (Python + Rust, no network)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `telemetry/__init__.py` | **CREATE** | Python package entry |
| `telemetry/central_schema.py` | **CREATE** | Shared validation logic |
| `telemetry/client.py` | **CREATE** | Python CentralTelemetryClient |
| `telemetry/config.py` | **CREATE** | TelemetryConfig dataclass |
| `telemetry/circuit_breaker.py` | **CREATE** | Circuit breaker implementation |
| `telemetry/retry.py` | **CREATE** | Exponential backoff + jitter |
| `telemetry/simulation.py` | **CREATE** | SIMULATION mode capture |
| `telemetry/Cargo.toml` | **CREATE** | Rust crate manifest |
| `telemetry/src/lib.rs` | **CREATE** | Rust crate entry |
| `telemetry/src/central_schema.rs` | **CREATE** | Rust validation port |
| `telemetry/src/client.rs` | **CREATE** | Rust CentralTelemetryClient |
| `telemetry/src/config.rs` | **CREATE** | Rust TelemetryConfig |
| `telemetry/src/circuit_breaker.rs` | **CREATE** | Rust circuit breaker |
| `telemetry/src/retry.rs` | **CREATE** | Rust retry logic |
| `telemetry/src/simulation.rs` | **CREATE** | Rust SIMULATION mode |
| `tests/central_schema_vectors.json` | **CREATE** | Shared test vectors |
| `tests/test_central_schema_python.py` | **CREATE** | Python validator tests |
| `tests/test_central_schema_rust.rs` | **CREATE** | Rust validator tests |
| `tests/test_cross_validation.py` | **CREATE** | Cross-validation test |
| `tests/test_telemetry_client_python.py` | **CREATE** | Python client tests |
| `tests/test_telemetry_client_rust.rs` | **CREATE** | Rust client tests |
| `scripts/build_telemetry.sh` | **CREATE** | Build script |
| `pyproject.toml` | **UPDATE** | Add telemetry package |

### Dependencies
```python
# Python
aiohttp >= 3.9
pydantic >= 2.0
pyyaml >= 6.0

# Rust (Cargo.toml)
[dependencies]
reqwest = { version = "0.12", features = ["rustls-tls", "json"] }
rustls = "0.23"
rustls-pemfile = "1.0"
tokio = { version = "1", features = ["full"] }
serde = { version = "1", features = ["derive"] }
serde_json = "1.0"
thiserror = "1.0"
tracing = "0.1"
```

### Config Keys
```python
TELEMETRY_DEFAULTS = {
    "telemetry.enabled": True,
    "telemetry.gateway_url": "https://gateway.wasl.local:8443",
    "telemetry.client_cert_path": "",  # set by keystore (F3)
    "telemetry.client_key_path": "",   # set by keystore (F3)
    "telemetry.ca_cert_path": "",      # gateway CA
    "telemetry.server_fingerprint_sha256": "",  # SEC2 cert pinning
    "telemetry.batch_size": 10,
    "telemetry.flush_interval_sec": 60,
    "telemetry.max_retries": 5,
    "telemetry.base_retry_sec": 1.0,
    "telemetry.max_retry_sec": 60.0,
    "telemetry.queue_max": 1000,
    "telemetry.simulation": False,
}
```

---

## 4. Security Considerations

- **mTLS Mandatory:** All connections use client certificate authentication
- **Cert Pinning:** Server fingerprint (SHA-256) verified on every connection (SEC2)
- **Client Cert from Keystore:** Private key never leaves platform keystore (F3: Android Keystore/DPAPI/libsecret)
- **Security Exclusion:** Reports with `taskType=security` dropped at enqueue with audit log
- **Payload Cap:** 4096 bytes enforced locally before send
- **Future Skew:** `startedAt` ≤ now + 300s enforced
- **Queue Limits:** Bounded queue prevents memory exhaustion
- **Circuit Breaker:** Prevents cascade failures to gateway
- **SIMULATION:** Zero network, zero keystore access

---

## 5. Disk Gate Compliance

- Python package: ~100 KB
- Rust crate: ~500 KB source, ~5 MB compiled
- Test vectors: ~10 KB
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor
- **Policy:** Build in `/tmp/wasl-telemetry-build/`, clean after

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create Python package `telemetry/` with validation, client, config, circuit breaker, retry, SIMULATION
2. Create Rust crate `telemetry/` with same features, feature flags
3. Create shared test vectors `tests/central_schema_vectors.json`
4. Write cross-validation test (Python + Rust produce identical results)
5. Write 6 test files (Python validator, Rust validator, cross-validation, Python client, Rust client, SIMULATION)
6. Run all tests — verify cross-validation passes
7. Verify SIMULATION mode works (no network, captures reports)
8. Measure disk before/after
9. Report: `cycle:WASLExec:completed:central-telemetry-client`

**Verification:**
- All CTC-1 through CTC-5 acceptance criteria literally verified
- Central Schema v1 validation identical in Python and Rust (cross-validated)
- Security exclusion: `taskType=security` never enqueued
- Payload cap 4096B enforced
- Future skew ≤300s enforced
- Fingerprint computation matches spec (SHA-256 of toolId|taskType|errorCode|errorSignature|versionWindow)
- mTLS with client cert from keystore, server fingerprint pinning
- Batching (configurable size + flush interval)
- Retry with exponential backoff + jitter (base 1s, max 60s)
- Circuit breaker (5 failures/30s → open 60s)
- SIMULATION mode captures reports in memory, no network
- Integration: Core Daemon, Android App (via IPC), Desktop App (via IPC), PH3 Campaign all use client

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:31:31:central-telemetry-client-spec-delivered
```

---

*Generated by continuous improvement policy cycle 33 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*