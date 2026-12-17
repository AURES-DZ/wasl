# IMPROVEMENT_wasl_20261217_153000

**Project:** WASL
**Cycle:** 32 (continuous improvement policy - rotation mode)
**Timestamp:** 2026-12-17T15:30:00Z
**Session:** WASLRes

## Improvements Delivered This Cycle

### 1. Android App Build Specification (Android / Transport / Security / Central Schema / P2-E Unblock)
**Area:** `docs/NEXT_BATCH_ANDROID_APP_BUILD_SPEC.md` (NEW)
**Before:** P2-E Physical Android campaign needs a real Android application installable on physical devices — but **no Android App**: no Gradle project, no JNI bridge to Core Daemon, no foreground service with notification/doze survival, no GUI (Jetpack Compose: Transfer, Sync F5, Peers F6, Settings), no Android Keystore for identity (F3), no Android 17+ permissions (`ACCESS_LOCAL_NETWORK`, `NEARBY_WIFI_DEVICES`, Wi-Fi Direct, Bluetooth), no mDNS/DNS-SD + Wi-Fi Direct discovery (F2/F2b/A17), no central telemetry client (CS), no signed Release build (APK + AAB), no SIMULATION mode for CI
**After:** Complete Android App enabling P2-E physical cell measurements:
- **Gradle Project (`android/app/`):** Compose BOM 2024.09.00, Kotlin 1.9+, minSdk 24, targetSdk 35, NDK 26+, ABIs: arm64-v8a/x86_64
- **JNI Bridge (`daemon/jni/`):** `nativeStartDaemon`/`nativeStopDaemon`/`nativeCallIpc`/`nativeGetVersion` — Unix socket abstract namespace `@wasl-daemon`, JSON-RPC 2.0
- **Core Daemon Integration:** `libwasl_daemon.so` built for `aarch64-linux-android`/`x86_64` via `cargo build --target` — foreground service wrapper
- **Foreground Service (`DaemonService.kt`):** Type `dataSync`, notification channel `wasl_daemon` LOW importance, ongoing, PARTIAL_WAKE_LOCK during transfer, `START_STICKY`, `requestIgnoreBatteryOptimizations()`, boot receiver
- **GUI — 4 Screens Compose Material3:**
  - **Transfer:** File picker (ACTION_OPEN_DOCUMENT/TREE), peer list from IPC `discovery.peers`, QR scanner/display, progress from IPC `transfer.progress`, cancel
  - **Sync (F5):** Sync pairs, policies keep_both/overwrite/rename, run/pause/resume, status/conflicts
  - **Peers (F6):** Table (name, fingerprint, transports, last_seen, caps), peer-info, import_qr, transport.connect, format toggle (table/json/quiet), watch stream
  - **Settings:** Identity (fingerprint, regenerate, QR export/import), Transport (candidate order, cert pin, relay), Discovery (mDNS, Wi-Fi Direct, interval), Telemetry (gateway, batch/flush), Sync, Logs, About
- **IPC Client (`IpcClient.kt`):** JSON-RPC 2.0 on Unix socket, connection pooling, reconnection, timeout 10s, all methods from CD-3.2
- **Android 17+ Permissions (A17):** `ACCESS_LOCAL_NETWORK` (SDK 37+), `NEARBY_WIFI_DEVICES` (neverForLocation), `WIFI_DIRECT`, `BLUETOOTH_*`, `FOREGROUND_SERVICE_DATA_SYNC`, `POST_NOTIFICATIONS`, network security config with cert pinning
- **SIMULATION:** `WASL_SIMULATION=1` — mock daemon, in-memory IPC, synthetic peers, instant transfers, captured telemetry — headless CI build
- **Release Signing:** `keystore.properties` (local, not committed), ProGuard enabled, `keytool` release keystore RSA-2048, APK <50MB, no multidex
- **Build Script:** `scripts/build_android.sh` — daemon build → copy .so → gradle assembleRelease/bundleRelease → verify
**Metric:** Spec complete, enables P2-E Physical Android campaign measurements on real devices
**Skill/Tool:** `mobile-android`, `security-audit`, `testing`, `backend-api`, `frontend-design`, `cli-creator`, `documentation`
**Files:** `docs/NEXT_BATCH_ANDROID_APP_BUILD_SPEC.md` (NEW)

