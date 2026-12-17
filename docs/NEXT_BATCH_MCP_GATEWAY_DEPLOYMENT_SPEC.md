# NEXT_BATCH_MCP_GATEWAY_DEPLOYMENT_SPEC

**Project:** WASL
**Batch:** MCP Gateway Deployment — Production Gateway for Central Telemetry (Client → Gateway → Collector)
**Phase Gate:** Deploys the MCP gateway that terminates mTLS from Central Telemetry Client and forwards to Collector
**Priority:** HIGH — completes central telemetry transport path, enables production telemetry flow
**Dependencies:** Central Telemetry Client (sender), Central Telemetry Collector (receiver), P2F Relay (cross-network), SEC2 (cert pinning)
**Disk Gate:** Light work only (stdlib + asyncio + ssl)

---

## 1. Problem Statement

**Current State:**
- Central Telemetry Client spec delivered (cycle 17) — sends validated central schema v1 reports via MCP `telemetry_report`
- Central Telemetry Collector spec delivered (cycle 26) — receives via MCP stdio, validates, stores, queries
- P2F Rendezvous/Relay spec delivered (cycle 13) — provides relay infrastructure for cross-network
- SEC Hardening Phase 2 spec delivered (cycle 21) — cert pinning, replay protection, rate limiting
- **Missing:** Production MCP Gateway that:
  - Terminates mTLS from Central Telemetry Client (mutual TLS)
  - Validates client certificates against WASL CA
  - Forwards `telemetry_report` calls to Collector (stdio or HTTP)
  - Handles connection pooling, retry, circuit breaker
  - Provides health/metrics endpoints
  - Deploys as systemd service / Docker container
  - SIMULATION mode for CI testing

**Required State:** MCP Gateway that:
- Listens on TCP port (default 8443) with mTLS
- Validates client cert: signed by WASL CA, not expired, correct EKU
- Forwards JSON-RPC `telemetry_report` to Collector subprocess (stdio) or HTTP endpoint
- Connection pool: max 100 concurrent, 30s idle timeout
- Retry: 3 attempts with exponential backoff (100ms, 200ms, 400ms)
- Circuit breaker: 5 failures in 10s → open 30s
- Rate limit: per-client 100 req/min (reuse SEC2 token bucket)
- Health: `/health` (gateway + collector), `/metrics` (Prometheus)
- Auth: mTLS required, optional client cert allowlist
- Logging: structured JSON, correlation IDs
- SIMULATION: in-memory, mock Collector, no TLS

---

## 2. Acceptance Criteria (Literal, Testable)

### GW-1 mTLS Termination & Client Validation
- [ ] **GW-1.1** `gateway/tls_server.py` — mTLS server:
  ```python
  class MCPGatewayTLS:
      def __init__(self, config: GatewayConfig):
          self.config = config
          self.ssl_context = self._create_ssl_context()
      
      def _create_ssl_context(self) -> ssl.SSLContext:
          ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
          ctx.load_cert_chain(config.server_cert, config.server_key)
          ctx.load_verify_locations(config.ca_cert)
          ctx.verify_mode = ssl.CERT_REQUIRED
          ctx.check_hostname = False
          # Require client cert with EKU clientAuth
          return ctx
      
      async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
          """Handle single mTLS connection."""
          # 1. Get peer cert: writer.get_extra_info('peercert')
          # 2. Validate: not expired, signed by CA, EKU clientAuth
          # 3. Extract client_id from cert CN or SAN
          # 4. Check allowlist (if configured)
          # 5. Create session with client_id, forward to collector
  ```
- [ ] **GW-1.2** Client cert validation: expiration, CA chain, EKU=clientAuth, allowlist (optional)
- [ ] **GW-1.3** Certificate revocation: stub (SIMULATION returns valid), OCSP/CRL configurable
- [ ] **GW-1.4** Tests: Valid cert accepted, expired rejected, wrong CA rejected, missing EKU rejected, allowlist enforced

