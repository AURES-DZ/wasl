# NEXT_BATCH_DESKTOP_APP_SPEC

**Project:** WASL
**Batch:** Desktop Application — Cross-Platform GUI for Transfer, Sync, Peer Management, and Telemetry
**Phase Gate:** Provides the desktop counterpart to Android app; required for P2D Physical Desktop campaign measurements
**Priority:** HIGH — enables P2D cells (D1 Windows 11, D2 Ubuntu 24.04) to run real measurements
**Dependencies:** F3 Platform Keystores (identity storage), P2D Physical Desktop (campaign), Central Telemetry Client (telemetry), A17 Transport (Nearby/Wi-Fi Direct on Windows/Linux), Transport stack (mTLS/TCP, QUIC candidates)
**Disk Gate:** Moderate (GUI framework + transport + keystore)

---

## 1. Problem Statement

**Current State:**
- P2D Physical Desktop spec delivered — campaigns on Windows 11 (D1) and Ubuntu 24.04 (D2)
- F3 Platform Keystores spec delivered — Windows DPAPI, Linux libsecret, Android Keystore
- Transport stack: mTLS/TCP implemented, QUIC candidates (quinn/iroh) behind `measure_candidate` flag
- Central Telemetry Client spec delivered — sends telemetry via MCP gateway
- Android App Build spec delivered — APK/AAB for Android
- **Missing:** Desktop application that:
  - Runs on Windows 11 and Linux (Ubuntu 24.04+)
  - Provides GUI for file transfer, folder sync, peer discovery/presence
  - Uses platform keystore (DPAPI/libsecret) for identity/keys
  - Implements transport stack (mTLS/TCP + QUIC candidates via flag)
  - Integrates mDNS/DNS-SD discovery (F2) and advertisement (F2b)
  - Supports Nearby Connections / Wi-Fi Direct on Windows/Linux (A17 equivalent)
  - Sends central telemetry via MCP gateway
  - SIMULATION mode for CI testing
  - Packaging: Windows MSIX/EXE, Linux AppImage/Flatpak/deb

**Required State:** Desktop Application that:
- **GUI:** Transfer view (send/receive files), Sync view (F5 one-way folder sync), Peers view (F6 presence), Settings
- **Identity:** Generates/stores Ed25519 identity in platform keystore (F3), QR pairing
- **Transport:** mTLS/TCP primary, QUIC candidates (quinn/iroh) behind `measure_candidate` flag, fallback chain
- **Discovery:** mDNS/DNS-SD query (F2) + advertisement (F2b), Wi-Fi Direct (Windows), Nearby-like (Linux)
- **Telemetry:** Central Telemetry Client integration (MCP `telemetry_report`)
- **Packaging:** Windows (MSIX via winget, EXE), Linux (AppImage, Flatpak, deb)
- **SIMULATION:** Headless mode, mock transport/discovery/keystore, synthetic telemetry

---

## 2. Acceptance Criteria (Literal, Testable)

### DA-1 Application Framework & Platform Abstraction
- [ ] **DA-1.1** `desktop/app.py` — main entry point:
  ```python
  class WaslDesktopApp:
      def __init__(self, config: DesktopConfig):
          self.config = config
          self.keystore: KeystoreBackend = create_keystore()  # F3: DPAPI/libsecret
          self.transport: TransportManager = create_transport()  # mTLS/TCP + QUIC flag
          self.discovery: DiscoveryManager = create_discovery()  # mDNS + Wi-Fi Direct
          self.telemetry: TelemetryClient = create_telemetry()  # Central Telemetry Client
          self.transfer_engine: TransferEngine = create_transfer_engine()
          self.sync_engine: SyncEngine = create_sync_engine()  # F5
          self.peer_manager: PeerManager = create_peer_manager()  # F6
      async def start(self) -> None:
          \"\"\"Initialize all subsystems, start GUI event loop.\"\"\"
      async def shutdown(self) -> None:
          \"\"\"Graceful shutdown: flush telemetry, close connections.\"\"\"
  ```
