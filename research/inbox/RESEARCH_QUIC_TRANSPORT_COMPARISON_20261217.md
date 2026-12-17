# RESEARCH_QUIC_TRANSPORT_COMPARISON_20261217

**Project:** WASL
**Topic:** QUIC Transport Comparison — quinn vs iroh/noq for P2-B ADR
**Date:** 2026-12-17
**Status:** Research complete — ready for P2-B ADR evidence pack
**Blocking Gate:** P2-A physical cells must be MEASURED before P2-B decision

---

## 1. Executive Summary

| Aspect | quinn (upstream) | iroh / noq (fork) |
|--------|------------------|-------------------|
| **Maturity** | Stable, production-grade, widely used | iroh 1.0 released July 2026, noq fork maintained by n0 |
| **Architecture** | sans-I/O core (`quinn-proto`) + async wrapper | Fork of quinn with QUIC Multipath, QAD, QNT |
| **NAT Traversal** | None (requires external solution) | Built-in: QUIC-native NAT traversal + DERP relay fallback |
| **Multipath** | Not supported | Full QUIC Multipath spec implementation |
| **Address Discovery** | None | QUIC Address Discovery (QAD) — replaces STUN |
| **Identity Model** | SocketAddr (IP:port) | Public key (EndpointId) — dial by key |
| **Relay Fallback** | None | DERP relay ecosystem (open, measured) |
| **Dependencies** | rustls + ring (C/asm crypto) | Same + noq fork |
| **MSRV** | 1.83.0 | 1.83.0 |
| **License** | MIT/Apache-2.0 | MIT/Apache-2.0 (n0 additions) |

---

## 2. Key Findings from Official Sources

### 2.1 iroh 1.0 Restructure (July 2026)
- **Source:** `iroh.computer/blog/the-road-to-iroh-1-0` (2026-07-09)
- Major API restructure: `magicsock` → `Socket`, "discovery" → `address_lookup`, `NodeId` → `EndpointId`
- DISCO UDP side-protocol + STUN **replaced** by QUIC-native NAT traversal + QAD inside `noq-proto`
- Pre-1.0 code does not compile; treat with suspicion

### 2.2 Why iroh Forked quinn (May 2024)
- **Source:** `iroh.computer/blog/why-we-forked-quinn` (2024-05-20)
- Congestion controller unaware of path switching → 20s vs 3s latency on poor connections
- Fork (`noq`) adds: Multipath, QAD, QNT, expanded QLog
- Published as `iroh-quinn` on crates.io

### 2.3 noq Features (March 2026)
- **Source:** `iroh.computer/blog/noq-announcement` (2026-03-19)
- **QUIC Multipath:** Full implementation of draft-ietf-quic-multipath
- **QUIC NAT Traversal:** First production-grade implementation of draft-seemann-quic-nat-traversal
- **QUIC Address Discovery (QAD):** Replaces STUN, encrypted, privacy-preserving
- **QLog:** Expanded support for debugging/visualization

### 2.4 Transport Comparison (from blvm docs)
| Feature | TCP | Quinn QUIC | Iroh QUIC |
|---------|-----|------------|-----------|
| Protocol | TCP/IP | QUIC | QUIC + DERP |
| NAT Traversal | ❌ | ❌ | ✅ (DERP) |
| Multiplexing | ❌ | ✅ | ✅ |
| Encryption | ❌ (TLS optional) | ✅ Built-in | ✅ Built-in |
| Connection Migration | ❌ | ✅ | ✅ |
| Addressing | SocketAddr | SocketAddr | Public Key |
| Default | ✅ | ❌ | ❌ |

---

## 3. WASL-Relevant Analysis

### 3.1 Current WASL Transport (mTLS/TCP)
- Works on all platforms (Windows, Linux, Android)
- No NAT traversal (requires manual port forward or same LAN)
- No connection migration
- Simple, auditable, stdlib-compatible (via `rustls` in Python via `cryptography`)

### 3.2 quinn (if adopted directly)
- **Pros:** Pure Rust, mature, sans-I/O core testable, pluggable crypto (rustls/ring)
- **Cons:** No NAT traversal, no multipath, SocketAddr addressing (IP-based), requires external discovery/relay
- **For WASL:** Would need to build NAT traversal, relay, discovery on top — significant effort

### 3.3 iroh/noq (if adopted)
- **Pros:** 
  - Dial by public key (matches WASL identity model)
  - Built-in NAT traversal (QUIC-native, congestion-aware)
  - Multipath (seamless Wi-Fi ↔ cellular handoff)
  - DERP relay fallback (open ecosystem, measured)
  - QAD replaces STUN (encrypted, privacy-preserving)
  - Connection migration (survives network changes)
- **Cons:**
  - Heavier dependency (noq fork + iroh crates)
  - Default crypto uses `ring` (C/asm) — not stdlib-only
  - DERP relay introduces centralization (though open ecosystem)
  - API in flux (1.0 restructure July 2026)
  - Requires Rust (not Python) — WASL is Python-first

### 3.4 Critical WASL Constraints
1. **Python-first codebase** — QUIC libraries are Rust; would need FFI or rewrite
2. **Stdlib-only policy** — `ring` crypto has C/asm; violates zero-deps policy
3. **P2-B gate:** No transport code before P2-B ruling; P2-B blocked on P2-A MEASURED cells
4. **Android target:** iroh supports Android but via Rust/NDK, not Python

