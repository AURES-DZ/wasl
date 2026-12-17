# NEXT_BATCH_F5_ONE_WAY_SYNC_SPEC

**Project:** WASL
**Batch:** F5 One-Way Folder Sync — Manifest-based Delta Synchronization
**Phase Gate:** Implements reliable one-way folder sync with resume, conflict policies, and transport integration
**Priority:** HIGH — core sync feature, depends on SEC Hardening Phase 2 for transport security
**Dependencies:** Transport layer (mtls-tcp + SEC2), F3 Keystore (identity), F4 Quick Send (small payloads), CS schema (telemetry), SQLite (manifest DB)
**Disk Gate:** Light work only (stdlib + cryptography)

---

## 1. Problem Statement

**Current State:**
- Transport layer: mTLS/TCP with SEC2 runtime protections (cert pinning, replay, rate limit, audit)
- Identity: Ed25519 keys in OS keystore (F3), QR pairing established
- Quick Send: F4 handles ≤1KB text/link payloads over QUICK_PAYLOAD frame
- Telemetry: REP sender + Central Telemetry Client for monitoring
- **Missing:** Folder synchronization capability:
  - Manifest-based delta detection (what changed since last sync)
  - Conflict resolution policies (keep_both, overwrite, rename)
  - Resume capability (survive interruption, continue from checkpoint)
  - Progress tracking and bandwidth throttling
  - Integration with transport layer (streaming, not loading all in memory)
  - SIMULATION mode for CI testing

**Required State:** One-way folder sync that:
- Sender scans source folder, builds manifest (file paths, sizes, mtimes, hashes)
- Compares with receiver's manifest (from last sync or full scan)
- Computes delta: new, modified, deleted, unchanged
- Streams files over transport with progress callbacks
- Handles conflicts per policy: keep_both (rename), overwrite, rename (auto-suffix)
- Checkpoints progress in SQLite for resume
- Emits telemetry for sync events (started, file_transferred, completed, failed)
- All operations: SIMULATION-mode testable, stdlib + cryptography only

---

## 2. Acceptance Criteria (Literal, Testable)

### F5-1 Manifest & Delta Engine
- [ ] **F5-1.1** `core/sync_manifest.py` — manifest operations:
  ```python
  @dataclass
  class FileEntry:
      path: str                    # relative to sync root
      size: int
      mtime_ns: int                # nanoseconds since epoch
      blake3_hash: str             # hex, 64 chars (blake3 for speed)
      mode: int                    # stat mode bits
  
  @dataclass
  class Manifest:
      root: str
      entries: dict[str, FileEntry]  # path -> entry
      version: int                   # schema version
      created_at: int                # timestamp ms
      sync_id: str                   # unique sync session ID
  
  def build_manifest(root: Path, sync_id: str) -> Manifest:
      """Walk root, compute blake3 for each file, return Manifest."""
      # Parallel hash computation (ThreadPoolExecutor)
      # Skip symlinks, follow directory structure
      # Handle permission errors gracefully (log, skip)
  
  def load_manifest(path: Path) -> Manifest:
      """Load manifest from JSON file."""
  
  def save_manifest(manifest: Manifest, path: Path) -> None:
      """Save manifest to JSON (atomic write)."""
  
  def compute_delta(local: Manifest, remote: Manifest) -> Delta:
      """Compare two manifests, return Delta."""
  ```
- [ ] **F5-1.2** `core/sync_delta.py` — delta computation:
  ```python
  @dataclass
  class Delta:
      new_files: list[FileEntry]       # in local, not in remote
      modified_files: list[FileEntry]  # in both, different hash/size/mtime
      deleted_files: list[str]         # in remote, not in local (paths)
      unchanged_files: list[str]       # in both, same hash
      conflicts: list[Conflict]        # same path, both modified differently
  
  @dataclass
  class Conflict:
      path: str
      local_entry: FileEntry
      remote_entry: FileEntry
  ```
- [ ] **F5-1.3** Hash algorithm: BLAKE3 (fast, parallelizable) — use `blake3` if available, fallback to `hashlib.blake2b` (stdlib)
- [ ] **F5-1.4** Tests: Empty dirs, single file, nested dirs, symlinks (skipped), permission errors, large files (streaming hash)