- [ ] **DA-1.2** Platform abstraction layer (`desktop/platform.py`):
  ```python
  class Platform:
      @staticmethod
      def create_keystore() -> KeystoreBackend:
          if sys.platform == "win32": return DPAPIKeystore()
          elif sys.platform == "linux": return LibsecretKeystore()
          else: return FileKeystore()  # fallback for SIMULATION
      @staticmethod
      def create_wifi_direct() -> WiFiDirectBackend:
          if sys.platform == "win32": return WindowsWiFiDirect()
          elif sys.platform == "linux": return LinuxWiFiDirect()  # wpa_supplicant P2P
          else: return MockWiFiDirect()
      @staticmethod
      def get_app_data_dir() -> Path: ...
      @staticmethod
      def get_log_dir() -> Path: ...
  ```
- [ ] **DA-1.3** SIMULATION: `--simulation` uses FileKeystore, MockWiFiDirect, mock transport
- [ ] **DA-1.4** Tests: Platform detection, keystore creation, Wi-Fi Direct backend selection

### DA-2 GUI — Transfer, Sync, Peers, Settings
- [ ] **DA-2.1** `desktop/gui/main_window.py` — Main window with tabs:
  - **Transfer Tab:** Send files (drag-drop, file picker), Receive (show QR for pairing), Progress list (speed, ETA, pause/cancel)
  - **Sync Tab (F5):** Folder pairs (source→dest), policies (keep_both/overwrite/rename), manifest view, resume/pause, conflict resolution UI
  - **Peers Tab (F6):** Discovered peers table (name, transport, last_seen, capabilities), `wasl peers` CLI output mirror, peer-info detail
  - **Settings Tab:** Identity (show fingerprint, regenerate, export QR), Transport (candidate flag, fallback order), Telemetry (opt-in, gateway URL), Keystore (backend info)
- [ ] **DA-2.2** Framework: **Tauri 2.x** (Rust backend + Web frontend) — **NOT Electron** (smaller, secure, system WebView)
  - Backend: Rust (transport, keystore via F3, discovery, telemetry)
  - Frontend: TypeScript + React + Tailwind (shipped in repo, no build at runtime)
  - IPC: Tauri commands for all backend operations
- [ ] **DA-2.3** Accessibility: WCAG 2.1 AA, keyboard navigation, screen reader labels
- [ ] **DA-2.4** Tests: GUI smoke tests (headless), tab navigation, settings persistence

### DA-3 Identity & Keystore Integration (F3)
- [ ] **DA-3.1** `desktop/identity.rs` — identity management:
  ```rust
  pub struct IdentityManager {
      keystore: Box<dyn KeystoreBackend>,
  }
  impl IdentityManager {
      pub async fn get_or_create(&self) -> Result<Identity> {
          // Load Ed25519 keypair from keystore (F3 backend)
          // If missing: generate, store in keystore, return
      }
      pub async fn sign(&self, data: &[u8]) -> Result<Signature> { ... }
      pub async fn export_qr(&self) -> Result<String> {
          // wasl://pair?pk=<b64>&name=<device_name>
      }
      pub async fn import_qr(&self, qr: &str) -> Result<PeerIdentity> { ... }
  }
  ```
- [ ] **DA-3.2** Keystore backends (reuse F3 `core/keystore.py` via Python-Rust bridge OR reimplement in Rust):
  - Windows: DPAPI (`windows-rs` crate, `CryptProtectData`)
  - Linux: libsecret (`secret-service` crate, `secret-tool` CLI fallback)
  - SIMULATION: File-based (encrypted with password)
- [ ] **DA-3.3** QR pairing: Generate QR for outbound, scan QR for inbound (camera or file)
- [ ] **DA-3.4** Tests: Identity create/load/sign/export/import, keystore backend swap

