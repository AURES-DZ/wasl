# NEXT_BATCH_ANDROID_APP_BUILD_SPEC

**Project:** WASL
**Batch:** Android App Build — Signed APK/AAB for P2-E Physical Android Campaign
**Phase Gate:** Produces installable Android application for physical device measurements (P2-E cells)
**Priority:** HIGH — enables P2-E Physical Android campaign on real devices
**Dependencies:** Core Daemon (shared runtime), F3 Platform Keystores (Android Keystore), A17 Android 17 Transport, F2/F2b Discovery, Central Telemetry Client, SEC Hardening Phase 2
**Disk Gate:** Moderate (Android SDK, Gradle, build artifacts)

---

## 1. Problem Statement

**Current State:**
- Core Daemon spec delivered — unified Rust runtime for Android/Desktop
- F3 Platform Keystores spec delivered — Android Keystore backend for identity storage
- A17 Android 17 Transport spec delivered — `ACCESS_LOCAL_NETWORK` permission, Nearby Connections, Wi-Fi Direct
- F2/F2b Discovery specs delivered — mDNS query/advertise for `_wasl._tcp.local`
- Central Telemetry Client spec delivered — central schema v1, mTLS to MCP Gateway
- SEC Hardening Phase 2 spec delivered — cert pinning, replay protection, secure memory
- **Missing:** Actual **Android App** — APK/AAB build that:
  - Embeds Core Daemon as foreground service (JNI bridge)
  - Provides GUI (Jetpack Compose) for transfer/sync/peers/settings
  - Uses Android Keystore for identity (F3)
  - Requests Android 17+ permissions correctly (A17)
  - Implements mDNS/DNS-SD + Wi-Fi Direct discovery (F2/F2b/A17)
  - Sends telemetry via central schema (CS)
  - Builds signed Release APK and AAB (Play Store ready)
  - Supports SIMULATION mode for CI testing

**Required State:** Android App that:
- **Single Gradle project** with Core Daemon JNI integration
- **GUI:** Jetpack Compose Material3 — 4 screens: Transfer, Sync (F5), Peers (F6), Settings
- **Daemon Integration:** JNI bridge to `wasl-daemon` (foreground service, Unix socket IPC)
- **Keystore:** Android Keystore (hardware-backed) for Ed25519 identity
- **Permissions:** `ACCESS_LOCAL_NETWORK` (SDK 37+), `NEARBY_WIFI_DEVICES`, `WIFI_DIRECT`, `BLUETOOTH_*`, `FOREGROUND_SERVICE_DATA_SYNC`, `POST_NOTIFICATIONS`
- **Transport:** mTLS/TCP via Core Daemon, QUIC candidates behind `measure_candidate` flag
- **Discovery:** mDNS query/advertise + Wi-Fi Direct + Nearby Connections
- **Telemetry:** Central schema v1 via Core Daemon's TelemetryClient
- **Build:** `./gradlew assembleRelease bundleRelease` — signed with release keystore
- **SIMULATION:** `WASL_SIMULATION=1` — mock daemon, synthetic peers, in-memory transport

---

## 2. Acceptance Criteria (Literal, Testable)

