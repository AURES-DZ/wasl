"""Persistent store: SQLite WAL job queue, peers/trust, encrypted manifests.

Plan step 1 (docs/EMERGENCY_OFFLINE_PLAN.md): SQLite in WAL mode with
full synchronous commits; a job's manifest (files, sizes, per-segment
BLAKE3, destination, trust binding) is pinned on disk BEFORE any byte
is transferred. Tables: jobs, chunks, peers, trust_events, plus
manifests (encrypted), notifications, discovery_attempts, network_log,
rename_journal, job_events, settings.

At-rest classification (plan G-3 / SUP-2): manifest JSON — the only
record holding file names/paths — is encrypted with ChaCha20-Poly1305
under a per-device storage key kept in OS keystore (F3) or 0600 file fallback.
sqlite files are created 0600. Activity rows never contain file
contents or secrets. Secure drop deletes manifest+chunks and truncates
the WAL; physical flash erasure is NOT guaranteed (stated honestly).
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

from .keystore import KeyStore, FileKeyStore, create_keystore, migrate_from_file

POLICIES = ("immediately", "when_available", "wifi_only", "charging_only",
            "night_sync", "manual_approval")
PRIORITIES = ("urgent", "normal", "low")
_PRIORITY_WEIGHT = {"urgent": 0, "normal": 1, "low": 2}
TRUST_LEVELS = ("trusted", "limited", "unknown", "revoked")
STATES = ("Initializing", "Queued", "DiscoveringDevice", "Authenticating",
          "Connecting", "NegotiatingTransport", "Transferring", "Paused",
          "Waiting", "WaitingForDevice", "WaitingForApproval",
          "Verifying", "Interrupted", "StorageFull",
          "Conflict", "Completed", "Failed", "AbandonedSecurity", "Cancelled")
# Transient in-flight states a boot recovery must turn into Interrupted (CORE-4).
TRANSIENT_STATES = ("Transferring", "Verifying", "DiscoveringDevice",
                    "Authenticating", "Connecting", "NegotiatingTransport")
# States a scheduler may (re)attempt, subject to policy eligibility.
# Transient in-flight states are included so a stuck attempt is retried,
# never silently stranded; boot recovery still converts them visibly.
SCHEDULABLE = ("Queued", "Waiting", "WaitingForDevice", "Interrupted",
               "StorageFull") + TRANSIENT_STATES

UI_LABELS = {
    # Proposal ب§6 transfer-state names, persisted with a reason (CORE-4):
    "Initializing": ("Initializing", "جارٍ التهيئة"),
    "DiscoveringDevice": ("Discovering Device", "جارٍ اكتشاف الجهاز"),
    "Authenticating": ("Authenticating", "جارٍ التحقق من الهوية"),
    "Connecting": ("Connecting", "جارٍ الاتصال"),
    "NegotiatingTransport": ("Negotiating Transport", "جارٍ التفاوض على قناة النقل"),
    "Paused": ("Paused", "موقوف مؤقتًا"),
    "Queued": ("Queued", "في الطابور"),
    "Waiting": ("Waiting", "بانتظار"),
    "WaitingForDevice": ("Waiting for Device", "بانتظار الجهاز"),
    "WaitingForApproval": ("Waiting for Approval", "بانتظار الموافقة"),
    "Transferring": ("Transferring", "جارٍ النقل"),
    "Verifying": ("Verifying integrity", "جارٍ التحقق من السلامة"),
    "Interrupted": ("Interrupted — resumable", "منقطع — يمكن الاستئناف"),
    "StorageFull": ("Storage Full", "مساحة ممتلئة"),
    "Conflict": ("Conflict — decision needed", "تعارض — بانتظار قرارك"),
    "Completed": ("Completed", "اكتمل"),
    "Failed": ("Failed", "فشل"),
    "AbandonedSecurity": ("Abandoned (security)", "مهجورة أمنيًا"),
    "Cancelled": ("Cancelled", "ملغاة"),
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS peers (
  peer_fp TEXT PRIMARY KEY, device_id TEXT, name TEXT, pubkey_b64 TEXT,
  cert_fp TEXT, trust_level TEXT NOT NULL DEFAULT 'unknown',
  last_addr TEXT, last_seen REAL, created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS trust_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, peer_fp TEXT, event TEXT,
  detail TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS manifests (
  manifest_hash TEXT PRIMARY KEY, ciphertext BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (
  job_id TEXT PRIMARY KEY, role TEXT NOT NULL, peer_fp TEXT, peer_device_id TEXT,
  policy TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'normal',
  state TEXT NOT NULL, reason TEXT, state_detail TEXT,
  manifest_hash TEXT NOT NULL, total_bytes INTEGER NOT NULL DEFAULT 0,
  done_bytes INTEGER NOT NULL DEFAULT 0, segment_size INTEGER NOT NULL,
  manual_approved INTEGER NOT NULL DEFAULT 0,
  attempts INTEGER NOT NULL DEFAULT 0, next_attempt_at REAL NOT NULL DEFAULT 0,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS chunks (
  job_id TEXT NOT NULL, file_idx INTEGER NOT NULL, seg_idx INTEGER NOT NULL,
  offset INTEGER NOT NULL, length INTEGER NOT NULL, seg_hash TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'pending',
  PRIMARY KEY (job_id, file_idx, seg_idx));
CREATE TABLE IF NOT EXISTS rename_journal (
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL,
  file_idx INTEGER NOT NULL, final_rel_enc BLOB, tmp_rel_enc BLOB,
  state TEXT NOT NULL, created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, kind TEXT NOT NULL,
  message TEXT NOT NULL, created_at REAL, read INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS discovery_attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, provider TEXT NOT NULL,
  result TEXT NOT NULL, detail TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS network_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, direction TEXT, host TEXT,
  port INTEGER, provider TEXT, result TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS job_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, event TEXT NOT NULL,
  detail TEXT, created_at REAL);
CREATE INDEX IF NOT EXISTS idx_jobs_sched ON jobs(state, priority, created_at);
CREATE INDEX IF NOT EXISTS idx_chunks_job ON chunks(job_id, state);
"""

