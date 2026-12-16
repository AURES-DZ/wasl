"""Transfer engine: signed manifest, atomic resumable BLAKE3 segments.

Plan step 2. Manifest is built, signed with the sender identity key and
pinned (encrypted) in the sender store BEFORE any transfer; the receiver
verifies the signature, pins its own encrypted copy, then:
  space check -> dedup check -> conflict check -> segment exchange.
Receiver writes each verified segment (BLAKE3 match) into a `.wasl-part`
temp file, fsyncs, marks the chunk verified, and only then ACKs.
A file appears at its final path only after a whole-file BLAKE3 verify
and an Atomic rename journaled in the store (G-5). Verified segments
are never resent; the sender's per-segment sent/acked counters persist.

Path safety (G-6): relative paths only, no `..`, no symlinks (source
walk refuses them, destination components are re-checked), and the
manifest destination must sit inside the receiver's receive root.
Encryption-in-transit (TLS) is not malware scanning; received content
is never executed or auto-opened by this engine.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import shutil
import time
import uuid
from pathlib import Path

from . import identity as idmod
from .blake3_impl import blake3_file, blake3_hex
from .transport import Conn, ProtocolError, client_hello

TMP_SUFFIX = ".wasl-part"


class TransferError(Exception):
    pass


def validate_rel_path(rel: str) -> bool:
    if not rel or rel.startswith("/") or "\\" in rel:
        return False
    parts = rel.split("/")
    return all(p not in ("", ".", "..") for p in parts)


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(str(path), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def hash_file(path: Path) -> str:
    whole, _ = blake3_file(str(path))
    return whole


# ------------------------------------------------------------------ manifest
def build_manifest(identity, source_paths, dest_dir: str, peer_fp: str,
                   segment_size: int) -> dict:
    files = []
    for src in source_paths:
        src = Path(src)
        if src.is_symlink():
            raise TransferError(f"refusing symlink source: {src.name}")
        candidates = []
        if src.is_dir():
            for root, dirs, names in os.walk(src):
                dirs[:] = [d for d in dirs if not Path(root, d).is_symlink()]
                for n in sorted(names):
                    p = Path(root) / n
                    if p.is_symlink() or not p.is_file():
                        raise TransferError(f"refusing non-regular/symlink entry under {src.name}")
                    candidates.append(p)
            base = src
        elif src.is_file():
            candidates = [src]
            base = src.parent
        else:
            raise TransferError(f"source not found: {src}")
        for p in candidates:
            rel = p.relative_to(base).as_posix() if src.is_dir() else p.name
            if not validate_rel_path(rel):
                raise TransferError(f"unsafe relative path: {rel}")
            segs = []
            size = p.stat().st_size
            idx, offset = 0, 0
            with open(p, "rb") as f:
                while True:
                    data = f.read(segment_size)
                    if not data:
                        break
                    segs.append({"idx": idx, "offset": offset,
                                 "length": len(data), "blake3": blake3_hex(data)})
                    idx += 1
                    offset += len(data)
            whole, seg_hashes = blake3_file(str(p), segment_size)
            assert [s["blake3"] for s in segs] == seg_hashes
            st = p.stat()
            files.append({
                "rel_path": rel, "src_path": str(p.resolve()),
                "size": size, "mtime_ns": st.st_mtime_ns, "mode": st.st_mode & 0o777,
                "whole_blake3": whole, "segments": segs,
            })
    if not files:
        raise TransferError("no regular files to send")
    files.sort(key=lambda f: f["rel_path"])
    seen_folded = set()
    for f in files:
        key = f["rel_path"].casefold()
        if key in seen_folded:
            raise TransferError("case-insensitive path collision in source set")
        seen_folded.add(key)
    manifest = {
        "version": 1, "kind": "files", "job_id": uuid.uuid4().hex,
        "nonce": secrets.token_hex(16),
        "sender": {"device_id": identity.device_id, "name": identity.name,
                   "fingerprint": identity.fingerprint,
                   "pubkey": identity.public_key_b64},
        "peer_fp": peer_fp, "dest_dir": str(dest_dir),
        "segment_size": segment_size, "created_at": time.time(),
        "files": files,
    }
    mh = _manifest_hash(manifest)
    manifest["signature"] = base64.b64encode(
        identity.sign(mh.encode())).decode()
    return manifest


def _manifest_hash(manifest: dict) -> str:
    canonical = {k: v for k, v in manifest.items() if k != "signature"}
    import hashlib
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_received_manifest(manifest: dict, peer: dict) -> None:
    if manifest.get("sender", {}).get("fingerprint") != peer["peer_fp"]:
        raise TransferError("manifest sender fingerprint != pinned peer")
    if manifest.get("sender", {}).get("pubkey") != peer["pubkey_b64"]:
        raise TransferError("manifest sender pubkey != pinned peer pubkey")
    mh = _manifest_hash(manifest)
    sig = base64.b64decode(manifest.get("signature", ""))
    if not idmod.verify_signature(peer["pubkey_b64"], mh.encode(), sig):
        raise TransferError("manifest signature invalid")
    folded = set()
    for f in manifest["files"]:
        if not validate_rel_path(f["rel_path"]):
            raise TransferError("unsafe rel_path in manifest")
        key = f["rel_path"].casefold()
        if key in folded:
            raise TransferError("case-insensitive path collision in manifest")
        folded.add(key)


def effective_rel(rel: str, choice: str | None, peer_fp: str) -> str:
    if choice != "keep_both":
        return rel
    p = Path(rel)
    tag = "WASL copy from " + peer_fp.split(":")[0][:8]
    return p.with_name(f"{p.stem} ({tag}){p.suffix}").as_posix()


# ------------------------------------------------------------------ sender
class SenderEngine:
    def __init__(self, identity, store, connector):
        """connector(addr) -> Conn (TLS established, hello not yet done)."""
        self.identity = identity
        self.store = store
        self.connector = connector

    def _fail(self, job_id, state, reason, detail=""):
        self.store.update_job(job_id, state=state, reason=reason,
                              state_detail=detail, attempts_delta=1,
                              next_attempt_at=time.time() + 1.5)
        self.store.log_event(job_id, f"state_{state}", f"{reason} {detail}".strip())
        return {"ok": False, "state": state, "reason": reason}

    def run_job(self, job: dict, addr: str, route: str) -> dict:
        job_id = job["job_id"]
        manifest = self.store.load_manifest(job["manifest_hash"])
        if manifest is None:
            return self._fail(job_id, "Failed", "manifest_missing")
        # Source integrity vs the pinned manifest (size+mtime snapshot).
        for fi_src, f in enumerate(manifest["files"]):
            p = Path(f["src_path"])
            if p.is_symlink() or not p.is_file() or p.stat().st_size != f["size"] \
                    or p.stat().st_mtime_ns != f["mtime_ns"]:
                return self._fail(job_id, "Failed", "source_changed_since_manifest",
                                  f"file_idx={fi_src}")
        self.store.update_job(job_id, state="Connecting", reason="", attempts_delta=1)
        resolution = {}
        try:
            prev_detail = json.loads(job.get("state_detail") or "{}")
            resolution = prev_detail.get("resolution", {}) if isinstance(prev_detail, dict) else {}
        except Exception:
            resolution = {}
        conn = None
        try:
            conn = self.connector(addr)
            self.store.update_job(job_id, state="Authenticating", reason="")
            # SEC-1: pin the expected server fingerprint BEFORE any
            # signed hello. The acceptable set mirrors the existing
            # post-hello acceptance logic (cert_fp or peer_fp of the
            # pinned peer record); a missing peer fingerprint aborts
            # here too instead of skipping the check.
            _peer_rec = self.store.get_peer(job["peer_fp"])
            _expected_fp = set()
            if _peer_rec:
                for _k in ("cert_fp", "peer_fp"):
                    if _peer_rec.get(_k):
                        _expected_fp.add(_peer_rec[_k])
            if not _expected_fp:
                _expected_fp.add(job["peer_fp"])
            reply = client_hello(conn, self.identity, expected_fp=_expected_fp)
            if reply.get("type") == "hello_reject":
                why = reply.get("reason", "")
                if why in ("revoked", "key_changed", "unknown_peer"):
                    self.store.notify(job_id, "security",
                                      f"Blocked for security reasons ({why}). View Details.")
                    return self._fail(job_id, "AbandonedSecurity", why)
                return self._fail(job_id, "Interrupted", f"hello_rejected:{why}")
            if conn.peer_cert_fp:
                peer = self.store.get_peer(job["peer_fp"])
                if peer and peer["cert_fp"] and conn.peer_cert_fp != peer["cert_fp"] \
                        and conn.peer_cert_fp != peer["peer_fp"]:
                    return self._fail(job_id, "AbandonedSecurity", "cert_fingerprint_changed")
            self.store.update_job(job_id, state="NegotiatingTransport", reason="")
            conn.send({"type": "session_init", "job_id": job_id,
                       "manifest": manifest, "resolution": resolution})
            state_hdr, _ = conn.recv()
            if state_hdr.get("type") == "session_reject":
                return self._fail(job_id, "AbandonedSecurity",
                                  f"manifest_rejected:{state_hdr.get('reason','')}")
            self.store.update_job(job_id, state="Transferring", reason="")
            if state_hdr.get("type") == "paused":
                return self._fail(job_id, "Waiting", "receiver_paused")
            if state_hdr.get("type") == "approval_required":
                return self._fail(job_id, "Waiting", "awaiting_receiver_approval",
                                  state_hdr.get("inbound_job_id", ""))
            if state_hdr.get("type") == "storage_full":
                detail = json.dumps({"needed": state_hdr["needed"],
                                     "available": state_hdr["available"]})
                self.store.notify(job_id, "storage_full",
                                  "Storage Full on destination. "
                                  f"Needed {state_hdr['needed']} bytes, "
                                  f"available {state_hdr['available']} bytes.")
                return self._fail(job_id, "StorageFull", "destination_storage_full", detail)
            if state_hdr.get("type") != "session_state":
                return self._fail(job_id, "Interrupted",
                                  f"unexpected_state:{state_hdr.get('type')}")
            if state_hdr.get("conflict_files"):
                detail = json.dumps({"conflict_files": state_hdr["conflict_files"],
                                     "resolution": state_hdr.get("resolutions", {})})
                self.store.notify(job_id, "conflict",
                                  "Conflict: destination changed while waiting. Choose a resolution.")
                return self._fail(job_id, "Conflict", "destination_conflict", detail)
            # Mirror receiver resolutions + mark dedup/skipped segments verified.
            recv_res = state_hdr.get("resolutions", {})
            if recv_res:
                merged = dict(resolution); merged.update(recv_res)
                detail = json.dumps({"resolution": merged})
                self.store.update_job(job_id, state_detail=detail)
            for fi_s, segs in (state_hdr.get("verified") or {}).items():
                for si in segs:
                    self.store.mark_chunk_verified(job_id, int(fi_s), int(si))
            for fi in state_hdr.get("dedup_files", []) + state_hdr.get("skipped_files", []):
                for seg in manifest["files"][fi]["segments"]:
                    self.store.mark_chunk_verified(job_id, fi, seg["idx"])
            verified = {int(k): set(v) for k, v in (state_hdr.get("verified") or {}).items()}
            for fi in state_hdr.get("dedup_files", []) + state_hdr.get("skipped_files", []):
                verified[fi] = {s["idx"] for s in manifest["files"][fi]["segments"]}
            delay_ms = int(self.store.get_setting("segment_delay_ms", "0") or 0)
            skipped = set(state_hdr.get("skipped_files", []))
            for fi, f in enumerate(manifest["files"]):
                if fi in skipped:
                    continue
                src = Path(f["src_path"])
                with open(src, "rb") as fh:
                    for seg in f["segments"]:
                        if seg["idx"] in verified.get(fi, set()):
                            continue
                        _job_now = self.store.get_job(job_id)
                        _pdetail = {}
                        if _job_now is not None:
                            try:
                                _pdetail = json.loads(_job_now.get("state_detail") or "{}")
                            except Exception:
                                _pdetail = {}
                        if _job_now is not None and (_job_now["state"] == "Paused"
                                                     or _pdetail.get("pause_requested")):
                            # GAP-9: Paused becomes visible only NOW, at the
                            # segment boundary, when this worker actually
                            # stops. The in-flight segment already landed.
                            _pdetail.pop("pause_requested", None)
                            self.store.update_job(job_id, state="Paused",
                                                  reason="user_paused",
                                                  state_detail=json.dumps(_pdetail))
                            self.store.log_event(job_id, "paused", "user_paused")
                            return {"ok": False, "state": "Paused", "reason": "user_paused"}
                        _peer_now = self.store.get_peer(job["peer_fp"])
                        if _peer_now is not None and _peer_now["trust_level"] == "revoked":
                            self.store.notify(job_id, "security",
                                              "Device trust was revoked during transfer. Abandoned securely.")
                            return self._fail(job_id, "AbandonedSecurity", "peer_revoked_during_transfer")
                        fh.seek(seg["offset"])
                        data = fh.read(seg["length"])
                        if len(data) != seg["length"]:
                            return self._fail(job_id, "Failed", "source_truncated", f["rel_path"])
                        self.store.log_event(job_id, "segment_sent", f"{fi}:{seg['idx']}")
                        conn.send({"type": "segment", "job_id": job_id, "file_idx": fi,
                                   "seg_idx": seg["idx"]}, data)
                        if delay_ms:
                            time.sleep(delay_ms / 1000.0)
                        ack, _ = conn.recv()
                        if ack.get("type") != "segment_ack" or ack.get("seg_idx") != seg["idx"]:
                            return self._fail(job_id, "Interrupted",
                                              f"segment_nack:{ack.get('reason','')}")
                        self.store.log_event(job_id, "segment_acked", f"{fi}:{seg['idx']}")
                        self.store.mark_chunk_verified(job_id, fi, seg["idx"])
            self.store.update_job(job_id, state="Verifying", reason="")
            conn.send({"type": "complete", "job_id": job_id})
            done_hdr, _ = conn.recv()
            if done_hdr.get("type") == "complete_conflict":
                detail = json.dumps({"conflict_files": done_hdr.get("conflict_files", []),
                                     "resolution": resolution})
                self.store.notify(job_id, "conflict",
                                  "Conflict: destination changed during transfer. Choose a resolution.")
                return self._fail(job_id, "Conflict",
                                  "destination_conflict_during_transfer", detail)
            if done_hdr.get("type") == "complete_ok":
                self.store.update_job(job_id, state="Completed", reason="",
                                      state_detail=json.dumps({"route": route}))
                self.store.log_event(job_id, "completed", f"route={route}")
                self.store.notify(job_id, "completed", "Transfer completed and verified.")
                return {"ok": True, "state": "Completed", "reason": ""}
            return self._fail(job_id, "Interrupted",
                              f"complete_{done_hdr.get('type')}:{done_hdr.get('reason','')}")
        except ProtocolError as exc:
            if "cert_fingerprint_mismatch" in str(exc):
                # SEC-1: wrong/missing server fingerprint — no signed
                # hello was sent; abort as security with the same
                # reason as the legacy post-hello pin failure.
                self.store.log_event(job_id, "cert_fingerprint_rejected",
                                     "pre-hello pin mismatch")
                return self._fail(job_id, "AbandonedSecurity",
                                  "cert_fingerprint_changed")
            self.store.log_event(job_id, "transport_error", type(exc).__name__)
            return self._fail(job_id, "Interrupted", "connection_lost")
        except (ConnectionError, OSError) as exc:
            self.store.log_event(job_id, "transport_error", type(exc).__name__)
            return self._fail(job_id, "Interrupted", "connection_lost")
        finally:
            if conn is not None:
                conn.close()


# ------------------------------------------------------------------ receiver
class ReceiverEngine:
    def __init__(self, identity, store, receive_root: str):
        self.identity = identity
        self.store = store
        self.receive_root = Path(receive_root)

    # helpers -------------------------------------------------------
    def _find_inbound(self, manifest_hash: str):
        row = self.store.conn.execute(
            "SELECT * FROM jobs WHERE role='inbound' AND manifest_hash=?",
            (manifest_hash,)).fetchone()
        return dict(row) if row else None

    def _dest_dir(self, manifest) -> Path:
        dest = Path(manifest["dest_dir"]).resolve()
        root = self.receive_root.resolve()
        if dest != root and root not in dest.parents:
            raise TransferError("manifest dest_dir outside receiver receive_root")
        return dest

    def _tmp_path(self, dest_dir: Path, eff_rel: str) -> Path:
        tmp_rel = eff_rel + TMP_SUFFIX
        target = (dest_dir / tmp_rel).resolve()
        dest_r = dest_dir.resolve()
        if target != dest_r and dest_r not in target.parents:
            raise TransferError("temp path escapes destination")
        return dest_dir / tmp_rel

    def _final_path(self, dest_dir: Path, eff_rel: str) -> Path:
        return dest_dir / eff_rel

    def _resolutions(self, job: dict) -> dict:
        try:
            d = json.loads(job.get("state_detail") or "{}")
            return d.get("resolution", {}) if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _set_resolutions(self, job_id: str, resolutions: dict, state=None, reason=None):
        detail = json.dumps({"resolution": resolutions})
        self.store.update_job(job_id, state=state, reason=reason, state_detail=detail)

    def _revalidate(self, job_id: str, manifest, dest_dir: Path):
        """Verified chunks whose temp bytes no longer hash correctly are reset."""
        resolutions = self._resolutions(self.store.get_job(job_id) or {})
        for fi, f in enumerate(manifest["files"]):
            eff = effective_rel(f["rel_path"], resolutions.get(str(fi)),
                                manifest["sender"]["fingerprint"])
            try:
                tmp = self._tmp_path(dest_dir, eff)
            except TransferError:
                # Planted symlink temp escaping the destination: discard
                # this file's verified claims instead of killing the session.
                self.store.conn.execute(
                    "UPDATE chunks SET state='pending' WHERE job_id=? AND file_idx=?",
                    (job_id, fi))
                self.store.log_event(job_id, "segments_reset", f"{fi}:tmp_escape")
                continue
            verified = self.store.verified_segments(job_id, fi)
            bad = []
            for si in verified:
                seg = f["segments"][si]
                ok = False
                if tmp.is_file() and not tmp.is_symlink() and tmp.stat().st_size >= seg["offset"] + seg["length"]:
                    with open(tmp, "rb") as fh:
                        fh.seek(seg["offset"])
                        data = fh.read(seg["length"])
                    ok = blake3_hex(data) == seg["seg_hash"] if "seg_hash" in seg else \
                        blake3_hex(data) == seg["blake3"]
                if not ok:
                    bad.append(si)
            for si in bad:
                self.store.conn.execute(
                    "UPDATE chunks SET state='pending' WHERE job_id=? AND file_idx=? AND seg_idx=?",
                    (job_id, fi, si))
            if bad:
                self.store.log_event(job_id, "segments_reset", f"{fi}:{bad}")

    def resolve_conflict(self, job_id: str, choice: str, file_idx: int | None = None) -> dict:
        job = self.store.get_job(job_id)
        if job is None:
            raise TransferError("job not found")
        resolutions = self._resolutions(job)
        manifest = self.store.load_manifest(job["manifest_hash"])
        conflict_idx = []
        try:
            conflict_idx = json.loads(job.get("state_detail") or "{}").get("conflict_files", [])
        except Exception:
            pass
        targets = [file_idx] if file_idx is not None else conflict_idx
        if not targets:
            targets = list(range(len(manifest["files"])))
        for fi in targets:
            resolutions[str(fi)] = choice
        self._set_resolutions(job_id, resolutions, state="Queued", reason="conflict_resolved")
        self.store.log_event(job_id, "conflict_resolved", f"choice={choice} files={targets}")
        if choice == "keep_existing":
            for fi in targets:
                for seg in manifest["files"][fi]["segments"]:
                    self.store.mark_chunk_verified(job_id, fi, seg["idx"])
        return {"job_id": job_id, "choice": choice, "resolutions": resolutions}

    # main session --------------------------------------------------
    def _assert_inside(self, dest_dir: Path, path: Path) -> None:
        dest_r = dest_dir.resolve()
        resolved = path.resolve()
        if resolved != dest_r and dest_r not in resolved.parents:
            raise TransferError("destination path escapes receive root (symlink?)")

    def handle_session(self, conn: Conn, peer: dict, init: dict) -> None:
        manifest = init["manifest"]
        try:
            dest_dir = self._dest_dir(manifest)
            verify_received_manifest(manifest, peer)
            # CORE-1 binding: this manifest must be addressed to THIS device,
            # carry its nonce, and be verified BEFORE any chunk is written.
            if manifest.get("peer_fp") != self.identity.fingerprint:
                raise TransferError("manifest addressed to a different device")
            if not manifest.get("nonce"):
                raise TransferError("manifest nonce missing")
        except TransferError as exc:
            try:
                conn.send({"type": "session_reject", "reason": str(exc)})
            except (ProtocolError, ConnectionError, OSError):
                pass
            return
        # Drop receiver-only fields irrelevant to verification of content:
        manifest_hash = self.store.manifest_hash_of(manifest)
        inbound = self._find_inbound(manifest_hash)
        trusted = peer["trust_level"] == "trusted"
        if inbound is None:
            inbound = self.store.create_job(
                job_id=manifest["job_id"], role="inbound",
                peer_fp=peer["peer_fp"], peer_device_id=peer["device_id"],
                policy="manual_approval" if not trusted else "immediately",
                priority="normal", manifest=manifest,
                segment_size=manifest["segment_size"],
                manual_approved=1 if trusted else 0)
        else:
            # Sender re-presents the same manifest every resume attempt.
            self._set_resolutions(inbound["job_id"], self._resolutions(inbound))
            inbound = self.store.get_job(inbound["job_id"])
        # Merge resolutions offered by the sender in this session.
        resolutions = self._resolutions(inbound)
        merged = dict(resolutions)
        for k, v in (init.get("resolution") or {}).items():
            merged[str(k)] = v
        if merged != resolutions:
            self._set_resolutions(inbound["job_id"], merged)
            resolutions = merged
            inbound = self.store.get_job(inbound["job_id"])
        if not trusted and not int(inbound.get("manual_approved") or 0):
            self.store.update_job(inbound["job_id"], state="WaitingForApproval",
                                  reason="limited_peer_approval_required")
            conn.send({"type": "approval_required", "inbound_job_id": inbound["job_id"]})
            return
        if inbound["state"] == "Paused":
            conn.send({"type": "paused", "inbound_job_id": inbound["job_id"]})
            return
        self._revalidate(inbound["job_id"], manifest, dest_dir)
        self.store.log_event(inbound["job_id"], "session_resume",
                             f"verified={self.store.chunk_counts(inbound['job_id'])}")
        dedup_files, conflict_files, skipped_files = [], [], []
        verified_map: dict[str, list[int]] = {}
        for fi, f in enumerate(manifest["files"]):
            choice = resolutions.get(str(fi))
            if choice == "keep_existing":
                skipped_files.append(fi)
                continue
            eff = effective_rel(f["rel_path"], choice, peer["peer_fp"])
            final = self._final_path(dest_dir, eff)
            self._assert_inside(dest_dir, final)
            if final.is_file() and not final.is_symlink() \
                    and final.stat().st_size == f["size"] and hash_file(final) == f["whole_blake3"]:
                dedup_files.append(fi)
                continue
            if final.exists():
                conflict_files.append(fi)
                continue
            verified_map[str(fi)] = sorted(self.store.verified_segments(inbound["job_id"], fi))
        if conflict_files:
            detail = json.dumps({"conflict_files": conflict_files, "resolution": resolutions})
            self.store.update_job(inbound["job_id"], state="Conflict",
                                  reason="destination_conflict", state_detail=detail)
            self.store.notify(inbound["job_id"], "conflict",
                              "Conflict: a file changed at the destination. Resolve to continue.")
            conn.send({"type": "session_state", "inbound_job_id": inbound["job_id"],
                       "conflict_files": conflict_files, "dedup_files": dedup_files,
                       "skipped_files": skipped_files, "verified": verified_map,
                       "resolutions": resolutions})
            return
        # Space check BEFORE writing anything new (OFF-7).
        needed = 0
        for fi, f in enumerate(manifest["files"]):
            if fi in dedup_files or fi in skipped_files:
                continue
            done = self.store.verified_segments(inbound["job_id"], fi)
            needed += sum(s["length"] for s in f["segments"] if s["idx"] not in done)
        sim_free = self.store.get_setting("simulated_free_bytes")
        if sim_free:
            available = int(sim_free)
        else:
            probe = dest_dir if dest_dir.exists() else dest_dir.parent
            probe.mkdir(parents=True, exist_ok=True)
            available = shutil.disk_usage(probe).free
        if available < needed:
            detail = json.dumps({"needed": needed, "available": available})
            self.store.update_job(inbound["job_id"], state="StorageFull",
                                  reason="destination_storage_full", state_detail=detail)
            conn.send({"type": "storage_full", "needed": needed, "available": available,
                       "inbound_job_id": inbound["job_id"]})
            return
        for fi in dedup_files + skipped_files:
            for seg in manifest["files"][fi]["segments"]:
                self.store.mark_chunk_verified(inbound["job_id"], fi, seg["idx"])
        self.store.update_job(inbound["job_id"], state="Transferring", reason="")
        conn.send({"type": "session_state", "inbound_job_id": inbound["job_id"],
                   "conflict_files": [], "dedup_files": dedup_files,
                   "skipped_files": skipped_files, "verified": verified_map,
                   "resolutions": resolutions})
        # Segment loop. Payloads are capped at the manifest's declared
        # maximum segment length (GAP-7), indices are bounds-checked
        # before any use, and a planted symlink temp is refused.
        max_seg_len = max((s["length"] for f in manifest["files"] for s in f["segments"]),
                          default=0)
        try:
            while True:
                hdr, payload = conn.recv(max_payload=max_seg_len)
                if hdr.get("type") == "complete":
                    err = self._finish_files(inbound, manifest, dest_dir, resolutions,
                                             dedup_files, skipped_files)
                    if err is None:
                        conn.send({"type": "complete_ok", "inbound_job_id": inbound["job_id"]})
                    elif err[0] == "conflict":
                        conn.send({"type": "complete_conflict", "conflict_files": err[1]})
                    else:
                        conn.send({"type": "complete_error", "reason": err[1]})
                    return
                if hdr.get("type") != "segment":
                    conn.send({"type": "segment_nack", "reason": "unexpected_frame"})
                    continue
                _peer_now = self.store.get_peer(peer["peer_fp"])
                _job_now = self.store.get_job(inbound["job_id"])
                if _peer_now is None or _peer_now["trust_level"] == "revoked" \
                        or _job_now is None or _job_now["state"] == "AbandonedSecurity":
                    conn.send({"type": "segment_nack", "reason": "revoked"})
                    return
                _detail = {}
                try:
                    _detail = json.loads(_job_now.get("state_detail") or "{}")
                except Exception:
                    _detail = {}
                if _job_now["state"] == "Paused" or _detail.get("pause_requested"):
                    _nd = {k: v for k, v in _detail.items() if k != "pause_requested"}
                    self.store.update_job(inbound["job_id"], state="Paused",
                                          reason="user_paused",
                                          state_detail=json.dumps(_nd))
                    self.store.log_event(inbound["job_id"], "paused", "user_paused")
                    conn.send({"type": "segment_nack", "reason": "paused"})
                    return
                try:
                    fi, si = int(hdr["file_idx"]), int(hdr["seg_idx"])
                except (KeyError, TypeError, ValueError):
                    conn.send({"type": "segment_nack", "reason": "invalid_segment_index"})
                    continue
                if not (0 <= fi < len(manifest["files"])):
                    conn.send({"type": "segment_nack", "reason": "invalid_segment_index"})
                    continue
                f = manifest["files"][fi]
                seg_map = {s["idx"]: s for s in f["segments"]}
                if si not in seg_map:
                    conn.send({"type": "segment_nack", "reason": "invalid_segment_index"})
                    continue
                seg = seg_map[si]
                if len(payload) != seg["length"] or blake3_hex(payload) != seg["blake3"]:
                    conn.send({"type": "segment_nack", "seg_idx": si, "reason": "hash_mismatch"})
                    continue
                eff = effective_rel(f["rel_path"], resolutions.get(str(fi)), peer["peer_fp"])
                if (dest_dir / (eff + TMP_SUFFIX)).is_symlink():
                    conn.send({"type": "segment_nack", "reason": "symlink_tmp_refused"})
                    return
                tmp = self._tmp_path(dest_dir, eff)
                tmp.parent.mkdir(parents=True, exist_ok=True)
                mode = "r+b" if tmp.exists() else "w+b"
                with open(tmp, mode) as fh:
                    fh.seek(seg["offset"])
                    fh.write(payload)
                    fh.flush()
                    os.fsync(fh.fileno())
                self.store.mark_chunk_verified(inbound["job_id"], fi, si)
                conn.send({"type": "segment_ack", "seg_idx": si})
        except (ProtocolError, ConnectionError, OSError):
            cur = self.store.get_job(inbound["job_id"])
            if cur and cur["state"] == "Transferring":
                self.store.update_job(inbound["job_id"], state="Interrupted",
                                      reason="connection_lost")
                self.store.log_event(inbound["job_id"], "interrupted", "connection_lost")

    def _finish_files(self, inbound, manifest, dest_dir, resolutions, dedup_files, skipped_files):
        job_id = inbound["job_id"]
        self.store.update_job(job_id, state="Verifying", reason="")
        # GAP-1 preflight (CORE-6): the destination may have changed
        # DURING the transfer. Re-classify every file immediately before
        # any rename: matching content becomes dedup, differing content
        # becomes Conflict (never a silent replace) unless the user
        # explicitly resolved that file with `replace`.
        late_dedup: set[int] = set()
        conflicts: list[int] = []
        for fi, f in enumerate(manifest["files"]):
            if fi in dedup_files or fi in skipped_files:
                continue
            eff = effective_rel(f["rel_path"], resolutions.get(str(fi)),
                                manifest["sender"]["fingerprint"])
            final = self._final_path(dest_dir, eff)
            self._assert_inside(dest_dir, final)
            if final.exists():
                if final.is_file() and not final.is_symlink() \
                        and final.stat().st_size == f["size"] \
                        and hash_file(final) == f["whole_blake3"]:
                    late_dedup.add(fi)
                elif resolutions.get(str(fi)) != "replace":
                    conflicts.append(fi)
        if conflicts:
            detail = json.dumps({"conflict_files": conflicts, "resolution": resolutions})
            self.store.update_job(job_id, state="Conflict",
                                  reason="destination_conflict_during_transfer",
                                  state_detail=detail)
            self.store.log_event(job_id, "conflict_at_finish", f"files={conflicts}")
            self.store.notify(job_id, "conflict",
                              "Conflict: destination changed during transfer. Resolve to continue.")
            return ("conflict", conflicts)
        for fi in late_dedup:
            for seg in manifest["files"][fi]["segments"]:
                self.store.mark_chunk_verified(job_id, fi, seg["idx"])
        for fi, f in enumerate(manifest["files"]):
            if fi in dedup_files or fi in skipped_files:
                continue
            eff = effective_rel(f["rel_path"], resolutions.get(str(fi)),
                                manifest["sender"]["fingerprint"])
            try:
                tmp = self._tmp_path(dest_dir, eff)
            except TransferError:
                # Symlink temp escaping destination: reset this file and
                # remove only the link itself (never its target).
                self.store.conn.execute(
                    "UPDATE chunks SET state='pending' WHERE job_id=? AND file_idx=?",
                    (job_id, fi))
                self.store.update_job(job_id, state="Interrupted",
                                      reason="symlink_tmp_refused")
                try:
                    (dest_dir / (eff + TMP_SUFFIX)).unlink()
                except OSError:
                    pass
                return ("verify_failed", "symlink_tmp_refused")
            final = self._final_path(dest_dir, eff)
            if fi in late_dedup:
                try:
                    tmp.unlink()
                except OSError:
                    pass
                self.store.log_event(job_id, "late_dedup_at_finish", f"{fi}")
                continue
            if not tmp.is_file() or hash_file(tmp) != f["whole_blake3"]:
                # Corrupt/missing temp: reset only this file's chunks, keep others.
                self.store.conn.execute(
                    "UPDATE chunks SET state='pending' WHERE job_id=? AND file_idx=?",
                    (job_id, fi))
                self.store.log_event(job_id, "whole_verify_failed_reset", f"{fi}")
                self.store.update_job(job_id, state="Interrupted",
                                      reason="whole_file_verify_failed")
                try:
                    tmp.unlink()
                except OSError:
                    pass
                return ("verify_failed", f"whole_file_verify_failed:{fi}")
            self._assert_inside(dest_dir, tmp)
            self._assert_inside(dest_dir, final)
            tmp_rel = eff + TMP_SUFFIX
            jid = self.store.journal_put(job_id, fi, eff, tmp_rel, "prepared")
            final.parent.mkdir(parents=True, exist_ok=True)
            os.replace(tmp, final)
            _fsync_dir(final.parent)
            self.store.journal_set_state(jid, "done")
            self.store.log_event(job_id, "atomic_rename_done", f"{fi}")
        self.store.update_job(job_id, state="Completed", reason="")
        self.store.log_event(job_id, "completed", "receiver verified")
        self.store.notify(job_id, "completed", "Receiving completed and verified.")
        return None


def reconcile_rename_journals(store, receiver: ReceiverEngine) -> dict:
    """Boot-time power-loss reconciliation for atomic renames (G-5)."""
    summary = {"reconciled": 0, "redone": 0, "failed": 0}
    for entry in store.journal_open():
        if entry["state"] not in ("prepared", "renamed"):
            continue
        job = store.get_job(entry["job_id"])
        if job is None:
            store.journal_set_state(entry["id"], "done")
            continue
        manifest = store.load_manifest(job["manifest_hash"])
        if manifest is None:
            store.journal_set_state(entry["id"], "done")
            continue
        dest_dir = receiver._dest_dir(manifest)
        fi = entry["file_idx"]
        f = manifest["files"][fi]
        final = receiver._final_path(dest_dir, entry["final_rel"])
        tmp = receiver._tmp_path(dest_dir, entry["final_rel"])
        summary["reconciled"] += 1
        if final.is_file() and hash_file(final) == f["whole_blake3"]:
            store.journal_set_state(entry["id"], "done")
            continue
        if final.exists() and not (final.is_file() and hash_file(final) == f["whole_blake3"]):
            # GAP-1 at boot: a differing file appeared before the rename
            # could run. Never replace it silently; park as Conflict and
            # keep the temp for a keep_both/replace resolution.
            job_detail = {}
            try:
                job_detail = json.loads(job.get("state_detail") or "{}")
            except Exception:
                job_detail = {}
            choice = (job_detail.get("resolution") or {}).get(str(fi))
            if choice != "replace":
                detail = json.dumps({"conflict_files": [fi],
                                     "resolution": job_detail.get("resolution", {})})
                store.update_job(job["job_id"], state="Conflict",
                                 reason="destination_conflict_at_reconcile",
                                 state_detail=detail)
                store.journal_set_state(entry["id"], "done")
                store.log_event(job["job_id"], "conflict_at_reconcile", f"{fi}")
                summary["failed"] += 1
                continue
        if tmp.is_file() and hash_file(tmp) == f["whole_blake3"]:
            final.parent.mkdir(parents=True, exist_ok=True)
            os.replace(tmp, final)
            _fsync_dir(final.parent)
            store.journal_set_state(entry["id"], "done")
            summary["redone"] += 1
            continue
        # Unrecoverable temp: reset this file's chunks for a clean resend.
        try:
            tmp.unlink()
        except OSError:
            pass
        store.conn.execute("UPDATE chunks SET state='pending' WHERE job_id=? AND file_idx=?",
                           (job["job_id"], fi))
        store.journal_set_state(entry["id"], "done")
        store.update_job(job["job_id"], state="Interrupted",
                         reason="rename_reconcile_reset")
        summary["failed"] += 1
    return summary
