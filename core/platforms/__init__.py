"""Platform adapters shell (§9): Android / Windows / Linux / macOS, iOS later.

Each adapter owns only OS-specific duties: key storage in the OS
keystore/TPM, radio APIs (Wi-Fi Direct, BLE, Nearby), background
execution limits, and file-system grants. Shared logic stays in the
core modules. A platform that is not implemented reports that plainly
instead of pretending (see per-platform README files).
"""
