# NEXT_BATCH_CENTRAL_TELEMETRY_COLLECTOR_SPEC

**Project:** WASL
**Batch:** Central Telemetry Collector — MCP Server for Collecting, Storing, and Querying Telemetry
**Phase Gate:** Completes the central telemetry loop (Client → Gateway → Collector); required for PH3 campaign analysis and P2-B decision
**Priority:** HIGH — unblocks central telemetry persistence and querying for all campaigns
**Dependencies:** Central Telemetry Client (schema v1, mTLS), MCP Gateway Deployment (transport), MCP SDK (FastMCP or TypeScript)
**Disk Gate:** Moderate (MCP server + storage + query engine)

---

## 1. Problem Statement

**Current State:**
- Central Schema v1 defined (fetched from GitHub `my-main:docs/TELEMETRY-AGGREGATOR.md`)
- Central Telemetry Client spec delivered — Python + Rust clients with mTLS, validation, batching
- MCP Gateway Deployment spec delivered — mTLS gateway terminating client connections
- PH3 Campaign spec delivered — needs to query telemetry for analysis
- Validation Tools spec delivered — needs to emit telemetry to central loop
- **Missing:** **Central Telemetry Collector** — an MCP server that:
  - Receives telemetry reports via MCP `telemetry_report` method (from Gateway)
  - Validates against Central Schema v1 (reuse Client validation logic)
  - Persists to storage (SQLite for SIMULATION, PostgreSQL for production)
  - Provides MCP resources/tools for querying: by toolId, taskType, time range, outcome, fingerprint
  - Supports aggregation: counts, durations, error rates, regression detection
  - Exposes MCP resource: `telemetry://reports/{fingerprint}` for deduplication
  - Implements retention policy (configurable, default 90 days)
  - Runs in SIMULATION mode (in-memory, no persistence)
  - Integrates with MCP Gateway (Gateway forwards `telemetry_report` to Collector)

**Required State:** Central Telemetry Collector that:
- **MCP Server:** Implements `telemetry_report` method + query resources/tools
- **Schema Validation:** Reuses Central Schema v1 validator (identical to Client)
- **Storage:** SQLite (SIMULATION) / PostgreSQL (production) with indices
- **Query API:** MCP resources for time-range, toolId, taskType, outcome, fingerprint
- **Aggregation:** Built-in analytics (count, avg/p50/p95 duration, error rate, regression)
- **Deduplication:** Fingerprint-based (SHA-256 of toolId|taskType|errorCode|errorSignature|versionWindow)
- **Retention:** Configurable TTL, automatic cleanup
- **SIMULATION:** In-memory storage, deterministic, no external deps

---

## 2. Acceptance Criteria (Literal, Testable)

### CTCOL-1 MCP Server & Methods
- [ ] **CTCOL-1.1** `collector/server.py` — FastMCP server:
  ```python
  from fastmcp import FastMCP
  from telemetry.central_schema import validate_report, CentralReport

  mcp = FastMCP("wasl-telemetry-collector")

  @mcp.tool()
  async def telemetry_report(report: dict) -> TelemetryReportResult:
      """Receive a telemetry report from Gateway."""
      # 1. Validate via Central Schema v1 (reuse Client validator)
      # 2. Security exclusion check (taskType != "security")
      # 3. Compute fingerprint
      # 4. Check deduplication (fingerprint + seq)
      # 5. Persist to storage
      # 6. Return {accepted: bool, fingerprint: str, duplicate: bool, stored_at: int}

  @mcp.tool()
  async def telemetry_batch(reports: list[dict]) -> TelemetryBatchResult:
      """Receive batch of reports (from Client batching)."""
      # Process each, return aggregate result

  @mcp.resource("telemetry://reports/{fingerprint}")
  async def get_report(fingerprint: str) -> TelemetryReport:
      """Get single report by fingerprint."""

  @mcp.resource("telemetry://query")
  async def query_reports(
      tool_id: str = None,
      task_type: str = None,
      outcome: str = None,
      started_after: int = None,
      started_before: int = None,
      limit: int = 100,
      offset: int = 0
  ) -> TelemetryQueryResult:
      """Query reports with filters."""

  @mcp.resource("telemetry://aggregations")
  async def get_aggregations(
      tool_id: str = None,
      task_type: str = None,
      window: str = "1h"  # 1h, 24h, 7d, 30d
  ) -> TelemetryAggregations:
      """Aggregated metrics for dashboard."""
  ```
