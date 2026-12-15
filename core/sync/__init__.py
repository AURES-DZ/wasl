"""Sync Engine shell (Phase 3). Not implemented in the emergency-heart batch.

Contract reserved from WASL_PROPOSAL_NOTES §8: folder rules
(Two-Way/One-Way/Backup Only/Send Changes Only), conflict policy
(Ask Me default / Keep Both / Prefer Source / Prefer Destination),
no silent overwrite. The transfer-level conflict gate in
core.transfer already preserves both copies for this engine to consume.
"""
