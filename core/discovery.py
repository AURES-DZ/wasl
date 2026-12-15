"""Discovery Orchestrator (proposal §2, plan step 3).

Order: Cached Peer -> LAN -> Wi-Fi Direct -> BLE (init/short data) ->
Bluetooth fallback (small data only, separate from BLE per research
appendix) -> self-hosted Rendezvous -> user-owned Relay.

Zero-Cloud Mode disables Rendezvous/Relay and any global discovery
entirely: those providers return `disabled_zero_cloud` WITHOUT any
network attempt. Relay additionally obeys an explicit policy:
forbidden | self_only | ask (plan G-2/SUP-1).

On this Linux simulation host the LAN provider is a UDP beacon exchange
plus TCP probes to advertised/cached addresses; a real mDNS/DNS-SD
adapter replaces it on platforms (interface below) — the orchestrator
order, attempt tracing and fall-through semantics are the same.
Wi-Fi Direct / BLE / Bluetooth adapters are honest shells here: they
record `unavailable_no_adapter` and fall through, never fake success.
Every attempt is persisted (discovery_attempts + network_log) so the
UI/Network Center can show the sequence and its reasons (ب§11).
"""
from __future__ import annotations

import json
import socket
import threading
import time

PROVIDER_ORDER = ("cached", "lan", "wifi_direct", "ble", "bluetooth",
                  "rendezvous", "relay")


def _parse_addr(addr: str):
    host, port = addr.rsplit(":", 1)
    return host, int(port)


def _tcp_probe(store, addr: str, provider: str, timeout: float = 1.5) -> bool:
    host, port = _parse_addr(addr)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            pass
        store.log_network("out", host, port, provider, "connected")
        return True
    except OSError as exc:
        store.log_network("out", host, port, provider, f"failed:{exc.errno or 'timeout'}")
        return False