### AAB-1 Gradle Project & Build
- [ ] **AAB-1.1** `android/app/` — Gradle project structure:
  ```
  android/
  ├── app/
  │   ├── src/
  │   │   ├── main/
  │   │   │   ├── AndroidManifest.xml
  │   │   │   ├── java/com/wasl/app/
  │   │   │   │   ├── MainActivity.kt
  │   │   │   │   ├── WaslApplication.kt
  │   │   │   │   ├── daemon/
  │   │   │   │   │   ├── DaemonBridge.kt        # JNI bridge
  │   │   │   │   │   ├── DaemonService.kt       # Foreground service wrapper
  │   │   │   │   │   └── DaemonLifecycle.kt     # Start/stop/bind
  │   │   │   │   ├── ui/
  │   │   │   │   │   ├── MainNavHost.kt
  │   │   │   │   │   ├── screens/
  │   │   │   │   │   │   ├── TransferScreen.kt
  │   │   │   │   │   │   ├── SyncScreen.kt
  │   │   │   │   │   │   ├── PeersScreen.kt
  │   │   │   │   │   │   └── SettingsScreen.kt
  │   │   │   │   │   ├── components/
  │   │   │   │   │   │   ├── FilePicker.kt
  │   │   │   │   │   │   ├── QRScanner.kt
  │   │   │   │   │   │   ├── QRDisplay.kt
  │   │   │   │   │   │   └── ProgressCircle.kt
  │   │   │   │   │   └── theme/
  │   │   │   │   │       ├── Theme.kt
  │   │   │   │   │       └── Type.kt
  │   │   │   │   ├── ipc/
  │   │   │   │   │   ├── IpcClient.kt           # JSON-RPC over Unix socket
  │   │   │   │   │   └── IpcModels.kt           # Request/Response data classes
  │   │   │   │   └── util/
  │   │   │   │       ├── Permissions.kt
  │   │   │   │       └── Constants.kt
  │   │   │   ├── jniLibs/
  │   │   │   │   ├── arm64-v8a/libwasl_daemon.so
  │   │   │   │   └── x86_64/libwasl_daemon.so
  │   │   │   └── res/
  │   │   ├── release/                            # Release-only resources
  │   │   └── debug/                              # Debug-only resources
  │   ├── build.gradle.kts
  │   └── proguard-rules.pro
  ├── gradle/
  │   └── libs.versions.toml
  ├── settings.gradle.kts
  └── build.gradle.kts
  ```
- [ ] **AAB-1.2** `android/app/build.gradle.kts` — Config:
  ```kotlin
  android {
      namespace = "com.wasl.app"
      compileSdk = 35
      defaultConfig {
          applicationId = "com.wasl.app"
          minSdk = 24
          targetSdk = 35
          versionCode = 1
          versionName = "0.2.0-sim"
          // Signing config from keystore.properties (not committed)
      }
      signingConfigs {
          create("release") {
              storeFile = file(keystoreProps["storeFile"] ?: "")
              storePassword = keystoreProps["storePassword"]
              keyAlias = keystoreProps["keyAlias"]
              keyPassword = keystoreProps["keyPassword"]
          }
      }
      buildTypes {
          release {
              isMinifyEnabled = true
              proguardFiles("proguard-rules.pro")
              signingConfig = signingConfigs.getByName("release")
          }
      }
      ndk {
          abiFilters = listOf("arm64-v8a", "x86_64")
      }
      externalNativeBuild {
          cmake { path = "CMakeLists.txt" }
      }
  }
  dependencies {
      implementation(platform("androidx.compose:compose-bom:2024.09.00"))
      implementation("androidx.compose.ui:ui")
      implementation("androidx.compose.ui:ui-graphics")
      implementation("androidx.compose.ui:ui-tooling-preview")
      implementation("androidx.compose.material3:material3")
      implementation("androidx.activity:activity-compose:1.9.0")
      implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.0")
      implementation("androidx.navigation:navigation-compose:2.8.0")
      implementation("com.google.zxing:core:3.5.2")
      implementation("com.journeyapps:zxing-android-embedded:4.3.0")
      implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.0")
      implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.6.0")
      implementation("androidx.security:security-crypto:1.1.0")
      // JNI: libwasl_daemon.so loaded via System.loadLibrary
  }
  ```
- [ ] **AAB-1.3** `android/app/CMakeLists.txt` — JNI bridge:
  ```cmake
  cmake_minimum_required(VERSION 3.22)
  project("wasl_daemon" LANGUAGES CXX)
  add_library(wasl_daemon SHARED
      ../daemon/jni/daemon_bridge.cpp
      ../daemon/jni/ipc_client.cpp
  )
  target_link_libraries(wasl_daemon
      log
      android
      ${CMAKE_SOURCE_DIR}/../daemon/target/aarch64-linux-android/release/libwasl_daemon.a
  )
  ```
- [ ] **AAB-1.4** Build commands work:
  ```bash
  cd android && ./gradlew assembleRelease bundleRelease
  # Output: app/build/outputs/apk/release/app-release.apk
  #         app/build/outputs/bundle/release/app-release.aab
  ```
- [ ] **AAB-1.5** Tests: Build produces signed APK/AAB, `aapt2 dump badging` shows correct package/version/permissions

