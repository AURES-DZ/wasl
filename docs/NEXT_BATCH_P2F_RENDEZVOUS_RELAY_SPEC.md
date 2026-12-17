# NEXT_BATCH_P2F_RENDEZVOUS_RELAY_SPEC

**Project:** WASL
**Batch:** P2-F Self-Hosted Rendezvous/Relay Server
**Phase Gate:** Enables NAT traversal for P2-A cells, provides MCP gateway endpoint for central telemetry, required for production deployment
**Priority:** HIGH — unblocks P2-B transport decision (needs relay for QUIC candidates), enables central telemetry conformance (live transport)
**Dependencies:** F3 keystores (identity), transport layer (mTLS/TCP), central schema (CS spec), QUIC research (archived)
**Disk Gate:** Light work only (stdlib + optional `cryptography` for TLS, no new deps)

---

## 1. Problem Statement

**Current State:**
- Transport: mTLS/TCP baseline (works on LAN only, no NAT traversal)
- QUIC candidates (quinn/iroh) deferred behind `measure_candidate` flag — both need relay for NAT traversal
- Central telemetry: MCP gateway `telemetry_report` expected but no live endpoint — conformance `NOT VERIFIED`
- P2-A cells: Cannot measure across networks (CGNAT, UDP-blocked, two-network scenarios) without relay
- Android 17: Nearby Connections handles some NAT but not all cases; Wi-Fi Direct limited range

**Required State:** Self-hosted Rendezvous/Relay server that:
- Provides **rendezvous** (peer discovery via public endpoint) for NAT traversal
- Provides **relay** (TURN-like) for UDP/TCP traffic when direct connection fails
- Serves as **MCP gateway** for central telemetry (`telemetry_report` endpoint with cert auth)
- Runs on standard VPS (Linux, systemd, Docker)
- Uses existing WASL identity (Ed25519) for authentication
- Integrates with existing transport factory (mTLS/TCP + QUIC shells)
- Honest: `NOT VERIFIED` until deployed and tested with physical P2-A cells

---

## 2. Acceptance Criteria (Literal, Testable)

### P2F-1 Rendezvous Service
- [ ] **P2F-1.1** `core/rendezvous.py` — HTTP/HTTPS service:
  ```python
  class RendezvousServer:
      async def register_peer(peer_id: str, endpoints: list[Endpoint], ttl: int) -> bool
      async def lookup_peer(peer_id: str) -> list[Endpoint] | None
      async def heartbeat(peer_id: str) -> bool
      async def unregister_peer(peer_id: str) -> bool
  ```
- [ ] **P2F-1.2** Endpoint format: `{type: "tcp"|"udp"|"quic", host: str, port: int, fingerprint: str}`
- [ ] **P2F-1.3** Peer registration: POST `/rendezvous/register` with JWT signed by peer identity (Ed25519)
- [ ] **P2F-1.4** Peer lookup: GET `/rendezvous/lookup/{peer_id}` → returns endpoints + TTL
- [ ] **P2F-1.5** Heartbeat: POST `/rendezvous/heartbeat/{peer_id}` every 30s, TTL expiry = 90s
- [ ] **P2F-1.6** In-memory store with TTL cleanup (stdlib `asyncio`, no Redis dependency)
- [ ] **P2F-1.7** Rate limiting: max 10 registrations/peer/hour, max 100 lookups/peer/hour

### P2F-2 Relay Service (TURN-like)
- [ ] **P2F-2.1** `core/relay.py` — TCP/UDP relay:
  ```python
  class RelayServer:
      async def allocate_relay(peer_id: str, protocol: str) -> RelayAllocation
      async def relay_data(allocation_id: str, data: bytes, target: Endpoint) -> int
      async def close_allocation(allocation_id: str) -> None
  ```
