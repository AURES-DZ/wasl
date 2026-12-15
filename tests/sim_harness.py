"""Two-simulated-devices harness for WASL acceptance tests.

Each 'device' is a real core.daemon subprocess with its own data dir,
identity, SQLite store, ports and receive root -- a second simulated
device on this host (explicitly allowed by the batch order). Lifecycle
operations (kill/restart) act on real processes, which is what makes
OFF-1/OFF-3/OFF-4 evidence meaningful.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from core.cli import control_call  # noqa: E402
from core.identity import create_identity  # noqa: E402


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Device:
    def __init__(self, root: Path, name: str):
        self.root = Path(root)
        self.name = name
        self.data_dir = self.root / name
        self.receive_root = self.root / f"recv-{name}"
        self.tls_port = free_port()
        self.control_port = free_port()
        self.discovery_port = free_port()
        self.proc: subprocess.Popen | None = None
        self.log_path = self.root / f"{name}.daemon.log"
        self.fingerprint = None

    @property
    def ctl(self) -> str:
        return f"127.0.0.1:{self.control_port}"

    @property
    def tls_addr(self) -> str:
        return f"127.0.0.1:{self.tls_port}"

    def start(self, timeout: float = 20.0):
        if self.proc is not None and self.proc.poll() is None:
            raise RuntimeError(f"{self.name} already running")
        self.receive_root.mkdir(parents=True, exist_ok=True)
        log = open(self.log_path, "ab")
        self.proc = subprocess.Popen(
            [sys.executable, "-X", "faulthandler", "-m", "core.daemon",
             "--data-dir", str(self.data_dir), "--tls-port", str(self.tls_port),
             "--control-port", str(self.control_port),
             "--discovery-port", str(self.discovery_port),
             "--receive-root", str(self.receive_root)],
            cwd=str(REPO), stdout=log, stderr=subprocess.STDOUT)
        log.close()  # child holds its own dup; parent copy must not linger
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"daemon {self.name} exited early rc={self.proc.returncode} "
                    f"log tail: {self.log_path.read_text(errors='replace')[-2000:]}")
            try:
                r = self.call("ping")
                if r.get("ok"):
                    self.fingerprint = r["fingerprint"]
                    return self
            except Exception:
                pass
            time.sleep(0.15)
        raise RuntimeError(f"daemon {self.name} did not come up")

    def stop(self, kill: bool = False):
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGKILL if kill else signal.SIGTERM)
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        self.proc = None

    def restart(self, kill: bool = False):
        self.stop(kill=kill)
        time.sleep(0.3)
        return self.start()

    # control helpers -------------------------------------------------
    def call(self, cmd: str, args: dict | None = None) -> dict:
        return control_call(self.ctl, cmd, args or {})

    def status(self) -> dict:
        r = self.call("status")
        assert r.get("ok"), r
        return r

    def job(self, job_id: str) -> dict | None:
        for j in self.status()["jobs"]:
            if j["job_id"] == job_id:
                return j
        return None

    def wait_job(self, job_id: str, states, timeout: float = 60.0,
                 poll: float = 0.25) -> dict:
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            last = self.job(job_id)
            if last is not None and last["state"] in states:
                return last
            time.sleep(poll)
        raise AssertionError(
            f"job {job_id} on {self.name} never reached {states}; last={last}")

    def db(self, sql: str, params: tuple = ()) -> list[dict]:
        path = self.data_dir / "wasl.db"
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]
        finally:
            conn.close()


class SimulatedPair:
    """A (sender) + B (receiver) with temp root and pairing helpers."""

    def __init__(self, test):
        self.test = test
        self.root = Path(tempfile.mkdtemp(prefix="wasl-test-", dir="/tmp/opencode"))
        self.a = Device(self.root, "A")
        self.b = Device(self.root, "B")
        create_identity(self.a.data_dir, "DeviceA")
        create_identity(self.b.data_dir, "DeviceB")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        for d in (self.a, self.b):
            try:
                d.stop(kill=True)
            except Exception:
                pass

    def start_both(self):
        self.b.start()
        self.a.start()
        return self

    def pair(self):
        qr = self.a.call("make_qr", {"addrs": [self.a.tls_addr]})["qr"]
        r = self.b.call("pair_scan", {"qr_text": qr, "confirm": True})
        assert r.get("ok"), r
        for dev in (self.a, self.b):
            peer = [p for p in dev.status()["peers"]
                    if p["name"] != dev.name][0]
            assert peer["trust_level"] == "trusted", (dev.name, peer)
        return self

    def configure_beacons(self):
        # Direct loopback UDP beacons between the two simulated LAN
        # segments (each device listens on its own discovery port).
        self.a.call("set_beacon_targets",
                    {"targets": [["127.0.0.1", self.b.discovery_port]],
                     "lan_broadcast": "0"})
        self.b.call("set_beacon_targets",
                    {"targets": [["127.0.0.1", self.a.discovery_port]],
                     "lan_broadcast": "0"})
        return self

    def set_segment_defaults(self, a: Device, b: Device, size=16384, delay_ms=0):
        a.call("set_env", {"segment_size": str(size), "segment_delay_ms": str(delay_ms)})
        b.call("set_env", {"segment_size": str(size), "segment_delay_ms": str(delay_ms)})

    def write_src(self, name: str, size: int, seed: int = 7) -> Path:
        src_dir = self.root / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        path = src_dir / name
        block = bytes(((i * 31 + seed) & 0xFF) for i in range(4096))
        with open(path, "wb") as f:
            remaining = size
            while remaining > 0:
                chunk = block[:remaining] if remaining < len(block) else block
                f.write(chunk)
                remaining -= len(chunk)
        return path

    def send(self, src, dest_dir=None, policy="when_available", priority="normal"):
        r = self.a.call("send", {
            "peer_fp": self.b.fingerprint, "paths": [str(src)],
            "dest_dir": str(dest_dir or (self.b.receive_root / "incoming")),
            "policy": policy, "priority": priority})
        assert r.get("ok"), r
        return r["job"]["job_id"]

    def dest_dir(self, name="incoming") -> Path:
        return self.b.receive_root / name


def blake3_of(path) -> str:
    from core.blake3_impl import blake3_file
    return blake3_file(str(path))[0]


def dump_log_tail(device: Device, n=3000):
    try:
        return device.log_path.read_text(errors="replace")[-n:]
    except OSError:
        return "<no log>"