### DA-4 Transport Stack Integration
- [ ] **DA-4.1** `desktop/transport.rs` — transport manager:
  ```rust
  pub struct TransportManager {
      mtls_tcp: MtlsTcpTransport,
      quinn: Option<QuinnTransport>,      // behind measure_candidate flag
      iroh: Option<IrohTransport>,        // behind measure_candidate flag
      candidate_order: Vec<TransportType>, // configurable
  }
  impl TransportManager {
      pub async fn connect(&self, peer: PeerAddr) -> Result<Connection> {
          // Try candidates in order: mtls_tcp → quinn → iroh
          // On failure: log, try next, return first success
          // Return Connection with unified async read/write
      }
      pub async fn listen(&self) -> Result<Listener> { ... }
  }
  ```
- [ ] **DA-4.2** mTLS/TCP: Rust `rustls` + `tokio` (stdlib-only equivalent of Python `core/transport.py`)
- [ ] **DA-4.3** QUIC candidates: `quinn` crate, `iroh` crate — **only compiled/linked when `measure_candidate` feature enabled**
- [ ] **DA-4.4** Fallback chain: Identity verification → mTLS/TCP → QUIC candidates (if flag) → relay (P2F)
- [ ] **DA-4.5** Tests: mTLS connect/listen, QUIC candidates load only with flag, fallback order

### DA-5 Discovery & Advertisement (F2 + F2b + A17 Desktop)
- [ ] **DA-5.1** `desktop/discovery.rs` — unified discovery:
  ```rust
  pub struct DiscoveryManager {
      mdns: MdnsDiscovery,           // F2: _wasl._tcp.local query
      advertisement: MdnsAdvertisement, // F2b: announce _wasl._tcp.local
      wifi_direct: WiFiDirectDiscovery, // A17: Windows Wi-Fi Direct / Linux P2P
  }
  impl DiscoveryManager {
      pub async fn start(&self) -> Result<()> {
          self.mdns.start_query().await?;
          self.advertisement.start().await?;
          self.wifi_direct.start().await?;
      }
      pub async fn discover_peers(&self) -> Vec<DiscoveredPeer> { ... }
  }
  ```
- [ ] **DA-5.2** mDNS: `mdns-sd` crate (Rust), RFC 6762/6763, TXT allowlist (fp/p/v), 1500B cap, defensive parsing
- [ ] **DA-5.3** Wi-Fi Direct:
  - Windows: `windows-rs` → `Windows.Devices.WiFiDirect` API
  - Linux: `wpa_supplicant` P2P via `dbus` or `iw` CLI
- [ ] **DA-5.4** Advertisement: Announces local service with TXT (fingerprint, port, version)
- [ ] **DA-5.5** Tests: mDNS query/advertise, Wi-Fi Direct discovery (mock in SIM)

### DA-6 Central Telemetry Integration
- [ ] **DA-6.1** `desktop/telemetry.rs` — Central Telemetry Client:
  ```rust
  pub struct TelemetryClient {
      gateway_url: String,  // MCP gateway (mTLS)
      client_cert: Certificate,
      client_key: PrivateKey,
  }
  impl TelemetryClient {
      pub async fn report(&self, report: CentralReport) -> Result<()> {
          // Validate locally (reuse central_schema logic)
          // mTLS POST to gateway /telemetry_report
          // Handle retry/backoff
      }
  }
  ```
- [ ] **DA-6.2** Uses central schema v1 (same as Python `core/central_schema.py`)
- [ ] **DA-6.3** mTLS to MCP Gateway (cycle 27) with client cert from keystore
- [ ] **DA-6.4** Tests: Report validation, mTLS send, retry logic

### DA-7 Transfer & Sync Engines
- [ ] **DA-7.1** `desktop/transfer.rs` — file transfer:
  ```rust
  pub struct TransferEngine {
      transport: TransportManager,
      chunk_size: usize,  // 1MiB default
  }
  impl TransferEngine {
      pub async fn send(&self, peer: PeerAddr, files: Vec<FileEntry>) -> Result<TransferId> {
          // 1. Negotiate protocol version
          // 2. Send manifest (names, sizes, hashes)
          // 3. Stream chunks with progress callbacks
          // 4. Verify checksums
          // 5. Emit telemetry (transfer_complete)
      }
      pub async fn receive(&self, listener: Listener) -> Result<IncomingTransfer> { ... }
  }
  ```
