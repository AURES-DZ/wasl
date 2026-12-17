# NEXT_BATCH_ANDROID17_TRANSPORT_SPEC

**Project:** WASL
**Batch:** Android 17 Transport Integration (P2-D/P2-E Prep)
**Phase Gate:** Enables physical Android transport for P2-A cells A1/A2/A3
**Priority:** HIGH — unblocks P2-A Android measurements, required for P2-B decision
**Dependencies:** F2 mDNS (discovery), F3 keystores (identity), Android 17 (API 37) runtime
**Disk Gate:** Light work only (stdlib + Android SDK, no new Python deps)

---

## 1. Problem Statement

**Current State:** WASL transport is mTLS/TCP only (Python, works on all platforms). No physical Android transport exists. P2-A cells A1/A2/A3 (Pixel 8, Galaxy S24, Xiaomi 14) remain `NOT VERIFIED` because no Android transport implementation exists.

**Android 17 (API 37) Changes (Mandatory):**
- `ACCESS_LOCAL_NETWORK` runtime permission **required** for all local network access (mDNS, raw sockets, NsdManager)
- Apps targeting SDK 37+ blocked by default
- Two paths: privacy-preserving pickers (system-mediated) OR broad runtime permission
- Nearby Connections API (Google Play Services) abstracts Bluetooth/BLE/Wi-Fi
- Wi-Fi Direct (P2P) available with WPA2 encryption

**Required State:** Android transport module that:
- Requests `ACCESS_LOCAL_NETWORK` at runtime (broad access path)
- Implements transport via Nearby Connections API (primary) + Wi-Fi Direct (fallback)
- Integrates with existing WASL identity (Ed25519) and pairing (QR)
- Provides same interface as mTLS/TCP for upper layers (transfer, sync, quick)
- Works in SIMULATION mode (stdlib mock) for CI/testing

---

## 2. Acceptance Criteria (Literal, Testable)

### A17-1 Android Permission Handling
- [ ] **A17-1.1** Declare `android.permission.ACCESS_LOCAL_NETWORK` in manifest (minSdk 37)
- [ ] **A17-1.2** Declare `android.permission.NEARBY_WIFI_DEVICES` (minSdk 33, `neverForLocation`)
- [ ] **A17-1.3** Declare Bluetooth permissions for Nearby Connections:
  - `BLUETOOTH_ADVERTISE`, `BLUETOOTH_CONNECT`, `BLUETOOTH_SCAN` (minSdk 31)
- [ ] **A17-1.4** Runtime permission request flow:
  - Check `ContextCompat.checkSelfPermission(ACCESS_LOCAL_NETWORK)`
  - If denied → `ActivityCompat.requestPermissions()` with rationale
  - Handle `onRequestPermissionsResult` → retry or fail gracefully
  - **Never** proceed with local network ops without permission

### A17-2 Nearby Connections Transport (Primary)
- [ ] **A17-2.1** `NearbyConnectionsTransport` class implementing `Transport` interface:
  ```python
  # Abstract interface (shared with mTLS/TCP)
  class Transport:
      async def connect(peer_fp: str) -> Connection
      async def listen() -> AsyncIterator[Connection]
      async def close()
  ```
- [ ] **A17-2.2** Advertising: `startAdvertising(identity_pubkey, service_id="wasl")`
  - Uses `Strategy.P2P_STAR` (high bandwidth, low latency)
  - Advertises our Ed25519 public key as endpoint name (truncated)
  - Handles `ConnectionLifecycleCallback.onConnectionInitiated()`
- [ ] **A17-2.3** Discovery: `startDiscovery(service_id="wasl")`
  - Finds nearby advertisers with "wasl" service ID
  - Handles `EndpointDiscoveryCallback.onEndpointFound()`
  - Verifies endpoint identity via Ed25519 public key in endpoint name
- [ ] **A17-2.4** Connection: `requestConnection(endpoint_id, local_identity)`
  - Symmetric authentication (both sides verify)
  - On accept: `onConnectionAccepted()` → establish `PayloadCallback`
  - On reject: `onConnectionRejected()` → cleanup
