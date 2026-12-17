# NEXT_BATCH_F6_CLI_PEER_PRESENCE_SPEC

**Project:** WASL
**Batch:** F6 CLI Peer Presence — Transient Local Discovery & Peer Status
**Phase Gate:** Implements `wasl peers` / `wasl peer-info` commands with 60s cache, no continuous broadcast
**Priority:** HIGH — completes core CLI triad (transfer, sync, presence), depends on F2/F2b discovery
**Dependencies:** F2 mDNS query client, F2b mDNS advertisement, transport layer (for peer-info detail), CS schema (telemetry)
**Disk Gate:** Light work only (stdlib)

---

## 1. Problem Statement

**Current State:**
- F2: mDNS/DNS-SD query client for `_wasl._tcp.local` (RFC 6762/6763)
- F2b: mDNS advertisement service announcing `_wasl._tcp.local` with TXT `fp/p/v`
- Transport: mTLS/TCP with SEC2 protections
- Identity: Ed25519 keys in OS keystore (F3), fingerprints available
- **Missing:** CLI for peer presence:
  - `wasl peers` — list discovered peers (table/JSON/quiet)
  - `wasl peer-info <fingerprint>` — detailed peer status (via transport)
  - 60-second cache (no continuous broadcast, transient discovery)
  - Honest: Shows `NOT VERIFIED` for physical capabilities until P2-A measured

**Required State:** Peer presence CLI that:
- Queries mDNS for `_wasl._tcp.local` (uses F2 client)
- Displays peer list: fingerprint, name, port, version, last seen, transport status
- On-demand peer-info: connects via transport to get detailed status (battery, storage, OS, capabilities)
- Caches results for 60 seconds (configurable)
- Output formats: table (default), JSON, quiet (fingerprints only)
- No continuous broadcast — only queries on command invocation
- SIMULATION mode for CI (mock mDNS responses)
- Telemetry for peer query events

---

## 2. Acceptance Criteria (Literal, Testable)

### F6-1 Peer Discovery (mDNS Query)
- [ ] **F6-1.1** `core/peer_discovery.py` — discovery logic:
  ```python
  @dataclass
  class DiscoveredPeer:
      fingerprint: str      # from TXT fp=
      name: str             # from mDNS instance name
      port: int             # from TXT p=
      version: str          # from TXT v=
      ip: str               # from mDNS A/AAAA record
      hostname: str         # from mDNS PTR/SRV
      last_seen: int        # timestamp ms
      source: str           # "mdns" | "cache"
  
  class PeerDiscovery:
      def __init__(self, cache_ttl_s: int = 60):
          self.cache_ttl_s = cache_ttl_s
          self._cache: dict[str, DiscoveredPeer] = {}
          self._cache_time: dict[str, int] = {}
      
      async def discover(self, force_refresh: bool = False) -> list[DiscoveredPeer]:
          """Query mDNS for _wasl._tcp.local, update cache, return peers."""
          if not force_refresh and self._cache_valid():
              return list(self._cache.values())
          # Use F2 mDNS query client
          peers = await self._query_mdns()
          self._update_cache(peers)
          return peers
      
      def _cache_valid(self) -> bool:
          now = int(time.time() * 1000)
          return all(now - t < self.cache_ttl_s * 1000 for t in self._cache_time.values())
  ```
- [ ] **F6-1.2** Uses `core/discovery.py` mDNS query client (F2) — no new mDNS code
- [ ] **F6-1.3** Parses TXT record allowlist: `fp` (fingerprint), `p` (port), `v` (version) — silent drop on malformed
- [ ] **F6-1.4** Cache: 60s default, configurable via `discovery.cache_ttl_s`
- [ ] **F6-1.5** Tests: Cache hit/miss, TXT parsing, malformed TXT ignored, force refresh