- [ ] **DA-7.2** `desktop/sync.rs` — F5 one-way folder sync:
  ```rust
  pub struct SyncEngine {
      transfer: TransferEngine,
      manifest_db: SqliteManifestDb,  // SQLite for manifest state
  }
  impl SyncEngine {
      pub async fn sync(&self, pair: SyncPair) -> Result<SyncResult> {
          // 1. Scan source, build manifest (Blake3)
          // 2. Compare with dest manifest (SQLite)
          // 3. Compute delta (new/modified/deleted)
          // 4. Apply per policy: keep_both/overwrite/rename
          // 5. Resume on interruption (SQLite checkpoint)
      }
  }
  ```
- [ ] **DA-7.3** StorageFull/Conflict handling (F1 ruling): Non-terminal states, not emitted to telemetry
- [ ] **DA-7.4** Tests: Transfer send/receive, sync delta/policy/resume, telemetry emission

### DA-8 Packaging & Distribution
- [ ] **DA-8.1** Windows:
  - **MSIX:** `tauri build --target x86_64-pc-windows-msvc --msix` → `.msix` for Microsoft Store / winget
  - **EXE:** NSIS installer (offline install, auto-update via GitHub Releases)
  - Code signing: Authenticode cert (configured in CI)
- [ ] **DA-8.2** Linux:
  - **AppImage:** `tauri build --target x86_64-unknown-linux-gnu --appimage` → `.AppImage`
  - **Flatpak:** `flatpak-builder` manifest → `org.wasl.Wasl.flatpak`
  - **deb:** `cargo-deb` → `wasl_<version>_amd64.deb`
- [ ] **DA-8.3** Auto-update: GitHub Releases API (private remote), signature verification
- [ ] **DA-8.4** CI: GitHub Actions (when enabled) / local build script `scripts/build_desktop.sh`
- [ ] **DA-8.5** Tests: Artifact generation, signature verify, install/uninstall smoke

### DA-9 SIMULATION Mode (CI, <60s)
- [ ] **DA-9.1** `--simulation` flag (env `WASL_SIMULATION=1`):
  - FileKeystore (encrypted JSON in temp dir)
  - Mock transport (in-memory, latency injection)
  - Mock discovery (returns synthetic peers)
  - Mock telemetry (captures reports in memory)
  - Headless mode: no GUI, runs CLI commands programmatically
- [ ] **DA-9.2** SIMULATION CLI: `wasl-desktop simulate transfer/sync/discover/telemetry`
- [ ] **DA-9.3** Tests: All DA-1 through DA-8 in SIMULATION mode

### DA-10 CLI Parity (Headless Operations)
- [ ] **DA-10.1** `desktop/cli.rs` — CLI for automation/P2D campaign:
  ```bash
  wasl-desktop transfer send --peer <fingerprint> --files <paths>
  wasl-desktop sync run --pair <pair_id>
  wasl-desktop peers list --format table|json|quiet
  wasl-desktop peer-info <fingerprint>
  wasl-desktop identity show|regenerate|export-qr
  wasl-desktop telemetry send --report <json>
  wasl-desktop simulate <scenario>
  ```
- [ ] **DA-10.2** Used by PH3 Physical Campaign (`physical_campaign.py`) for D1/D2 cells
- [ ] **DA-10.3** Tests: All CLI commands in SIMULATION