_DEFAULT_SETTINGS = {
    "zero_cloud": "1",
    # Comparative-measurement prototype flag (Phase 2 spec): default off,
    # behaviour unchanged unless an operator explicitly sets a candidate.
    "measure_candidate": "off",
    # Diagnostics telemetry (REP-1..3): per-tool switches + export config.
    # Zero-Cloud overrides all switches; no aggregator address by default.
    "diag_transfer": "1",
    "diag_sync": "1",
    "diag_git": "1",
    "telemetry_addr": "",
    "telemetry_policy": "when_available",
    "telemetry_ttl_hours": "24",
    "telemetry_window_hours": "6",
    "telemetry_interval_hours": "6",
    "telemetry_last_export_at": "0",
    "telemetry_seq": "0",  # v1 flat-report seq high-water mark (RA-2)
    "relay_policy": "forbidden",   # forbidden | self_only | ask
    "rendezvous_enabled": "0",
    "rendezvous_addr": "",
    "relay_enabled": "0",
    "relay_addr": "",
    "relay_self_hosted": "0",
    "network_kind": "lan",         # lan | wifi | cellular | offline
    "charging": "1",
    "night_start": "22:00",
    "night_end": "07:00",
    "segment_size": "65536",
    "segment_delay_ms": "0",       # test/simulation hook, default off
    "receive_root": "",
    "internet_reachable": "1",
    # mDNS/DNS-SD discovery (F2): query-only, fallback to UDP beacon.
    "mdns_enabled": "1",
    "mdns_query_timeout_s": "2",
    "mdns_retry": "2",
    # F3 Platform Keystore: auto|android|dpapi|libsecret|file
    "keystore_backend": "auto",
}


