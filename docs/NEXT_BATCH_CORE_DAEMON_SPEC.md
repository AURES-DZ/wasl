# NEXT_BATCH_CORE_DAEMON_SPEC

**Project:** WASL
**Batch:** Core Daemon — Unified Background Service for Transport, Discovery, Identity, Sync, and Telemetry (Android + Desktop)
**Phase Gate:** Provides the shared runtime for Android App and Desktop App; required for P2-A/P2D/P2E physical measurements
**Priority:** CRITICAL — the actual WASL runtime that all apps and campaigns depend on
**Dependencies:** F3 Platform Keystores, Transport Stack, Discovery (F2/F2b/A17), Central Telemetry Client, F5 Sync, F6 Peer Presence, SEC Hardening Phase 2
**Disk Gate:** Moderate (daemon + platform backends)

---

## 1. Problem Statement

**Current State:**
- Android App Build spec delivered — builds APK/AAB
- Desktop App spec delivered — Tauri 2.x GUI application
- Transport stack: mTLS/TCP + QUIC candidates behind flag
- Discovery: mDNS/DNS-SD + Wi-Fi Direct
- Central Telemetry: Client → Gateway → Collector loop
- F5 Sync, F6 Peer Presence specs delivered
- SEC Hardening Phase 2 spec delivered
- **Missing:** The **core daemon** — the unified background service that:
  - Runs on Android (foreground service) and Desktop (system service/daemon)
  - Manages identity lifecycle (generate, store in keystore, rotate)
  - Handles all transport connections (mTLS/TCP, QUIC candidates, relay)
  - Runs discovery (mDNS query/advertise, Wi-Fi Direct)
  - Executes transfers (send/receive, chunked, resume)
  - Runs sync engine (F5: manifest, delta, policies, resume)
  - Maintains peer presence (F6: cache, TTL, notifications)
  - Sends telemetry (central schema v1 via MCP gateway)
  - Exposes IPC/API for GUI apps (Android: AIDL/Binder, Desktop: Unix socket/named pipe)
  - Handles lifecycle: start/stop/restart, config reload, log rotation
  - SIMULATION mode for CI testing

**Required State:** Core Daemon that:
- **Single codebase** (Rust) compiled for: `aarch64-linux-android`, `x86_64-linux-android`, `x86_64-pc-windows-msvc`, `x86_64-unknown-linux-gnu`
- **Platform backends** for keystore (F3), Wi-Fi Direct, network config, service management
- **IPC Interface:** `wasl-daemon` CLI + JSON-RPC over Unix socket (Linux/Android) / named pipe (Windows)
- **Android:** Runs as foreground service (notification), survives doze/app standby
- **Desktop:** Runs as systemd service (Linux) / Windows Service / launchd (macOS future)
- **Config:** TOML file + env overrides, hot-reload on SIGHUP
- **Logging:** Structured JSON, rotation, log levels per module
- **SIMULATION:** In-memory transport/discovery/keystore, deterministic

---

## 2. Acceptance Criteria (Literal, Testable)

### CD-1 Daemon Framework & Lifecycle
- [ ] **CD-1.1** `daemon/main.rs` — entry point:
  ```rust
  #[tokio::main]
  async fn main() -> Result<()> {
      let config = Config::load()?;
      let platform = Platform::detect()?;
      let keystore = platform.create_keystore()?;
      let identity = IdentityManager::new(keystore).get_or_create().await?;
      let transport = TransportManager::new(&config.transport, &identity).await?;
      let discovery = DiscoveryManager::new(&config.discovery, &transport).await?;
      let telemetry = TelemetryClient::new(&config.telemetry, &identity).await?;
      let transfer = TransferEngine::new(transport.clone());
      let sync = SyncEngine::new(transfer.clone());
      let peers = PeerManager::new(discovery.clone(), transport.clone());
      
      let daemon = Daemon {
          config, identity, transport, discovery, telemetry,
          transfer, sync, peers, ipc: IpcServer::new()?,
      };
      
      // Register signal handlers (SIGTERM, SIGHUP, SIGINT)
      // Start all subsystems
      // Serve IPC until shutdown signal
      daemon.run().await
  }
  ```