### DA-11 Gates
- [ ] **DA-11.1** Platform abstraction: **IMPLEMENTED** (Windows DPAPI, Linux libsecret, SIM file)
- [ ] **DA-11.2** GUI: **IMPLEMENTED** (Tauri 2.x, Transfer/Sync/Peers/Settings tabs)
- [ ] **DA-11.3** Identity/Keystore: **IMPLEMENTED** (F3 integration, Ed25519, QR pairing)
- [ ] **DA-11.4** Transport: **IMPLEMENTED** (mTLS/TCP, QUIC candidates behind flag, fallback)
- [ ] **DA-11.5** Discovery: **IMPLEMENTED** (mDNS query/advertise, Wi-Fi Direct Win/Linux)
- [ ] **DA-11.6** Telemetry: **IMPLEMENTED** (Central schema v1, mTLS to gateway)
- [ ] **DA-11.7** Transfer/Sync: **IMPLEMENTED** (chunked, manifest, delta, policies, resume)
- [ ] **DA-11.8** Packaging: **IMPLEMENTED** (MSIX/EXE, AppImage/Flatpak/deb)
- [ ] **DA-11.9** SIMULATION: **ALL PASSING** (<60s)
- [ ] **DA-11.10** CLI: **IMPLEMENTED** (parity with GUI, used by PH3 campaign)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `desktop/Cargo.toml` | **CREATE** | Rust workspace, Tauri 2.x deps |
| `desktop/src/main.rs` | **CREATE** | Entry point, Tauri app setup |
| `desktop/src/platform.rs` | **CREATE** | Platform abstraction (keystore, Wi-Fi Direct, paths) |
| `desktop/src/identity.rs` | **CREATE** | IdentityManager, KeystoreBackend trait |
| `desktop/src/keystore_dpapi.rs` | **CREATE** | Windows DPAPI backend |
| `desktop/src/keystore_libsecret.rs` | **CREATE** | Linux libsecret backend |
| `desktop/src/keystore_file.rs` | **CREATE** | SIMULATION file backend |
| `desktop/src/transport.rs` | **CREATE** | TransportManager, mTLS/TCP, QUIC candidates |
| `desktop/src/discovery.rs` | **CREATE** | DiscoveryManager, mDNS, Wi-Fi Direct |
| `desktop/src/telemetry.rs` | **CREATE** | TelemetryClient, central schema v1 |
| `desktop/src/transfer.rs` | **CREATE** | TransferEngine, chunked transfer |
| `desktop/src/sync.rs` | **CREATE** | SyncEngine, F5 manifest/delta/policies |
| `desktop/src/cli.rs` | **CREATE** | CLI commands (clap) |
| `desktop/src/simulation.rs` | **CREATE** | SIMULATION mocks |
| `desktop/src-tauri/tauri.conf.json` | **CREATE** | Tauri config (window, security, updater) |
| `desktop/src-tauri/src/main.rs` | **CREATE** | Tauri Rust backend commands |
| `desktop/src/frontend/` | **CREATE** | React + TypeScript + Tailwind frontend |
| `scripts/build_desktop.sh` | **CREATE** | Build script for all targets |
| `deploy/windows/Wasl.wxs` | **CREATE** | WiX/MSIX manifest |
| `deploy/linux/flatpak/org.wasl.Wasl.yml` | **CREATE** | Flatpak manifest |
| `tests/test_desktop_platform.py` | **CREATE** | Platform abstraction tests |
| `tests/test_desktop_identity.py` | **CREATE** | Identity/keystore tests |
| `tests/test_desktop_transport.py` | **CREATE** | Transport tests |
| `tests/test_desktop_discovery.py` | **CREATE** | Discovery tests |
| `tests/test_desktop_telemetry.py` | **CREATE** | Telemetry tests |
| `tests/test_desktop_transfer.py` | **CREATE** | Transfer tests |
| `tests/test_desktop_sync.py` | **CREATE** | Sync tests |
| `tests/test_desktop_packaging.py` | **CREATE** | Packaging tests |
| `tests/test_desktop_simulation.py` | **CREATE** | Full SIMULATION flow |

### Dependencies (Rust/Cargo)
```toml
[dependencies]
tauri = { version = "2.0", features = ["cli", "updater"] }
tokio = { version = "1", features = ["full"] }
rustls = "0.23"
quinn = { version = "0.11", optional = true }  # measure_candidate feature
iroh = { version = "0.1", optional = true }    # measure_candidate feature
mdns-sd = "0.8"
windows = { version = "0.58", target = "cfg(windows)", features = ["Win32_Security_Cryptography", "Devices_WiFiDirect"] }
secret-service = { version = "2", target = "cfg(target_os = \"linux\")" }
dpapi = { version = "0.5", target = "cfg(windows)" }
sqlite = "0.34"
clap = { version = "4", features = ["derive"] }
serde = { version = "1", features = ["derive"] }
blake3 = "1.5"
```

### Config Keys
```python
DESKTOP_DEFAULTS = {
    "desktop.keystore_backend": "auto",  # auto|dpapi|libsecret|file
    "desktop.transport_candidates": ["mtls-tcp"],  # add quinn,iroh when measure_candidate
    "desktop.mdns_enabled": True,
    "desktop.wifi_direct_enabled": True,
    "desktop.telemetry_enabled": True,
    "desktop.telemetry_gateway": "https://gateway.wasl.local:8443",
    "desktop.chunk_size_mib": 1,
    "desktop.simulation": False,
}
```

---

## 4. Security Considerations

- **Keystore:** Platform-native (DPAPI/libsecret) — no plaintext keys on disk
- **Transport:** mTLS mandatory, certificate validation, QUIC candidates behind flag
- **Code signing:** Windows Authenticode, Linux GPG-signed packages
- **Auto-update:** Signature verification before install, reproducible builds
- **Sandboxing:** Tauri 2.x — restricted capabilities, no arbitrary file access
- **Telemetry:** Opt-in, central schema v1, security exclusion (no SEC jobs)
- **SIMULATION:** Zero network, zero keystore access, fully isolated

---

## 5. Disk Gate Compliance

- Rust toolchain: ~2-3 GB (install once, not in repo)
- Tauri/WebView2: ~150 MB (Windows), ~50 MB (Linux WebKitGTK)
- Build artifacts: ~50-100 MB per target
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor
- **Policy:** Build in `/tmp/wasl-desktop-build/`, clean after packaging

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create Rust workspace (`desktop/`) with Tauri 2.x
2. Implement 13 core modules (platform, identity, keystores×3, transport, discovery, telemetry, transfer, sync, cli, simulation)
3. Create Tauri frontend (React + TypeScript + Tailwind) — Transfer/Sync/Peers/Settings tabs
4. Create packaging configs (MSIX, EXE, AppImage, Flatpak, deb)
5. Write 10 SIMULATION test files
6. Run full SIMULATION: identity → transport → discovery → transfer → sync → telemetry
7. Verify F3 keystore integration, QUIC candidates behind flag, mDNS/Wi-Fi Direct, central telemetry
8. Measure disk before/after
9. Report: `cycle:WASLExec:completed:desktop-app`

**Verification:**
- All DA-1 through DA-10 acceptance criteria literally verified
- Platform abstraction selects correct keystore (DPAPI on Win, libsecret on Linux)
- GUI launches, tabs functional, settings persist
- Identity generates/loads Ed25519 from keystore, QR export/import works
- mTLS/TCP connect/listen works, QUIC candidates only load with `measure_candidate` flag
- mDNS query/advertise works (RFC 6762/6763, TXT allowlist, 1500B cap)
- Wi-Fi Direct backend loads (Windows API / Linux wpa_supplicant)
- Central telemetry sends validated reports via mTLS to gateway
- Transfer sends/receives files with progress, sync computes delta/applies policies/resumes
- Packaging generates MSIX/EXE (Win), AppImage/Flatpak/deb (Linux)
- SIMULATION completes in <60s headless
- CLI commands work for PH3 campaign automation

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:27:27:desktop-app-spec-delivered
```

---

*Generated by continuous improvement policy cycle 29 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*