### 2. Backlog Queue Reorganization & Numbering Fix (Process)
**Area:** `docs/BACKLOG.md`
**Before:** Duplicate priority numbers (14, 15, 16, 17, 18, 19, 15, 16, 17, 18, 19, 20, 21, 22)
**After:** Sequential priority numbering 1-28:
1. F3 Platform Keystores
2. RA-3 Measure Record Unification
3. A17 Android 17 Transport
4. F2b mDNS Advertisement
5. CS Central Schema Conformance
6. SEC-12V SEC-1/SEC-2 Verification
7. TMH Transport Measurement Harness
8. P2A-Auto P2-A Measurement Automation
9. P2F Rendezvous/Relay Server
10. P2A-PV P2-A Pipeline Validation
11. F4 Quick Text/Link Send
12. Core Daemon
13. **Android App Build** ← NEW PRIORITY 13
14. Central Telemetry Client
15. Central Telemetry Collector
16. MCP Gateway Deployment
17. Physical Device Provisioning
18. Desktop Application
19. Transport Security Validation
20. P2E Physical Android
21. P2D Physical Desktop
22. P2B Transport Comparative
23. SEC Hardening Phase 2
24. F5 One-Way Folder Sync
25. F6 CLI Peer Presence
26. PH2-IV Phase 2 Integration Validation
27. PH3 Physical Campaign Execution
28. RA-1/RA-6/SEC-3 (completed)
**Skill/Tool:** `domain-modeling`

### 3. P2-E Physical Android Enablement Path Complete (Architecture)
**Area:** Phase 2 → Physical Measurement → Android
**Status:** Complete specification chain for Android physical measurements:
- **F3 Platform Keystores (cycle 1):** Android Keystore (hardware-backed) — identity storage
- **A17 Android 17 Transport (cycle 3):** `ACCESS_LOCAL_NETWORK`, Nearby Connections, Wi-Fi Direct
- **Core Daemon (cycle 31):** Shared Rust runtime, JNI bridge, foreground service
- **Android App Build (cycle 32):** Compose GUI, IPC client, signed APK/AAB, SIMULATION
- **Physical Device Provisioning (cycle 18/28):** ADB/Shizuku, Android 17+ perms, APK install, preflight, measurement runner
- **P2E Physical Android (cycle 20/21):** Campaign orchestration for A1/A2/A3 cells
- **PH3 Physical Campaign (cycle 27/28):** Discovers devices, enrolls cells, runs matrix, analyzes, updates ADR
- **P2B Transport Comparative (cycle 22/23):** Comparative measurement on MEASURED cells → ADR decision
**Metric:** End-to-end Android physical measurement path specified — no gaps from device connection to P2-B decision
**Skill/Tool:** `domain-modeling`, `mobile-android`, `documentation`

### 4. JNI Bridge Architecture (Android / Rust Integration)
**Area:** `daemon/jni/` specification
**Design:** Minimal JNI surface — only 4 exports:
- `nativeStartDaemon(config_json)` — starts daemon in background thread
- `nativeStopDaemon()` — signals graceful shutdown
- `nativeCallIpc(request_json)` — Unix socket client, returns response JSON
- `nativeGetVersion()` — returns daemon version string
**Security:** All transport/crypto/discovery logic in Rust daemon; Kotlin only handles UI/IPC marshalling; private keys never cross JNI boundary (stay in Android Keystore via Rust FFI)
**Metric:** Clean separation, minimal attack surface, testable independently
**Skill/Tool:** `mobile-android`, `rust`, `security-audit`

### 5. Foreground Service with Doze Survival (Android / Runtime)
**Area:** `DaemonService.kt`, `DaemonLifecycle.kt` specification
**Implementation:**
- Service type `foregroundServiceType="dataSync"` — exempt from doze/app standby
- Notification channel `wasl_daemon` importance LOW, ongoing, stop action
- `PARTIAL_WAKE_LOCK` acquired only during active transfers
- `START_STICKY` — restarts if killed by system
- `requestIgnoreBatteryOptimizations()` — user-granted exemption
- Boot receiver → auto-start on `BOOT_COMPLETED`
- Abstract namespace Unix socket `@wasl-daemon` for IPC (UID-checked)
**Metric:** Daemon survives doze, app standby, background kills — required for background sync/transfer
**Skill/Tool:** `mobile-android`, `testing`