### GW-2 JSON-RPC Forwarding to Collector
- [ ] **GW-2.1** `gateway/forwarder.py` — forwards `telemetry_report`:
  ```python
  class CollectorForwarder:
      def __init__(self, config: GatewayConfig):
          self.config = config
          self.collector_proc: Optional[asyncio.subprocess.Process] = None
          self.http_session: Optional[aiohttp.ClientSession] = None
      
      async def start(self):
          if config.collector_mode == "stdio":
              self.collector_proc = await asyncio.create_subprocess_exec(
                  sys.executable, "-m", "collector.main",
                  stdin=asyncio.subprocess.PIPE,
                  stdout=asyncio.subprocess.PIPE,
                  stderr=asyncio.subprocess.PIPE
              )
          elif config.collector_mode == "http":
              self.http_session = aiohttp.ClientSession()
      
      async def forward(self, request: JSONRPCRequest, client_id: str) -> JSONRPCResponse:
          """Forward telemetry_report to collector."""
          # Add correlation_id, client_id to request
          # If stdio: write JSON line to stdin, read response from stdout
          # If HTTP: POST to collector endpoint
          # Handle collector crash/restart
          # Apply retry + circuit breaker
  ```
- [ ] **GW-2.2** Two collector modes: `stdio` (subprocess) and `http` (collector HTTP API)
- [ ] **GW-2.3** Correlation IDs: Generated per request, logged throughout
- [ ] **GW-2.4** Tests: stdio mode, HTTP mode, collector crash recovery, malformed requests

### GW-3 Connection Pool & Resilience
- [ ] **GW-3.1** `gateway/pool.py` — connection management:
  ```python
  class ConnectionPool:
      max_connections: int = 100
      idle_timeout_s: float = 30.0
      
      async def acquire(self, client_id: str) -> Connection:
          """Get or create connection for client."""
          # Per-client connection tracking
          # Enforce max_connections globally
          # Cleanup idle connections
      
      async def release(self, conn: Connection):
          """Return connection to pool or close."""
  ```
- [ ] **GW-3.2** Retry policy: 3 attempts, exponential backoff (100ms, 200ms, 400ms)
- [ ] **GW-3.3** Circuit breaker: 5 failures in 10s → open 30s → half-open test
- [ ] **GW-3.4** Rate limiting: Per-client token bucket (100 req/min, burst 20) — reuse SEC2 `RateLimiter`
- [ ] **GW-3.5** Tests: Pool exhaustion, idle cleanup, retry success, circuit breaker open/half-open/closed, rate limit enforcement

### GW-4 Health, Metrics & Logging
- [ ] **GW-4.1** `gateway/health.py` — health endpoints:
  ```python
  @app.get("/health")
  async def health() -> HealthResponse:
      return HealthResponse(
          status="healthy",
          gateway="running",
          collector=await check_collector_health(),
          uptime_s=time.time() - start_time,
          active_connections=pool.active_count(),
          circuit_breaker_state=cb.state
      )
  
  @app.get("/metrics")
  async def metrics() -> Response:
      """Prometheus format."""
      return Response(content=generate_prometheus_metrics(), media_type="text/plain")
  ```
- [ ] **GW-4.2** Prometheus metrics:
  - `gateway_requests_total{method,status,client_id}`
  - `gateway_request_duration_seconds{method}`
  - `gateway_active_connections`
  - `gateway_collector_forward_duration_seconds`
  - `gateway_circuit_breaker_state{state}` (0=closed,1=open,2=half-open)
  - `gateway_rate_limit_exceeded_total{client_id}`
  - `gateway_tls_handshake_duration_seconds`
  - `gateway_cert_validation_duration_seconds`
- [ ] **GW-4.3** Structured JSON logging with correlation IDs
- [ ] **GW-4.4** Tests: Health endpoint, metrics format, log structure, correlation ID propagation