def _in_night_window(now_dt: datetime, start: str, end: str) -> bool:
    def to_min(v):
        h, m = v.split(":")
        return int(h) * 60 + int(m)
    cur = now_dt.hour * 60 + now_dt.minute
    s, e = to_min(start), to_min(end)
    if s <= e:
        return s <= cur < e
    return cur >= s or cur < e


def policy_eligibility(job: dict, env: dict, now_dt: datetime) -> tuple[bool, str]:
    """Pure policy gate (plan §سياسات الجدولة). Returns (eligible, reason_key)."""
    policy = job["policy"]
    if policy == "manual_approval" and not int(job.get("manual_approved") or 0):
        return False, "manual_approval_required"
    if policy == "wifi_only" and env.get("network_kind") not in ("wifi", "lan"):
        return False, "wifi_only_network_unavailable"
    if policy == "charging_only" and str(env.get("charging")) != "1":
        return False, "charging_required"
    if policy == "night_sync" and not _in_night_window(
            now_dt, env.get("night_start", "22:00"), env.get("night_end", "07:00")):
        return False, "outside_night_window"
    return True, "eligible"


class Store:
    # Thread-local connections: a single shared sqlite3 connection used
    # concurrently from scheduler/control/TLS threads intermittently
    # raised InterfaceError ("bad parameter or other API misuse") under
    # polling load. WAL is designed for multi-connection access, so each
    # thread gets its own connection (busy_timeout serializes writers).
    @property
    def conn(self):
        c = getattr(self._tls, "conn", None)
        if c is None:
            c = self._new_conn()
            self._tls.conn = c
        return c

    @conn.setter
    def conn(self, value):
        self._tls.conn = value

    def _new_conn(self):
        c = sqlite3.connect(str(self.db_path), timeout=30,
                            check_same_thread=False,
                            isolation_level=None)  # explicit txns
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=FULL")
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=30000")
        return c

    def __init__(
        self,
        data_dir: str | Path,
        keystore_backend: Optional[str] = None,
        simulation: bool = True,
    ):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.data_dir, 0o700)
        self.db_path = self.data_dir / "wasl.db"
        self._tls = threading.local()

        # First, create connection and initialize schema
        self.conn = self._new_conn()
        try:
            os.chmod(self.db_path, 0o600)
        except OSError:
            pass
        self.conn.executescript(_SCHEMA)
        for k, v in _DEFAULT_SETTINGS.items():
            self.conn.execute(
                "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))

        # Now read keystore_backend from settings (or use passed parameter)
        backend = keystore_backend or self.get_setting("keystore_backend", "auto")
        self._keystore = create_keystore(backend, self.data_dir, simulation=simulation)

        # Load or create storage key using keystore
        self._storage_key = self._load_or_create_storage_key()
        self._aead = ChaCha20Poly1305(self._storage_key)

    # ------------------------------------------------------------- key / crypto
    def _load_or_create_storage_key(self) -> bytes:
        # Try keystore first
        key = self._keystore.load_storage_key()
        if key is not None:
            return key

        # Fallback to file (legacy) — SEC-2: tighten BEFORE reading
        key_path = self.data_dir / "storage.key"
        if key_path.exists():
            try:
                os.chmod(key_path, 0o600)
            except OSError as exc:
                raise PermissionError("storage_key_chmod_failed") from exc
            key = key_path.read_bytes()

            # Attempt migration to keystore if not file backend
            if self._keystore.name != "file":
                # Delete file BEFORE storing in keystore (F3-1.6 check)
                try:
                    key_path.unlink()
                except OSError:
                    pass
                self._keystore.store_storage_key(key)
                # Verify migration worked
                migrated = self._keystore.load_storage_key()
                if migrated != key:
                    raise RuntimeError("storage key migration verification failed")
            return key

        # Generate new key and store in keystore
        key = os.urandom(32)
        self._keystore.store_storage_key(key)
        return key

    def encrypt_blob(self, plaintext: bytes) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._aead.encrypt(nonce, plaintext, None)

    def decrypt_blob(self, blob: bytes) -> bytes:
        return self._aead.decrypt(blob[:12], blob[12:], None)

    # ------------------------------------------------------------- settings
    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?",
                                (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def env_dict(self) -> dict:
        keys = ("network_kind", "charging", "night_start", "night_end")
        return {k: self.get_setting(k, _DEFAULT_SETTINGS.get(k, "")) for k in keys}

    # ------------------------------------------------------------- peers/trust
    def upsert_peer(self, peer_fp, device_id, name, pubkey_b64, cert_fp,
                    trust_level=None, last_addr=None) -> dict:
        now = time.time()
        row = self.conn.execute("SELECT * FROM peers WHERE peer_fp=?",
                                (peer_fp,)).fetchone()
        if row is None:
            level = trust_level or "unknown"
            self.conn.execute(
                "INSERT INTO peers(peer_fp,device_id,name,pubkey_b64,cert_fp,"
                "trust_level,last_addr,last_seen,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (peer_fp, device_id, name, pubkey_b64, cert_fp, level,
                 last_addr, now, now, now))
        else:
            level = trust_level or row["trust_level"]
            self.conn.execute(
                "UPDATE peers SET device_id=?,name=?,pubkey_b64=?,cert_fp=?,"
                "trust_level=?,last_addr=COALESCE(?,last_addr),last_seen=?,"
                "updated_at=? WHERE peer_fp=?",
                (device_id, name, pubkey_b64, cert_fp, level, last_addr,
                 now, now, peer_fp))
        return self.get_peer(peer_fp)

    def get_peer(self, peer_fp: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM peers WHERE peer_fp=?",
                                (peer_fp,)).fetchone()
        return dict(row) if row else None

    def get_peer_by_device(self, device_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM peers WHERE device_id=?",
                                (device_id,)).fetchone()
        return dict(row) if row else None

    def list_peers(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM peers ORDER BY last_seen DESC").fetchall()
        return [dict(r) for r in rows]

    def set_trust(self, peer_fp: str, level: str, detail: str = "") -> None:
        assert level in TRUST_LEVELS
        self.conn.execute("UPDATE peers SET trust_level=?,updated_at=? WHERE peer_fp=?",
                          (level, time.time(), peer_fp))
        self.conn.execute(
            "INSERT INTO trust_events(peer_fp,event,detail,created_at) VALUES(?,?,?,?)",
            (peer_fp, f"trust_{level}", detail, time.time()))

    def trust_event(self, peer_fp: str, event: str, detail: str = "") -> None:
        self.conn.execute(
            "INSERT INTO trust_events(peer_fp,event,detail,created_at) VALUES(?,?,?,?)",
            (peer_fp, event, detail, time.time()))

    def list_trust_events(self, peer_fp: str | None = None) -> list[dict]:
        if peer_fp:
            rows = self.conn.execute(
                "SELECT * FROM trust_events WHERE peer_fp=? ORDER BY id", (peer_fp,)).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM trust_events ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------- manifests
    @staticmethod
    def manifest_hash_of(manifest: dict) -> str:
        canonical = {k: v for k, v in manifest.items() if k != "signature"}
        raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(raw).hexdigest()

    def store_manifest(self, manifest: dict) -> str:
        mh = self.manifest_hash_of(manifest)
        blob = self.encrypt_blob(json.dumps(manifest, sort_keys=True).encode())
        self.conn.execute(
            "INSERT OR REPLACE INTO manifests(manifest_hash,ciphertext) VALUES(?,?)",
            (mh, blob))
        return mh

    def load_manifest(self, manifest_hash: str) -> dict | None:
        row = self.conn.execute("SELECT ciphertext FROM manifests WHERE manifest_hash=?",
                                (manifest_hash,)).fetchone()
        if row is None:
            return None
        return json.loads(self.decrypt_blob(bytes(row["ciphertext"])).decode())

    def delete_manifest(self, manifest_hash: str) -> None:
        self.conn.execute("DELETE FROM manifests WHERE manifest_hash=?", (manifest_hash,))

    # ------------------------------------------------------------- jobs
    def create_job(self, *, job_id, role, peer_fp, peer_device_id, policy,
                   priority, manifest: dict, segment_size: int,
                   manual_approved: int = 0) -> dict:
        """Pin manifest + job + all chunk rows in ONE transaction, before transfer."""
        assert policy in POLICIES
        assert priority in PRIORITIES
        mh = self.store_manifest(manifest)  # caller signs before calling (embedded)
        total = sum(f["size"] for f in manifest["files"])
        now = time.time()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            self.conn.execute(
                "INSERT INTO jobs(job_id,role,peer_fp,peer_device_id,policy,priority,"
                "state,reason,manifest_hash,total_bytes,done_bytes,segment_size,"
                "manual_approved,attempts,next_attempt_at,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,0,?,?)",
                (job_id, role, peer_fp, peer_device_id, policy, priority,
                 "Queued", "", mh, total, 0, segment_size, manual_approved, now, now))
            for fi, f in enumerate(manifest["files"]):
                for seg in f["segments"]:
                    self.conn.execute(
                        "INSERT INTO chunks(job_id,file_idx,seg_idx,offset,length,"
                        "seg_hash,state) VALUES(?,?,?,?,?,?,'pending')",
                        (job_id, fi, seg["idx"], seg["offset"], seg["length"],
                         seg["blake3"]))
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
        self.log_event(job_id, "job_created",
                       f"policy={policy} priority={priority} files={len(manifest['files'])}")
        return self.get_job(job_id)

    def get_job(self, job_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return dict(row) if row else None

    def list_jobs(self, role: str | None = None, states: tuple | None = None) -> list[dict]:
        q = "SELECT * FROM jobs"
        conds, params = [], []
        if role:
            conds.append("role=?"); params.append(role)
        if states:
            conds.append("state IN (%s)" % ",".join("?" * len(states)))
            params.extend(states)
        if conds:
            q += " WHERE " + " AND ".join(conds)
        q += " ORDER BY created_at"
        return [dict(r) for r in self.conn.execute(q, params).fetchall()]

    def jobs_for_peer(self, peer_fp: str) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM jobs WHERE peer_fp=?", (peer_fp,)).fetchall()
        return [dict(r) for r in rows]

    def update_job(self, job_id: str, state: str | None = None, reason: str | None = None,
                   state_detail: str | None = None, attempts_delta: int = 0,
                   next_attempt_at: float | None = None,
                   manual_approved: int | None = None) -> dict | None:
        sets, params = ["updated_at=?"], [time.time()]
        if state is not None:
            sets.append("state=?"); params.append(state)
        if reason is not None:
            sets.append("reason=?"); params.append(reason)
        if state_detail is not None:
            sets.append("state_detail=?"); params.append(state_detail)
        if attempts_delta:
            sets.append("attempts=attempts+?"); params.append(attempts_delta)
        if next_attempt_at is not None:
            sets.append("next_attempt_at=?"); params.append(next_attempt_at)
        if manual_approved is not None:
            sets.append("manual_approved=?"); params.append(manual_approved)
        params.append(job_id)
        self.conn.execute(f"UPDATE jobs SET {','.join(sets)} WHERE job_id=?", params)
        return self.get_job(job_id)

    def schedulable_jobs(self, role: str = "outbound") -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM jobs WHERE role=? AND state IN (%s) ORDER BY created_at" % ",".join("?" * len(SCHEDULABLE)),
            (role, *SCHEDULABLE)).fetchall()
        jobs = [dict(r) for r in rows]
        jobs.sort(key=lambda j: (_PRIORITY_WEIGHT.get(j["priority"], 1), j["created_at"]))
        return jobs

    # ------------------------------------------------------------- chunks/progress
    def mark_chunk_verified(self, job_id: str, file_idx: int, seg_idx: int) -> None:
        """Idempotent; updates done_bytes from verified rows. Caller fsyncs data first."""
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self.conn.execute(
                "SELECT length,state FROM chunks WHERE job_id=? AND file_idx=? AND seg_idx=?",
                (job_id, file_idx, seg_idx)).fetchone()
            if row is not None and row["state"] != "verified":
                self.conn.execute(
                    "UPDATE chunks SET state='verified' WHERE job_id=? AND file_idx=? AND seg_idx=?",
                    (job_id, file_idx, seg_idx))
            done = self.conn.execute(
                "SELECT COALESCE(SUM(length),0) s FROM chunks WHERE job_id=? AND state='verified'",
                (job_id,)).fetchone()["s"]
            self.conn.execute("UPDATE jobs SET done_bytes=?,updated_at=? WHERE job_id=?",
                              (int(done), time.time(), job_id))
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def verified_segments(self, job_id: str, file_idx: int) -> set[int]:
        rows = self.conn.execute(
            "SELECT seg_idx FROM chunks WHERE job_id=? AND file_idx=? AND state='verified'",
            (job_id, file_idx)).fetchall()
        return {r["seg_idx"] for r in rows}

    def chunk_counts(self, job_id: str) -> dict:
        rows = self.conn.execute(
            "SELECT state,COUNT(*) n FROM chunks WHERE job_id=? GROUP BY state",
            (job_id,)).fetchall()
        sent = self.conn.execute(
            "SELECT COUNT(*) n FROM job_events WHERE job_id=? AND event='segment_sent'",
            (job_id,)).fetchone()["n"]
        return {"chunks": {r["state"]: r["n"] for r in rows}, "segments_sent_total": sent}

    def reset_unverified(self, job_id: str) -> None:
        self.conn.execute("UPDATE chunks SET state='pending' WHERE job_id=? AND state!='verified'",
                          (job_id,))

    # ------------------------------------------------------------- rename journal
    def journal_put(self, job_id: str, file_idx: int, final_rel: str, tmp_rel: str,
                    state: str = "prepared") -> int:
        cur = self.conn.execute(
            "INSERT INTO rename_journal(job_id,file_idx,final_rel_enc,tmp_rel_enc,state,"
            "created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
            (job_id, file_idx, self.encrypt_blob(final_rel.encode()),
             self.encrypt_blob(tmp_rel.encode()), state, time.time(), time.time()))
        return cur.lastrowid

    def journal_set_state(self, journal_id: int, state: str) -> None:
        self.conn.execute("UPDATE rename_journal SET state=?,updated_at=? WHERE id=?",
                          (state, time.time(), journal_id))

    def journal_open(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM rename_journal WHERE state!='done' ORDER BY id").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["final_rel"] = self.decrypt_blob(bytes(d.pop("final_rel_enc"))).decode()
            d["tmp_rel"] = self.decrypt_blob(bytes(d.pop("tmp_rel_enc"))).decode()
            out.append(d)
        return out

    # ------------------------------------------------------------- logs/notifications
    def log_event(self, job_id: str | None, event: str, detail: str = "") -> None:
        self.conn.execute(
            "INSERT INTO job_events(job_id,event,detail,created_at) VALUES(?,?,?,?)",
            (job_id, event, detail, time.time()))

    def job_events(self, job_id: str) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM job_events WHERE job_id=? ORDER BY id",
                                 (job_id,)).fetchall()
        return [dict(r) for r in rows]

    def notify(self, job_id: str | None, kind: str, message: str) -> bool:
        """Substantial changes only. De-duplicated per (job, kind) while unread."""
        row = self.conn.execute(
            "SELECT id FROM notifications WHERE job_id=? AND kind=? AND read=0",
            (job_id, kind)).fetchone()
        if row is not None:
            return False
        self.conn.execute(
            "INSERT INTO notifications(job_id,kind,message,created_at) VALUES(?,?,?,?)",
            (job_id, kind, message, time.time()))
        return True

    def list_notifications(self, unread_only: bool = False) -> list[dict]:
        q = "SELECT * FROM notifications"
        if unread_only:
            q += " WHERE read=0"
        q += " ORDER BY id DESC LIMIT 100"
        return [dict(r) for r in self.conn.execute(q).fetchall()]

    def log_discovery(self, job_id, provider, result, detail="") -> None:
        self.conn.execute(
            "INSERT INTO discovery_attempts(job_id,provider,result,detail,created_at) "
            "VALUES(?,?,?,?,?)", (job_id, provider, result, detail, time.time()))

    def discovery_log(self, job_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM discovery_attempts WHERE job_id=? ORDER BY id", (job_id,)).fetchall()
        return [dict(r) for r in rows]

    def log_network(self, direction, host, port, provider, result) -> None:
        self.conn.execute(
            "INSERT INTO network_log(direction,host,port,provider,result,created_at) "
            "VALUES(?,?,?,?,?,?)", (direction, str(host), port, provider, result, time.time()))

    def network_log(self, limit: int = 200) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM network_log ORDER BY id DESC LIMIT ?",
                                 (limit,)).fetchall()
        return [dict(reversed(list(dict(r).items()))) if False else dict(r) for r in rows]

    # ------------------------------------------------------------- recovery/drop
    def recover_on_boot(self) -> dict:
        """Plan step 4/§5: pending/interrupted jobs return to scheduling as-is.

        Transferring/Verifying jobs become Interrupted (visible at once with
        preserved progress); verified chunks are never reset. Rename-journal
        reconciliation is driven by core.transfer with the job manifests.
        """
        now = time.time()
        rows = self.conn.execute(
            "SELECT job_id,state FROM jobs WHERE state IN (%s,'Queued')"
            % ",".join("?" * len(TRANSIENT_STATES)),
            TRANSIENT_STATES,
        ).fetchall()
        interrupted = []
        for r in rows:
            if r["state"] in TRANSIENT_STATES:
                self.update_job(r["job_id"], state="Interrupted", reason="app_restart")
                interrupted.append(r["job_id"])
            else:
                self.update_job(r["job_id"], next_attempt_at=now)
        for jid in interrupted:
            self.log_event(jid, "recovered_on_boot", "Transferring->Interrupted (progress kept)")
        pending = self.conn.execute(
            "SELECT COUNT(*) n FROM jobs WHERE state IN (%s)" % ",".join("?" * len(SCHEDULABLE)),
            SCHEDULABLE).fetchone()["n"]
        return {"interrupted_on_boot": interrupted, "schedulable": pending,
                "open_rename_journal": len(self.journal_open())}

    def secure_drop_job_rows(self, job_id: str, manifest_hash: str) -> None:
        """Delete chunks+manifest+events for a job, then truncate the WAL (G-3)."""
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            self.conn.execute("DELETE FROM chunks WHERE job_id=?", (job_id,))
            self.conn.execute("DELETE FROM rename_journal WHERE job_id=?", (job_id,))
            self.conn.execute("DELETE FROM manifests WHERE manifest_hash=?", (manifest_hash,))
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
        try:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass

    def wal_checkpoint_truncate(self) -> None:
        try:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass

    def ui_state(self, job: dict) -> dict:
        en, ar = UI_LABELS.get(job["state"], (job["state"], job["state"]))
        return {
            "state": job["state"], "label_en": en, "label_ar": ar,
            "reason": job.get("reason") or "",
            "detail": job.get("state_detail") or "",
            "policy": job["policy"], "priority": job["priority"],
            "done_bytes": job["done_bytes"], "total_bytes": job["total_bytes"],
        }

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass
