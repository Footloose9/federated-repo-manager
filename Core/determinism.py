"""Deterministic numeric derivations independent of process hash randomisation."""

import hashlib


def stable_unit_interval(*parts):
    """Map labelled parts to a stable float in [0, 1) using SHA-256."""
    payload = "|".join(str(p) for p in parts).encode("utf-8")
    digest = hashlib.sha256(payload).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)