- [ ] **A17-2.5** Data transfer: `Payload` API (bytes, file, stream)
  - Reuses WASL chunking/BLAKE3 for large files
  - `QUICK_PAYLOAD` equivalent for small messages (<1KB)
- [ ] **A17-2.6** Disconnection: `disconnectFromEndpoint(endpoint_id)`
  - Clean cleanup, notify upper layer

### A17-3 Wi-Fi Direct Transport (Fallback)
- [ ] **A17-3.1** `WifiDirectTransport` class implementing same `Transport` interface
- [ ] **A17-3.2** Uses `WifiP2pManager` for peer discovery and connection
- [ ] **A17-3.3** Service discovery via `WifiP2pManager.addServiceRequest()`
  - Advertises `_wasl._tcp` via Bonjour/mDNS over Wi-Fi Direct
- [ ] **A17-3.4** Group owner negotiation (handled by framework)
- [ ] **A17-3.5** Socket communication over established group
  - Standard Java sockets (`ServerSocket`/`Socket`) over Wi-Fi Direct interface
  - Wraps in mTLS using existing `cryptography`/identity logic

### A17-4 Transport Selection & Fallback
- [ ] **A17-4.1** `AndroidTransportManager` selects transport at runtime:
  1. Try Nearby Connections (highest bandwidth, handles BT/BLE/Wi-Fi)
  2. Fallback to Wi-Fi Direct (if Nearby unavailable/failed)
  3. Fallback to mTLS/TCP over LAN (if both fail, existing path)
- [ ] **A17-4.2** Transport capability advertising in discovery:
  - mDNS TXT record: `t=nc,wfd,mtls` (transport capabilities)
  - Peer selects best common transport

### A17-5 Identity & Pairing Integration
- [ ] **A17-5.1** Ed25519 public key advertised in endpoint name (Nearby) / TXT record (Wi-Fi Direct)
- [ ] **A17-5.2** QR pairing flow unchanged — QR contains identity + address hint
- [ ] **A17-5.3** On connection: verify remote identity matches advertised public key
- [ ] **A17-5.4** SEC-1: Pin server fingerprint before any hello send/sign (already in transport layer)
- [ ] **A17-5.5** SEC-2: Keys from Android Keystore (F3) — fail-closed if unavailable

### A17-6 SIMULATION Mode (CI/Testing)
- [ ] **A17-6.1** `core/android_transport_mock.py` — stdlib mock implementation
  - Simulates Nearby Connections / Wi-Fi Direct behavior
  - Used by `tests/test_android_transport.py` in CI
  - No Android SDK required for test execution
- [ ] **A17-6.2** Mock validates permission flow, discovery, connection, data transfer
- [ ] **A17-6.3** All tests stdlib only, zero deps, SIMULATION mode

### A17-7 Tests (SIMULATION + Android Instrumented)
- [ ] **A17-7.1** Unit: permission request flow (granted/denied/never-ask-again)
- [ ] **A17-7.2** Unit: Nearby Connections advertise/discover/connect mock
- [ ] **A17-7.3** Unit: Wi-Fi Direct discovery/connection mock
- [ ] **A17-7.4** Unit: transport selection/fallback logic
- [ ] **A17-7.5** Integration: mock end-to-end transfer (small + large)
- [ ] **A17-7.6** Android instrumented: real device test (marked `NOT VERIFIED` in SIM)
- [ ] **A17-7.7** All SIMULATION tests <5s, stdlib only

### A17-8 Gates (Unchanged)
- [ ] Central conformance / live transport: `NOT VERIFIED`
- [ ] P2-A physical cells: `NOT VERIFIED` (this batch enables them)
- [ ] Android: `NOT VERIFIED` (requires physical device)
- [ ] P2-B: Deferred

---

## 3. Implementation Plan