class DiscoveryOrchestrator:
    def __init__(self, store, identity):
        self.store = store
        self.identity = identity
        self._seen: dict[str, dict] = {}  # peer_fp -> {addr, at, info}
        self._lock = threading.Lock()

    # -- LAN beacon bookkeeping (fed by the daemon's UDP listener) --
    def note_beacon(self, info: dict, addr: str) -> None:
        with self._lock:
            self._seen[info["fingerprint"]] = {
                "addr": addr, "at": time.time(), "info": info}

    def fresh_addr(self, peer_fp: str, max_age: float = 15.0):
        with self._lock:
            item = self._seen.get(peer_fp)
        if item and (time.time() - item["at"]) < max_age:
            return item["addr"]
        return None

    # -- providers -------------------------------------------------
    def _provider_cached(self, peer, job_id):
        addr = peer.get("last_addr") if peer else None
        if not addr:
            return None, "no_cached_address"
        if _tcp_probe(self.store, addr, "cached"):
            return addr, "cached_address_reachable"
        return None, "cached_address_unreachable"

    def _provider_lan(self, peer, job_id):
        if peer is None:
            return None, "no_peer_record"
        fresh = self.fresh_addr(peer["peer_fp"])
        candidates = []
        if fresh:
            candidates.append(fresh)
        # Advertised addresses recorded at pairing live in last_addr too;
        # a fresh probe here re-checks reachability on the LAN segment.
        if peer.get("last_addr") and peer["last_addr"] not in candidates:
            candidates.append(peer["last_addr"])
        manual = self.store.get_setting(f"manual_addr:{peer['peer_fp']}")
        if manual and manual not in candidates:
            candidates.append(manual)
        if not candidates:
            return None, "no_lan_announcement"
        for addr in candidates:
            if _tcp_probe(self.store, addr, "lan"):
                return addr, "lan_reachable"
        return None, "lan_unreachable"

    def _unavailable(self, job_id, provider):
        return None, "unavailable_no_adapter_on_this_platform"

    def _provider_rendezvous(self, peer, job_id):
        if self.store.get_setting("zero_cloud", "1") == "1":
            return None, "disabled_zero_cloud"
        if self.store.get_setting("rendezvous_enabled", "0") != "1":
            return None, "disabled_not_enabled"
        addr = self.store.get_setting("rendezvous_addr")
        if not addr:
            return None, "not_configured"
        if _tcp_probe(self.store, addr, "rendezvous"):
            return addr, "rendezvous_reachable"
        return None, "rendezvous_unreachable"

    def _provider_relay(self, peer, job_id):
        if self.store.get_setting("zero_cloud", "1") == "1":
            return None, "disabled_zero_cloud"
        policy = self.store.get_setting("relay_policy", "forbidden")
        if policy == "forbidden":
            return None, "disabled_policy_forbidden"
        if self.store.get_setting("relay_enabled", "0") != "1":
            return None, "disabled_not_enabled"
        if policy == "ask":
            return None, "blocked_awaiting_user_approval"
        if policy == "self_only" and self.store.get_setting("relay_self_hosted", "0") != "1":
            return None, "blocked_not_self_hosted"
        addr = self.store.get_setting("relay_addr")
        if not addr:
            return None, "not_configured"
        if _tcp_probe(self.store, addr, "relay"):
            return addr, "relay_reachable"
        return None, "relay_unreachable"

    def resolve(self, peer_fp: str, job_id: str | None = None) -> dict:
        """Try providers in order; log every attempt; first success wins."""
        peer = self.store.get_peer(peer_fp)
        providers = {
            "cached": lambda: self._provider_cached(peer, job_id),
            "lan": lambda: self._provider_lan(peer, job_id),
            "wifi_direct": lambda: self._unavailable(job_id, "wifi_direct"),
            "ble": lambda: self._unavailable(job_id, "ble"),
            "bluetooth": lambda: self._unavailable(job_id, "bluetooth"),
            "rendezvous": lambda: self._provider_rendezvous(peer, job_id),
            "relay": lambda: self._provider_relay(peer, job_id),
        }
        attempts = []
        for name in PROVIDER_ORDER:
            addr, result = providers[name]()
            self.store.log_discovery(job_id, name, result, addr or "")
            attempts.append({"provider": name, "result": result, "addr": addr or ""})
            if addr:
                return {"ok": True, "addr": addr, "route": name, "attempts": attempts}
        return {"ok": False, "addr": "", "route": "", "attempts": attempts}


def run_beacon_sender(store, identity, tls_addr, discovery_port, targets, stop_evt):
    info = {"device_id": identity.device_id, "name": identity.name,
            "fingerprint": identity.fingerprint, "addr": tls_addr}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        while not stop_evt.is_set():
            payload = json.dumps({"type": "wasl-beacon", **info}).encode()
            current = targets() if callable(targets) else targets
            for host, port in current:
                try:
                    sock.sendto(payload, (host, int(port)))
                except OSError:
                    pass
            stop_evt.wait(0.7)
    finally:
        sock.close()


def run_beacon_listener(store, orchestrator, port, stop_evt):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("0.0.0.0", port))
    except OSError:
        return
    sock.settimeout(0.5)
    try:
        while not stop_evt.is_set():
            try:
                data, _ = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                msg = json.loads(data.decode())
            except Exception:
                continue
            if msg.get("type") != "wasl-beacon" or "fingerprint" not in msg:
                continue
            orchestrator.note_beacon(msg, msg.get("addr", ""))
            peer = store.get_peer(msg["fingerprint"])
            if peer and peer["trust_level"] in ("trusted", "limited") \
                    and not store.get_setting(f"manual_addr:{msg['fingerprint']}"):
                store.upsert_peer(msg["fingerprint"], msg["device_id"], msg["name"],
                                  peer["pubkey_b64"], peer["cert_fp"],
                                  last_addr=msg.get("addr"))
    finally:
        sock.close()


class MdnsAdapter:  # shell: real mDNS/DNS-SD on platform adapters (Phase 2)
    def browse(self):
        raise NotImplementedError("mDNS adapter is a platform shell in this batch")
