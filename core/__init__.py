"""WASL shared core.

Emergency-heart batch (2026-12-15, user immediate order): the offline queue,
signed/encrypted manifest store, atomic BLAKE3 resumable transfer over
mutual-TLS TCP fallback, discovery orchestration with Zero-Cloud, and boot
recovery are implemented here and proven by OFF-1..OFF-10 tests against a
second simulated device on this host.

Not yet implemented (Phase 0 / later phases, shells only): QUIC/Iroh
transport (interface in core.transport), real mDNS/Wi-Fi Direct/BLE/
Bluetooth adapters, Sync Engine, Local Git Engine, Secure Vault UI,
platform apps. See docs/IMPLEMENTATION_STATUS.md for the honest matrix.
"""

__version__ = "0.1.0-emergency-heart"