- [ ] **CD-1.2** `daemon/daemon.rs` — `Daemon` struct with lifecycle:
  ```rust
  pub struct Daemon {
      config: Config,
      identity: IdentityManager,
      transport: TransportManager,
      discovery: DiscoveryManager,
      telemetry: TelemetryClient,
      transfer: TransferEngine,
      sync: SyncEngine,
      peers: PeerManager,
      ipc: IpcServer,
      shutdown: ShutdownSignal,
  }
  impl Daemon {
      pub async fn run(&mut self) -> Result<()> {
          self.transport.start_listener().await?;
          self.discovery.start().await?;
          self.peers.start().await?;
          self.ipc.serve(self).await?;  // Blocks until shutdown
          self.shutdown_graceful().await
      }
      async fn shutdown_graceful(&mut self) -> Result<()> {
          self.ipc.close().await;
          self.peers.stop().await;
          self.discovery.stop().await;
          self.transport.stop().await;
          self.telemetry.flush().await;
          // Wait for in-flight transfers (max 30s)
      }
  }
  ```
- [ ] **CD-1.3** Signal handling: SIGTERM/SIGINT → graceful shutdown, SIGHUP → config reload
- [ ] **CD-1.4** PID file management (Linux), service registration (Windows)
- [ ] **CD-1.5** Tests: Start/stop, signal handling, config reload, graceful shutdown with in-flight transfer

### CD-2 Platform Abstraction & Backends
- [ ] **CD-2.1** `daemon/platform.rs` — `Platform` trait:
  ```rust
  pub trait Platform: Send + Sync {
      fn create_keystore(&self) -> Box<dyn KeystoreBackend>;
      fn create_wifi_direct(&self) -> Box<dyn WiFiDirectBackend>;
      fn create_service_manager(&self) -> Box<dyn ServiceManager>;
      fn get_data_dir(&self) -> PathBuf;
      fn get_log_dir(&self) -> PathBuf;
      fn get_config_dir(&self) -> PathBuf;
  }
  ```
- [ ] **CD-2.2** Android backend (`platform_android.rs`):
  - Keystore: Android Keystore (hardware-backed)
  - Wi-Fi Direct: `WifiP2pManager` API
  - Service: Foreground service with notification channel
  - IPC: Unix domain socket (abstract namespace) + Binder for GUI
  - Permissions: `FOREGROUND_SERVICE_DATA_SYNC`, `POST_NOTIFICATIONS`
- [ ] **CD-2.3** Linux backend (`platform_linux.rs`):
  - Keystore: libsecret (D-Bus Secret Service)
  - Wi-Fi Direct: `wpa_supplicant` P2P via D-Bus
  - Service: systemd (Type=notify, WatchdogSec)
  - IPC: Unix domain socket (`/run/wasl/daemon.sock`)
- [ ] **CD-2.4** Windows backend (`platform_windows.rs`):
  - Keystore: DPAPI (CryptProtectData)
  - Wi-Fi Direct: `Windows.Devices.WiFiDirect` API
  - Service: Windows Service (ServiceBase, EventLog)
  - IPC: Named pipe (`\\.\pipe\wasl-daemon`)
- [ ] **CD-2.5** SIMULATION backend (`platform_sim.rs`): All mocks
- [ ] **CD-2.6** Tests: Each backend compiles, keystore/Wi-Fi Direct/service mocks work in SIM

### CD-3 IPC Interface (JSON-RPC 2.0)
- [ ] **CD-3.1** `daemon/ipc.rs` — `IpcServer`:
  ```rust
  pub struct IpcServer {
      socket: Listener,  // UnixListener / NamedPipeListener
      router: MethodRouter,
  }
  impl IpcServer {
      pub async fn serve(&mut self, daemon: &Daemon) -> Result<()> {
          loop {
              let (stream, addr) = self.socket.accept().await?;
              tokio::spawn(handle_connection(stream, daemon.clone()));
          }
      }
  }
  ```