### AAB-2 Android Manifest & Permissions (A17 Compliant)
- [ ] **AAB-2.1** `AndroidManifest.xml` — Permissions:
  ```xml
  <!-- Network / Local Network (Android 17+ SDK 37+) -->
  <uses-permission android:name="android.permission.ACCESS_LOCAL_NETWORK" />
  <uses-permission android:name="android.permission.INTERNET" />
  <uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" />
  <uses-permission android:name="android.permission.ACCESS_WIFI_STATE" />
  <uses-permission android:name="android.permission.CHANGE_WIFI_STATE" />
  <uses-permission android:name="android.permission.CHANGE_NETWORK_STATE" />
  <!-- Nearby Connections (Google Play Services) -->
  <uses-permission android:name="android.permission.NEARBY_WIFI_DEVICES"
      android:usesPermissionFlags="neverForLocation" />
  <uses-permission android:name="android.permission.BLUETOOTH" />
  <uses-permission android:name="android.permission.BLUETOOTH_ADMIN" />
  <uses-permission android:name="android.permission.BLUETOOTH_CONNECT" />
  <uses-permission android:name="android.permission.BLUETOOTH_ADVERTISE" />
  <uses-permission android:name="android.permission.BLUETOOTH_SCAN" />
  <!-- Wi-Fi Direct -->
  <uses-permission android:name="android.permission.WIFI_DIRECT" />
  <!-- Foreground Service -->
  <uses-permission android:name="android.permission.FOREGROUND_SERVICE" />
  <uses-permission android:name="android.permission.FOREGROUND_SERVICE_DATA_SYNC" />
  <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
  <!-- Storage (scoped) -->
  <uses-permission android:name="android.permission.READ_MEDIA_IMAGES" />
  <uses-permission android:name="android.permission.READ_MEDIA_VIDEO" />
  <uses-permission android:name="android.permission.READ_MEDIA_AUDIO" />
  <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE"
      android:maxSdkVersion="32" />
  <!-- Boot / Wake -->
  <uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED" />
  <uses-permission android:name="android.permission.WAKE_LOCK" />
  ```
- [ ] **AAB-2.2** Foreground Service declaration:
  ```xml
  <service
      android:name=".daemon.DaemonService"
      android:foregroundServiceType="dataSync"
      android:exported="false" />
  ```
- [ ] **AAB-2.3** Main Activity: `android:exported="true"`, `launchMode="singleTop"`, handles `ACTION_SEND` for file sharing
- [ ] **AAB-2.4** Network Security Config: `res/xml/network_security_config.xml` — cleartext for local dev, cert pinning for production (SEC2)
- [ ] **AAB-2.5** Tests: Manifest merges correctly, all permissions declared, foreground service type correct

### AAB-3 JNI Bridge to Core Daemon
- [ ] **AAB-3.1** `daemon/jni/daemon_bridge.cpp` — JNI exports:
  ```cpp
  extern "C" JNIEXPORT void JNICALL
  Java_com_wasl_app_daemon_DaemonBridge_nativeStartDaemon(
      JNIEnv* env, jobject thiz, jstring config_json) {
      // 1. Parse config JSON
      // 2. Initialize daemon platform (Android)
      // 3. Start daemon in background thread
      // 4. Return when IPC socket ready
  }
  extern "C" JNIEXPORT void JNICALL
  Java_com_wasl_app_daemon_DaemonBridge_nativeStopDaemon(JNIEnv*, jobject) { ... }
  extern "C" JNIEXPORT jstring JNICALL
  Java_com_wasl_app_daemon_DaemonBridge_nativeCallIpc(
      JNIEnv* env, jobject, jstring request_json) {
      // 1. Connect to Unix domain socket (abstract namespace: "wasl-daemon")
      // 2. Send JSON-RPC request
      // 3. Read response
      // 4. Return response JSON string
  }
  extern "C" JNIEXPORT jstring JNICALL
  Java_com_wasl_app_daemon_DaemonBridge_nativeGetVersion(JNIEnv*, jobject) { ... }
  ```
- [ ] **AAB-3.2** `daemon/jni/ipc_client.cpp` — Unix socket client (abstract namespace `@wasl-daemon`)
- [ ] **AAB-3.3** `DaemonBridge.kt` — Kotlin wrapper:
  ```kotlin
  object DaemonBridge {
      private external fun nativeStartDaemon(configJson: String)
      private external fun nativeStopDaemon()
      private external fun nativeCallIpc(requestJson: String): String
      external fun nativeGetVersion(): String

      fun start(config: DaemonConfig) = nativeStartDaemon(config.toJson())
      fun stop() = nativeStopDaemon()
      suspend fun call(request: IpcRequest): IpcResponse = withContext(Dispatchers.IO) {
          val responseJson = nativeCallIpc(request.toJson())
          IpcResponse.fromJson(responseJson)
      }
  }
  ```
- [ ] **AAB-3.4** Daemon binary: `libwasl_daemon.so` built for `aarch64-linux-android` and `x86_64` via `cargo build --target aarch64-linux-android --release`
- [ ] **AAB-3.5** Tests: JNI loads, daemon starts/stops, IPC round-trip works, version returned

### AAB-4 Foreground Service & Lifecycle
- [ ] **AAB-4.1** `DaemonService.kt` — Foreground service:
  ```kotlin
  class DaemonService : Service() {
      override fun onCreate() {
          super.onCreate()
          // Create notification channel "wasl_daemon" importance LOW
          // Start foreground with notification
          // Acquire PARTIAL_WAKE_LOCK
          // Start daemon via DaemonBridge.start(config)
      }
      override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
          return START_STICKY
      }
      override fun onDestroy() {
          DaemonBridge.stop()
          // Release wake lock
          stopForeground(true)
          super.onDestroy()
      }
      override fun onBind(intent: Intent?): IBinder? = null
  }
  ```
- [ ] **AAB-4.2** Notification: Ongoing, "WASL running — tap to open", action to stop service, channel importance LOW
- [ ] **AAB-4.3** Doze/App Standby: `requestIgnoreBatteryOptimizations()`, `FOREGROUND_SERVICE_DATA_SYNC` exemption
- [ ] **AAB-4.4** Boot Receiver: `BootReceiver` starts service on `BOOT_COMPLETED`
- [ ] **AAB-4.5** `DaemonLifecycle.kt` — App-level lifecycle:
  ```kotlin
  class DaemonLifecycle(private val context: Context) {
      fun ensureStarted() {
          if (!isDaemonRunning()) {
              val intent = Intent(context, DaemonService::class.java)
              ContextCompat.startForegroundService(context, intent)
          }
      }
      fun stop() { context.stopService(Intent(context, DaemonService::class.java)) }
      fun isDaemonRunning(): Boolean { /* check service state */ }
  }
  ```
- [ ] **AAB-4.6** Tests: Service starts/stops, notification shown, survives doze, IPC works after restart

### AAB-5 GUI — Jetpack Compose Material3 (4 Screens)
- [ ] **AAB-5.1** `MainNavHost.kt` — Navigation:
  ```kotlin
  @Composable
  fun MainNavHost(daemonLifecycle: DaemonLifecycle) {
      val navController = rememberNavController()
      NavHost(navController, "transfer") {
          composable("transfer") { TransferScreen(onNavigate = { navController.navigate(it) }) }
          composable("sync") { SyncScreen() }
          composable("peers") { PeersScreen() }
          composable("settings") { SettingsScreen() }
      }
  }
  ```
- [ ] **AAB-5.2** `TransferScreen.kt` — Send/Receive:
  - Send: File picker (ACTION_OPEN_DOCUMENT/TREE), peer list (from IPC `discovery.peers`), QR scanner for peer fingerprint, progress (IPC `transfer.progress`), cancel
  - Receive: Auto-accept via settings, save location picker, incoming transfer notification
  - IPC calls: `transfer.send`, `transfer.list`, `transfer.cancel`, `discovery.peers`
- [ ] **AAB-5.3** `SyncScreen.kt` — F5 Sync:
  - List sync pairs (IPC `sync.list_pairs`)
  - Create pair: source/dest pickers, policy (keep_both/overwrite/rename), name
  - Run/pause/resume (IPC `sync.run`, `sync.pause`, `sync.resume`)
  - Status: progress, conflicts, last sync (IPC `sync.status`)
- [ ] **AAB-5.4** `PeersScreen.kt` — F6 Peers:
  - Table: Name, Fingerprint, Transports, Last Seen, Capabilities
  - Actions: `peer-info` (detail), `identity.import_qr` (pair), `transport.connect`
  - Format toggle: Table / JSON / Quiet (IPC `peers.list`)
  - Watch: Live updates via `peers.watch` stream
- [ ] **AAB-5.5** `SettingsScreen.kt`:
  - Identity: Show fingerprint, regenerate, export QR, import QR
  - Transport: Candidate order, cert pin (SHA-256), relay toggle
  - Discovery: mDNS on/off, Wi-Fi Direct on/off, advertise interval
  - Telemetry: Enable/disable, gateway URL, batch/flush
  - Sync: Checkpoint interval, manifest DB location
  - Logs: Level, view recent (IPC `daemon.logs`)
  - About: Version, daemon version, licenses
- [ ] **AAB-5.6** Theme: Material3, dynamic colors (Android 12+), dark/light, WCAG 2.1 AA contrast
- [ ] **AAB-5.7** Tests: All screens render, IPC calls work, navigation works, theme applies

### AAB-6 IPC Client (JSON-RPC 2.0)
- [ ] **AAB-6.1** `IpcClient.kt` — Unix socket client:
  ```kotlin
  class IpcClient(private val socketPath: String = "@wasl-daemon") {
      private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
      suspend fun call(method: String, params: Map<String, Any>?): IpcResponse {
          val socket = UnixDomainSocketAddress(socketPath, true) // abstract namespace
          val channel = SocketChannel.open(StandardProtocolFamily.UNIX)
          try {
              channel.connectBlocking(socket)
              val request = IpcRequest(id = nextId(), method = method, params = params)
              channel.write(ByteBuffer.wrap(request.toJson().toByteArray()))
              val response = readResponse(channel)
              return IpcResponse.fromJson(response)
          } finally { channel.close() }
      }
  }
  ```
- [ ] **AAB-6.2** Request/Response models (`IpcModels.kt`) matching daemon IPC spec (CD-3.2)
- [ ] **AAB-6.3** Connection pooling: Reuse socket, reconnect on failure, timeout 10s
- [ ] **AAB-6.4** Tests: All IPC methods work, reconnection works, timeout handled

### AAB-7 SIMULATION Mode
- [ ] **AAB-7.1** `WASL_SIMULATION=1` env / `--simulation` flag:
  - `DaemonBridge` returns mock responses (no JNI load)
  - `IpcClient` uses in-memory channel
  - Synthetic peers returned by `discovery.peers`
  - Transfers complete instantly with fake progress
  - Telemetry captured in memory
- [ ] **AAB-7.2** `WaslApplication.kt` detects simulation:
  ```kotlin
  class WaslApplication : Application() {
      val isSimulation: Boolean = System.getenv("WASL_SIMULATION") == "1"
      override fun onCreate() {
          if (isSimulation) {
              // Initialize mock daemon, mock IPC
          } else {
              DaemonLifecycle(this).ensureStarted()
          }
      }
  }
  ```
- [ ] **AAB-7.3** SIMULATION build: `./gradlew assembleDebug -Pwasl.simulation=true`
- [ ] **AAB-7.4** Tests: Full app flows in SIMULATION (transfer, sync, peers, settings)

### AAB-8 Release Signing & Distribution
- [ ] **AAB-8.1** `keystore.properties` (not committed, local only):
  ```properties
  storeFile=../wasl-release.keystore
  storePassword=***
  keyAlias=wasl-release
  keyPassword=***
  ```
- [ ] **AAB-8.2** Release keystore: `keytool -genkeypair -alias wasl-release -keyalg RSA -keysize 2048 -validity 10000 -keystore wasl-release.keystore`
- [ ] **AAB-8.3** `proguard-rules.pro`:
  ```pro
  -keep class com.wasl.app.daemon.** { *; }
  -keep class com.wasl.app.ipc.** { *; }
  -keep class com.wasl.app.ui.** { *; }
  -dontwarn org.chromium.**
  -dontwarn kotlinx.coroutines.**
  ```
- [ ] **AAB-8.4** APK Analyzer: Size < 50 MB, DEX count < 64K (no multidex needed), native libs included
- [ ] **AAB-8.5** Tests: Signed APK installs on device, runs, daemon starts, IPC works

### AAB-9 Gates
- [ ] **AAB-9.1** Gradle build: **IMPLEMENTED** (assembleRelease, bundleRelease, signed)
- [ ] **AAB-9.2** Manifest/Permissions: **IMPLEMENTED** (A17 compliant, foreground service)
- [ ] **AAB-9.3** JNI Bridge: **IMPLEMENTED** (daemon start/stop, IPC, version)
- [ ] **AAB-9.4** Foreground Service: **IMPLEMENTED** (notification, doze, boot, lifecycle)
- [ ] **AAB-9.5** GUI: **IMPLEMENTED** (4 screens, Material3, IPC integration)
- [ ] **AAB-9.6** IPC Client: **IMPLEMENTED** (JSON-RPC, all methods, reconnection)
- [ ] **AAB-9.7** SIMULATION: **IMPLEMENTED** (mock daemon, full flows, headless CI)
- [ ] **AAB-9.8** Release Signing: **IMPLEMENTED** (keystore, ProGuard, APK/AAB)
- [ ] **AAB-9.9** Core Daemon Integration: **IMPLEMENTED** (shared runtime, F3/A17/F2/CS/SEC2)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `android/app/src/main/AndroidManifest.xml` | **CREATE** | Permissions, service, activity |
| `android/app/src/main/java/com/wasl/app/WaslApplication.kt` | **CREATE** | App entry, simulation detect |
| `android/app/src/main/java/com/wasl/app/MainActivity.kt` | **CREATE** | Main activity, nav host |
| `android/app/src/main/java/com/wasl/app/daemon/DaemonBridge.kt` | **CREATE** | JNI bridge |
| `android/app/src/main/java/com/wasl/app/daemon/DaemonService.kt` | **CREATE** | Foreground service |
| `android/app/src/main/java/com/wasl/app/daemon/DaemonLifecycle.kt` | **CREATE** | App-level lifecycle |
| `android/app/src/main/java/com/wasl/app/ui/MainNavHost.kt` | **CREATE** | Navigation |
| `android/app/src/main/java/com/wasl/app/ui/screens/TransferScreen.kt` | **CREATE** | Transfer UI |
| `android/app/src/main/java/com/wasl/app/ui/screens/SyncScreen.kt` | **CREATE** | Sync (F5) UI |
| `android/app/src/main/java/com/wasl/app/ui/screens/PeersScreen.kt` | **CREATE** | Peers (F6) UI |
| `android/app/src/main/java/com/wasl/app/ui/screens/SettingsScreen.kt` | **CREATE** | Settings UI |
| `android/app/src/main/java/com/wasl/app/ui/components/*.kt` | **CREATE** | Reusable components |
| `android/app/src/main/java/com/wasl/app/ui/theme/Theme.kt` | **CREATE** | Material3 theme |
| `android/app/src/main/java/com/wasl/app/ipc/IpcClient.kt` | **CREATE** | JSON-RPC client |
| `android/app/src/main/java/com/wasl/app/ipc/IpcModels.kt` | **CREATE** | Request/Response models |
| `android/app/src/main/java/com/wasl/app/util/Permissions.kt` | **CREATE** | Permission helpers |
| `android/app/src/main/jniLibs/arm64-v8a/libwasl_daemon.so` | **COPY** | From daemon build |
| `android/app/src/main/jniLibs/x86_64/libwasl_daemon.so` | **COPY** | From daemon build |
| `android/app/CMakeLists.txt` | **CREATE** | JNI native build |
| `android/app/build.gradle.kts` | **CREATE** | Gradle config |
| `android/app/proguard-rules.pro` | **CREATE** | ProGuard rules |
| `android/gradle/libs.versions.toml` | **CREATE** | Version catalog |
| `android/settings.gradle.kts` | **CREATE** | Settings |
| `android/build.gradle.kts` | **CREATE** | Root build |
| `android/keystore.properties` | **LOCAL** | Not committed |
| `android/app/src/main/res/xml/network_security_config.xml` | **CREATE** | Network security |
| `daemon/jni/daemon_bridge.cpp` | **CREATE** | JNI implementation |
| `daemon/jni/ipc_client.cpp` | **CREATE** | Unix socket client |
| `scripts/build_android.sh` | **CREATE** | Full build script |
| `tests/test_android_build.py` | **CREATE** | Build verification |
| `tests/test_android_manifest.py` | **CREATE** | Manifest verification |
| `tests/test_android_jni.py` | **CREATE** | JNI/IPC tests |
| `tests/test_android_ui.py` | **CREATE** | UI tests (Compose) |
| `tests/test_android_simulation.py` | **CREATE** | SIMULATION tests |

