"""Device daemon: listeners (mTLS transfer, LAN beacons, local control),
boot recovery, outbound scheduler, pairing and trust administration.

This is the simulated-device process used by the OFF tests (two daemons
on one host = two devices). The control socket is loopback-only and is
the simulation stand-in for in-process/platform IPC in a shipped app;
it is never a network service.
"""
from __future__ import annotations

import argparse
import json
import queue
import socket
import ssl
import threading
import time
from datetime import datetime
from pathlib import Path

from . import discovery as disc
from . import identity as idmod
from . import telemetry as telem
from . import transport as tx
from .store import SCHEDULABLE, TRANSIENT_STATES, Store, policy_eligibility
from .transfer import (ReceiverEngine, SenderEngine, TransferError,
                       build_manifest, reconcile_rename_journals)


def _parse_addr(addr: str):
    host, port = addr.rsplit(":", 1)
    return host, int(port)


class DeviceDaemon:
    def __init__(
        self,
        data_dir: str,
        tls_port: int,
        control_port: int,
        discovery_port: int,
        receive_root: str | None = None,
        keystore_backend: str = "auto",
        simulation: bool = True,
    ):
        self.data_dir = Path(data_dir)
        self.identity = idmod.load_identity(self.data_dir, keystore_backend=keystore_backend, simulation=simulation)
        self.tls_port = tls_port
        self.control_port = control_port
        self.discovery_port = discovery_port
        self.receive_root = Path(receive_root) if receive_root else self.data_dir / "received"
        self.receive_root.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.data_dir, keystore_backend=keystore_backend, simulation=simulation)
        if not self.store.get_setting("receive_root"):
            self.store.set_setting("receive_root", str(self.receive_root))
        else:
            self.receive_root = Path(self.store.get_setting("receive_root"))
            self.receive_root.mkdir(parents=True, exist_ok=True)
        self.orchestrator = disc.DiscoveryOrchestrator(self.store, self.identity)
        self.receiver = ReceiverEngine(self.identity, self.store, str(self.receive_root))
        self.sender = SenderEngine(self.identity, self.store, self._connect_tls)
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.recovered: dict = {}
        # Persistent worker pools only: this host's runtime aborts when a
        # short-lived thread exits holding socket objects (reproduced with
        # plain sockets in isolation). Connection work therefore always
        # runs on long-lived workers fed by queues.
        self._tls_queue: queue.Queue = queue.Queue(maxsize=64)
        self._control_queue: queue.Queue = queue.Queue(maxsize=64)
        self._telemetry_lock = threading.Lock()

    # ---------------------------------------------------------- transport
    def tls_addr(self) -> str:
        return f"127.0.0.1:{self.tls_port}"

    def _connect_tls(self, addr: str) -> tx.Conn:
        host, port = _parse_addr(addr)
        raw = socket.create_connection((host, port), timeout=10)
        wrapped = tx.client_context().wrap_socket(raw, server_hostname="localhost")
        self.store.log_network("out", host, port, "transfer", "connected")
        return tx.Conn(wrapped)

    # ---------------------------------------------------------- lifecycle
    def start(self) -> None:
        self.recovered = self.store.recover_on_boot()
        self.recovered["rename"] = reconcile_rename_journals(self.store, self.receiver)
        self.store.log_event(None, "boot_recovery", json.dumps(self.recovered)[:200])
        for target, args in (
            (self._tls_loop, ()), (self._control_loop, ()),
            (self._scheduler_loop, ()), (self._tls_worker_loop, ()),
            (self._tls_worker_loop, ()), (self._control_worker_loop, ()),
            (self._control_worker_loop, ()),
        ):
            t = threading.Thread(target=target, args=args, daemon=True)
            t.start(); self._threads.append(t)
        # LAN beacon listener + sender (targets from settings, JSON list).
        t = threading.Thread(target=disc.run_beacon_listener,
                             args=(self.store, self.orchestrator,
                                   self.discovery_port, self._stop), daemon=True)
        t.start(); self._threads.append(t)
        targets = self._beacon_targets()
        t = threading.Thread(target=disc.run_beacon_sender,
                             args=(self.store, self.identity, self.tls_addr(),
                                   self.discovery_port, self._beacon_targets,
                                   self._stop), daemon=True)
        t.start(); self._threads.append(t)

    def _beacon_targets(self):
        out = []
        raw = self.store.get_setting("beacon_targets", "[]")
        try:
            for host, port in json.loads(raw):
                out.append((str(host), int(port)))
        except Exception:
            pass
        if self.store.get_setting("lan_broadcast", "1") == "1":
            out.append(("255.255.255.255", self.discovery_port))
        return out

    def stop(self) -> None:
        self._stop.set()

    # ---------------------------------------------------------- TLS server
    def _tls_loop(self):
        ctx = tx.server_context(self.identity)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", self.tls_port))
        srv.listen(16)
        srv.settimeout(0.5)
        try:
            while not self._stop.is_set():
                try:
                    raw, addr = srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                try:
                    self._tls_queue.put_nowait((ctx, raw, addr))
                except queue.Full:
                    raw.close()
        finally:
            srv.close()

    def _tls_worker_loop(self):
        while not self._stop.is_set() or not self._tls_queue.empty():
            try:
                ctx, raw, addr = self._tls_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            self._handle_tls_conn(ctx, raw, addr)
            self._tls_queue.task_done()

    def _handle_tls_conn(self, ctx, raw, addr):
        conn = None
        try:
            wrapped = ctx.wrap_socket(raw, server_side=True)
            self.store.log_network("in", addr[0], addr[1], "transfer", "connected")
            conn = tx.Conn(wrapped)
            peer, error, hello, intent = tx.server_verify_hello(
                conn, self.store, allow_pairing=True)
            if error is not None:
                if hello and hello.get("fingerprint"):
                    self.store.trust_event(hello["fingerprint"],
                                           "hello_rejected", error)
                return
            if intent == "pair":
                conn.send({"type": "hello_ok", "info": tx.my_info(self.identity)})
                hdr, _ = conn.recv()
                if hdr.get("type") != "pair_confirm":
                    return
                confirm = bool(hdr.get("confirm"))
                if peer is None:
                    peer = self.store.upsert_peer(
                        hello["fingerprint"], hello["device_id"], hello["name"],
                        hello["pubkey"], hello["fingerprint"], trust_level="limited",
                        last_addr=hdr.get("tls_addr"))
                elif hdr.get("tls_addr"):
                    self.store.upsert_peer(
                        peer["peer_fp"], peer["device_id"], peer["name"],
                        peer["pubkey_b64"], peer["cert_fp"],
                        last_addr=hdr["tls_addr"])
                if confirm:
                    self.store.set_trust(peer["peer_fp"], "trusted",
                                         "qr_pairing_mutual_confirm")
                    conn.send({"type": "pair_ok", "info": tx.my_info(self.identity)})
                else:
                    conn.send({"type": "pair_declined"})
                return
            if peer is None:
                conn.send({"type": "hello_reject", "reason": "unknown_peer"})
                return
            if peer["trust_level"] == "revoked":
                conn.send({"type": "hello_reject", "reason": "revoked"})
                return
            conn.send({"type": "hello_ok", "info": tx.my_info(self.identity)})
            hdr, payload = conn.recv()
            if hdr.get("type") == "session_init":
                self.receiver.handle_session(conn, self.store.get_peer(peer["peer_fp"]), hdr)
            elif hdr.get("type") == "quick_payload":
                from .quick import handle_quick_payload
                handle_quick_payload(conn, payload, self.receive_root, self.store, peer["peer_fp"])
        except (ssl.SSLError, OSError, tx.ProtocolError, TransferError, KeyError,
                ValueError, IndexError, json.JSONDecodeError):
            # A failed/foreign connection must never take the daemon down.
            # Errors here carry no secrets; details stay in the audit tables.
            return
        finally:
            if conn is not None:
                conn.close()
            else:
                try:
                    raw.close()
                except OSError:
                    pass

    # ---------------------------------------------------------- scheduler
    def _scheduler_loop(self):
        while not self._stop.is_set():
            try:
                attempted = self._schedule_once()
                if not attempted:
                    # File transfers always go first (REP-2: telemetry
                    # never blocks file jobs).
                    self._telemetry_once()
            except Exception:
                # Scheduler must survive any single job/platform failure;
                # job states remain the source of truth on disk.
                pass
            self._stop.wait(0.3)

    def _schedule_once(self) -> bool:
        now = time.time()
        env = self.store.env_dict()
        attempted = False
        for job in self.store.schedulable_jobs("outbound"):
            fresh = self.store.get_job(job["job_id"])
            if fresh is None or fresh["state"] not in SCHEDULABLE:
                continue
            if now < float(fresh["next_attempt_at"] or 0):
                continue
            _detail = {}
            try:
                _detail = json.loads(fresh.get("state_detail") or "{}")
            except Exception:
                _detail = {}
            if _detail.get("pause_requested"):
                # Idle worker (between attempts): Paused is honest now.
                _detail.pop("pause_requested", None)
                self.store.update_job(fresh["job_id"], state="Paused",
                                      reason="user_paused",
                                      state_detail=json.dumps(_detail))
                self.store.log_event(fresh["job_id"], "paused", "user_paused")
                continue
            eligible, reason = policy_eligibility(fresh, env, datetime.now())
            if not eligible:
                target = "WaitingForApproval" if reason == "manual_approval_required" else "Waiting"
                if fresh["state"] != target or fresh["reason"] != reason:
                    self.store.update_job(fresh["job_id"], state=target, reason=reason)
                continue
            peer = self.store.get_peer(fresh["peer_fp"])
            if peer is None or peer["trust_level"] == "revoked":
                if peer is not None and peer["trust_level"] == "revoked":
                    self.store.update_job(fresh["job_id"], state="AbandonedSecurity",
                                          reason="peer_revoked")
                continue
            # Measurement-candidate gate (prototype spec §1): refuse BEFORE
            # any connection/discovery for unimplemented candidates; never
            # silently fall back to mTLS/TCP labelled as the candidate.
            _candidate = self.store.get_setting("measure_candidate", "off")
            _gate = tx.candidate_gate(_candidate)
            if _gate:
                if not (fresh["state"] == "Waiting" and fresh["reason"] == _gate):
                    self.store.update_job(
                        fresh["job_id"], state="Waiting", reason=_gate,
                        attempts_delta=1, next_attempt_at=now + 30)
                    self.store.log_event(
                        fresh["job_id"], "measure_refused",
                        f"candidate={_candidate} reason={_gate}")
                else:
                    self.store.update_job(fresh["job_id"], next_attempt_at=now + 30)
                continue
            was_waiting = fresh["state"].startswith("Waiting")
            if fresh["state"] != "DiscoveringDevice":
                self.store.update_job(fresh["job_id"], state="DiscoveringDevice",
                                      reason="discovery_orchestrator")
                fresh = self.store.get_job(fresh["job_id"])
            result = self.orchestrator.resolve(fresh["peer_fp"], fresh["job_id"])
            if not result["ok"]:
                cur = self.store.get_job(fresh["job_id"])
                peer_now = self.store.get_peer(fresh["peer_fp"])
                if cur is None or cur["state"] == "AbandonedSecurity" \
                        or (peer_now and peer_now["trust_level"] == "revoked"):
                    continue  # revocation won the race; never resurrect the job
                if fresh["state"] != "WaitingForDevice":
                    self.store.log_event(fresh["job_id"], "waiting_for_device",
                                         result["attempts"][0]["result"] if result["attempts"] else "")
                self.store.update_job(
                    fresh["job_id"], state="WaitingForDevice",
                    reason="target_unavailable",
                    state_detail=json.dumps({"attempts": result["attempts"]}),
                    next_attempt_at=now + 1.5)
                continue
            if was_waiting:
                self.store.notify(fresh["job_id"], "peer_available",
                                  "The awaited device is available. View Pending Tasks.")
            attempted = True
            self.sender.run_job(fresh, result["addr"], result["route"])
        return attempted

    # ---------------------------------------------------------- telemetry (REP)
    def _telemetry_once(self) -> dict:
        # Serialize scheduler vs control-triggered passes: concurrent
        # passes could otherwise both enqueue+send duplicate exports.
        with self._telemetry_lock:
            return self._telemetry_once_locked()

    def _telemetry_once_locked(self) -> dict:
        """One scheduled diagnostics pass: TTL sweep, enqueue if due, send.

        Never runs ahead of file transfers (caller checks attempted).
        Zero-Cloud disables entirely, overriding per-tool switches.
        """
        store = self.store
        now = time.time()
        # TTL sweep: expired pending exports are dropped securely.
        for job in telem.pending_telemetry_jobs(store):
            manifest = store.load_manifest(job["manifest_hash"]) or {}
            expires = float(manifest.get("expires_at") or 0)
            if expires and now > expires:
                store.update_job(job["job_id"], state="Cancelled",
                                 reason="telemetry_ttl_expired")
                store.log_event(job["job_id"], "telemetry_ttl_dropped", "")
                store.secure_drop_job_rows(job["job_id"], job["manifest_hash"])
        if store.get_setting("zero_cloud", "1") == "1":
            return {"sent": False, "reason": "zero_cloud_disabled"}
        if not telem.any_tool_effective(store):
            return {"sent": False, "reason": "diagnostics_keys_off"}
        addr = store.get_setting("telemetry_addr", "")
        if not addr:
            return {"sent": False, "reason": "aggregator_not_configured"}
        pending = telem.pending_telemetry_jobs(store)
        if not pending:
            interval_h = float(store.get_setting("telemetry_interval_hours", "6") or 6)
            last = float(store.get_setting("telemetry_last_export_at", "0") or 0)
            if last and now - last < interval_h * 3600:
                return {"sent": False, "reason": "export_not_due"}
            payload = telem.aggregate(store, now)
            job = telem.enqueue_export(store, payload, now)
            if job is None:
                return {"sent": False, "reason": "telemetry_dropped_full"}
            pending = [job]
        job = pending[0]
        eligible, reason = policy_eligibility(job, store.env_dict(), datetime.now())
        if not eligible:
            store.update_job(job["job_id"], state="Waiting", reason=reason,
                             next_attempt_at=now + 30)
            return {"sent": False, "reason": reason, "job_id": job["job_id"]}
        manifest = store.load_manifest(job["manifest_hash"]) or {}
        payload = manifest.get("payload") or {}
        raw = telem.payload_bytes(payload)
        if len(raw) > telem.PAYLOAD_CAP_BYTES:
            store.update_job(job["job_id"], state="Cancelled",
                             reason="telemetry_payload_over_cap")
            store.log_event(job["job_id"], "telemetry_dropped_over_cap",
                            f"bytes={len(raw)}")
            store.secure_drop_job_rows(job["job_id"], job["manifest_hash"])
            return {"sent": False, "reason": "telemetry_payload_over_cap"}
        store.update_job(job["job_id"], state="Transferring", reason="")
        host, port = addr.rsplit(":", 1)
        try:
            with socket.create_connection((host, int(port)), timeout=5) as sock:
                sock.sendall(raw + b"\n")
        except (OSError, ValueError) as exc:
            store.update_job(job["job_id"], state="Interrupted",
                             reason="aggregator_unreachable",
                             next_attempt_at=now + 60)
            store.log_event(job["job_id"], "telemetry_send_failed",
                            f"error_class={type(exc).__name__}")
            return {"sent": False, "reason": "aggregator_unreachable",
                    "job_id": job["job_id"]}
        store.update_job(job["job_id"], state="Completed", reason="")
        store.set_setting("telemetry_last_export_at", str(now))
        store.log_event(job["job_id"], "telemetry_sent", f"bytes={len(raw)}")
        store.log_network("out", host, int(port), "telemetry", "connected")
        return {"sent": True, "reason": "exported", "job_id": job["job_id"],
                "bytes": len(raw)}

    # ---------------------------------------------------------- control plane
    def _control_loop(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", self.control_port))
        srv.listen(16)
        srv.settimeout(0.5)
        try:
            while not self._stop.is_set():
                try:
                    raw, _ = srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                try:
                    self._control_queue.put_nowait(raw)
                except queue.Full:
                    raw.close()
        finally:
            srv.close()

    def _control_worker_loop(self):
        while not self._stop.is_set() or not self._control_queue.empty():
            try:
                raw = self._control_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            self._handle_control(raw)
            self._control_queue.task_done()

    def _handle_control(self, raw):
        try:
            data = b""
            while b"\n" not in data:
                chunk = raw.recv(65536)
                if not chunk:
                    break
                data += chunk
                if len(data) > (1 << 20):
                    break
            if not data:
                return
            req = json.loads(data.decode().splitlines()[0])
            resp = self.dispatch(req.get("cmd", ""), req.get("args") or {})
            raw.sendall((json.dumps(resp) + "\n").encode())
        except Exception as exc:
            try:
                raw.sendall((json.dumps(
                    {"ok": False, "error": f"{type(exc).__name__}: {exc}"}) + "\n").encode())
            except OSError:
                pass
        finally:
            try:
                raw.close()
            except OSError:
                pass

    # ---------------------------------------------------------- commands
    def _job_view(self, job: dict) -> dict:
        view = dict(job)
        view["ui"] = self.store.ui_state(job)
        view["counts"] = self.store.chunk_counts(job["job_id"])
        return view

    def dispatch(self, cmd: str, args: dict) -> dict:
        store = self.store
        if cmd == "ping":
            return {"ok": True, "device_id": self.identity.device_id,
                    "name": self.identity.name, "fingerprint": self.identity.fingerprint}
        if cmd == "status":
            # New grouped structure (RA-5) + backward-compat flat keys
            zero_cloud = store.get_setting("zero_cloud", "1")
            measure_candidate = store.get_setting("measure_candidate", "off")
            relay_policy = store.get_setting("relay_policy", "forbidden")
            network_kind = store.get_setting("network_kind")
            internet_reachable = store.get_setting("internet_reachable")
            return {"ok": True,
                    # Backward-compat flat keys (tests depend on these)
                    "device_id": self.identity.device_id,
                    "name": self.identity.name,
                    "fingerprint": self.identity.fingerprint,
                    "fingerprint_grouped": idmod.group_fingerprint(self.identity.fingerprint),
                    "zero_cloud": zero_cloud,
                    "measure_candidate": measure_candidate,
                    "relay_policy": relay_policy,
                    "network_kind": network_kind,
                    "internet_reachable": internet_reachable,
                    "receive_root": str(self.receive_root),
                    "recovered_on_boot": self.recovered,
                    # New grouped structure for readability
                    "device": {
                        "device_id": self.identity.device_id,
                        "name": self.identity.name,
                        "fingerprint": self.identity.fingerprint,
                        "fingerprint_grouped": idmod.group_fingerprint(self.identity.fingerprint),
                    },
                    "discovery": {
                        "zero_cloud": zero_cloud,
                        "measure_candidate": measure_candidate,
                    },
                    "telemetry": {
                        "diag": {t: telem.tool_effective(store, t) for t in telem.TOOLS},
                        "zero_cloud_blocks": zero_cloud == "1",
                        "addr_configured": bool(store.get_setting("telemetry_addr", "")),
                        "pending": len(telem.pending_telemetry_jobs(store)),
                        "last_export_at": store.get_setting("telemetry_last_export_at", "0"),
                        "payload_cap_bytes": telem.PAYLOAD_CAP_BYTES,
                    },
                    "relay": {
                        "policy": relay_policy,
                    },
                    "network": {
                        "kind": network_kind,
                        "internet_reachable": internet_reachable,
                    },
                    "storage": {
                        "receive_root": str(self.receive_root),
                    },
                    "runtime": {
                        "recovered_on_boot": self.recovered,
                    },
                    "jobs": [self._job_view(j) for j in store.list_jobs()],
                    "peers": store.list_peers(),
                    "notifications_unread": len(store.list_notifications(unread_only=True))}
        if cmd == "job":
            job = store.get_job(args["job_id"])
            if job is None:
                return {"ok": False, "error": "job_not_found"}
            manifest = store.load_manifest(job["manifest_hash"]) or {}
            return {"ok": True, "job": self._job_view(job),
                    "files": [f["rel_path"] for f in manifest.get("files", [])],
                    "events": store.job_events(job["job_id"])[-30:],
                    "discovery": store.discovery_log(job["job_id"])}
        if cmd == "peers":
            return {"ok": True, "peers": store.list_peers()}
        if cmd == "make_qr":
            addrs = args.get("addrs") or [self.tls_addr()]
            return {"ok": True,
                    "qr": idmod.make_qr_payload(self.identity, addrs,
                                                 int(args.get("ttl", 600)))}
        if cmd == "pair_scan":
            return self._pair_scan(args["qr_text"], bool(args.get("confirm", True)))
        if cmd == "revoke":
            return self._revoke(args["peer_fp"])
        if cmd == "send":
            return self._send(args)
        if cmd == "send_quick":
            return self._send_quick(args)
        if cmd == "approve":
            job = store.get_job(args["job_id"])
            if job is None:
                return {"ok": False, "error": "job_not_found"}
            store.update_job(job["job_id"], state="Queued", reason="approved_by_user",
                             manual_approved=1, next_attempt_at=time.time())
            store.log_event(job["job_id"], "approved_by_user", job["role"])
            return {"ok": True, "job": self._job_view(store.get_job(job["job_id"]))}
        if cmd == "resolve_conflict":
            return self._resolve_conflict(args)
        if cmd == "pause":
            job = store.get_job(args["job_id"])
            if job is None:
                return {"ok": False, "error": "job_not_found"}
            if job["state"] in ("Completed", "Cancelled", "Failed", "AbandonedSecurity"):
                return {"ok": False, "error": f"job_already_{job['state']}"}
            detail = {}
            try:
                detail = json.loads(job.get("state_detail") or "{}")
            except Exception:
                detail = {}
            detail["pause_requested"] = True
            store.log_event(job["job_id"], "pause_requested", "")
            if job["state"] in TRANSIENT_STATES:
                # GAP-9: an active worker owns this job. Store the request
                # WITHOUT publishing Paused; the worker publishes Paused
                # only at the segment boundary where it actually stops.
                store.update_job(job["job_id"], reason="pause_requested",
                                 state_detail=json.dumps(detail))
            else:
                detail.pop("pause_requested", None)
                store.update_job(job["job_id"], state="Paused", reason="user_paused",
                                 state_detail=json.dumps(detail))
                store.log_event(job["job_id"], "paused", "user_paused")
            return {"ok": True, "job": self._job_view(store.get_job(job["job_id"]))}
        if cmd == "resume":
            job = store.get_job(args["job_id"])
            if job is None:
                return {"ok": False, "error": "job_not_found"}
            if job["state"] != "Paused":
                return {"ok": False, "error": f"job_not_paused:{job['state']}"}
            detail = {}
            try:
                detail = json.loads(job.get("state_detail") or "{}")
            except Exception:
                detail = {}
            detail.pop("pause_requested", None)
            store.update_job(job["job_id"], state="Queued", reason="resumed_by_user",
                             state_detail=json.dumps(detail),
                             next_attempt_at=time.time())
            store.log_event(job["job_id"], "resumed_by_user", "")
            return {"ok": True, "job": self._job_view(store.get_job(job["job_id"]))}
        if cmd == "cancel":
            job = store.get_job(args["job_id"])
            if job is None:
                return {"ok": False, "error": "job_not_found"}
            if job["state"] in ("Completed", "Cancelled", "Failed", "AbandonedSecurity"):
                return {"ok": False, "error": f"job_already_{job['state']}"}
            store.update_job(job["job_id"], state="Cancelled", reason="cancelled_by_user")
            return {"ok": True, "job": self._job_view(store.get_job(job["job_id"]))}
        if cmd == "set_env":
            for k in ("network_kind", "charging", "night_start", "night_end",
                      "segment_size", "simulated_free_bytes", "segment_delay_ms",
                      "internet_reachable"):
                if args.get(k) is not None:
                    store.set_setting(k, str(args[k]))
            return {"ok": True, "env": store.env_dict()}
        if cmd == "set_zero_cloud":
            store.set_setting("zero_cloud", "1" if args.get("enabled") else "0")
            return {"ok": True, "zero_cloud": store.get_setting("zero_cloud")}
        if cmd == "set_diagnostics":
            tool = args.get("tool")
            if tool not in telem.TOOLS:
                return {"ok": False, "error": "invalid_diagnostics_tool"}
            value = args.get("value")
            if value not in (True, False, "1", "0", 1, 0):
                return {"ok": False, "error": "invalid_diagnostics_value"}
            store.set_setting(f"diag_{tool}", "1" if value in (True, "1", 1) else "0")
            return {"ok": True, "tool": tool,
                    "effective": telem.tool_effective(store, tool),
                    "zero_cloud_blocks": store.get_setting("zero_cloud", "1") == "1"}
        if cmd == "set_telemetry":
            policy = args.get("policy")
            if policy is not None and policy not in telem.REP_POLICIES:
                return {"ok": False, "error": "invalid_telemetry_policy"}
            # RA-4 hardening: validate numbers and address BEFORE
            # storing anything; a rejected call changes no setting.
            updates = {}
            _num_keys = {"ttl_hours": "telemetry_ttl_hours",
                         "window_hours": "telemetry_window_hours",
                         "interval_hours": "telemetry_interval_hours"}
            for k, key in _num_keys.items():
                if args.get(k) is not None:
                    raw = args[k]
                    try:
                        num = float(raw)
                    except (TypeError, ValueError):
                        return {"ok": False, "error": "invalid_telemetry_number",
                                "field": k}
                    if isinstance(raw, bool) or num < 0 or num != num \
                            or num in (float("inf"), float("-inf")):
                        return {"ok": False, "error": "invalid_telemetry_number",
                                "field": k}
                    updates[key] = str(raw)
            if args.get("addr") is not None:
                addr = args["addr"]
                valid = False
                if isinstance(addr, str):
                    host, sep, port_s = addr.rpartition(":")
                    if sep and host.strip() and port_s.isdigit() \
                            and not any(c.isspace() for c in host):
                        valid = 1 <= int(port_s) <= 65535
                if not valid:
                    return {"ok": False, "error": "invalid_telemetry_addr"}
                updates["telemetry_addr"] = addr
            for key, value in updates.items():
                store.set_setting(key, value)
            if policy is not None:
                store.set_setting("telemetry_policy", policy)
            return {"ok": True}
        if cmd == "telemetry_export_now":
            return {"ok": True, "result": self._telemetry_once()}
        if cmd == "set_measure_candidate":
            value = args.get("value")
            if not tx.validate_measure_candidate(value):
                return {"ok": False, "error": "invalid_measure_candidate",
                        "measure_candidate": store.get_setting("measure_candidate", "off")}
            store.set_setting("measure_candidate", value)
            store.log_event(None, "measure_candidate_set", f"value={value}")
            return {"ok": True, "measure_candidate": store.get_setting("measure_candidate")}
        if cmd == "measure_record":
            return self._measure_record(args.get("record") or {})
        if cmd == "measure_run":
            return self._measure_run(args)
        if cmd == "set_relay":
            for k in ("relay_policy", "rendezvous_enabled", "rendezvous_addr",
                      "relay_enabled", "relay_addr", "relay_self_hosted"):
                if args.get(k) is not None:
                    store.set_setting(k, str(args[k]))
            return {"ok": True}
        if cmd == "set_beacon_targets":
            store.set_setting("beacon_targets", json.dumps(args.get("targets") or []))
            store.set_setting("lan_broadcast", str(args.get("lan_broadcast", "0")))
            return {"ok": True, "targets": self._beacon_targets()}
        if cmd == "set_peer_addr":
            store.set_setting(f"manual_addr:{args['peer_fp']}", args["addr"])
            peer = store.get_peer(args["peer_fp"])
            if peer:
                store.upsert_peer(peer["peer_fp"], peer["device_id"], peer["name"],
                                  peer["pubkey_b64"], peer["cert_fp"],
                                  last_addr=args["addr"])
            return {"ok": True}
        if cmd == "set_sim_free":
            if args.get("bytes") is None:
                store.set_setting("simulated_free_bytes", "")
            else:
                store.set_setting("simulated_free_bytes", str(int(args["bytes"])))
            return {"ok": True}
        if cmd == "set_segment_delay":
            store.set_setting("segment_delay_ms", str(int(args.get("ms", 0))))
            return {"ok": True}
        if cmd == "notifications":
            return {"ok": True,
                    "notifications": store.list_notifications(bool(args.get("unread_only")))}
        if cmd == "network_log":
            return {"ok": True, "network_log": store.network_log(int(args.get("limit", 200)))}
        if cmd == "discovery_log":
            return {"ok": True, "discovery_log": store.discovery_log(args["job_id"])}
        if cmd == "trust_events":
            return {"ok": True, "trust_events": store.list_trust_events(args.get("peer_fp"))}
        return {"ok": False, "error": f"unknown_command:{cmd}"}

    # ------------------------------------------------- measurement records
    _MEASURE_FIELDS = {
        "cell", "model", "oem", "os_build", "wasl_commit", "scenario", "run",
        "candidate", "candidate_implemented", "transport_baseline", "network",
        "verdict", "reason", "duration_s", "bytes_total", "segments_sent_total",
        "segments_verified", "resent_verified", "resume_first_chunk_s",
        "resume_complete_s", "discovery_s", "kill_proof", "cpu_pct",
        "cpu_source", "ram_peak", "ram_source", "pct_start", "pct_end",
        "pct_per_gib", "mah_per_gib", "temp_start_c", "temp_end_c",
        "segment_delay_ms", "job_id",
    }
    _MEASURE_NETWORK_FIELDS = {"ap", "band", "rtt_ms", "nat_case"}
    _MEASURE_KILL_FIELDS = {"done_bytes_at_kill", "total_bytes"}
    _FORBIDDEN_KEY_PARTS = ("path", "secret", "serial", "fingerprint",
                            "password", "private_key")

    def _measure_scan_forbidden(self, node,top: bool = True):
        """Return offending field name (no content) or None. Recursive."""
        import re as _re
        if isinstance(node, dict):
            for k, v in node.items():
                lk = str(k).lower()
                if lk in ("src", "dest", "peer_fp", "peer_addr", "address",
                          "ip", "ip_address", "content", "file_content",
                          "token", "api_key", "dest_dir", "filename",
                          "file_name", "file_path") \
                        or any(p in lk for p in self._FORBIDDEN_KEY_PARTS):
                    return str(k)
                hit = self._measure_scan_forbidden(v, top=False)
                if hit:
                    return hit
        elif isinstance(node, (list, tuple)):
            for item in node:
                hit = self._measure_scan_forbidden(item, top=False)
                if hit:
                    return hit
        elif isinstance(node, str):
            if _re.fullmatch(r"[0-9a-f]{64}", node.strip()) \
                    or "PRIVATE KEY" in node or "private_key" in node:
                return "<value>"
        return None

    def _measure_record(self, record: dict) -> dict:
        store = self.store
        job_id = record.get("job_id") if isinstance(record, dict) else None
        bad = self._measure_scan_forbidden(record) if isinstance(record, dict) else "<record>"
        if bad:
            store.log_event(job_id if isinstance(job_id, str) else None,
                            "measure_record_rejected", f"field={bad}")
            return {"ok": False, "error": "measure_record_forbidden_field",
                    "field": bad}
        if not isinstance(record, dict):
            return {"ok": False, "error": "measure_record_not_object"}
        for k in record:
            if k not in self._MEASURE_FIELDS:
                store.log_event(job_id if isinstance(job_id, str) else None,
                                "measure_record_rejected", f"field={k}")
                return {"ok": False, "error": "measure_record_unknown_field",
                        "field": str(k)}
        for sub, allowed in (("network", self._MEASURE_NETWORK_FIELDS),
                             ("kill_proof", self._MEASURE_KILL_FIELDS)):
            sub_obj = record.get(sub)
            if isinstance(sub_obj, dict):
                for k in sub_obj:
                    if k not in allowed:
                        store.log_event(job_id if isinstance(job_id, str) else None,
                                        "measure_record_rejected", f"field={k}")
                        return {"ok": False, "error": "measure_record_unknown_field",
                                "field": str(k)}
            elif sub_obj is not None:
                return {"ok": False, "error": f"measure_{sub}_not_object"}
        candidate = record.get("candidate")
        if candidate is not None and not tx.validate_measure_candidate(candidate):
            return {"ok": False, "error": "invalid_measure_candidate"}
        scenario = record.get("scenario")
        if scenario is not None and scenario not in ("M1", "M2", "M3", "M4"):
            return {"ok": False, "error": "invalid_measure_scenario"}
        run_no = record.get("run")
        if run_no is not None and not (isinstance(run_no, int) and 1 <= run_no <= 3):
            return {"ok": False, "error": "invalid_measure_run"}
        # RA-3/F1 section-4 completeness (same gate as scripts/p2a_record.py):
        # M2 requires kill_proof integers with done<total; M1/M4 require
        # cpu_pct/cpu_source/ram_peak/ram_source. Incomplete records are
        # rejected as incomplete_measure_fields and never stored.
        def _incomplete(field):
            store.log_event(job_id if isinstance(job_id, str) else None,
                            "measure_record_rejected", f"field={field}")
            return {"ok": False, "error": "incomplete_measure_fields",
                    "field": field}

        if scenario == "M2":
            kp = record.get("kill_proof")
            if not isinstance(kp, dict):
                return _incomplete("kill_proof")
            done_b, total_b = kp.get("done_bytes_at_kill"), kp.get("total_bytes")
            if not (isinstance(done_b, int) and not isinstance(done_b, bool)
                    and isinstance(total_b, int) and not isinstance(total_b, bool)
                    and done_b >= 0 and done_b < total_b):
                return _incomplete("kill_proof")
        if scenario in ("M1", "M4"):
            for f in ("cpu_pct", "cpu_source", "ram_peak", "ram_source"):
                v = record.get(f)
                if f in ("cpu_source", "ram_source"):
                    if not isinstance(v, str) or not v.strip():
                        return _incomplete(f)
                elif not isinstance(v, (int, float)) or isinstance(v, bool):
                    return _incomplete(f)
        job = None
        if job_id is not None:
            job = store.get_job(job_id) if isinstance(job_id, str) else None
            if job is None:
                return {"ok": False, "error": "job_not_found"}
        sanitized = {k: v for k, v in record.items() if k != "job_id"}
        # Daemon-forced semantics: baseline + implemented flag derive from
        # the candidate, never from operator assertion.
        sanitized["transport_baseline"] = "mTLS/TCP"
        sanitized["candidate_implemented"] = (candidate == "mtls-tcp")
        if job is not None:
            counts = store.chunk_counts(job["job_id"])
            sanitized["bytes_total"] = job["total_bytes"]
            sanitized["segments_sent_total"] = counts["segments_sent_total"]
            sanitized["segments_verified"] = counts["chunks"].get("verified", 0)
            sent = {}
            for ev in store.job_events(job["job_id"]):
                if ev["event"] == "segment_sent":
                    sent[ev["detail"]] = sent.get(ev["detail"], 0) + 1
            resent = 0
            _mf = store.load_manifest(job["manifest_hash"]) or {}
            for fi in range(len(_mf.get("files", []))):
                for si in store.verified_segments(job["job_id"], fi):
                    if sent.get(f"{fi}:{si}", 0) > 1:
                        resent += 1
            sanitized["resent_verified"] = resent
        store.log_event(job["job_id"] if job else None, "measure_record",
                        json.dumps(sanitized, sort_keys=True)[:4000])
        return {"ok": True, "measure_record": sanitized}

    # ---------------------------------------------------------- measurement run
    def _measure_run(self, args: dict) -> dict:
        """Run a single measurement scenario for P2-A."""
        cell = args.get("cell")
        scenario = args.get("scenario")
        run = args.get("run")
        candidate = args.get("candidate")
        simulation = args.get("simulation", False)

        if not all([cell, scenario, run, candidate]):
            return {"ok": False, "error": "missing_required_args"}

        if scenario not in ("M1", "M2", "M3", "M4"):
            return {"ok": False, "error": "invalid_scenario"}
        if not (isinstance(run, int) and 1 <= run <= 3):
            return {"ok": False, "error": "invalid_run"}
        if not tx.validate_measure_candidate(candidate):
            return {"ok": False, "error": "invalid_candidate"}

        if simulation:
            # Return simulated measurement record
            import time
            import uuid
            base_record = {
                "cell": cell,
                "model": "SIMULATION",
                "oem": "WASL",
                "os_build": "sim",
                "wasl_commit": "sim",
                "scenario": scenario,
                "run": run,
                "candidate": candidate,
                "candidate_implemented": (candidate == "mtls-tcp"),
                "transport_baseline": "mTLS/TCP",
                "network": {"ap": "sim", "band": "2.4GHz", "rtt_ms": 2, "nat_case": "none"},
                "verdict": "SIMULATED",
                "reason": "simulation_mode",
                "duration_s": 1.5,
                "bytes_total": 1024 * 1024,
                "segments_sent_total": 100,
                "segments_verified": 100,
                "resent_verified": 0,
                "resume_first_chunk_s": 0.1,
                "resume_complete_s": 0.5,
                "discovery_s": 0.3,
                "kill_proof": {"done_bytes_at_kill": 512 * 1024, "total_bytes": 1024 * 1024},
                "cpu_pct": 12.5,
                "cpu_source": "sim",
                "ram_peak": 32 * 1024 * 1024,
                "ram_source": "sim",
                "pct_start": 85.0,
                "pct_end": 84.5,
                "pct_per_gib": 0.5,
                "mah_per_gib": 10.0,
                "temp_start_c": 35.0,
                "temp_end_c": 36.0,
                "segment_delay_ms": 0,
                "job_id": str(uuid.uuid4())[:8],
            }
            # Apply scenario-specific adjustments
            if scenario == "M3":
                base_record["bytes_total"] = 10 * 1024 * 1024
                base_record["segments_sent_total"] = 1000
                base_record["segments_verified"] = 1000
                base_record["duration_s"] = 5.0
            elif scenario == "M2":
                base_record["kill_proof"] = {"done_bytes_at_kill": 5 * 1024 * 1024, "total_bytes": 10 * 1024 * 1024}
            elif scenario in ("M1", "M4"):
                base_record["cpu_pct"] = 15.0
                base_record["ram_peak"] = 48 * 1024 * 1024

            store = self.store
            store.log_event(None, "measure_run", f"cell={cell} scenario={scenario} run={run} candidate={candidate} simulation=1")
            return {"ok": True, "measure_record": base_record}

        # Physical mode - not implemented, return candidate_not_implemented per P2-B gate
        store = self.store
        store.log_event(None, "measure_run", f"cell={cell} scenario={scenario} run={run} candidate={candidate} simulation=0")
        return {"ok": False, "error": "candidate_not_implemented"}

    # ---------------------------------------------------------- pairing
    def _pair_scan(self, qr_text: str, confirm: bool) -> dict:
        payload = idmod.parse_and_verify_qr(qr_text)
        store = self.store
        existing = store.get_peer(payload["fingerprint"])
        if existing and existing["trust_level"] == "revoked":
            return {"ok": False, "error": "peer_revoked"}
        addr = (payload.get("addrs") or [None])[0]
        if not addr:
            return {"ok": False, "error": "no_address_in_qr"}
        store.upsert_peer(payload["fingerprint"], payload["device_id"],
                          payload["name"], payload["pubkey"], payload["fingerprint"],
                          trust_level="limited", last_addr=addr)
        conn = self._connect_tls(addr)
        try:
            try:
                # SEC-1: pin the advertiser fingerprint from the QR
                # BEFORE any signed hello or pair_confirm is sent.
                reply = tx.client_hello(conn, self.identity, intent="pair",
                                        expected_fp=payload["fingerprint"])
            except tx.ProtocolError as exc:
                if "cert_fingerprint_mismatch" in str(exc):
                    return {"ok": False, "error": "advertiser_fingerprint_mismatch"}
                raise
            if reply.get("type") != "hello_ok":
                return {"ok": False, "error": f"hello_{reply.get('reason', reply.get('type'))}"}
            # Pin: the TLS peer must be exactly the device the QR named.
            if conn.peer_cert_fp != payload["fingerprint"]:
                return {"ok": False, "error": "advertiser_fingerprint_mismatch"}
            info = reply.get("info") or {}
            if info.get("fingerprint") != payload["fingerprint"]:
                return {"ok": False, "error": "advertiser_info_mismatch"}
            conn.send({"type": "pair_confirm", "confirm": confirm,
                       "tls_addr": self.tls_addr()})
            ans, _ = conn.recv()
            if ans.get("type") == "pair_ok":
                if confirm:
                    store.set_trust(payload["fingerprint"], "trusted",
                                    "qr_pairing_mutual_confirm")
                else:
                    store.set_trust(payload["fingerprint"], "limited",
                                    "qr_pairing_declined_by_scanner")
                return {"ok": True, "peer_fingerprint": payload["fingerprint"],
                        "trust": store.get_peer(payload["fingerprint"])["trust_level"]}
            if ans.get("type") == "pair_declined":
                store.set_trust(payload["fingerprint"], "limited",
                                "qr_pairing_declined_by_advertiser")
                return {"ok": True, "peer_fingerprint": payload["fingerprint"],
                        "trust": "limited"}
            return {"ok": False, "error": f"unexpected_pair_reply:{ans.get('type')}"}
        finally:
            conn.close()

    # ---------------------------------------------------------- revoke/secure drop
    def _revoke(self, peer_fp: str) -> dict:
        store = self.store
        peer = store.get_peer(peer_fp)
        if peer is None:
            return {"ok": False, "error": "peer_not_found"}
        store.set_trust(peer_fp, "revoked", "user_revoked")
        abandoned, dropped_temps = [], 0
        for job in store.jobs_for_peer(peer_fp):
            if job["state"] in ("Completed", "Cancelled", "Failed", "AbandonedSecurity"):
                continue
            manifest = store.load_manifest(job["manifest_hash"])
            if job["role"] == "inbound" and manifest:
                try:
                    dest = Path(manifest["dest_dir"])
                    resolutions = {}
                    try:
                        resolutions = json.loads(job.get("state_detail") or "{}").get("resolution", {})
                    except Exception:
                        pass
                    from .transfer import effective_rel, TMP_SUFFIX
                    for fi, f in enumerate(manifest["files"]):
                        eff = effective_rel(f["rel_path"], resolutions.get(str(fi)), peer_fp)
                        tmp = dest / (eff + TMP_SUFFIX)
                        try:
                            tmp.unlink()
                            dropped_temps += 1
                        except OSError:
                            pass
                except (OSError, ValueError, KeyError):
                    pass
            store.update_job(job["job_id"], state="AbandonedSecurity",
                             reason="peer_revoked")
            store.notify(job["job_id"], "security",
                         "Device trust revoked. Its pending transfer was abandoned securely.")
            store.secure_drop_job_rows(job["job_id"], job["manifest_hash"])
            store.log_event(job["job_id"], "abandoned_security_revocation", "")
            abandoned.append(job["job_id"])
        store.wal_checkpoint_truncate()
        return {"ok": True, "peer_fp": peer_fp, "jobs_abandoned": abandoned,
                "temp_files_deleted": dropped_temps}

    # ---------------------------------------------------------- send/resolve
    def _send(self, args: dict) -> dict:
        store = self.store
        peer_fp = args["peer_fp"]
        peer = store.get_peer(peer_fp)
        if peer is None:
            return {"ok": False, "error": "unknown_peer_needs_pairing"}
        if peer["trust_level"] == "revoked":
            return {"ok": False, "error": "peer_revoked"}
        if peer["trust_level"] not in ("trusted", "limited"):
            return {"ok": False, "error": "peer_not_trusted"}
        segment_size = int(store.get_setting("segment_size", "65536") or 65536)
        try:
            manifest = build_manifest(self.identity, args["paths"],
                                      args["dest_dir"], peer_fp, segment_size)
        except TransferError as exc:
            return {"ok": False, "error": str(exc)}
        policy = args.get("policy", "when_available")
        job = store.create_job(
            job_id=manifest["job_id"], role="outbound", peer_fp=peer_fp,
            peer_device_id=peer["device_id"], policy=policy,
            priority=args.get("priority", "normal"), manifest=manifest,
            segment_size=segment_size,
            manual_approved=0 if policy == "manual_approval" else 1)
        if policy == "manual_approval":
            store.update_job(job["job_id"], state="WaitingForApproval",
                             reason="manual_approval_required")
            job = store.get_job(job["job_id"])
        return {"ok": True, "job": self._job_view(job)}

    def _send_quick(self, args: dict) -> dict:
        """Send a quick text/link/json payload to a paired peer (F4)."""
        from .quick import send_quick_payload, MAX_QUICK_PAYLOAD
        store = self.store
        peer_fp = args["peer_fp"]
        content = args.get("content", "")
        qtype = args.get("qtype", "text")
        peer = store.get_peer(peer_fp)
        if peer is None:
            return {"ok": False, "error": "unknown_peer_needs_pairing"}
        if peer["trust_level"] == "revoked":
            return {"ok": False, "error": "peer_revoked"}
        if peer["trust_level"] not in ("trusted", "limited"):
            return {"ok": False, "error": "peer_not_trusted"}
        # Validate payload size
        payload_bytes = content.encode("utf-8")
        if len(payload_bytes) > MAX_QUICK_PAYLOAD:
            return {"ok": False, "error": f"payload exceeds {MAX_QUICK_PAYLOAD} bytes"}
        # Resolve address via discovery orchestrator
        result = self.orchestrator.resolve(peer_fp, job_id=None)
        if not result["ok"]:
            return {"ok": False, "error": "peer_unavailable",
                    "detail": result["attempts"][0]["result"] if result["attempts"] else "no route"}
        # Connect and do hello exchange (same as transfer)
        conn = None
        try:
            conn = self._connect_tls(result["addr"])
            # SEC-1: pin expected server fingerprint before any signed hello
            _expected_fp = set()
            if peer:
                for _k in ("cert_fp", "peer_fp"):
                    if peer.get(_k):
                        _expected_fp.add(peer[_k])
            if not _expected_fp:
                _expected_fp.add(peer_fp)
            reply = tx.client_hello(conn, self.identity, expected_fp=_expected_fp)
            if reply.get("type") == "hello_reject":
                why = reply.get("reason", "")
                return {"ok": False, "error": f"hello_rejected:{why}"}
            # Send quick payload
            reply = send_quick_payload(conn, content)
        except (OSError, ssl.SSLError, tx.ProtocolError) as exc:
            return {"ok": False, "error": f"transport_failed: {exc}"}
        finally:
            if conn is not None:
                conn.close()
        if reply.get("type") != "quick_ok":
            return {"ok": False, "error": f"peer_rejected: {reply.get('reason', reply.get('type'))}"}
        return {"ok": True, "peer_fp": peer_fp, "type": reply.get("qtype"), "saved_as": reply.get("saved_as")}

    def _resolve_conflict(self, args: dict) -> dict:
        store = self.store
        job = store.get_job(args["job_id"])
        if job is None:
            return {"ok": False, "error": "job_not_found"}
        choice = args.get("choice", "keep_both")
        if choice not in ("keep_both", "replace", "keep_existing"):
            return {"ok": False, "error": "invalid_choice"}
        file_idx = args.get("file_idx")
        if job["role"] == "inbound":
            out = self.receiver.resolve_conflict(job["job_id"], choice,
                                                 int(file_idx) if file_idx is not None else None)
            return {"ok": True, "resolution": out}
        # Outbound: the sender carries the user's decision into the next
        # session (receiver merges it before re-checking conflicts).
        detail = {}
        try:
            detail = json.loads(job.get("state_detail") or "{}")
        except Exception:
            detail = {}
        resolutions = detail.get("resolution", {})
        conflict_files = detail.get("conflict_files") or []
        manifest = store.load_manifest(job["manifest_hash"])
        targets = [int(file_idx)] if file_idx is not None else \
            [int(i) for i in conflict_files] or list(range(len(manifest["files"])))
        for fi in targets:
            resolutions[str(fi)] = choice
        store.update_job(job["job_id"], state="Queued", reason="conflict_resolved_by_user",
                         state_detail=json.dumps({"resolution": resolutions}),
                         next_attempt_at=time.time())
        store.log_event(job["job_id"], "conflict_resolved", f"choice={choice} files={targets}")
        if choice == "keep_existing":
            for fi in targets:
                for seg in manifest["files"][fi]["segments"]:
                    store.mark_chunk_verified(job["job_id"], fi, seg["idx"])
        return {"ok": True, "job": self._job_view(store.get_job(job["job_id"]))}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wasl-daemon")
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--tls-port", type=int, default=22001)
    ap.add_argument("--control-port", type=int, default=22002)
    ap.add_argument("--discovery-port", type=int, default=22003)
    ap.add_argument("--receive-root", default=None)
    ap.add_argument("--keystore-backend", default="auto", choices=["auto", "android", "dpapi", "libsecret", "file"])
    ap.add_argument("--simulation", action="store_true", default=True)
    args = ap.parse_args(argv)
    daemon = DeviceDaemon(args.data_dir, args.tls_port, args.control_port,
                          args.discovery_port, args.receive_root,
                          keystore_backend=args.keystore_backend,
                          simulation=args.simulation)
    daemon.start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        daemon.stop()


if __name__ == "__main__":
    main()