- [ ] **CD-3.2** Methods (all async, return JSON-RPC response):
  ```json
  // Identity
  "identity.get" -> {pubkey, fingerprint, name}
  "identity.regenerate" -> {pubkey, fingerprint}
  "identity.export_qr" -> {qr_data_uri}
  "identity.import_qr" -> {peer_fingerprint}
  
  // Transport
  "transport.connect" {peer_fingerprint, candidate?} -> {connection_id}
  "transport.disconnect" {connection_id} -> {}
  "transport.list" -> [{connection_id, peer, candidate, state, stats}]
  
  // Discovery
  "discovery.start" -> {}
  "discovery.stop" -> {}
  "discovery.peers" -> [{fingerprint, name, transports[], last_seen, caps[]}]
  "discovery.peer_info" {fingerprint} -> {details...}
  
  // Transfer
  "transfer.send" {peer_fingerprint, files[{path, size, hash}]} -> {transfer_id}
  "transfer.receive" {transfer_id, save_dir} -> {}
  "transfer.progress" {transfer_id} -> {bytes_sent, total, speed, eta}
  "transfer.cancel" {transfer_id} -> {}
  "transfer.list" -> [{transfer_id, peer, files[], state, progress}]
  
  // Sync (F5)
  "sync.create_pair" {source, dest, policy, name} -> {pair_id}
  "sync.run" {pair_id} -> {sync_id}
  "sync.pause" {sync_id} -> {}
  "sync.resume" {sync_id} -> {}
  "sync.status" {pair_id} -> {state, progress, conflicts[], manifest_hash}
  "sync.list_pairs" -> [{pair_id, name, source, dest, policy, last_sync}]
  
  // Peers (F6)
  "peers.list" {format: "table|json|quiet"} -> peers
  "peers.watch" -> stream of peer events (join/leave/update)
  
  // Telemetry
  "telemetry.send" {report} -> {accepted, fingerprint}
  "telemetry.status" -> {queue_depth, last_sent, errors}
  
  // Config
  "config.get" -> {config}
  "config.set" {key, value} -> {}
  "config.reload" -> {}
  
  // Daemon
  "daemon.status" -> {uptime, version, platform, subsystems{} }
  "daemon.shutdown" -> {}
  "daemon.logs" {level, lines} -> {logs[]}
  ```
- [ ] **CD-3.3** Authentication: Unix socket credentials (SO_PEERCRED) / Windows pipe impersonation
- [ ] **CD-3.4** Tests: All methods work, auth enforced, concurrent connections handled

### CD-4 Identity Management
- [ ] **CD-4.1** `daemon/identity.rs` — `IdentityManager`:
  ```rust
  pub struct IdentityManager {
      keystore: Box<dyn KeystoreBackend>,
      current: Option<Identity>,
  }
  impl IdentityManager {
      pub async fn get_or_create(&mut self) -> Result<Identity> {
          if let Some(id) = self.current.clone() { return Ok(id); }
          // Try load from keystore
          // If missing: generate Ed25519, store in keystore, create self-signed cert
          // Cache and return
      }
      pub async fn sign(&self, data: &[u8]) -> Result<Signature> { ... }
      pub async fn rotate(&mut self) -> Result<Identity> {
          // Generate new, store, update cert, notify peers via discovery
      }
  }
  ```
- [ ] **CD-4.2** Keystore operations: All private key ops via `KeystoreBackend` trait (F3)
- [ ] **CD-4.3** Certificate: Self-signed X.509, Ed25519, 1 year validity, auto-renewal 30 days before expiry
- [ ] **CD-4.4** QR format: `wasl://pair?pk=<base64_pubkey>&name=<device_name>&fp=<fingerprint>`
- [ ] **CD-4.5** Tests: Generate/load/rotate/sign/export/import, keystore backend swap

### CD-5 Transport Manager
- [ ] **CD-5.1** `daemon/transport.rs` — `TransportManager`:
  ```rust
  pub struct TransportManager {
      mtls_tcp: MtlsTcpTransport,
      quinn: Option<QuinnTransport>,   // feature = "measure_candidate"
      iroh: Option<IrohTransport>,     // feature = "measure_candidate"
      listener: Listener,
      connections: DashMap<ConnectionId, Connection>,
      candidate_order: Vec<TransportType>,
  }
  impl TransportManager {
      pub async fn start_listener(&mut self) -> Result<()> {
          // Bind to configured port (default: 0 = OS assign)
          // Start accepting loop
      }
      pub async fn connect(&self, peer: PeerAddr) -> Result<ConnectionId> {
          // Try candidates in order, return first success
      }
      pub async fn get_connection(&self, id: ConnectionId) -> Option<Connection> { ... }
  }
  ```
- [ ] **CD-5.2** mTLS/TCP: `rustls` + `tokio`, certificate verification (pinning from SEC2)
- [ ] **CD-5.3** QUIC candidates: `quinn` / `iroh` behind `measure_candidate` feature flag
- [ ] **CD-5.4** Relay (P2F): Fallback via rendezvous/relay when direct fails
- [ ] **CD-5.5** Connection stats: bytes sent/recv, latency, handshake_time, candidate_used
- [ ] **CD-5.6** Tests: mTLS connect/accept, QUIC with flag, fallback order, relay fallback