### Build Script (`scripts/build_android.sh`)
```bash
#!/usr/bin/env bash
set -euo pipefail

# 1. Build Core Daemon for Android targets
cd daemon
cargo build --target aarch64-linux-android --release
cargo build --target x86_64-linux-android --release

# 2. Copy .so files to Android project
mkdir -p ../android/app/src/main/jniLibs/arm64-v8a
mkdir -p ../android/app/src/main/jniLibs/x86_64
cp target/aarch64-linux-android/release/libwasl_daemon.so ../android/app/src/main/jniLibs/arm64-v8a/
cp target/x86_64-linux-android/release/libwasl_daemon.so ../android/app/src/main/jniLibs/x86_64/

# 3. Build Android App
cd ../android
./gradlew assembleRelease bundleRelease

# 4. Verify outputs
ls -la app/build/outputs/apk/release/app-release.apk
ls -la app/build/outputs/bundle/release/app-release.aab

# 5. SIMULATION build
./gradlew assembleDebug -Pwasl.simulation=true
```

### Dependencies
- Android SDK 35, NDK 26+, Gradle 8.5+
- Kotlin 1.9+, Compose BOM 2024.09.00
- Rust toolchain with `aarch64-linux-android`, `x86_64-linux-android` targets
- Release keystore (local only)

---

## 4. Security Considerations

- **Keystore:** Android Keystore (hardware-backed) for identity — private keys never leave TEE
- **JNI:** Minimal surface, no direct memory access from Kotlin, all logic in Rust daemon
- **IPC:** Abstract namespace Unix socket, credential check (UID match)
- **Permissions:** Minimum required, `ACCESS_LOCAL_NETWORK` for SDK 37+, Nearby Connections via Play Services
- **Network:** Network Security Config — cleartext only for local dev, cert pinning for production
- **Foreground Service:** `dataSync` type, wake lock only during active transfers
- **ProGuard:** Obfuscation enabled for release, keep JNI/IPC/UI classes
- **SIMULATION:** Zero network, zero keystore access, fully isolated

---

## 5. Disk Gate Compliance

- Android SDK/NDK: ~5-10 GB (install once)
- Gradle cache: ~1-2 GB
- Daemon build: ~2 GB (target dir)
- APK/AAB: ~20-50 MB each
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor
- **Policy:** Build in `/tmp/wasl-android-build/`, clean after packaging

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create Gradle project (`android/`) with Compose Material3 GUI
2. Implement JNI bridge (`daemon/jni/`) and copy `libwasl_daemon.so` for both ABIs
3. Implement Foreground Service with notification, doze survival, boot receiver
4. Implement 4 GUI screens (Transfer, Sync, Peers, Settings) with IPC integration
5. Implement IPC Client (JSON-RPC over Unix socket, abstract namespace)
6. Implement SIMULATION mode (mock daemon, in-memory IPC)
7. Configure release signing (keystore.properties local, ProGuard)
8. Write 6 test files (build, manifest, JNI, UI, simulation, integration)
9. Run `scripts/build_android.sh` — verify signed APK/AAB produced
10. Verify SIMULATION build works headless
11. Measure disk before/after
12. Report: `cycle:WASLExec:completed:android-app-build`

**Verification:**
- All AAB-1 through AAB-8 acceptance criteria literally verified
- `./gradlew assembleRelease bundleRelease` produces signed APK and AAB
- `aapt2 dump badging` shows correct package, version, all A17 permissions
- JNI loads `libwasl_daemon.so`, daemon starts/stops, IPC round-trip works
- Foreground service shows notification, survives doze, starts on boot
- All 4 GUI screens render, navigate, IPC calls work
- IPC Client implements all daemon methods (CD-3.2), reconnection works
- SIMULATION mode: full flows work without JNI/network/keystore
- Release APK installs on device, daemon starts, transfer/sync/peers functional
- Core Daemon integration: F3 Keystore (Android Keystore), A17 Transport, F2/F2b Discovery, CS Telemetry, SEC2 hardening

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:30:30:android-app-build-spec-delivered
```

---

*Generated by continuous improvement policy cycle 32 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*