### F6-2 Peer Info (Transport Detail)
- [ ] **F6-2.1** `core/peer_info.py` — detailed peer status via transport:
  ```python
  @dataclass
  class PeerInfo:
      fingerprint: str
      name: str
      # Transport connection
      transport_connected: bool
      transport_type: str        # "mtls-tcp" | "quinn" | "iroh" | "relay-tcp" | "relay-udp"
      # Device info (from peer)
      device_name: str
      device_model: str
      os: str                    # "android" | "windows" | "linux"
      os_version: str
      # Runtime status
      battery_percent: Optional[int]
      storage_free_gb: Optional[float]
      cpu_percent: Optional[float]
      ram_free_gb: Optional[float]
      # Capabilities
      supports_quick_send: bool
      supports_folder_sync: bool
      supports_relay: bool
      # Verification status
      p2a_verified: bool         # True if cell MEASURED
      central_conformance: bool
  
  async def get_peer_info(fingerprint: str, endpoint: str, 
                          timeout_s: float = 10.0) -> Optional[PeerInfo]:
      """Connect via transport, request peer status, return PeerInfo."""
      # 1. Connect to endpoint (from discovery) with identity pinning
      # 2. Send PEER_INFO_REQUEST frame
      # 3. Receive PEER_INFO_RESPONSE frame
      # 4. Validate response fingerprint matches requested
      # 5. Return parsed PeerInfo
  ```
- [ ] **F6-2.2** Frame types (extend transport):
  - `PEER_INFO_REQUEST`: `{requester_fingerprint: str}`
  - `PEER_INFO_RESPONSE`: `{peer_info_json: str}` (json of PeerInfo fields)
- [ ] **F6-2.3** Connection: Uses SEC2 transport (cert pinning, replay, rate limit)
- [ ] **F6-2.4** Timeout: 10s default, configurable
- [ ] **F6-2.5** Tests: Successful query, timeout, fingerprint mismatch, transport error

### F6-3 CLI Commands
- [ ] **F6-3.1** `cli/peers.py` — peer commands:
  ```bash
  wasl peers [--json] [--quiet] [--refresh]
  wasl peer-info <fingerprint> [--json] [--timeout 10]
  ```
- [ ] **F6-3.2** `wasl peers` output formats:
  - **Table (default):**
    ```
    FINGERPRINT                    NAME           PORT  VERSION  LAST_SEEN  SOURCE
    sha256:abc123...               Phone-Pixel    54321 0.2.0    2s ago     mdns
    sha256:def456...               Laptop-Ubuntu  54321 0.2.0    45s ago    cache
    ```
  - **JSON:** Array of peer objects with all fields
  - **Quiet:** One fingerprint per line (for scripting)
- [ ] **F6-3.3** `wasl peer-info` output:
  - **Table (default):** Key-value pairs for all PeerInfo fields
  - **JSON:** Full PeerInfo object
  - Shows `NOT VERIFIED` for `p2a_verified` and `central_conformance` unless physically measured
- [ ] **F6-3.4** `--refresh` flag on `peers`: Forces mDNS query (bypasses cache)
- [ ] **F6-3.5** Tests: All output formats, refresh flag, missing peer, timeout

### F6-4 Telemetry Integration
- [ ] **F6-4.1** Emit REP telemetry:
  - `peer_discovery`: `{peer_count, cache_hit, duration_ms}`
  - `peer_info_query`: `{fingerprint, success, duration_ms, transport_type}`
- [ ] **F6-4.2** Map to central: `taskType=other` (discovery), `outcome=ok/fail/timeout`
- [ ] **F6-4.3** Tests: Events emitted with correct payload

### F6-5 SIMULATION Mode (CI, <10s)
- [ ] **F6-5.1** `--simulation` flag: Mock mDNS responses, mock transport responses
- [ ] **F6-5.2** Predefined test peers: 3 peers (Android, Windows, Linux) with varied capabilities
- [ ] **F6-5.3** `wasl peers` and `wasl peer-info` work end-to-end in SIMULATION
- [ ] **F6-5.4** Cache behavior testable (time mocking)