- [ ] **CTCOL-1.2** Method signatures match Central Schema v1 exactly
- [ ] **CTCOL-1.3** Error responses: validation_error, duplicate, storage_error, unauthorized
- [ ] **CTCOL-1.4** Tests: All methods work, validation rejects invalid, deduplication works

### CTCOL-2 Storage Layer
- [ ] **CTCOL-2.1** `collector/storage.py` — Storage abstraction:
  ```python
  class TelemetryStorage:
      async def init(self): ...  # Create tables/indices
      async def insert(self, report: CentralReport) -> InsertResult: ...
      async def insert_batch(self, reports: list[CentralReport]) -> BatchResult: ...
      async def get_by_fingerprint(self, fingerprint: str) -> Optional[CentralReport]: ...
      async def query(self, filters: QueryFilters) -> QueryResult: ...
      async def aggregate(self, agg_request: AggregationRequest) -> AggregationResult: ...
      async def cleanup_retention(self, ttl_days: int) -> CleanupResult: ...
      async def close(self): ...
  ```
- [ ] **CTCOL-2.2** SQLite backend (`storage_sqlite.py`):
  ```sql
  CREATE TABLE telemetry_reports (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      fingerprint TEXT NOT NULL UNIQUE,
      tool_id TEXT NOT NULL,
      project_id TEXT,
      session_id TEXT,
      task_type TEXT NOT NULL,
      started_at INTEGER NOT NULL,
      duration_ms INTEGER NOT NULL,
      outcome TEXT NOT NULL,
      error_code TEXT,
      error_signature TEXT,
      queue_depth INTEGER,
      version TEXT,
      seq INTEGER,
      payload_json TEXT NOT NULL,  -- full report for replay
      received_at INTEGER NOT NULL,  -- collector receipt time
      INDEX idx_tool_task (tool_id, task_type),
      INDEX idx_started (started_at),
      INDEX idx_outcome (outcome),
      INDEX idx_fingerprint (fingerprint)
  );
  ```
- [ ] **CTCOL-2.3** PostgreSQL backend (`storage_postgres.py`) — same schema, asyncpg
- [ ] **CTCOL-2.4** SIMULATION backend (`storage_sim.py`) — in-memory dict, no persistence
- [ ] **CTCOL-2.5** Config: `storage.backend = "sqlite|postgres|simulation"`
- [ ] **CTCOL-2.6** Tests: CRUD, query filters, aggregation, retention cleanup, SIMULATION

### CTCOL-3 Query & Aggregation
- [ ] **CTCOL-3.1** Query filters (all optional, combinable):
  - `tool_id`, `project_id`, `session_id`, `task_type`, `outcome`
  - `started_after`, `started_before` (epoch ms)
  - `limit`, `offset` for pagination
- [ ] **CTCOL-3.2** Aggregation metrics (per toolId/taskType/window):
  - `count_total`, `count_ok`, `count_fail`, `count_timeout`
  - `duration_avg`, `duration_p50`, `duration_p95`, `duration_p99`
  - `error_rate` (fail+timeout / total)
  - `unique_fingerprints`, `unique_sessions`
  - `regression_flags` (from RegressionDetector if available)
- [ ] **CTCOL-3.3** Time windows: `1h`, `24h`, `7d`, `30d`, `all`
- [ ] **CTCOL-3.4** Tests: All filter combinations, aggregation accuracy, window boundaries

### CTCOL-4 Deduplication & Fingerprinting
- [ ] **CTCOL-4.1** Fingerprint computation (matches Client/Gateway):
  ```python
  def compute_fingerprint(report: CentralReport) -> str:
      version_window = report.version.split(".")[0]  # major version
      parts = [
          report.tool_id,
          report.task_type,
          report.error_code or "",
          report.error_signature or "",
          version_window
      ]
      return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]
  ```