- [ ] **P2F-2.2** Allocation: POST `/relay/allocate` → returns `{allocation_id, relay_host, relay_port, expires_at}`
- [ ] **P2F-2.3** Permission model: Peer A allocates, Peer B gets permission via rendezvous
- [ ] **P2F-2.4** Data relay: Raw TCP/UDP proxy (no TLS termination — end-to-end encryption preserved)
- [ ] **P2F-2.5** Bandwidth accounting: Track bytes per allocation for quota enforcement
- [ ] **P2F-2.6** Quota: Default 10 GiB/month per peer identity (configurable)

### P2F-3 MCP Gateway for Central Telemetry
- [ ] **P2F-3.1** `core/mcp_gateway.py` — MCP `telemetry_report` endpoint:
  ```python
  class MCPGateway:
      async def telemetry_report(payload: dict, cert_fingerprint: str) -> dict
  ```
- [ ] **P2F-3.2** Endpoint: POST `/mcp/telemetry_report` with mTLS client cert
- [ ] **P2F-3.3** Validates payload via `core.central_schema.validate_payload()` (CS spec)
- [ ] **P2F-3.4** Validates client cert fingerprint against registered peer identities
- [ ] **P2F-3.5** Forwards to central aggregator (configurable URL) or stores locally
- [ ] **P2F-3.6** Returns `{accepted: true, seq: int}` or `{accepted: false, error: str}`

### P2F-4 Server Deployment & Config
- [ ] **P2F-4.1** `scripts/run_relay_server.py` — entry point:
  ```bash
  run_relay_server.py --config relay.yaml
  ```
- [ ] **P2F-4.2** Config `relay.yaml`:
  ```yaml
  server:
    host: "0.0.0.0"
    https_port: 443
    relay_tcp_port: 3478
    relay_udp_port: 3478
  tls:
    cert_file: "server.pem"
    key_file: "server.key"
    ca_file: "ca.pem"  # for client cert verification
  quotas:
    default_monthly_gib: 10
    max_allocation_hours: 24
  central:
    aggregator_url: "https://telemetry.example.com"  # optional
    tool_id: "wasl"
  ```
- [ ] **P2F-4.3** Systemd unit: `wasl-relay.service`
- [ ] **P2F-4.4** Dockerfile: multi-stage, distroless final, <50MB
- [ ] **P2F-4.5** Health endpoint: GET `/health` → `{status: "ok", uptime_s, peers, allocations}`

### P2F-5 Transport Integration
- [ ] **P2F-5.1** `core/transport.py` — `RelayTransport` class implementing `Transport` interface
- [ ] **P2F-5.2** Fallback chain: Direct mTLS/TCP → Direct QUIC → Relay (TCP) → Relay (UDP)
- [ ] **P2F-5.3** Relay discovery: Via rendezvous lookup (returns relay endpoints)
- [ ] **P2F-5.4** Candidate flag: `measure_candidate=relay` enables relay path in P2-A measurement

### P2F-6 SIMULATION Mode (CI)
- [ ] **P2F-6.1** `core/rendezvous_mock.py`, `core/relay_mock.py`, `core/mcp_gateway_mock.py`
- [ ] **P2F-6.2** Mock rendezvous: In-memory dict, instant register/lookup
- [ ] **P2F-6.3** Mock relay: Loopback proxy, no network
- [ ] **P2F-6.4** Mock MCP gateway: Validates payload via CS, returns accepted
- [ ] **P2F-6.5** All SIMULATION tests <5s, stdlib only

### P2F-7 Tests (SIMULATION, stdlib, <5s)
- [ ] **P2F-7.1** `tests/test_rendezvous.py`: register, lookup, heartbeat, expiry, rate limit
- [ ] **P2F-7.2** `tests/test_relay.py`: allocate, relay data, permission, quota, close
- [ ] **P2F-7.3** `tests/test_mcp_gateway.py`: valid payload accepted, invalid rejected, cert auth
- [ ] **P2F-7.4** `tests/test_relay_transport.py`: fallback chain works, relay path selected
- [ ] **P2F-7.5** Integration: peer A registers → peer B looks up → relay allocation → data flows
- [ ] **P2F-7.6** All tests stdlib only (optional `cryptography` for TLS in real mode only)