### CD-6 Discovery Manager
- [ ] **CD-6.1** `daemon/discovery.rs` — `DiscoveryManager`:
  ```rust
  pub struct DiscoveryManager {
      mdns_query: MdnsQuery,           // F2: query _wasl._tcp.local
      mdns_advertise: MdnsAdvertise,   // F2b: announce _wasl._tcp.local
      wifi_direct: WiFiDirectDiscovery, // A17: Wi-Fi Direct
      peers: DashMap<Fingerprint, DiscoveredPeer>,
  }
  impl DiscoveryManager {
      pub async fn start(&mut self) -> Result<()> {
          self.mdns_query.start().await?;
          self.mdns_advertise.start(self.identity.fingerprint(), self.transport.local_addr()).await?;
          self.wifi_direct.start().await?;
      }
      pub fn get_peers(&self) -> Vec<DiscoveredPeer> { ... }
  }
  ```
- [ ] **CD-6.2** mDNS query: RFC 6762/6763, TXT allowlist (fp, p, v), 1500B cap, defensive parsing
- [ ] **CD-6.3** mDNS advertise: Announces local service with fingerprint, port, version
- [ ] **CD-6.4** Wi-Fi Direct: Platform backend (Windows API / Linux wpa_supplicant / Android WifiP2pManager)
- [ ] **CD-6.5** Peer cache: TTL 60s (F6), updated on each discovery response
- [ ] **CD-6.6** Tests: mDNS query/advertise, Wi-Fi Direct discovery, peer cache TTL

### CD-7 Transfer Engine
- [ ] **CD-7.1** `daemon/transfer.rs` — `TransferEngine`:
  ```rust
  pub struct TransferEngine {
      transport: TransportManager,
      active: DashMap<TransferId, TransferState>,
      chunk_size: usize,  // 1 MiB default
  }
  impl TransferEngine {
      pub async fn send(&self, peer: PeerAddr, files: Vec<FileEntry>) -> Result<TransferId> {
          // 1. Connect to peer (transport.connect)
          // 2. Negotiate protocol version
          // 3. Send manifest: [{name, size, blake3_hash, mime}]
          // 4. For each file: stream chunks, wait for ack, update progress
          // 5. Verify final checksums
          // 6. Emit telemetry: transfer_complete {files, bytes, duration, candidate}
      }
      pub async fn handle_incoming(&self, conn: Connection) -> Result<()> { ... }
  }
  ```
- [ ] **CD-7.2** Protocol: Manifest → chunked data (1MiB) → checksum verification
- [ ] **CD-7.3** Resume: Manifest includes file offsets, can resume from interruption
- [ ] **CD-7.4** StorageFull/Conflict: Non-terminal states (F1 ruling), not emitted to telemetry
- [ ] **CD-7.5** Tests: Send/receive, resume, multiple files, progress tracking, telemetry emission

### CD-8 Sync Engine (F5)
- [ ] **CD-8.1** `daemon/sync.rs` — `SyncEngine`:
  ```rust
  pub struct SyncEngine {
      transfer: TransferEngine,
      manifest_db: SqliteManifestDb,  // SQLite: path, hash, size, mtime, sync_state
      policies: HashMap<PairId, SyncPolicy>,
  }
  impl SyncEngine {
      pub async fn run(&self, pair_id: PairId) -> Result<SyncResult> {
          // 1. Scan source, compute manifest (Blake3)
          // 2. Load dest manifest from SQLite
          // 3. Diff: new, modified, deleted
          // 4. Apply policy: keep_both / overwrite / rename
          // 5. Transfer deltas via TransferEngine
          // 6. Update SQLite with new manifest
          // 7. Checkpoint for resume
      }
  }
  ```
- [ ] **CD-8.2** Manifest DB: SQLite with indices on path, hash, sync_state
- [ ] **CD-8.3** Policies: `keep_both` (suffix _conflict_N), `overwrite`, `rename` (suffix _synced_N)
- [ ] **CD-8.4** Resume: Checkpoint every 100 files, survives daemon restart
- [ ] **CD-8.5** Tests: Delta computation, all policies, resume after kill, conflict handling

### CD-9 Peer Manager (F6)
- [ ] **CD-9.1** `daemon/peers.rs` — `PeerManager`:
  ```rust
  pub struct PeerManager {
      discovery: DiscoveryManager,
      transport: TransportManager,
      cache: PeerCache,  // TTL 60s, F6 spec
      watchers: broadcast::Sender<PeerEvent>,
  }
  impl PeerManager {
      pub async fn start(&mut self) -> Result<()> {
          // Subscribe to discovery updates
          // Periodic cleanup of expired peers
      }
      pub fn list(&self, format: Format) -> Vec<PeerInfo> { ... }
      pub fn watch(&self) -> broadcast::Receiver<PeerEvent> { ... }
  }
  ```