---

## 4. Recommendation for P2-B ADR

### Deferred Decision (Current Policy)
- **P2-B decision deferred** until P2-A physical cells MEASURED
- Comparative prototype authorized only behind `measure_candidate` flag
- Quinn/iroh values return `candidate_not_implemented` — never silent fallback

### Evidence Needed for P2-B ADR (per P2B-1.1..1.5)
1. **Dated official evidence** — collected above (iroh blog posts, noq announcement, blvm docs)
2. **Blocking comparative measurement** on MEASURED P2-A cells across:
   - LAN (same subnet)
   - Two-network (Wi-Fi + cellular)
   - UDP-blocked (firewall)
   - CGNAT (carrier-grade NAT)
3. **Relay policy triad** with n0 defaults forbidden:
   - Direct only
   - Direct + relay fallback
   - Relay only
4. **Identity/0-RTT/GAP-7 requirements** — must be demonstrated
5. **Single ADR with tested TCP fallback** — mTLS/TCP must remain baseline

### Measurement Prototype Plan (from PHASE2_MEASUREMENT_PROTOTYPE_SPEC.md)
- Flag: `measure_candidate` (default OFF)
- Cells: M1 (quinn), M2 (iroh/noq), M3 (mTLS/TCP baseline), M4 (hybrid)
- Metrics: connection time, throughput, latency, NAT traversal success rate, relay usage
- All measurements on physical P2-A cells (A1/A2/A3/D1/D2)

---

## 5. Android 17 / API 37 Considerations (for P2-D/P2-E)

### 5.1 ACCESS_LOCAL_NETWORK (Mandatory for SDK 37+)
- **Source:** developer.android.com (2026-12-01)
- Apps targeting SDK 37+ **blocked by default** from local network access
- Must declare `android.permission.ACCESS_LOCAL_NETWORK` in manifest
- Must request at runtime (dangerous permission)
- Falls under `NEARBY_DEVICES` permission group
- **Impact on WASL:** mDNS discovery, raw sockets, NsdManager all require this permission

### 5.2 Two Paths for Local Network Access
1. **Privacy-preserving pickers** (system-mediated) — no permission needed
   - Media streaming: Cast output switcher
   - Nearby devices: Nearby Connections API
2. **Runtime permission** (broad access) — `ACCESS_LOCAL_NETWORK`
   - Required for complex IoT/home automation use cases
   - **WASL path:** Need broad access for peer discovery → must request permission

### 5.3 Nearby Connections API (Google Play Services)
- **Source:** developers.google.com/nearby/connections (2026-10-29)
- P2P networking: Bluetooth, BLE, Wi-Fi (automatic selection)
- High-bandwidth, low-latency, encrypted
- Advertising + discovery + connection + data exchange (bytes/files/streams)
- **Permissions required (SDK 37+):**
  - `ACCESS_LOCAL_NETWORK` (for WIFI_LAN)
  - `NEARBY_WIFI_DEVICES` (SDK 33+)
  - `BLUETOOTH_ADVERTISE`, `BLUETOOTH_CONNECT`, `BLUETOOTH_SCAN` (SDK 31+)
  - `ACCESS_FINE_LOCATION` (SDK 29-32)
- **Pros:** Handles all transport complexity, works offline, Google-maintained
- **Cons:** Requires Google Play Services, not pure Rust/Python, opaque transport selection

### 5.4 Wi-Fi Direct (P2P)
- **Source:** developer.android.com/develop/connectivity/wifi/wifi-direct (2026-12-14)
- Direct device-to-device Wi-Fi (range > Bluetooth)
- WPA2 encryption, service discovery
- **Permissions:** `ACCESS_FINE_LOCATION`, `CHANGE_WIFI_STATE`, `ACCESS_WIFI_STATE`, `INTERNET`, `NEARBY_WIFI_DEVICES` (SDK 33+)
- **For WASL:** Could be transport option in P2-E, but requires Java/Kotlin (not Python)

---

## 6. Monitoring Lines

```
research:wasl:quic-comparison:quinn:stable-no-nat:official-docs
research:wasl:quic-comparison:iroh-noq:nat-multipath-qad:official-blog
research:wasl:android17:access-local-network:mandatory-sdk37:official-docs
research:wasl:android17:nearby-connections:play-services:official-docs
research:wasl:android17:wifi-direct:p2p-wpa2:official-docs
```

---

## 7. Next Actions

1. **Archive this research** in `docs/VERIFICATION_M3_WIP.md` under P2-B evidence
2. **Wait for P2-A physical cells** to be provisioned and MEASURED
3. **Then:** Run measurement prototype on MEASURED cells (M1..M4)
4. **Then:** Write P2-B ADR with comparative evidence
5. **P2-D/P2-E:** Android 17 permission model adopted in specs; Nearby Connections / Wi-Fi Direct as transport candidates

---

*Generated by WASLRes research cycle 4 — rotation mode*
*Sources: iroh.computer blog (2024-2026), developer.android.com (2026), developers.google.com, blvm docs, crates.io*