### P2F-8 Gates (Unchanged)
- [ ] Central conformance / live transport: `NOT VERIFIED` (this enables live transport)
- [ ] P2-A physical cells: `NOT VERIFIED` (this enables cross-network measurement)
- [ ] Android: `NOT VERIFIED`
- [ ] P2-B: Deferred (this provides relay for QUIC candidates)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `core/rendezvous.py` | **CREATE** | Rendezvous HTTP service |
| `core/relay.py` | **CREATE** | TCP/UDP relay service |
| `core/mcp_gateway.py` | **CREATE** | MCP telemetry_report endpoint |
| `core/rendezvous_mock.py` | **CREATE** | SIMULATION mock |
| `core/relay_mock.py` | **CREATE** | SIMULATION mock |
| `core/mcp_gateway_mock.py` | **CREATE** | SIMULATION mock |
| `core/transport.py` | **MODIFY** | Add `RelayTransport` to factory |
| `scripts/run_relay_server.py` | **CREATE** | Server entry point |
| `config/relay.yaml.example` | **CREATE** | Example config |
| `deploy/systemd/wasl-relay.service` | **CREATE** | Systemd unit |
| `deploy/Dockerfile.relay` | **CREATE** | Docker image |
| `tests/test_rendezvous.py` | **CREATE** | SIMULATION tests |
| `tests/test_relay.py` | **CREATE** | SIMULATION tests |
| `tests/test_mcp_gateway.py` | **CREATE** | SIMULATION tests |
| `tests/test_relay_transport.py` | **CREATE** | SIMULATION tests |

### Rendezvous Service (Simplified)
```python
# core/rendezvous.py
from __future__ import annotations
import asyncio
import time
from dataclasses import dataclass
from typing import Optional

@dataclass
class Endpoint:
    type: str  # tcp, udp, quic
    host: str
    port: int
    fingerprint: str  # peer Ed25519 fingerprint

@dataclass
class PeerRegistration:
    peer_id: str
    endpoints: list[Endpoint]
    expires_at: float
    last_heartbeat: float

class RendezvousServer:
    def __init__(self, max_regs_per_hour: int = 10, max_lookups_per_hour: int = 100):
        self.peers: dict[str, PeerRegistration] = {}
        self.rate_limits: dict[str, list[float]] = {}  # peer_id -> timestamps
    
    async def register_peer(self, peer_id: str, endpoints: list[Endpoint], ttl: int = 300) -> bool:
        # Rate limit check
        if not self._check_rate_limit(peer_id, "register", self.max_regs_per_hour):
            return False
        
        self.peers[peer_id] = PeerRegistration(
            peer_id=peer_id,
            endpoints=endpoints,
            expires_at=time.time() + ttl,
            last_heartbeat=time.time()
        )
        return True
    
    async def lookup_peer(self, peer_id: str) -> Optional[list[Endpoint]]:
        if not self._check_rate_limit(peer_id, "lookup", self.max_lookups_per_hour):
            return None
        
        reg = self.peers.get(peer_id)
        if not reg or reg.expires_at < time.time():
            return None
        return reg.endpoints
    
    async def heartbeat(self, peer_id: str) -> bool:
        reg = self.peers.get(peer_id)
        if not reg:
            return False
        reg.last_heartbeat = time.time()
        reg.expires_at = time.time() + 90  # TTL reset
        return True
    
    def _check_rate_limit(self, peer_id: str, action: str, limit: int) -> bool:
        now = time.time()
        key = f"{peer_id}:{action}"
        timestamps = self.rate_limits.get(key, [])
        timestamps = [t for t in timestamps if now - t < 3600]
        if len(timestamps) >= limit:
            return False
        timestamps.append(now)
        self.rate_limits[key] = timestamps
        return True
    
    async def cleanup_expired(self):
        while True:
            await asyncio.sleep(60)
            now = time.time()
            expired = [pid for pid, reg in self.peers.items() if reg.expires_at < now]
            for pid in expired:
                del self.peers[pid]
```