- [ ] **CD-9.2** Cache: TTL 60s, indexed by fingerprint, includes transports, capabilities, last_seen
- [ ] **CD-9.3** Events: `PeerJoined`, `PeerLeft`, `PeerUpdated` (transport change, capability change)
- [ ] **CD-9.4** Tests: Cache TTL, watch events, format outputs (table/json/quiet)

### CD-10 Telemetry Client
- [ ] **CD-10.1** `daemon/telemetry.rs` — `TelemetryClient`:
  ```rust
  pub struct TelemetryClient {
      gateway_url: Url,
      client_cert: Certificate,
      client_key: PrivateKey,
      queue: mpsc::Sender<CentralReport>,
      worker: JoinHandle<()>,
  }
  impl TelemetryClient {
      pub async fn report(&self, report: CentralReport) -> Result<()> {
          // Validate locally (central schema v1)
          // Enqueue for background worker
      }
  }
  ```
- [ ] **CD-10.2** Background worker: mTLS to MCP Gateway, retry with exponential backoff, circuit breaker
- [ ] **CD-10.3** Central schema v1: Reuses validation logic (Python `core/central_schema.py` ported to Rust)
- [ ] **CD-10.4** Security exclusion: Never enqueue SEC-1/SEC-2 job reports
- [ ] **CD-10.5** Tests: Local validation, mTLS send, retry, circuit breaker, queue depth

### CD-11 Configuration & Logging
- [ ] **CD-11.1** `daemon/config.rs` — TOML config with env overrides:
  ```toml
  [daemon]
  data_dir = "/var/lib/wasl"  # or %LOCALAPPDATA%\wasl
  log_dir = "/var/log/wasl"
  pid_file = "/run/wasl/daemon.pid"
  
  [identity]
  keystore_backend = "auto"  # auto|android_keystore|dpapi|libsecret|file
  
  [transport]
  listen_port = 0  # OS assign
  candidates = ["mtls-tcp"]  # add "quinn","iroh" with measure_candidate
  candidate_order = ["mtls-tcp", "quinn", "iroh", "relay"]
  cert_pin_sha256 = ""  # SEC2 cert pinning
  
  [discovery]
  mdns_enabled = true
  mdns_service_name = "_wasl._tcp.local"
  wifi_direct_enabled = true
  advertise_interval_sec = 30
  
  [telemetry]
  enabled = true
  gateway_url = "https://gateway.wasl.local:8443"
  batch_size = 10
  flush_interval_sec = 60
  
  [sync]
  manifest_db = "sync_manifest.db"
  checkpoint_interval = 100
  
  [logging]
  level = "info"
  format = "json"
  rotation = "daily"
  max_files = 30
  ```
- [ ] **CD-11.2** Hot reload on SIGHUP: Re-reads config, applies changes (log level, discovery intervals, telemetry batch)
- [ ] **CD-11.3** Structured JSON logging: `tracing` crate, fields: timestamp, level, module, message, correlation_id
- [ ] **CD-11.4** Log rotation: Daily, max 30 files, compress old
- [ ] **CD-11.5** Tests: Config load/override, hot reload, log format/rotation

### CD-12 Android Foreground Service
- [ ] **CD-12.1** `daemon/android_service.rs` — Android foreground service:
  ```rust
  #[service(foreground = true, notification = "wasl_running")]
  pub struct WaslService;
  impl WaslService {
      fn on_start(&self, intent: Intent) {
          // Start daemon in background thread
          // Show persistent notification with "WASL running" + stop action
          // Acquire wake lock (PARTIAL) for transfers
      }
      fn on_stop(&self) {
          // Signal daemon shutdown
          // Release wake lock
          // Stop notification
      }
  }
  ```
- [ ] **CD-12.2** Notification: Channel "wasl_daemon", importance LOW, ongoing, action to stop service
- [ ] **CD-12.3** Doze/App Standby: `FOREGROUND_SERVICE_DATA_SYNC` exemption, `requestIgnoreBatteryOptimizations`
- [ ] **CD-12.4** IPC: Unix domain socket (abstract namespace `wasl-daemon`) + Binder for GUI app
- [ ] **CD-12.5** Tests: Service start/stop, notification shown, doze survival, IPC works

