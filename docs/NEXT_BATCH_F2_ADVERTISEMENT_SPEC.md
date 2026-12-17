# NEXT_BATCH_F2_ADVERTISEMENT_SPEC

**Project:** WASL
**Batch:** F2b — mDNS/DNS-SD Service Advertisement (Announce `_wasl._tcp.local`)
**Phase Gate:** Completes F2 mDNS — enables full peer discovery (query + announce)
**Priority:** HIGH — unblocks peer discoverability, required for P2-A physical cells
**Dependencies:** F2 mDNS query client (delivered `8a179e3`), F3 keystores (identity), transport layer
**Disk Gate:** Light work only (stdlib, no downloads)

---

## 1. Problem Statement

**Current State (F2 Query Only):** `core/discovery.py` implements mDNS/DNS-SD **query client** (RFC 6762/6763) — discovers other peers advertising `_wasl._tcp.local`. But WASL does **not advertise itself**, so other peers cannot discover us.

**Required State:** Full mDNS participation — both **query** (client) and **advertise** (server):
- Advertise `_wasl._tcp.local` with our identity (fingerprint, port, version)
- Respond to queries with our TXT record (`fp`, `p`, `v`)
- Handle multicast DNS probes/announcements per RFC 6762
- Coexist with query client (shared socket, same parser)
- Honest fallback to UDP beacon when mDNS disabled/failed (same as F2)

---

## 2. Acceptance Criteria (Literal, Testable)

### F2b-1 Advertisement Core
- [ ] **F2b-1.1** New `MdnsAdvertiser` class in `core/discovery.py`:
  ```python
  class MdnsAdvertiser:
      def __init__(self, port: int, identity_fp: str, version: str, settings: Settings)
      async def start() -> None           # Begin advertising
      async def stop() -> None            # Stop advertising (send goodbye)
      async def update_txt(txt: dict) -> None  # Update TXT record (e.g., port change)
  ```
- [ ] **F2b-1.2** Advertises service: `_wasl._tcp.local` with instance name `wasl-<fp-prefix>`
- [ ] **F2b-1.3** TXT record fields (allowlist only, per F2 spec):
  - `fp` = full identity fingerprint (64 hex chars)
  - `p` = TCP port (decimal string)
  - `v` = protocol version (e.g., `"1"`)
  - **No other fields** — silent drop on malformed
- [ ] **F2b-1.4** RFC 6762 compliance:
  - Probe phase (3 probes, 250ms interval) before announce
  - Announce phase (3 announcements, increasing intervals)
  - Goodbye packet on stop (TTL=0)
  - Conflict detection (defend name if probed by other)
- [ ] **F2b-1.5** Shared UDP socket with query client (port 5353, multicast 224.0.0.251)

### F2b-2 Integration with Discovery Orchestration
- [ ] **F2b-2.1** `DiscoveryManager` (or `core/discovery.py` top-level) starts advertiser when:
  - `mdns_enabled = true` (setting from F2)
  - Identity keys loaded (F3 keystore or file fallback)
  - Transport listening on port (mTLS/TCP or Android transport)
- [ ] **F2b-2.2** Advertiser stops on:
  - `mdns_enabled = false`
  - Identity unloaded/keys removed
  - Daemon shutdown
- [ ] **F2b-2.3** TXT `p` (port) updated automatically if transport port changes

### F2b-3 Fallback & Safety (Per F2 Spec)
- [ ] **F2b-3.1** Honest fallback: if `mdns_enabled=0` or multicast fails → **no advertisement**, rely on UDP beacon
- [ ] **F2b-3.2** Defensive parsing: 1500B packet limit, pointer compression bounds, label length limits
- [ ] **F2b-3.3** Silent drop on malformed packets (no crash, no log spam)
- [ ] **F2b-3.4** Provider order unchanged: `cached` → `mdns` → `lan` (advertiser only affects `mdns` visibility)

### F2b-4 Settings (Extend F2 Settings)
- [ ] **F2b-4.1** Existing settings (from F2): `mdns_enabled`, `mdns_query_timeout_s`, `mdns_retry`
- [ ] **F2b-4.2** New settings (numeric hardening via `set_telemetry` pattern):
  - `mdns_advertise_enabled` (bool, default: same as `mdns_enabled`)
  - `mdns_instance_name` (string, optional, default: `wasl-<fp-prefix>`)
  - `mdns_probe_count` (int 1..5, default: 3)
  - `mdns_announce_count` (int 1..5, default: 3)

### F2b-5 Tests (SIMULATION, stdlib, <5s)
- [ ] **F2b-5.1** Unit: TXT record encoding/decoding (allowlist only)
- [ ] **F2b-5.2** Unit: probe/announce/goodbye packet construction
- [ ] **F2b-5.3** Unit: conflict detection (simulated probe from other)
- [ ] **F2b-5.4** Integration: start advertiser → query client discovers self
- [ ] **F2b-5.5** Integration: stop advertiser → goodbye sent → query client no longer sees self
- [ ] **F2b-5.6** Integration: `mdns_enabled=false` → no advertisement, UDP beacon only
- [ ] **F2b-5.7** Integration: port change → TXT `p` updated → query sees new port
- [ ] **F2b-5.8** Fuzzing: malformed packets → silent drop, no crash
- [ ] **F2b-5.9** All tests stdlib only, zero deps, SIMULATION mode