### GW-5 Deployment & Configuration
- [ ] **GW-5.1** `config/gateway.yaml` — gateway configuration:
  ```yaml
  gateway:
    listen_addr: "0.0.0.0:8443"
    server_cert: "/etc/wasl/gateway/server.crt"
    server_key: "/etc/wasl/gateway/server.key"
    ca_cert: "/etc/wasl/gateway/ca.crt"
    client_allowlist: []  # optional list of CNs/SANs
    collector_mode: "stdio"  # stdio|http
    collector_http_url: "http://127.0.0.1:8080"  # for http mode
    max_connections: 100
    idle_timeout_s: 30
    retry_attempts: 3
    retry_base_delay_ms: 100
    circuit_breaker_threshold: 5
    circuit_breaker_window_s: 10
    circuit_breaker_open_s: 30
    rate_limit_rpm: 100
    rate_limit_burst: 20
    log_level: "INFO"
    log_format: "json"
  ```
- [ ] **GW-5.2** `deploy/systemd/wasl-gateway.service` — systemd unit:
  ```ini
  [Unit]
  Description=WASL MCP Gateway
  After=network.target
  
  [Service]
  Type=simple
  User=wasl
  Group=wasl
  ExecStart=/usr/local/bin/wasl-gateway --config /etc/wasl/gateway.yaml
  Restart=on-failure
  RestartSec=5
  StandardOutput=journal
  StandardError=journal
  
  [Install]
  WantedBy=multi-user.target
  ```
- [ ] **GW-5.3** `deploy/docker/Dockerfile.gateway` — Docker image:
  ```dockerfile
  FROM python:3.12-slim
  COPY --from=builder /app /app
  WORKDIR /app
  EXPOSE 8443
  ENTRYPOINT ["wasl-gateway"]
  CMD ["--config", "/etc/wasl/gateway.yaml"]
  ```
- [ ] **GW-5.4** `scripts/generate_certs.py` — cert generation for testing:
  ```bash
  # Generates: CA, server cert, client certs (for Client + tests)
  # Usage: generate_certs.py --out /etc/wasl/gateway --client-cn wasl-client
  ```
- [ ] **GW-5.5** Tests: Config parsing, systemd unit syntax, Docker build, cert generation

### GW-6 SIMULATION Mode (CI, <30s)
- [ ] **GW-6.1** `--simulation` flag: No TLS, mock Collector, in-memory
- [ ] **GW-6.2** Mock Collector: Accepts `telemetry_report`, returns `{accepted: true, fingerprint: "sim:..."}`
- [ ] **GW-6.3** No cert files needed in SIMULATION
- [ ] **GW-6.4** Full flow: Client → Gateway (mock TLS) → Mock Collector → response
- [ ] **GW-6.5** Tests: All GW-1 through GW-5 in SIMULATION

### GW-7 Gates
- [ ] **GW-7.1** mTLS termination: **IMPLEMENTED** (validates client cert, CA, EKU, allowlist)
- [ ] **GW-7.2** JSON-RPC forwarding: **IMPLEMENTED** (stdio + HTTP modes, correlation IDs)
- [ ] **GW-7.3** Connection pool: **IMPLEMENTED** (max 100, idle cleanup)
- [ ] **GW-7.4** Resilience: **IMPLEMENTED** (retry 3x, circuit breaker, rate limit)
- [ ] **GW-7.5** Health/Metrics: **IMPLEMENTED** (/health, /metrics Prometheus)
- [ ] **GW-7.6** Logging: **IMPLEMENTED** (JSON, correlation IDs)
- [ ] **GW-7.7** Deployment: **IMPLEMENTED** (systemd, Docker, cert generation)
- [ ] **GW-7.8** SIMULATION: **ALL PASSING** (<30s)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `gateway/tls_server.py` | **CREATE** | mTLS server with client cert validation |
| `gateway/forwarder.py` | **CREATE** | JSON-RPC forwarding to Collector (stdio/HTTP) |
| `gateway/pool.py` | **CREATE** | Connection pool with limits |
| `gateway/resilience.py` | **CREATE** | Retry, circuit breaker, rate limit (reuse SEC2) |
| `gateway/health.py` | **CREATE** | Health + metrics endpoints (FastAPI) |
| `gateway/main.py` | **CREATE** | Entry point, config, lifecycle |
| `gateway/config.py` | **CREATE** | Configuration schema |
| `config/gateway.yaml.template` | **CREATE** | Template config |
| `deploy/systemd/wasl-gateway.service` | **CREATE** | systemd unit |
| `deploy/docker/Dockerfile.gateway` | **CREATE** | Docker image |
| `scripts/generate_certs.py` | **CREATE** | Cert generation for testing |
| `tests/test_gateway_tls.py` | **CREATE** | mTLS validation tests |
| `tests/test_gateway_forwarder.py` | **CREATE** | Forwarding tests |
| `tests/test_gateway_pool.py` | **CREATE** | Pool tests |
| `tests/test_gateway_resilience.py` | **CREATE** | Resilience tests |
| `tests/test_gateway_health.py` | **CREATE** | Health/metrics tests |
| `tests/test_gateway_integration.py` | **CREATE** | Full SIMULATION flow |

