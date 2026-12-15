"""OFF-5 child: runs INSIDE `unshare -n` (no external route exists at all).

Proves: with no internet whatsoever, a transfer over the local segment
(loopback LAN inside the namespace) completes with BLAKE3 verified.
"""
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sim_harness import SimulatedPair, blake3_of  # noqa: E402


def main():
    # External reachability must really be absent in this namespace.
    try:
        socket.create_connection(("198.51.100.23", 443), timeout=3)
        print("FAIL: external address reachable inside netns")
        return 1
    except OSError as exc:
        print(f"external unreachable confirmed: {type(exc).__name__}")

    with SimulatedPair(None) as sim:
        sim.start_both().pair().configure_beacons()
        sim.set_segment_defaults(sim.a, sim.b, size=16384)
        sim.a.call("set_env", {"internet_reachable": "0"})
        sim.b.call("set_env", {"internet_reachable": "0"})
        sim.a.call("set_zero_cloud", {"enabled": True})
        sim.b.call("set_zero_cloud", {"enabled": True})
        src = sim.write_src("off5.bin", 131072, seed=5)
        job_id = sim.send(src)
        job = sim.a.wait_job(job_id, {"Completed"}, timeout=90)
        assert job["done_bytes"] == job["total_bytes"], job
        dest = sim.dest_dir() / "off5.bin"
        assert dest.is_file(), "destination file missing"
        assert blake3_of(src) == blake3_of(dest), "BLAKE3 mismatch"
        ui = sim.a.job(job_id)["ui"]
        print(f"OFF5 PASS job={job_id} ui={ui['label_en']}/{ui['label_ar']}")
        print(f"root={sim.root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