### CD-13 Desktop Service Management
- [ ] **CD-13.1** Linux: systemd unit (`deploy/systemd/wasl-daemon.service`):
  ```ini
  [Unit]
  Description=WASL Core Daemon
  After=network.target
  [Service]
  Type=notify
  ExecStart=/usr/local/bin/wasl-daemon
  WatchdogSec=30
  Restart=on-failure
  User=wasl
  [Install]
  WantedBy=multi-user.target
  ```
- [ ] **CD-13.2** Windows: Windows Service (`daemon/windows_service.rs`):
  ```rust
  pub struct WaslService;
  impl Service for WaslService {
      fn start(&mut self, _args: Vec<OsString>) -> Result<()> { /* start daemon */ }
      fn stop(&mut self) -> Result<()> { /* signal shutdown */ }
  }
  ```
- [ ] **CD-13.3** Auto-start: systemd enable / Windows Service auto-start
- [ ] **CD-13.4** Tests: Unit file syntax, service install/start/stop, watchdog

### CD-14 SIMULATION Mode (CI, <60s)
- [ ] **CD-14.1** `--simulation` flag / `WASL_SIMULATION=1`:
  - Platform: `platform_sim.rs` (FileKeystore, MockWiFiDirect, MockServiceManager)
  - Transport: In-memory, configurable latency/loss
  - Discovery: Returns synthetic peers
  - Telemetry: Captures in memory
  - IPC: In-memory channel
  - No network, no filesystem (temp dir only), no system services
- [ ] **CD-14.2** Headless CLI: `wasl-daemon simulate <scenario>` runs scripted scenario
- [ ] **CD-14.3** Scenarios: `identity`, `transport`, `discovery`, `transfer`, `sync`, `telemetry`, `full`
- [ ] **CD-14.4** Tests: All CD-1 through CD-13 in SIMULATION

### CD-15 CLI Wrapper (`wasl-daemon` CLI)
- [ ] **CD-15.1** `daemon/cli.rs` — commands for admin/automation:
  ```bash
  wasl-daemon start [--config]           # Start daemon (foreground)
  wasl-daemon stop                        # Stop daemon (graceful)
  wasl-daemon restart                     # Restart
  wasl-daemon status                      # Show status JSON
  wasl-daemon logs [--level] [--lines]    # Show recent logs
  wasl-daemon config get|set|reload       # Config management
  wasl-daemon identity show|regenerate|qr # Identity management
  wasl-daemon transport list|connect      # Transport management
  wasl-daemon discovery peers|start|stop  # Discovery
  wasl-daemon transfer send|list|cancel   # Transfer
  wasl-daemon sync create|run|list|status # Sync (F5)
  wasl-daemon peers list|watch            # Peers (F6)
  wasl-daemon telemetry send|status       # Telemetry
  wasl-daemon simulate <scenario>         # SIMULATION
  wasl-daemon install-service             # Install systemd/Windows service
  wasl-daemon uninstall-service           # Uninstall service
  ```
- [ ] **CD-15.2** Used by: PH3 campaign (`physical_campaign.py`), Android App, Desktop App, manual admin
- [ ] **CD-15.3** Tests: All commands work in SIMULATION

