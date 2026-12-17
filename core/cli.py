"""WASL command line: device init, daemon launch, local-control client.

Run from the repository root, e.g.:
  python3 -m core.cli init --data-dir devices-sim/a --name "Laptop"
  python3 -m core.cli daemon --data-dir devices-sim/a --tls-port 22011 \
      --control-port 22012 --discovery-port 22013
  python3 -m core.cli --control 127.0.0.1:22002 status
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
    ap = argparse.ArgumentParser(
        prog="wasl",
        description="WASL (وَصْل) — Local-first secure device transfer/sync",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Command groups:\n"
            "  Device setup:   init, daemon\n"
            "  Status/query:   status, peers, notifications, job, network-log, discovery-log\n"
            "  Pairing:        make-qr, pair-scan, revoke\n"
            "  Transfer:       send, approve, pause, resume, resolve-conflict, set-peer-addr\n"
            "  Environment:    set-env, set-zero-cloud, set-relay\n"
            "  Telemetry:      set-telemetry, telemetry-export-now, set-diagnostics\n"
            "  Measurement:    set-measure-candidate, measure-record\n"
        ),
    )
    ap.add_argument("--control", default="127.0.0.1:22002",
                    help="loopback control address of a running daemon")
    sub = ap.add_subparsers(dest="command", required=True, metavar="COMMAND")

    # Device setup
    p = sub.add_parser("init", help="Create a new device identity (keys + self-signed cert)")
    p.add_argument("--data-dir", required=True, help="Directory to store device data")
    p.add_argument("--name", required=True, help="Human-readable device name")
    p.add_argument("--keystore-backend", default="auto", choices=["auto", "android", "dpapi", "libsecret", "file"],
                   help="Keystore backend (default: auto)")
    p.add_argument("--simulation", action="store_true", default=True, help="Run in simulation mode (default: on)")
    p.add_argument("--no-simulation", action="store_false", dest="simulation", help="Disable simulation mode")

    p = sub.add_parser("daemon", help="Start the WASL daemon (transfer + discovery + telemetry)")
    p.add_argument("--data-dir", required=True, help="Device data directory")
    p.add_argument("--tls-port", type=int, default=22001, help="TLS listener port (default: 22001)")
    p.add_argument("--control-port", type=int, default=22002, help="Local control port (default: 22002)")
    p.add_argument("--discovery-port", type=int, default=22003, help="Discovery UDP port (default: 22003)")
    p.add_argument("--receive-root", default=None, help="Root directory for received files")
    p.add_argument("--keystore-backend", default="auto", choices=["auto", "android", "dpapi", "libsecret", "file"],
                   help="Keystore backend (default: auto)")
    p.add_argument("--simulation", action="store_true", default=True, help="Run in simulation mode (default: on)")
    p.add_argument("--no-simulation", action="store_false", dest="simulation", help="Disable simulation mode")

    # Status/query
    sub.add_parser("status", help="Show daemon status (device, peers, jobs, telemetry, relay)")
    sub.add_parser("peers", help="List paired peers with trust levels and last-seen")
    sub.add_parser("notifications", help="List unread notifications")

    p = sub.add_parser("job", help="Show detailed job status by ID")
    p.add_argument("--job-id", required=True, help="Job ID to inspect")

    p = sub.add_parser("network-log", help="Show recent network events (connects, disconnects, errors)")
    p.add_argument("--limit", type=int, default=200, help="Max events to show (default: 200)")

    p = sub.add_parser("discovery-log", help="Show discovery events for a specific job")
    p.add_argument("--job-id", required=True, help="Job ID to show discovery log for")

    # Pairing
    p = sub.add_parser("make-qr", help="Generate a QR pairing payload")
    p.add_argument("--addr", default=None, help="Override address (default: daemon TLS address)")
    p.add_argument("--ttl", type=int, default=600, help="TTL in seconds (default: 600)")

    p = sub.add_parser("pair-scan", help="Scan a QR code to pair with a peer")
    p.add_argument("--qr-file", default=None, help="Path to file containing QR text")
    p.add_argument("--qr-text", default=None, help="QR text directly (mutually exclusive with --qr-file)")
    p.add_argument("--decline", action="store_true", help="Decline the pairing instead of accepting")

    p = sub.add_parser("revoke", help="Revoke trust for a peer (blocks future transfers)")
    p.add_argument("--peer-fp", required=True, help="Peer fingerprint (64 hex chars)")

    # Transfer
    p = sub.add_parser("send", help="Queue a new outbound transfer job")
    p.add_argument("--peer-fp", required=True, help="Target peer fingerprint (64 hex chars)")
    p.add_argument("--path", action="append", required=True, dest="paths",
                   help="File or directory path(s) to send (repeat for multiple)")
    p.add_argument("--dest-dir", required=True, help="Destination directory on peer")
    p.add_argument("--policy", default="when_available",
                   choices=["immediately", "when_available", "wifi_only", "charging_only", "night_sync", "manual_approval"],
                   help="Scheduling policy (default: when_available)")
    p.add_argument("--priority", default="normal", choices=["low", "normal", "high"],
                   help="Job priority (default: normal)")

    p = sub.add_parser("approve", help="Approve a pending manual-approval job")
    p.add_argument("--job-id", required=True, help="Job ID to approve")

    p = sub.add_parser("pause", help="Request pause of a running/queued job (stops at segment boundary)")
    p.add_argument("--job-id", required=True, help="Job ID to pause")

    p = sub.add_parser("resume", help="Resume a paused job")
    p.add_argument("--job-id", required=True, help="Job ID to resume")

    p = sub.add_parser("resolve-conflict", help="Resolve a file conflict on receiver side")
    p.add_argument("--job-id", required=True, help="Job ID with conflict")
    p.add_argument("--choice", choices=["keep_both", "replace", "keep_existing"], default="keep_both",
                   help="Conflict resolution: keep_both (default), replace, or keep_existing")
    p.add_argument("--file-idx", type=int, default=None, help="Specific file index (default: all conflicts)")

    p = sub.add_parser("set-peer-addr", help="Manually set/update a peer's address (bypasses discovery)")
    p.add_argument("--peer-fp", required=True, help="Peer fingerprint (64 hex chars)")
    p.add_argument("--addr", required=True, help="Address in host:port format")

    # Quick payload (F4)
    p = sub.add_parser("send-text", help="Send a quick text snippet to a paired peer (<=1KB)")
    p.add_argument("--peer-fp", required=True, help="Target peer fingerprint (64 hex chars)")
    p.add_argument("text", help="Text content to send")

    p = sub.add_parser("send-link", help="Send a quick link/URL to a paired peer (<=1KB)")
    p.add_argument("--peer-fp", required=True, help="Target peer fingerprint (64 hex chars)")
    p.add_argument("url", help="URL to send (http/https)")

    p = sub.add_parser("send-json", help="Send a quick JSON payload to a paired peer (<=1KB)")
    p.add_argument("--peer-fp", required=True, help="Target peer fingerprint (64 hex chars)")
    p.add_argument("json_text", help="JSON string to send")

    # Environment
    p = sub.add_parser("set-env", help="Set environment conditions for scheduling (network, charging, night window)")
    p.add_argument("--network-kind", dest="network_kind", default=None,
                   help="Network kind: wifi, ethernet, metered, vpn, unknown")
    p.add_argument("--charging", default=None, choices=["true", "false"],
                   help="Whether device is charging (true/false)")
    p.add_argument("--night-start", dest="night_start", default=None,
                   help="Night window start HH:MM (e.g., 22:00)")
    p.add_argument("--night-end", dest="night_end", default=None,
                   help="Night window end HH:MM (e.g., 06:00)")

    p = sub.add_parser("set-zero-cloud", help="Enable/disable Zero-Cloud mode (default: on)")
    p.add_argument("--enabled", choices=["on", "off"], default="on",
                   help="Zero-Cloud: only LAN/direct peers, no rendezvous/relay")

    p = sub.add_parser("set-relay", help="Configure relay/rendezvous settings")
    p.add_argument("--policy", default=None, choices=["forbidden", "allow", "prefer"],
                   help="Relay policy: forbidden (default), allow, prefer")
    p.add_argument("--rendezvous-enabled", dest="rendezvous_enabled", default=None, choices=["true", "false"],
                   help="Enable rendezvous discovery")
    p.add_argument("--rendezvous-addr", dest="rendezvous_addr", default=None,
                   help="Rendezvous server address (host:port)")
    p.add_argument("--relay-enabled", dest="relay_enabled", default=None, choices=["true", "false"],
                   help="Enable relay transport")
    p.add_argument("--relay-addr", dest="relay_addr", default=None,
                   help="Relay server address (host:port)")
    p.add_argument("--relay-self-hosted", dest="relay_self_hosted", default=None, choices=["true", "false"],
                   help="Whether relay is self-hosted")

    # Telemetry
    p = sub.add_parser("set-telemetry", help="Configure telemetry export (aggregated, encrypted, low-priority)")
    p.add_argument("--addr", default=None, help="Telemetry collector address (host:port)")
    p.add_argument("--policy", default=None,
                   choices=["when_available", "wifi_only", "charging_only"],
                   help="Export scheduling policy (default: when_available)")
    p.add_argument("--ttl-hours", dest="ttl_hours", default=None, type=int,
                   help="Job TTL in hours (>=0)")
    p.add_argument("--window-hours", dest="window_hours", default=None, type=int,
                   help="Export window in hours (>=0)")
    p.add_argument("--interval-hours", dest="interval_hours", default=None, type=int,
                   help="Export interval in hours (>=0)")

    sub.add_parser("telemetry-export-now", help="Trigger immediate telemetry export (bypasses scheduling)")

    p = sub.add_parser("set-diagnostics", help="Enable/disable per-tool diagnostics (transfer/sync/git)")
    p.add_argument("--tool", required=True, choices=["transfer", "sync", "git"])
    p.add_argument("--on", dest="enabled", action="store_true", help="Enable diagnostics for tool")
    p.add_argument("--off", dest="enabled", action="store_false", help="Disable diagnostics for tool")

    # Measurement
    p = sub.add_parser("set-measure-candidate", help="Set transport candidate for measurement (default: off)")
    p.add_argument("--value", required=True, choices=["off", "mtls-tcp", "quinn", "iroh"],
                   help="Candidate: off (default), mtls-tcp, quinn, iroh")

    p = sub.add_parser("measure-record", help="Submit a P2-A measurement record (validated & sanitized)")
    p.add_argument("--record-file", required=True, help="Path to JSON file with measurement record")

    # Measure run (for P2-A automation)
    measure_sub = sub.add_parser("measure", help="Measurement commands")
    measure_sub_sub = measure_sub.add_subparsers(dest="measure_cmd", required=True)
    p = measure_sub_sub.add_parser("run", help="Run a single measurement scenario")
    p.add_argument("--cell", required=True, help="Cell ID (e.g., LAB-AND-01)")
    p.add_argument("--scenario", required=True, choices=["M3", "M1", "M2", "M4"])
    p.add_argument("--run", required=True, type=int, choices=[1, 2, 3])
    p.add_argument("--candidate", required=True, choices=["mtls-tcp", "quinn", "iroh"])
    p.add_argument("--simulation", action="store_true", help="Run in SIMULATION mode")

    args = ap.parse_args(argv)

    if args.command == "init":
        from .identity import create_identity
        ident = create_identity(args.data_dir, args.name, args.keystore_backend, args.simulation)
        return _emit({"ok": True, "device_id": ident.device_id, "name": ident.name,
                      "fingerprint": ident.fingerprint, "data_dir": str(args.data_dir)})
    if args.command == "daemon":
        from .daemon import main as daemon_main
        daemon_main(["--data-dir", args.data_dir, "--tls-port", str(args.tls_port),
                     "--control-port", str(args.control_port),
                     "--discovery-port", str(args.discovery_port)] +
                    (["--receive-root", args.receive_root] if args.receive_root else []) +
                    ["--keystore-backend", args.keystore_backend] +
                    (["--simulation"] if args.simulation else ["--no-simulation"]))
        return 0

    # Handle commands that don't need job_id first (to avoid AttributeError)
    if args.command == "send-text":
        return _emit(control_call(args.control, "send_quick", {
            "peer_fp": args.peer_fp, "content": args.text, "qtype": "text"}))
    if args.command == "send-link":
        return _emit(control_call(args.control, "send_quick", {
            "peer_fp": args.peer_fp, "content": args.url, "qtype": "link"}))
    if args.command == "send-json":
        # Validate it's valid JSON before sending
        try:
            json.loads(args.json_text)
        except json.JSONDecodeError as exc:
            return _emit({"ok": False, "error": f"invalid_json: {exc}"})
        return _emit(control_call(args.control, "send_quick", {
            "peer_fp": args.peer_fp, "content": args.json_text, "qtype": "json"}))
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

    # Commands that require job_id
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
        "resolve-conflict": ("resolve_conflict", {"job_id": args.job_id}),
    }
    if args.command in cmd_map:
        cmd, payload = cmd_map[args.command]
        if args.command == "resolve-conflict":
            payload = {"job_id": args.job_id, "choice": args.choice}
            if args.file_idx is not None:
                payload["file_idx"] = args.file_idx
        return _emit(control_call(args.control, cmd, payload))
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
    if args.command == "measure":
        if args.measure_cmd == "run":
            return _emit(control_call(args.control, "measure_run", {
                "cell": args.cell,
                "scenario": args.scenario,
                "run": args.run,
                "candidate": args.candidate,
                "simulation": args.simulation
            }))
    return 2


if __name__ == "__main__":
    sys.exit(main())