### F5-2 Conflict Resolution Policies
- [ ] **F5-2.1** `core/sync_conflict.py` — policy implementations:
  ```python
  class ConflictPolicy(Enum):
      KEEP_BOTH = "keep_both"      # rename local: file.txt → file (1).txt
      OVERWRITE = "overwrite"      # replace remote with local
      RENAME = "rename"            # auto-suffix: file.txt → file.sync-<timestamp>.txt
  
  def resolve_conflict(conflict: Conflict, policy: ConflictPolicy) -> Resolution:
      """Return action for each conflict."""
      if policy == ConflictPolicy.KEEP_BOTH:
          # Generate unique name: stem + " (" + counter + ")" + suffix
          return Resolution(action="rename_local", new_path=generate_unique_name(conflict.path))
      elif policy == ConflictPolicy.OVERWRITE:
          return Resolution(action="overwrite_remote")
      elif policy == ConflictPolicy.RENAME:
          # Append .sync-<timestamp>
          return Resolution(action="rename_local", new_path=f"{conflict.path}.sync-{int(time.time())}")
  ```
- [ ] **F5-2.2** Configurable per-sync: `sync.conflict_policy` (default: `keep_both`)
- [ ] **F5-2.3** Tests: Each policy with various conflict scenarios (same name different content, same content different mtime, etc.)

### F5-3 Transport Integration & Streaming
- [ ] **F5-3.1** `core/sync_transport.py` — streaming file transfer:
  ```python
  async def send_file(transport: Transport, entry: FileEntry, 
                      progress_cb: Callable[[int, int], None]) -> bool:
      """Stream file in chunks, call progress_cb(bytes_sent, total)."""
      # Open file, read in 64KB chunks
      # Send FILE_START frame (path, size, hash, mode)
      # Send FILE_CHUNK frames (data)
      # Send FILE_END frame (hash verification)
      # Handle backpressure via transport flow control
  
  async def receive_file(transport: Transport, dest_root: Path,
                         progress_cb: Callable[[int, int], None]) -> bool:
      """Receive streamed file, write to dest_root/path."""
      # Receive FILE_START, create parent dirs
      # Write chunks to temp file (atomic rename on complete)
      # Verify hash on FILE_END
      # Set mode/mtime
  ```
- [ ] **F5-3.2** Frame types (extend transport protocol):
  - `FILE_START`: `{path, size, blake3_hash, mode, mtime_ns}`
  - `FILE_CHUNK`: `{data: bytes}` (max 64KB)
  - `FILE_END`: `{verified: bool}`
  - `SYNC_MANIFEST`: `{manifest_json: str}` (initial manifest exchange)
  - `SYNC_DELTA`: `{delta_json: str}` (delta exchange)
  - `SYNC_PROGRESS`: `{files_done, bytes_done, files_total, bytes_total}`
  - `SYNC_COMPLETE`: `{success: bool, stats: {...}}`
- [ ] **F5-3.3** Bandwidth throttling: `sync.max_bandwidth_kbps` (0 = unlimited), token bucket per sync session
- [ ] **F5-3.4** Tests: Small files, large files (streaming), network interruption (resume), hash mismatch, throttling

### F5-4 Resume Capability (SQLite Checkpointing)
- [ ] **F5-4.1** `core/sync_checkpoint.py` — checkpoint persistence:
  ```python
  @dataclass
  class SyncCheckpoint:
      sync_id: str
      source_root: str
      dest_root: str
      policy: str
      phase: str          # "manifest" | "delta" | "transfer" | "complete"
      files_completed: list[str]
      files_failed: list[tuple[str, str]]  # (path, error)
      bytes_transferred: int
      started_at: int
      updated_at: int
  
  def save_checkpoint(cp: SyncCheckpoint, db_path: Path) -> None:
      """UPSERT into SQLite sync_checkpoints table."""
  
  def load_checkpoint(sync_id: str, db_path: Path) -> Optional[SyncCheckpoint]:
      """Load latest checkpoint for sync_id."""
  
  def can_resume(cp: SyncCheckpoint, current_manifest: Manifest) -> bool:
      """Verify checkpoint is compatible with current state."""
      # Check source_root, dest_root, policy match
      # Check completed files still exist with same hash
  ```