### CD-16 Gates
- [ ] **CD-16.1** Daemon lifecycle: **IMPLEMENTED** (start/stop/restart, signals, graceful shutdown)
- [ ] **CD-16.2** Platform backends: **IMPLEMENTED** (Android/Linux/Windows/SIM, keystore/Wi-Fi Direct/service)
- [ ] **CD-16.3** IPC: **IMPLEMENTED** (JSON-RPC 2.0, auth, all methods)
- [ ] **CD-16.4** Identity: **IMPLEMENTED** (generate/load/rotate/sign/QR, keystore trait)
- [ ] **CD-16.5** Transport: **IMPLEMENTED** (mTLS/TCP, QUIC behind flag, fallback, relay)
- [ ] **CD-16.6** Discovery: **IMPLEMENTED** (mDNS query/advertise, Wi-Fi Direct, peer cache TTL)
- [ ] **CD-16.7** Transfer: **IMPLEMENTED** (manifest, chunked, resume, telemetry)
- [ ] **CD-16.8** Sync (F5): **IMPLEMENTED** (manifest SQLite, delta, policies, resume)
- [ ] **CD-16.9** Peers (F6): **IMPLEMENTED** (cache 60s, watch events, formats)
- [ ] **CD-16.10** Telemetry: **IMPLEMENTED** (central schema v1, mTLS, retry, security exclusion)
- [ ] **CD-16.11** Config/Logging: **IMPLEMENTED** (TOML, hot reload, JSON, rotation)
- [ ] **CD-16.12** Android Service: **IMPLEMENTED** (foreground, notification, doze, IPC)
- [ ] **CD-16.13** Desktop Service: **IMPLEMENTED** (systemd/Windows Service, watchdog, auto-start)
- [ ] **CD-16.14** SIMULATION: **ALL PASSING** (<60s)
- [ ] **CD-16.15** CLI: **IMPLEMENTED** (all commands, used by PH3/Android/Desktop)

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `daemon/Cargo.toml` | **CREATE** | Rust workspace, features: default, measure_candidate |
| `daemon/src/main.rs` | **CREATE** | Entry point |
| `daemon/src/daemon.rs` | **CREATE** | Daemon struct, lifecycle |
| `daemon/src/platform.rs` | **CREATE** | Platform trait |
| `daemon/src/platform_android.rs` | **CREATE** | Android backend |
| `daemon/src/platform_linux.rs` | **CREATE** | Linux backend |
| `daemon/src/platform_windows.rs` | **CREATE** | Windows backend |
| `daemon/src/platform_sim.rs` | **CREATE** | SIMULATION backend |
| `daemon/src/ipc.rs` | **CREATE** | JSON-RPC server |
| `daemon/src/identity.rs` | **CREATE** | IdentityManager |
| `daemon/src/transport.rs` | **CREATE** | TransportManager |
| `daemon/src/discovery.rs` | **CREATE** | DiscoveryManager |
| `daemon/src/transfer.rs` | **CREATE** | TransferEngine |
| `daemon/src/sync.rs` | **CREATE** | SyncEngine (F5) |
| `daemon/src/peers.rs` | **CREATE** | PeerManager (F6) |
| `daemon/src/telemetry.rs` | **CREATE** | TelemetryClient |
| `daemon/src/config.rs` | **CREATE** | Config + hot reload |
| `daemon/src/logging.rs` | **CREATE** | Structured logging + rotation |
| `daemon/src/android_service.rs` | **CREATE** | Android foreground service |
| `daemon/src/windows_service.rs` | **CREATE** | Windows Service |
| `daemon/src/cli.rs` | **CREATE** | CLI wrapper |
| `daemon/src/simulation.rs` | **CREATE** | SIMULATION mocks |
| `deploy/systemd/wasl-daemon.service` | **CREATE** | systemd unit |
| `scripts/build_daemon.sh` | **CREATE** | Build script for all targets |
| `tests/test_daemon_lifecycle.py` | **CREATE** | Lifecycle tests |
| `tests/test_daemon_platform.py` | **CREATE** | Platform backend tests |
| `tests/test_daemon_ipc.py` | **CREATE** | IPC tests |
| `tests/test_daemon_identity.py` | **CREATE** | Identity tests |
| `tests/test_daemon_transport.py` | **CREATE** | Transport tests |
| `tests/test_daemon_discovery.py` | **CREATE** | Discovery tests |
| `tests/test_daemon_transfer.py` | **CREATE** | Transfer tests |
| `tests/test_daemon_sync.py` | **CREATE** | Sync tests |
| `tests/test_daemon_peers.py` | **CREATE** | Peers tests |
| `tests/test_daemon_telemetry.py` | **CREATE** | Telemetry tests |
| `tests/test_daemon_config.py` | **CREATE** | Config/logging tests |
| `tests/test_daemon_android.py` | **CREATE** | Android service tests |
| `tests/test_daemon_windows.py` | **CREATE** | Windows service tests |
| `tests/test_daemon_simulation.py` | **CREATE** | Full SIMULATION flow |

### Dependencies (Rust/Cargo)
```toml
[features]
default = ["mtls-tcp", "android", "linux", "windows"]
measure_candidate = ["quinn", "iroh"]
mtls-tcp = ["rustls", "tokio-rustls"]
android = ["jni", "android-activity", "log"]
linux = ["dbus", "sd-notify", "tokio-signal"]
windows = ["windows-service", "named-pipe", "windows-rs"]
simulation = []

[dependencies]
tokio = { version = "1", features = ["full", "signal"] }
rustls = { version = "0.23", optional = true }
quinn = { version = "0.11", optional = true }
iroh = { version = "0.1", optional = true }
mdns-sd = "0.8"
sqlite = "0.34"
blake3 = "1.5"
serde = { version = "1", features = ["derive"] }
toml = "0.8"
tracing = { version = "0.1", features = ["std"] }
tracing-subscriber = { version = "0.3", features = ["json", "env-filter"] }
clap = { version = "4", features = ["derive"] }
dashmap = "5.5"
anyhow = "1.0"
```