- [ ] **CTCOL-4.2** Deduplication: Same fingerprint + same seq → duplicate (return existing)
- [ ] **CTCOL-4.3** Different seq with same fingerprint → new version (store both, flag)
- [ ] **CTCOL-4.4** Tests: Fingerprint matches Client, deduplication works, versioning works

### CTCOL-5 Retention & Maintenance
- [ ] **CTCOL-5.1** Configurable retention (default 90 days):
  ```python
  RETENTION_DEFAULTS = {
      "telemetry.retention_days": 90,
      "telemetry.cleanup_interval_hours": 24,
      "telemetry.max_storage_gb": 10,
  }
  ```
- [ ] **CTCOL-5.2** Background cleanup task: Runs every `cleanup_interval_hours`, deletes `started_at < now - retention_days`
- [ ] **CTCOL-5.3** Storage quota: If `max_storage_gb` exceeded, trigger aggressive cleanup (oldest first)
- [ ] **CTCOL-5.4** Tests: Retention cleanup, quota enforcement, SIMULATION (no-op)

### CTCOL-6 MCP Gateway Integration
- [ ] **CTCOL-6.1** Gateway forwards `telemetry_report`/`telemetry_batch` to Collector via MCP
- [ ] **CTCOL-6.2** Collector exposes MCP endpoint: `stdio` or `http` (configurable)
- [ ] **CTCOL-6.3** Gateway config: `collector.endpoint = "stdio://collector"` or `http://collector:8080/mcp`
- [ ] **CTCOL-6.4** Tests: Gateway → Collector round-trip, batch forwarding, error propagation

### CTCOL-7 SIMULATION Mode
- [ ] **CTCOL-7.1** `--simulation` flag / `TELEMETRY_SIMULATION=1`:
  - Storage: `storage_sim.py` (in-memory dict)
  - No external dependencies
  - Deterministic IDs (incrementing counter)
  - All methods functional
- [ ] **CTCOL-7.2** Headless test: `python -m collector.server --simulation` starts, accepts MCP calls
- [ ] **CTCOL-7.3** Tests: Full Collector flow in SIMULATION (report → query → aggregate)

### CTCOL-8 Gates
- [ ] **CTCOL-8.1** MCP Server: **IMPLEMENTED** (telemetry_report, telemetry_batch, query resources)
- [ ] **CTCOL-8.2** Storage: **IMPLEMENTED** (SQLite/PostgreSQL/SIMULATION, indices, retention)
- [ ] **CTCOL-8.3** Query: **IMPLEMENTED** (filters, pagination, aggregation)
- [ ] **CTCOL-8.4** Deduplication: **IMPLEMENTED** (fingerprint matches Client, seq versioning)
- [ ] **CTCOL-8.5** Retention: **IMPLEMENTED** (configurable TTL, background cleanup, quota)
- [ ] **CTCOL-8.6** Gateway Integration: **IMPLEMENTED** (MCP forward, error handling)
- [ ] **CTCOL-8.7** SIMULATION: **ALL PASSING** (no external deps, deterministic)
- [ ] **CTCOL-8.8** Schema Reuse: **IMPLEMENTED** (identical validator to Client, cross-validated)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `collector/__init__.py` | **CREATE** | Package entry |
| `collector/server.py` | **CREATE** | FastMCP server with methods/resources |
| `collector/storage.py` | **CREATE** | Storage abstraction |
| `collector/storage_sqlite.py` | **CREATE** | SQLite backend |
| `collector/storage_postgres.py` | **CREATE** | PostgreSQL backend |
| `collector/storage_sim.py` | **CREATE** | SIMULATION backend |
| `collector/query.py` | **CREATE** | Query builder + filters |
| `collector/aggregation.py` | **CREATE** | Aggregation engine |
| `collector/retention.py` | **CREATE** | Retention cleanup task |
| `collector/fingerprint.py` | **CREATE** | Fingerprint computation (shared) |
| `collector/config.py` | **CREATE** | Configuration |
| `collector/main.py` | **CREATE** | CLI entry point |
| `tests/test_collector_server.py` | **CREATE** | MCP method tests |
| `tests/test_collector_storage.py` | **CREATE** | Storage backend tests |
| `tests/test_collector_query.py` | **CREATE** | Query/aggregation tests |
| `tests/test_collector_dedup.py` | **CREATE** | Deduplication tests |
| `tests/test_collector_retention.py` | **CREATE** | Retention tests |
| `tests/test_collector_simulation.py` | **CREATE** | SIMULATION tests |
| `tests/test_collector_gateway_integration.py` | **CREATE** | Gateway → Collector tests |
| `scripts/run_collector.py` | **CREATE** | Run script |
| `pyproject.toml` | **UPDATE** | Add collector package, FastMCP dep |

