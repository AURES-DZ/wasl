"""Secure Vault shell (Phase 5). Not implemented in this batch.

Reserved contract (proposal §10, plan G-3): vault keys live in the OS
keystore/TPM, vault file names/paths are encrypted fields, a vault
unlock key is never sent to another device automatically. The
emergency batch only encrypts on-disk job manifests (core.store);
it is not a vault.
"""