### Config Keys
```python
DAEMON_DEFAULTS = {
    "daemon.data_dir": "/var/lib/wasl",
    "daemon.log_dir": "/var/log/wasl",
    "daemon.pid_file": "/run/wasl/daemon.pid",
    "identity.keystore_backend": "auto",
    "transport.listen_port": 0,
    "transport.candidates": ["mtls-tcp"],
    "transport.candidate_order": ["mtls-tcp", "quinn", "iroh", "relay"],
    "transport.cert_pin_sha256": "",
    "discovery.mdns_enabled": True,
    "discovery.wifi_direct_enabled": True,
    "discovery.advertise_interval_sec": 30,
    "telemetry.enabled": True,
    "telemetry.gateway_url": "https://gateway.wasl.local:8443",
    "telemetry.batch_size": 10,
    "telemetry.flush_interval_sec": 60,
    "sync.manifest_db": "sync_manifest.db",
    "sync.checkpoint_interval": 100,
    "logging.level": "info",
    "logging.format": "json",
    "logging.rotation": "daily",
    "logging.max_files": 30,
    "simulation": False,
}
```

---

## 4. Security Considerations

- **Keystore:** Platform-native (Android Keystore, DPAPI, libsecret) — private keys never in memory
- **Transport:** mTLS mandatory, cert pinning (SEC2), QUIC candidates behind flag
- **IPC:** Credential-based auth (SO_PEERCRED / pipe impersonation), no unauthenticated access
- **Android:** Foreground service with notification, wake lock only during transfers
- **Desktop:** systemd/Windows Service with least privilege (dedicated user)
- **Config:** No secrets in TOML (certs/keys in keystore only)
- **Telemetry:** Security exclusion (no SEC jobs), central schema v1 validation
- **SIMULATION:** Zero network, zero keystore access, fully isolated

---

## 5. Disk Gate Compliance

- Rust toolchain: ~2-3 GB (install once)
- Daemon binary: ~10-20 MB per target
- Android service: ~5 MB (embedded in APK)
- Logs: ~10-50 MB (rotated daily, max 30 files)
- Manifest DB: ~1-10 MB
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor
- **Policy:** Build in `/tmp/wasl-daemon-build/`, clean after packaging

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create Rust workspace (`daemon/`) with platform backends and feature flags
2. Implement 18 core modules (daemon, platform×4, ipc, identity, transport, discovery, transfer, sync, peers, telemetry, config, logging, android_service, windows_service, cli, simulation)
3. Create systemd unit and Windows Service
4. Write 16 SIMULATION test files
5. Run full SIMULATION: identity → transport → discovery → transfer → sync → peers → telemetry
6. Verify F3 keystore integration, QUIC candidates behind flag, mDNS/Wi-Fi Direct, central telemetry, F5/F6
7. Measure disk before/after
8. Report: `cycle:WASLExec:completed:core-daemon`

**Verification:**
- All CD-1 through CD-15 acceptance criteria literally verified
- Daemon starts/stops/restarts gracefully, handles signals, waits for in-flight transfers
- Platform backends compile for Android/Linux/Windows/SIM, keystore/Wi-Fi Direct/service mocks work
- IPC serves all methods with JSON-RPC 2.0, credential auth enforced
- Identity generates/loads/rotates Ed25519 from keystore, QR export/import works
- mTLS/TCP connect/accept works, QUIC candidates only load with `measure_candidate` flag, fallback chain works
- mDNS query/advertise works (RFC 6762/6763, TXT allowlist, 1500B cap), Wi-Fi Direct discovers peers
- Transfer sends/receives with manifest/chunked/resume, emits telemetry
- Sync computes delta (Blake3), applies policies (keep_both/overwrite/rename), resumes from SQLite checkpoint
- Peer cache TTL 60s, watch events fire, formats (table/json/quiet) work
- Telemetry validates locally, sends via mTLS to gateway, retry/circuit breaker, security exclusion
- Config hot reload on SIGHUP, JSON logging with rotation
- Android foreground service shows notification, survives doze, IPC works
- systemd/Windows Service installs/starts/stops, watchdog works
- SIMULATION completes in <60s headless
- CLI commands all functional, used by PH3/Android/Desktop

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:29:29:core-daemon-spec-delivered
```

---

*Generated by continuous improvement policy cycle 31 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*