### Dependencies
- `aiohttp` (for HTTP collector mode) — optional, stdio mode is default
- `fastapi`, `uvicorn` (for health/metrics HTTP endpoints)
- `cryptography` (for cert validation) — already in deps
- **Policy:** stdio collector mode = zero new deps; HTTP collector mode = aiohttp only

### Config Keys (add to `core/settings.py` or gateway config)
```python
GATEWAY_DEFAULTS = {
    "gateway.listen_addr": "0.0.0.0:8443",
    "gateway.server_cert": "",
    "gateway.server_key": "",
    "gateway.ca_cert": "",
    "gateway.client_allowlist": [],
    "gateway.collector_mode": "stdio",
    "gateway.collector_http_url": "http://127.0.0.1:8080",
    "gateway.max_connections": 100,
    "gateway.idle_timeout_s": 30.0,
    "gateway.retry_attempts": 3,
    "gateway.retry_base_delay_ms": 100,
    "gateway.circuit_breaker_threshold": 5,
    "gateway.circuit_breaker_window_s": 10,
    "gateway.circuit_breaker_open_s": 30,
    "gateway.rate_limit_rpm": 100,
    "gateway.rate_limit_burst": 20,
    "gateway.log_level": "INFO",
    "gateway.log_format": "json",
}
```

---

## 4. Security Considerations

- **mTLS mandatory:** No plaintext, no cert-less connections
- **Client cert validation:** Full chain to WASL CA, expiration, EKU=clientAuth
- **Allowlist optional:** Additional CN/SAN allowlist for defense in depth
- **Rate limiting:** Per-client (cert-based identity), prevents DoS
- **Circuit breaker:** Protects collector from cascade failure
- **Correlation IDs:** Full request tracing for audit
- **No secrets in logs:** Certs, keys, raw reports never logged
- **Collector isolation:** Gateway runs as `wasl` user, collector as separate process
- **SIMULATION:** Zero TLS, zero external access, fully self-contained

---

## 5. Disk Gate Compliance

- New deps: `aiohttp` (optional, HTTP collector mode), `fastapi`, `uvicorn` (health/metrics)
- stdio collector mode = zero new Python deps
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor
- Cert files: ~2-5 KB each, minimal

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create 7 gateway modules (tls_server, forwarder, pool, resilience, health, main, config)
2. Create deployment artifacts (systemd, Docker, cert generation)
3. Write 6 SIMULATION test files
4. Run full SIMULATION: Client → Gateway → Mock Collector → response
5. Verify mTLS validation, forwarding, resilience, health/metrics
6. Measure disk before/after
7. Report: `cycle:WASLExec:completed:mcp-gateway-deployment`

**Verification:**
- All GW-1 through GW-6 acceptance criteria literally verified
- mTLS accepts valid client cert, rejects invalid/expired/wrong CA/missing EKU
- Forwards `telemetry_report` to Collector (stdio + HTTP modes)
- Connection pool enforces limits, cleans up idle
- Retry (3x exponential), circuit breaker (5/10/30), rate limit (100/min) all functional
- Health endpoint shows gateway+collector status, metrics in Prometheus format
- Structured JSON logs with correlation IDs
- systemd unit valid, Docker builds, cert generation works
- SIMULATION completes in <30s

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:25:25:mcp-gateway-deployment-spec-delivered
```

---

*Generated by continuous improvement policy cycle 27 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*