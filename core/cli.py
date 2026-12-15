"""WASL command line: device init, daemon launch, local-control client.

Run from the repository root, e.g.:
  python3 -m core.cli init --data-dir devices-sim/a --name "Laptop"
  python3 -m core.cli daemon --data-dir devices-sim/a --tls-port 22011 \
      --control-port 22012 --discovery-port 22013
  python3 -m core.cli --control 127.0.0.1:22012 status
"""
from __future__ import annotations

import argparse
import json
import socket
import sys
from pathlib import Path


def control_call(control: str, cmd: str, args: dict) -> dict:
    host, port = control.rsplit(":", 1)
    with socket.create_connection((host, int(port)), timeout=30) as sock:
        sock.sendall((json.dumps({"cmd": cmd, "args": args}) + "\n").encode())
        data = b""
        while not data.endswith(b"\n"):
            chunk = sock.recv(65536)
            if not chunk:
                break
            data += chunk
    return json.loads(data.decode())


def _emit(resp: dict) -> int:
    print(json.dumps(resp, ensure_ascii=False, indent=2))
    return 0 if resp.get("ok", True) else 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="wasl")
    ap.add_argument("--control", default="127.0.0.1:22002",
                    help="loopback control address of a running daemon")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init")
    p.add_argument("--data-dir", required=True)
    p.add_argument("--name", required=True)

    p = sub.add_parser("daemon")
    p.add_argument("--data-dir", required=True)
    p.add_argument("--tls-port", type=int, default=22001)
    p.add_argument("--control-port", type=int, default=22002)
    p.add_argument("--discovery-port", type=int, default=22003)
    p.add_argument("--receive-root", default=None)

    sub.add_parser("status")
    sub.add_parser("peers")
    sub.add_parser("notifications")

    p = sub.add_parser("make-qr")
    p.add_argument("--addr", default=None)
    p.add_argument("--ttl", type=int, default=600)

    p = sub.add_parser("pair-scan")
    p.add_argument("--qr-file", default=None)
    p.add_argument("--qr-text", default=None)
    p.add_argument("--decline", action="store_true")

    p = sub.add_parser("revoke")
    p.add_argument("--peer-fp", required=True)

    p = sub.add_parser("send")
    p.add_argument("--peer-fp", required=True)
    p.add_argument("--path", action="append", required=True, dest="paths")
    p.add_argument("--dest-dir", required=True)
    p.add_argument("--policy", default="when_available")
    p.add_argument("--priority", default="normal")

    p = sub.add_parser("job")
    p.add_argument("--job-id", required=True)

    p = sub.add_parser("approve")
    p.add_argument("--job-id", required=True)

    p = sub.add_parser("pause")
    p.add_argument("--job-id", required=True)

    p = sub.add_parser("resume")
    p.add_argument("--job-id", required=True)

    p = sub.add_parser("resolve-conflict")
    p.add_argument("--job-id", required=True)
    p.add_argument("--choice", choices=["keep_both", "replace", "keep_existing"],
                   default="keep_both")
    p.add_argument("--file-idx", type=int, default=None)

    p = sub.add_parser("set-env")
    p.add_argument("--network-kind", dest="network_kind", default=None)
    p.add_argument("--charging", default=None)
    p.add_argument("--night-start", dest="night_start", default=None)
    p.add_argument("--night-end", dest="night_end", default=None)

    p = sub.add_parser("set-zero-cloud")
    p.add_argument("--enabled", choices=["on", "off"], default="on")

    p = sub.add_parser("set-measure-candidate")
    p.add_argument("--value", required=True,
                   choices=["off", "mtls-tcp", "quinn", "iroh"])

    p = sub.add_parser("measure-record")
    p.add_argument("--record-file", required=True)

    p = sub.add_parser("set-diagnostics")
    p.add_argument("--tool", required=True, choices=["transfer", "sync", "git"])
    p.add_argument("--on", dest="enabled", action="store_true")
    p.add_argument("--off", dest="enabled", action="store_false")

    p = sub.add_parser("set-telemetry")
    p.add_argument("--addr", default=None)
    p.add_argument("--policy", default=None,
                   choices=["when_available", "wifi_only", "charging_only"])
    p.add_argument("--ttl-hours", dest="ttl_hours", default=None)
    p.add_argument("--window-hours", dest="window_hours", default=None)
    p.add_argument("--interval-hours", dest="interval_hours", default=None)

    sub.add_parser("telemetry-export-now")

    p = sub.add_parser("set-relay")
    p.add_argument("--policy", default=None)
    p.add_argument("--rendezvous-enabled", dest="rendezvous_enabled", default=None)
    p.add_argument("--rendezvous-addr", dest="rendezvous_addr", default=None)
    p.add_argument("--relay-enabled", dest="relay_enabled", default=None)
    p.add_argument("--relay-addr", dest="relay_addr", default=None)
    p.add_argument("--relay-self-hosted", dest="relay_self_hosted", default=None)

    p = sub.add_parser("set-peer-addr")
    p.add_argument("--peer-fp", required=True)
    p.add_argument("--addr", required=True)

    p = sub.add_parser("network-log")
    p.add_argument("--limit", type=int, default=200)

    p = sub.add_parser("discovery-log")
    p.add_argument("--job-id", required=True)

    args = ap.parse_args(argv)

    if args.command == "init":
        from .identity import create_identity
        ident = create_identity(args.data_dir, args.name)
        return _emit({"ok": True, "device_id": ident.device_id, "name": ident.name,
                      "fingerprint": ident.fingerprint, "data_dir": str(args.data_dir)})
    if args.command == "daemon":
        from .daemon import main as daemon_main
        daemon_main(["--data-dir", args.data_dir, "--tls-port", str(args.tls_port),
                     "--control-port", str(args.control_port),
                     "--discovery-port", str(args.discovery_port)] +
                    (["--receive-root", args.receive_root] if args.receive_root else []))
        return 0

    cmd_map = {
        "status": ("status", {}),
        "peers": ("peers", {}),
        "notifications": ("notifications", {}),
        "job": ("job", {"job_id": args.job_id}),
        "approve": ("approve", {"job_id": args.job_id}),
        "pause": ("pause", {"job_id": args.job_id}),
        "resume": ("resume", {"job_id": args.job_id}),
        "network-log": ("network_log", {"limit": args.limit}),
        "discovery-log": ("discovery_log", {"job_id": args.job_id}),
    }
    if args.command in cmd_map:
        cmd, payload = cmd_map[args.command]
        return _emit(control_call(args.control, cmd, payload))
    if args.command == "make-qr":
        payload = {"addrs": [args.addr]} if args.addr else {}
        payload["ttl"] = args.ttl
        return _emit(control_call(args.control, "make_qr", payload))
    if args.command == "pair-scan":
        qr_text = args.qr_text
        if args.qr_file:
            qr_text = Path(args.qr_file).read_text(encoding="utf-8").strip()
        if not qr_text:
            print(json.dumps({"ok": False, "error": "qr_text_or_file_required"}))
            return 2
        return _emit(control_call(args.control, "pair_scan",
                                  {"qr_text": qr_text, "confirm": not args.decline}))
    if args.command == "revoke":
        return _emit(control_call(args.control, "revoke", {"peer_fp": args.peer_fp}))
    if args.command == "send":
        return _emit(control_call(args.control, "send", {
            "peer_fp": args.peer_fp, "paths": args.paths, "dest_dir": args.dest_dir,
            "policy": args.policy, "priority": args.priority}))
    if args.command == "resolve-conflict":
        payload = {"job_id": args.job_id, "choice": args.choice}
        if args.file_idx is not None:
            payload["file_idx"] = args.file_idx
        return _emit(control_call(args.control, "resolve_conflict", payload))
    if args.command == "set-env":
        payload = {k: v for k, v in {
            "network_kind": args.network_kind, "charging": args.charging,
            "night_start": args.night_start, "night_end": args.night_end}.items()
            if v is not None}
        return _emit(control_call(args.control, "set_env", payload))
    if args.command == "set-zero-cloud":
        return _emit(control_call(args.control, "set_zero_cloud",
                                  {"enabled": args.enabled == "on"}))
    if args.command == "set-measure-candidate":
        return _emit(control_call(args.control, "set_measure_candidate",
                                  {"value": args.value}))
    if args.command == "set-diagnostics":
        return _emit(control_call(args.control, "set_diagnostics",
                                  {"tool": args.tool, "value": args.enabled}))
    if args.command == "set-telemetry":
        payload = {k: v for k, v in {
            "addr": args.addr, "policy": args.policy, "ttl_hours": args.ttl_hours,
            "window_hours": args.window_hours,
            "interval_hours": args.interval_hours}.items() if v is not None}
        return _emit(control_call(args.control, "set_telemetry", payload))
    if args.command == "telemetry-export-now":
        return _emit(control_call(args.control, "telemetry_export_now", {}))
    if args.command == "measure-record":
        record = json.loads(Path(args.record_file).read_text(encoding="utf-8"))
        return _emit(control_call(args.control, "measure_record",
                                  {"record": record}))
    if args.command == "set-relay":
        payload = {k: v for k, v in {
            "relay_policy": args.policy,
            "rendezvous_enabled": args.rendezvous_enabled,
            "rendezvous_addr": args.rendezvous_addr,
            "relay_enabled": args.relay_enabled,
            "relay_addr": args.relay_addr,
            "relay_self_hosted": args.relay_self_hosted}.items() if v is not None}
        return _emit(control_call(args.control, "set_relay", payload))
    if args.command == "set-peer-addr":
        return _emit(control_call(args.control, "set_peer_addr",
                                  {"peer_fp": args.peer_fp, "addr": args.addr}))
    return 2


if __name__ == "__main__":
    sys.exit(main())
