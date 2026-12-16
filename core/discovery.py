"""Discovery Orchestrator (proposal §2, plan step 3).

Order: Cached Peer -> mDNS -> LAN -> Wi-Fi Direct -> BLE (init/short data) ->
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
import select
import socket
import struct
import threading
import time

PROVIDER_ORDER = ("cached", "mdns", "lan", "wifi_direct", "ble", "bluetooth",
                  "rendezvous", "relay")

# mDNS constants (RFC 6762/6763)
_MDNS_MCAST_V4 = "224.0.0.251"
_MDNS_MCAST_V6 = "ff02::fb"
_MDNS_PORT = 5353
_MDNS_MAX_PACKET = 1500
_MDNS_QUERY_TYPE_PTR = 12
_MDNS_QUERY_TYPE_SRV = 33
_MDNS_QUERY_TYPE_TXT = 16
_MDNS_QUERY_CLASS_IN = 1
_MDNS_FLAG_QUERY = 0x0000
_MDNS_FLAG_RESPONSE = 0x8000
_MDNS_FLAG_AA = 0x0400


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

    # ---- mDNS/DNS-SD provider (F2) ----
    def _provider_mdns(self, peer, job_id):
        """Query _wasl._tcp.local via mDNS multicast (RFC 6762/6763).
        Returns first matching peer with TXT fp/p/v or None with reason."""
        if self.store.get_setting("mdns_enabled", "1") != "1":
            return None, "disabled_setting"
        if self.store.get_setting("zero_cloud", "1") == "1":
            # mDNS is a local discovery mechanism, not external cloud,
            # but we keep it under zero_cloud for policy consistency
            pass
        timeout = float(self.store.get_setting("mdns_query_timeout_s", "2") or 2)
        if not (1 <= timeout <= 10):
            timeout = 2
        retry = int(self.store.get_setting("mdns_retry", "2") or 2)
        if not (0 <= retry <= 3):
            retry = 2

        # Build standard mDNS PTR query for _wasl._tcp.local
        query = self._build_mdns_query()
        responses = self._send_mdns_query(query, timeout, retry)
        for resp in responses:
            peer_info = self._parse_mdns_response(resp)
            if peer_info and self._peer_matches_target(peer_info, peer):
                # Verify TXT fields are allowed only (fp, p, v)
                if not self._validate_txt_fields(peer_info.get("txt", {})):
                    self.store.log_discovery(job_id, "mdns", "txt_invalid", peer_info.get("addr", ""))
                    continue
                return peer_info["addr"], "mdns_resolved"
        return None, "mdns_no_matching_peer"

    def _build_mdns_query(self) -> bytes:
        """Build standard DNS query for _wasl._tcp.local PTR."""
        import random
        tid = random.randint(0, 65535)
        flags = _MDNS_FLAG_QUERY
        qdcount = 1
        ancount = nscount = arcount = 0
        header = struct.pack(">HHHHHH", tid, flags, qdcount, ancount, nscount, arcount)
        # QNAME: _wasl._tcp.local (labels with length prefixes)
        qname = b"\x05_wasl\x04_tcp\x05local\x00"
        qtype = struct.pack(">H", _MDNS_QUERY_TYPE_PTR)
        qclass = struct.pack(">H", _MDNS_QUERY_CLASS_IN)
        return header + qname + qtype + qclass

    def _send_mdns_query(self, query: bytes, timeout: float, retry: int) -> list[bytes]:
        """Send mDNS query to multicast group(s), collect responses."""
        responses = []
        sockets = []
        try:
            # IPv4 socket
            s4 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s4.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s4.settimeout(timeout)
            ttl = struct.pack("@i", 255)
            s4.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, ttl)
            sockets.append((s4, (_MDNS_MCAST_V4, _MDNS_PORT)))

            # IPv6 socket (best effort)
            try:
                s6 = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
                s6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s6.settimeout(timeout)
                s6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_HOPS, 255)
                sockets.append((s6, (_MDNS_MCAST_V6, _MDNS_PORT)))
            except OSError:
                pass

            for attempt in range(retry + 1):
                for sock, (mcast_ip, mcast_port) in sockets:
                    try:
                        sock.sendto(query, (mcast_ip, mcast_port))
                    except OSError:
                        continue

                # Collect responses
                deadline = time.time() + timeout
                while time.time() < deadline:
                    ready = select.select([s for s, _ in sockets], [], [], 0.2)[0]
                    for sock in ready:
                        try:
                            data, _ = sock.recvfrom(_MDNS_MAX_PACKET)
                            if len(data) <= _MDNS_MAX_PACKET:
                                responses.append(data)
                        except OSError:
                            continue
                if responses:
                    break
        finally:
            for sock, _ in sockets:
                try:
                    sock.close()
                except OSError:
                    pass
        return responses

    def _parse_dns_name(self, data: bytes, offset: int) -> tuple[str, int] | tuple[None, int]:
        """Parse a DNS name with compression pointer support (RFC 1035).
        Returns (name, new_offset) or (None, offset) on malformed."""
        labels = []
        jumped = False
        original_offset = offset
        max_jumps = 10
        jumps = 0
        while True:
            if offset >= len(data):
                return None, offset
            length = data[offset]
            if length == 0:
                offset += 1
                break
            # Compression pointer (top two bits = 11)
            if (length & 0xC0) == 0xC0:
                if offset + 1 >= len(data):
                    return None, offset
                pointer = ((length & 0x3F) << 8) | data[offset + 1]
                if not jumped:
                    original_offset = offset + 2
                    jumped = True
                if jumps >= max_jumps:
                    return None, offset
                jumps += 1
                offset = pointer
                continue
            offset += 1
            if offset + length > len(data):
                return None, offset
            labels.append(data[offset:offset + length].decode("ascii", errors="ignore"))
            offset += length
        name = ".".join(labels)
        if not jumped:
            original_offset = offset
        return name, original_offset

    def _parse_mdns_response(self, data: bytes) -> dict | None:
        """Parse mDNS response packet for PTR+SRV+TXT records.
        Returns dict with addr, port, txt, fingerprint or None if malformed."""
        if len(data) < 12:
            return None
        try:
            tid, flags, qdcount, ancount, nscount, arcount = struct.unpack(">HHHHHH", data[:12])
        except struct.error:
            return None
        if not (flags & _MDNS_FLAG_RESPONSE):
            return None
        offset = 12
        # Skip questions
        for _ in range(qdcount):
            name, offset = self._parse_dns_name(data, offset)
            if name is None:
                return None
            offset += 4  # qtype, qclass
        # Parse answers
        peers = {}
        for _ in range(ancount + nscount + arcount):
            if offset >= len(data):
                break
            name, offset = self._parse_dns_name(data, offset)
            if name is None or offset + 10 > len(data):
                return None
            rtype, rclass, ttl, rdlength = struct.unpack(">HHIH", data[offset:offset+10])
            offset += 10
            if offset + rdlength > len(data):
                return None
            rdata = data[offset:offset + rdlength]
            offset += rdlength

            if name.endswith("._tcp.local") and rtype == _MDNS_QUERY_TYPE_PTR:
                # PTR record: target service instance name
                target, _ = self._parse_dns_name(rdata, 0)
                if target:
                    peers.setdefault(target, {})["ptr"] = name
            elif name.startswith("_wasl._tcp.local") and rtype == _MDNS_QUERY_TYPE_SRV:
                # SRV record: priority, weight, port, target
                if len(rdata) >= 6:
                    priority, weight, port = struct.unpack(">HHH", rdata[:6])
                    target, _ = self._parse_dns_name(rdata, 6)
                    if target:
                        peers.setdefault(target, {})["srv"] = {"port": port, "target": target}
            elif rtype == _MDNS_QUERY_TYPE_TXT:
                # TXT record: key=value strings
                txt_data = {}
                i = 0
                while i < len(rdata):
                    length = rdata[i]
                    if length == 0:
                        i += 1
                        continue
                    if i + 1 + length > len(rdata):
                        break
                    txt = rdata[i+1:i+1+length].decode("ascii", errors="ignore")
                    if "=" in txt:
                        k, v = txt.split("=", 1)
                        txt_data[k] = v
                    i += 1 + length
                # Find which service this TXT belongs to
                for peer_name, info in peers.items():
                    if "txt" not in info:
                        info["txt"] = txt_data
                        break

        # Build peer info from collected records
        for target, info in peers.items():
            if "srv" in info and "txt" in info:
                port = info["srv"]["port"]
                txt = info["txt"]
                fingerprint = txt.get("fp", "").lower()
                if fingerprint and len(fingerprint) == 64 and all(c in "0123456789abcdef" for c in fingerprint):
                    # Resolve target hostname to IP (best effort)
                    try:
                        addr = socket.gethostbyname(info["srv"]["target"])
                    except OSError:
                        addr = ""
                    return {
                        "addr": f"{addr}:{port}" if addr else f":{port}",
                        "port": port,
                        "fingerprint": fingerprint,
                        "txt": {k: txt.get(k) for k in ("fp", "p", "v") if k in txt},
                    }
        return None

    def _validate_txt_fields(self, txt: dict) -> bool:
        """Only allow fp, p, v in TXT. Drop any record with extra fields."""
        allowed = {"fp", "p", "v"}
        return all(k in allowed for k in txt.keys())

    def _peer_matches_target(self, peer_info: dict, target_peer: dict | None) -> bool:
        """If we have a specific target peer_fp, match it; else accept any."""
        if target_peer is None:
            return True
        return peer_info.get("fingerprint") == target_peer.get("peer_fp")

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
            "mdns": lambda: self._provider_mdns(peer, job_id),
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