- [ ] **F5-4.2** SQLite schema: `sync_checkpoints` table with indices on `sync_id`, `updated_at`
- [ ] **F5-4.3** Resume flow: Load checkpoint → verify compatibility → skip completed files → continue from next
- [ ] **F5-4.4** Cleanup: Remove checkpoints older than 30 days (configurable)
- [ ] **F5-4.5** Tests: Checkpoint save/load, resume after interruption, incompatible checkpoint detection, cleanup

### F5-5 CLI & Progress Reporting
- [ ] **F5-5.1** `cli/sync.py` — sync commands:
  ```bash
  wasl sync start --source /path/to/src --dest peer_id:/path/to/dest \
      --policy keep_both --throttle 10000  # kbps
  wasl sync resume --sync-id <id>
  wasl sync status --sync-id <id>
  wasl sync list
  wasl sync cancel --sync-id <id>
  ```
- [ ] **F5-5.2** Progress output: Live updating line with files/bites, ETA, speed
- [ ] **F5-5.3** JSON output: `--json` flag for machine-readable progress
- [ ] **F5-5.4** Tests: CLI parsing, progress display, JSON output format

### F5-6 Telemetry Integration
- [ ] **F5-6.1** Emit REP telemetry events:
  - `sync_started`: `{sync_id, source_files, source_bytes, policy}`
  - `file_transferred`: `{sync_id, path, size, duration_ms, success}`
  - `sync_completed`: `{sync_id, files_ok, files_failed, bytes_total, duration_ms, outcome}`
- [ ] **F5-6.2** Map to central schema: `taskType=sync`, `outcome=ok/fail/timeout`
- [ ] **F5-6.3** Tests: Telemetry events emitted at correct points with correct payload

### F5-7 SIMULATION Mode (CI, <30s)
- [ ] **F5-7.1** `--simulation` flag: Uses in-memory transport mock, no network
- [ ] **F5-7.2** Mock filesystem: Temporary directory with test files
- [ ] **F5-7.3** Completes full sync cycle (manifest → delta → transfer → complete) in <5s
- [ ] **F5-7.4** Verifies all F5-1 through F5-6 logic in SIMULATION

### F5-8 Tests (SIMULATION, stdlib + cryptography, <30s total)
- [ ] **F5-8.1** `tests/test_f5_manifest.py`: Build, load, save, delta computation
- [ ] **F5-8.2** `tests/test_f5_conflict.py`: All three policies, edge cases
- [ ] **F5-8.3** `tests/test_f5_transport.py`: Streaming send/receive, frames, throttling
- [ ] **F5-8.4** `tests/test_f5_checkpoint.py`: Save, load, resume, cleanup
- [ ] **F5-8.5** `tests/test_f5_cli.py`: Command parsing, progress, JSON
- [ ] **F5-8.6** `tests/test_f5_telemetry.py`: Event emission, payload validation
- [ ] **F5-8.7** `tests/test_f5_integration.py`: Full sync cycle SIMULATION
- [ ] **F5-8.8** All tests deterministic, no external dependencies

### F5-9 Gates
- [ ] **F5-9.1** Manifest/delta engine: **IMPLEMENTED**
- [ ] **F5-9.2** Conflict policies: **IMPLEMENTED**
- [ ] **F5-9.3** Streaming transport: **IMPLEMENTED**
- [ ] **F5-9.4** Resume/checkpoint: **IMPLEMENTED**
- [ ] **F5-9.5** CLI/progress: **IMPLEMENTED**
- [ ] **F5-9.6** Telemetry: **IMPLEMENTED**
- [ ] **F5-9.7** SIMULATION tests: **ALL PASSING**
- [ ] **F5-9.8** Integration with SEC2 transport: **VERIFIED**

---

## 3. Implementation Plan