### F6-6 Tests (SIMULATION, stdlib, <15s total)
- [ ] **F6-6.1** `tests/test_f6_discovery.py`: Cache, mDNS query, TXT parsing, malformed handling
- [ ] **F6-6.2** `tests/test_f6_peer_info.py`: Transport query, response parsing, fingerprint validation
- [ ] **F6-6.3** `tests/test_f6_cli.py`: All output formats, flags, error cases
- [ ] **F6-6.4** `tests/test_f6_telemetry.py`: Event emission
- [ ] **F6-6.5** `tests/test_f6_integration.py`: Full CLI flow SIMULATION

### F6-7 Gates
- [ ] **F6-7.1** Discovery (mDNS query): **IMPLEMENTED**
- [ ] **F6-7.2** Peer info (transport): **IMPLEMENTED**
- [ ] **F6-7.3** CLI (peers/peer-info): **IMPLEMENTED**
- [ ] **F6-7.4** Telemetry: **IMPLEMENTED**
- [ ] **F6-7.5** SIMULATION tests: **ALL PASSING**
- [ ] **F6-7.6** Honest `NOT VERIFIED` for physical capabilities: **ENFORCED**

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `core/peer_discovery.py` | **CREATE** | Discovery logic, 60s cache |
| `core/peer_info.py` | **CREATE** | Transport query for detailed info |
| `core/peer_frames.py` | **CREATE** | PEER_INFO_REQUEST/RESPONSE frames |
| `cli/peers.py` | **CREATE** | CLI commands |
| `core/transport.py` | **MODIFY** | Add peer info frame handlers |
| `core/discovery.py` | **MODIFY** | Export query function for reuse |
| `core/telemetry.py` | **MODIFY** | Add peer discovery/info events |
| `core/settings.py` | **MODIFY** | Discovery cache TTL, peer info timeout |
| `tests/test_f6_*.py` | **CREATE** | 5 SIMULATION test files |

### Config Keys (add to `core/settings.py`)
```python
F6_DEFAULTS = {
    "discovery.cache_ttl_s": 60,
    "discovery.query_timeout_s": 5.0,
    "peer_info.timeout_s": 10.0,
    "peer_info.max_retries": 1,
}
```

### Peer Info Frame Protocol
```
PEER_INFO_REQUEST:  type=0x40, payload={requester_fingerprint}
PEER_INFO_RESPONSE: type=0x41, payload={peer_info_json}
```

---

## 4. Security Considerations

- **Identity pinning:** Peer info request only sent after fingerprint verified (SEC2 cert pinning)
- **No continuous broadcast:** Discovery only on command invocation — reduces attack surface
- **Rate limited:** Discovery queries rate limited (SEC2: 30/min per peer)
- **Fingerprint validation:** Response fingerprint must match requested — prevents spoofing
- **Minimal exposure:** Peer info only includes runtime status, no keys or sensitive data
- **Cache isolation:** Cache per user session, not shared

---

## 5. Disk Gate Compliance

- Zero Python dependencies (stdlib only: `asyncio`, `json`, `dataclasses`, `time`)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create 3 new core modules (`peer_discovery.py`, `peer_info.py`, `peer_frames.py`)
2. Create `cli/peers.py` with both commands
3. Modify `core/transport.py` for peer info frames
4. Modify `core/discovery.py` to export query function
5. Modify `core/telemetry.py` for peer events
6. Modify `core/settings.py` for config keys
7. Write 5 SIMULATION test files
8. Run full test suite (target: all passing)
9. Measure disk before/after
10. Report: `cycle:WASLExec:completed:f6-cli-peer-presence`

**Verification:**
- All F6-1 through F6-6 acceptance criteria literally verified
- `wasl peers` shows table/JSON/quiet with cache behavior
- `wasl peer-info` shows detailed status with transport connection
- `NOT VERIFIED` displayed for physical capabilities (p2a_verified, central_conformance)
- SIMULATION mode works end-to-end
- Telemetry events emitted and validated

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:21:21:f6-cli-peer-presence-spec-delivered
```

---

*Generated by continuous improvement policy cycle 23 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*