### Files to Create/Modify (Python + Android)
| File | Action | Notes |
|------|--------|-------|
| `core/android_transport.py` | **CREATE** | Python-side interface + JNI bridge stubs |
| `core/android_transport_mock.py` | **CREATE** | SIMULATION mock for CI |
| `core/transport.py` | **MODIFY** | Register Android transports in factory |
| `android/WASLTransport/` | **CREATE** | Android module (Kotlin) |
| `android/WASLTransport/src/main/java/com/wasl/transport/NearbyTransport.kt` | **CREATE** | Nearby Connections implementation |
| `android/WASLTransport/src/main/java/com/wasl/transport/WifiDirectTransport.kt` | **CREATE** | Wi-Fi Direct implementation |
| `android/WASLTransport/src/main/java/com/wasl/transport/TransportManager.kt` | **CREATE** | Selection/fallback logic |
| `android/WASLTransport/src/main/AndroidManifest.xml` | **CREATE** | Permissions + services |
| `tests/test_android_transport.py` | **CREATE** | SIMULATION tests |

### Python-Android Bridge (JNI via `pyjnius` or subprocess)
- Since WASL is Python-first, Android transport runs as separate process/service
- Communication via Unix domain socket or local TCP (localhost)
- `core/android_transport.py` speaks protocol to Android service
- **Alternative (simpler):** Android app is standalone, pairs via QR, runs daemon
  - Python CLI talks to Android daemon over network (mTLS/TCP or new transport)
  - This keeps Python codebase pure, Android separate

**Decision:** For SIMULATION and initial implementation, use **mock in Python**. Real Android implementation in `android/` module (Kotlin) built separately. Python `android_transport.py` provides interface stub that returns `NotImplementedError` in non-Android environments.

### Nearby Connections Implementation (Kotlin)
```kotlin
// NearbyTransport.kt
class NearbyTransport(
    private val context: Context,
    private val identity: Identity, // Ed25519 keypair from Keystore (F3)
    private val callback: TransportCallback
) {
    private val connectionsClient = Nearby.getConnectionsClient(context)
    
    fun startAdvertising() {
        val options = AdvertisingOptions.Builder()
            .setStrategy(Strategy.P2P_STAR)
            .build()
        connectionsClient.startAdvertising(
            endpointName = identity.publicKeyHex.substring(0, 16),
            serviceId = "wasl",
            connectionLifecycleCallback,
            options
        )
    }
    
    fun startDiscovery() {
        connectionsClient.startDiscovery(
            serviceId = "wasl",
            endpointDiscoveryCallback,
            DiscoveryOptions.Builder().setStrategy(Strategy.P2P_STAR).build()
        )
    }
    
    // ... connection handling, payload callbacks
}
```

---

## 4. Security Considerations

- **ACCESS_LOCAL_NETWORK** requested at runtime — no local network access without it
- **Nearby Connections** encrypts all traffic (Bluetooth/BLE/Wi-Fi) — no plaintext
- **Identity verification** — Ed25519 public key in endpoint name, verified on connection
- **SEC-1/SEC-2** — Fingerprint pinning + Keystore keys enforced at transport layer
- **No sensitive data in logs** — endpoint names truncated, no keys in logs
- **Permission rationale** — Clear user-facing explanation for `ACCESS_LOCAL_NETWORK`

---

## 5. Disk Gate Compliance

- Python side: zero new dependencies (stdlib only for mock)
- Android side: uses Android SDK + Google Play Services (Nearby) — system provided
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create `core/android_transport_mock.py` (SIMULATION mock)
2. Create `core/android_transport.py` (Python interface stub)
3. Create `android/WASLTransport/` Kotlin module with Nearby + Wi-Fi Direct
4. Add permissions to Android manifest
5. Wire into `core/transport.py` factory (returns mock in SIM, real on Android)
6. Write `tests/test_android_transport.py` (SIMULATION)
7. Run full test suite (49+ tests)
8. Measure disk before/after
9. Report: `cycle:WASLExec:completed:A17-android-transport`

**Blockers for Physical Verification:**
- Requires physical Android device (P2-A cells A1/A2/A3)
- Requires Android 17 (API 37) or ability to test permission flow
- Nearby Connections requires Google Play Services

All physical verification remains `NOT VERIFIED` until P2-A cells measured.

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:1:1:A17-android-transport-spec-delivered
```

---

*Generated by continuous improvement policy cycle 6 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*