### Files to Create/Modify
| File | Action | Notes |
|------|--------|-------|
| `core/sync_manifest.py` | **CREATE** | Manifest build, load, save, delta |
| `core/sync_delta.py` | **CREATE** | Delta computation, Conflict type |
| `core/sync_conflict.py` | **CREATE** | Policy enum, resolution logic |
| `core/sync_transport.py` | **CREATE** | Streaming send/receive, frames |
| `core/sync_checkpoint.py` | **CREATE** | SQLite checkpoint persistence |
| `core/sync_frames.py` | **CREATE** | Frame type definitions |
| `cli/sync.py` | **CREATE** | Sync CLI commands |
| `core/transport.py` | **MODIFY** | Add sync frame handlers |
| `core/telemetry.py` | **MODIFY** | Add sync event emission |
| `core/settings.py` | **MODIFY** | Sync config keys |
| `tests/test_f5_*.py` | **CREATE** | 7 SIMULATION test files |

### Config Keys (add to `core/settings.py`)
```python
F5_DEFAULTS = {
    "sync.conflict_policy": "keep_both",      # keep_both | overwrite | rename
    "sync.max_bandwidth_kbps": 0,             # 0 = unlimited
    "sync.chunk_size": 65536,                 # 64KB
    "sync.checkpoint_interval_files": 10,     # checkpoint every N files
    "sync.checkpoint_interval_bytes": 10_000_000,  # or every 10MB
    "sync.checkpoint_retention_days": 30,
    "sync.hash_algorithm": "blake3",          # blake3 | blake2b
    "sync.parallel_hash_workers": 4,
    "sync.verify_hash_on_receive": True,
}
```

### Sync Frame Protocol (add to transport)
```
FILE_START:  type=0x20, payload={path, size, hash, mode, mtime_ns}
FILE_CHUNK:  type=0x21, payload={data}
FILE_END:    type=0x22, payload={verified}
SYNC_MANIFEST: type=0x30, payload={manifest_json}
SYNC_DELTA:    type=0x31, payload={delta_json}
SYNC_PROGRESS: type=0x32, payload={files_done, bytes_done, files_total, bytes_total}
SYNC_COMPLETE: type=0x33, payload={success, stats}
```

---

## 4. Security Considerations

- **Path traversal protection:** Normalize and validate all paths; reject absolute paths, `..` components
- **Manifest integrity:** Blake3 hashes verify file content on receive
- **Checkpoint encryption:** SQLite checkpoints stored in `~/.wasl/sync.db` with 0600 perms (no encryption needed, local only)
- **Transport security:** All sync frames go through SEC2-protected transport (cert pinning, replay, rate limit, audit)
- **Resource limits:** Max file size configurable, max concurrent syncs = 1 (sequential)
- **No symlink following:** Skip symlinks in manifest build (security + portability)

---

## 5. Disk Gate Compliance

- Dependencies: `blake3` optional (fallback to `hashlib.blake2b` stdlib), `cryptography` (already in deps)
- SQLite is stdlib (`sqlite3`)
- Before/after disk measurement required by execution seat
- Current disk: ~162 GB free (26% used) — well above 5 GiB floor

---

## 6. Handoff to WASLExec

**Deliverable:** This spec.

**Execution Tasks:**
1. Create 6 new core modules (`sync_manifest.py`, `sync_delta.py`, `sync_conflict.py`, `sync_transport.py`, `sync_checkpoint.py`, `sync_frames.py`)
2. Create `cli/sync.py` with full CLI
3. Modify `core/transport.py` for sync frame handlers
4. Modify `core/telemetry.py` for sync events
5. Modify `core/settings.py` for sync config
6. Write 7 SIMULATION test files
7. Run full test suite (target: all passing)
8. Measure disk before/after
9. Report: `cycle:WASLExec:completed:f5-one-way-sync`

**Verification:**
- All F5-1 through F5-8 acceptance criteria literally verified
- Integration test: Full sync cycle with SEC2 transport
- Resume test: Interrupt mid-sync, resume, verify completion
- Conflict test: Each policy with actual file conflicts
- Telemetry test: Events emitted and central schema valid

---

## 7. Monitoring Line (Research Handoff)

```
research:wasl:20:20:f5-one-way-sync-spec-delivered
```

---

*Generated by continuous improvement policy cycle 22 — WASLRes (rotation mode)*
*Immediate handoff to WASLExec for implementation*