### F2b-6 Gates (Unchanged)
- [ ] Central conformance / live transport: `NOT VERIFIED`
- [ ] P2-A physical cells: `NOT VERIFIED`
- [ ] Android: `NOT VERIFIED`
- [ ] P2-B: Deferred

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `core/discovery.py` | **MODIFY** | Add `MdnsAdvertiser` class, integrate with `DiscoveryManager` |
| `core/store.py` | **MODIFY** | Add new `mdns_advertise_*` settings with numeric hardening |
| `core/daemon.py` | **MODIFY** | Start/stop advertiser on identity/transport lifecycle |
| `tests/test_mdns_advertisement.py` | **CREATE** | Unit + integration tests |

### Advertisement Logic (RFC 6762)
```python
# core/discovery.py additions

class MdnsAdvertiser:
    """mDNS/DNS-SD service advertiser for _wasl._tcp.local (RFC 6762/6763)."""
    
    SERVICE_TYPE = "_wasl._tcp.local"
    MDNS_ADDR = "224.0.0.251"
    MDNS_PORT = 5353
    
    def __init__(self, port: int, identity_fp: str, version: str, settings: Settings):
        self.port = port
        self.identity_fp = identity_fp.lower()
        self.version = version
        self.settings = settings
        self.instance_name = f"wasl-{identity_fp[:12]}"
        self._socket: socket.socket | None = None
        self._running = False
        self._task: asyncio.Task | None = None
    
    def _build_txt(self) -> bytes:
        """Build TXT record: fp=..., p=..., v=... (allowlist only)."""
        txt = {
            b"fp": self.identity_fp.encode(),
            b"p": str(self.port).encode(),
            b"v": self.version.encode(),
        }
        # Encode as length-prefixed key=value strings
        return b"".join(len(k)+1 + v for k, v in txt.items())
    
    def _build_srv(self) -> bytes:
        """Build SRV record: priority=0, weight=0, port, target=instance_name.local."""
        # ... SRV encoding
    
    async def start(self):
        if not self.settings.get("mdns_enabled", False):
            return  # Honest fallback: no advertisement
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        self._socket.bind(("", 0))  # Ephemeral source port
        self._running = True
        self._task = asyncio.create_task(self._run_probe_announce())
    
    async def _run_probe_announce(self):
        # Phase 1: Probe (3x, 250ms)
        for _ in range(self.settings.get("mdns_probe_count", 3)):
            if not self._running:
                return
            self._send_probe()
            await asyncio.sleep(0.25)
        # Phase 2: Announce (3x, increasing)
        for i in range(self.settings.get("mdns_announce_count", 3)):
            if not self._running:
                return
            self._send_announce()
            await asyncio.sleep(1.0 * (2 ** i))
        # Phase 3: Periodic re-announce (every ~60s)
        while self._running:
            await asyncio.sleep(60)
            self._send_announce()
    
    def _send_probe(self):
        # Query for our own instance name (conflict detection)
        # If response with same name → conflict → defend
        pass
    
    def _send_announce(self):
        # Send unsolicited announcement (PTR + SRV + TXT + A/AAAA)
        pass
    
    async def stop(self):
        self._running = False
        if self._socket:
            self._send_goodbye()  # TTL=0
            self._socket.close()
            self._socket = None
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
```

### Daemon Integration
```python
# core/daemon.py - in identity/transport lifecycle
async def _on_identity_loaded(self):
    if self.settings.get("mdns_enabled", False):
        self.mdns_advertiser = MdnsAdvertiser(
            port=self.tls_port,
            identity_fp=self.identity.fingerprint,
            version=__version__,
            settings=self.settings
        )
        await self.mdns_advertiser.start()

async def _on_transport_port_changed(self, new_port: int):
    if hasattr(self, "mdns_advertiser"):
        await self.mdns_advertiser.update_txt({"p": str(new_port)})

async def shutdown(self):
    if hasattr(self, "mdns_advertiser"):
        await self.mdns_advertiser.stop()
```

---

## 4. Security Considerations

- **Minimal exposure:** Only advertises fingerprint, port, version — no secrets, no paths, no keys
- **Fingerprint is public:** Ed25519 public key fingerprint is meant to be discoverable
- **No amplification:** Responses only to queries (probe/announce are unsolicited but small)
- **Rate limited:** Probe/announce counts configurable (default 3), re-announce ~60s
- **Fallback safe:** If mDNS disabled → no advertisement, UDP beacon only (same attack surface)

---

## 5. Disk Gate Compliance

- Zero downloads, zero new dependencies (stdlib only: `socket`, `asyncio`, `struct`)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Add `MdnsAdvertiser` class to `core/discovery.py`
2. Integrate with `DiscoveryManager` / daemon lifecycle
3. Add `mdns_advertise_*` settings to `core/store.py` with numeric hardening
4. Wire into `core/daemon.py` identity/transport start/stop
5. Write `tests/test_mdns_advertisement.py` (SIMULATION, stdlib)
6. Run full test suite (49+ tests)
7. Measure disk before/after
8. Report: `cycle:WASLExec:completed:F2b-mdns-advertisement`

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:F2b-mdns-advertisement-spec-delivered
```

---

*Generated by continuous improvement policy cycle 7 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*