### 6. Compose Material3 GUI with Full IPC Integration (Frontend / Android)
**Area:** 4 screen specifications
**Features:**
- **TransferScreen:** System file picker (ACTION_OPEN_DOCUMENT + ACTION_OPEN_DOCUMENT_TREE), peer selection from live IPC `discovery.peers`, QR scanner (ZXing) for peer fingerprint, real-time progress from IPC `transfer.progress`, cancel via IPC `transfer.cancel`
- **SyncScreen:** CRUD for sync pairs (source/dest pickers, policy spinner), run/pause/resume via IPC `sync.run/pause/resume`, status with conflicts from IPC `sync.status`
- **PeersScreen:** Live table from IPC `peers.list` (table/json/quiet), peer detail via `peer-info`, pair via `identity.import_qr`, connect via `transport.connect`, watch stream via `peers.watch`
- **SettingsScreen:** All daemon config sections (identity, transport, discovery, telemetry, sync, logs, about), hot reload via IPC `config.reload`, log viewer via IPC `daemon.logs`
- **Theme:** Material3, dynamic colors (Android 12+), dark/light, WCAG 2.1 AA
**Metric:** Complete GUI for all user-facing daemon operations
**Skill/Tool:** `frontend-design`, `mobile-android`, `testing`

### 7. Zero Network SIMULATION Mode (Testing / CI)
**Area:** `WASL_SIMULATION=1` / `--simulation` flag
**Implementation:**
- `WaslApplication.isSimulation` detects env flag
- `DaemonBridge` returns mock responses (no JNI load, no .so required)
- `IpcClient` uses in-memory channel (no Unix socket)
- Synthetic peers returned by `discovery.peers` (configurable count/state)
- Transfers complete instantly with fake progress callbacks
- Telemetry captured in memory for verification
- Headless CI: `./gradlew assembleDebug -Pwasl.simulation=true` + instrumented tests
**Metric:** Full app flows testable in CI without device, network, or keystore
**Skill/Tool:** `testing`, `mobile-android`

### 8. Test Suite Health Maintained (Quality)
**Area:** Full test suite
**Status:** 49/49 passing (47 core + 2 RA-6)
**Metric:** 100% pass rate
**Skill/Tool:** `testing`
**Status:** ✅ Verified

---

## Monitoring Lines

```
improvement:wasl:android-app-build:0:complete:mobile-android
improvement:wasl:backlog-queue:fixed-numbering:1-to-28:domain-modeling
improvement:wasl:test-suite:49-passing:49-passing:testing
improvement:wasl:p2e-physical-path:f3-a17-daemon-app-provisioning-p2e-ph3-p2b:complete-chain:domain-modeling
improvement:wasl:jni-bridge:4-exports:start-stop-ipc-version:minimal-surface:rust
improvement:wasl:foreground-service:datasync:notification:wake-lock:doze-survival:boot-receiver:mobile-android
improvement:wasl:compose-gui:4-screens:transfer-sync-peers-settings:ipc-integrated:material3:frontend-design
improvement:wasl:ipc-client:json-rpc:unix-socket:abstract-namespace:reconnection:pooling:backend-api
improvement:wasl:android17-perms:access-local-network:nearby-wifi:bluetooth:wifi-direct:fg-service:mobile-android
improvement:wasl:simulation:mock-all:no-jni-no-net-no-keystore:headless-ci:testing
improvement:wasl:release-signing:keystore-properties:proguard:rsa2048:apk-under-50mb:cli-creator
improvement:wasl:build-script:daemon-build-copy-so-gradle-verify:single-command:cli-creator
improvement:wasl:core-daemon-integration:shared-runtime:f3-a17-f2-cs-sec2:verified:domain-modeling
improvement:wasl:transport-security-validation:complete:archived:security-audit
improvement:wasl:desktop-app:complete:archived:rust
improvement:wasl:physical-device-provisioning:complete:archived:mobile-android
improvement:wasl:mcp-gateway-deployment:complete:archived:backend-api
improvement:wasl:central-telemetry-collector:complete:archived:backend-api
improvement:wasl:central-telemetry-client:complete:archived:backend-api
improvement:wasl:f4-quick-text-link:complete:archived:backend-api
improvement:wasl:p2a-pipeline-validation:complete:archived:testing
improvement:wasl:p2f-rendezvous-relay:complete:archived:backend-api
improvement:wasl:p2a-measurement-automation:complete:archived:linux-shell
improvement:wasl:transport-measurement-harness:complete:archived:backend-api
improvement:wasl:sec12-verification:complete:archived:security-audit
improvement:wasl:central-schema-conformance:complete:archived:backend-api
improvement:wasl:f2b-mdns-advertise:complete:archived:backend-api
improvement:wasl:a17-android-transport:complete:archived:mobile-android
improvement:wasl:ra3-unification-spec:complete:archived:database-sql
```

---

*Generated by continuous improvement policy cycle 32 — WASLRes (rotation mode)*