### Dependencies
```python
# Python
fastmcp >= 0.1.0  # or mcp[fastmcp]
aiohttp >= 3.9
aiosqlite >= 0.19
asyncpg >= 0.29  # optional, for PostgreSQL
pydantic >= 2.0
pyyaml >= 6.0
```

### Config Keys
```python
COLLECTOR_DEFAULTS = {
    "collector.host": "0.0.0.0",
    "collector.port": 8080,
    "collector.transport": "http",  # http|stdio
    "collector.storage_backend": "sqlite",  # sqlite|postgres|simulation
    "collector.sqlite_path": "telemetry.db",
    "collector.postgres_dsn": "",
    "collector.retention_days": 90,
    "collector.cleanup_interval_hours": 24,
    "collector.max_storage_gb": 10,
    "collector.simulation": False,
}
```

---

## 4. Security Considerations

- **Schema Validation:** All incoming reports validated against Central Schema v1 (same as Client)
- **Security Exclusion:** `taskType=security` rejected at ingestion (matches Client/Gateway)
- **No Auth in SIMULATION:** Production requires Gateway mTLS termination (Gateway authenticates clients)
- **Storage Encryption:** At-rest encryption for PostgreSQL (TDE), SQLite (SQLCipher optional)
- **Fingerprint Privacy:** Fingerprints are SHA-256 hashes, not reversible
- **Retention:** Automatic cleanup prevents indefinite storage
- **SIMULATION:** Zero network, zero persistence, fully isolated

---

## 5. Disk Gate Compliance

- Collector code: ~200 KB
- SQLite DB: ~1-100 MB (depends on volume, retention)
- PostgreSQL: External, not counted in project disk
- SIMULATION: In-memory only
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor
- **Policy:** Run in `/tmp/wasl-collector/`, clean after

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create MCP server `collector/` with FastMCP (telemetry_report, telemetry_batch, query resources)
2. Implement storage abstraction with 3 backends (SQLite, PostgreSQL, SIMULATION)
3. Implement query engine with filters + pagination
4. Implement aggregation engine (counts, durations, error rates, windows)
5. Implement fingerprint computation (matching Client/Gateway exactly)
6. Implement deduplication (fingerprint + seq) and versioning
7. Implement retention cleanup (configurable TTL, background task, quota)
8. Implement Gateway integration (MCP forward)
9. Write 7 test files (server, storage, query, dedup, retention, simulation, gateway)
10. Run all tests — verify SIMULATION passes, cross-validate fingerprint with Client
11. Measure disk before/after
12. Report: `cycle:WASLExec:completed:central-telemetry-collector`

**Verification:**
- All CTCOL-1 through CTCOL-7 acceptance criteria literally verified
- MCP server exposes `telemetry_report`, `telemetry_batch`, `telemetry://reports/{fingerprint}`, `telemetry://query`, `telemetry://aggregations`
- Central Schema v1 validation identical to Client (reuse `telemetry.central_schema`)
- Security exclusion: `taskType=security` rejected at ingestion
- Storage: SQLite/PostgreSQL/SIMULATION backends work, indices created
- Query: All filter combinations work, pagination works
- Aggregation: Metrics accurate (count, avg/p50/p95/p99 duration, error rate)
- Fingerprint: Matches Client computation exactly (cross-validated)
- Deduplication: Same fingerprint+seq → duplicate, different seq → versioned
- Retention: Background cleanup works, quota enforcement works
- Gateway Integration: Gateway forwards to Collector via MCP
- SIMULATION: Full flow works with in-memory storage, no external deps

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:32:32:central-telemetry-collector-spec-delivered
```

---

*Generated by continuous improvement policy cycle 34 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*