### Relay Service (Simplified)
```python
# core/relay.py
from __future__ import annotations
import asyncio
import secrets
from dataclasses import dataclass
from typing import Optional

@dataclass
class RelayAllocation:
    allocation_id: str
    peer_id: str
    protocol: str  # tcp, udp
    relay_host: str
    relay_port: int
    expires_at: float
    bytes_used: int = 0
    permitted_peers: set[str] = None  # peer IDs allowed to send to this allocation

class RelayServer:
    def __init__(self, max_allocation_hours: int = 24, default_quota_gib: int = 10):
        self.allocations: dict[str, RelayAllocation] = {}
        self.max_allocation_seconds = max_allocation_hours * 3600
        self.default_quota_bytes = default_quota_gib * 1024**3
    
    async def allocate_relay(self, peer_id: str, protocol: str) -> Optional[RelayAllocation]:
        allocation_id = secrets.token_urlsafe(16)
        # Bind to 0.0.0.0:0 for auto port, or use fixed port range
        # For SIMULATION: return loopback allocation
        allocation = RelayAllocation(
            allocation_id=allocation_id,
            peer_id=peer_id,
            protocol=protocol,
            relay_host="127.0.0.1",  # or public IP
            relay_port=0,  # auto
            expires_at=time.time() + self.max_allocation_seconds,
            permitted_peers=set()
        )
        self.allocations[allocation_id] = allocation
        return allocation
    
    async def add_permission(self, allocation_id: str, peer_id: str) -> bool:
        alloc = self.allocations.get(allocation_id)
        if not alloc:
            return False
        alloc.permitted_peers.add(peer_id)
        return True
    
    async def relay_data(self, allocation_id: str, from_peer: str, data: bytes, target: Endpoint) -> int:
        alloc = self.allocations.get(allocation_id)
        if not alloc or from_peer not in alloc.permitted_peers:
            return 0
        if alloc.bytes_used + len(data) > self.default_quota_bytes:
            return 0
        # In real impl: forward to target via TCP/UDP socket
        # In SIMULATION: loopback
        alloc.bytes_used += len(data)
        return len(data)
```

---

## 4. Security Considerations

- **Authentication:** All rendezvous/relay operations require Ed25519-signed JWT (peer identity)
- **Authorization:** Relay allocations require explicit permission grant via rendezvous
- **Encryption:** Relay is transparent proxy — end-to-end mTLS/QUIC encryption preserved
- **Rate limiting:** Prevents abuse of rendezvous/relay resources
- **Quotas:** Bandwidth limits per peer identity
- **Cert verification:** MCP gateway validates client cert against known peer fingerprints
- **No secrets in logs:** Only peer IDs (fingerprints) and metrics

---

## 5. Disk Gate Compliance

- Zero new Python dependencies (stdlib: `asyncio`, `ssl`, `socket`, `secrets`, `time`)
- Optional `cryptography` for TLS in real mode only (already in deps for mTLS)
- Docker image: distroless, <50MB
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create `core/rendezvous.py`, `core/relay.py`, `core/mcp_gateway.py`
2. Create `core/rendezvous_mock.py`, `core/relay_mock.py`, `core/mcp_gateway_mock.py`
3. Add `RelayTransport` to `core/transport.py` factory
4. Create `scripts/run_relay_server.py` with config loading
5. Create `config/relay.yaml.example`, systemd unit, Dockerfile
6. Write SIMULATION tests for all components
7. Run full test suite (49+ new tests)
8. Measure disk before/after
9. Report: `cycle:WASLExec:completed:p2f-rendezvous-relay`

**Blockers for Physical Verification:**
- Requires public VPS with static IP for real deployment
- Requires TLS certificates (Let's Encrypt or self-signed CA)
- Requires P2-A cells across different NATs to test relay path
- All physical verification remains `NOT VERIFIED` until deployed and tested

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:p2f-rendezvous-relay-spec-delivered
```

---

*Generated by continuous improvement policy cycle 13 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*