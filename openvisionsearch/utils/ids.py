"""Identifier helpers.

Catalogue ids are derived from the source's own identifiers, so replaying a
sync produces the same rows instead of duplicates. Event ids are random.
"""

from __future__ import annotations

import hashlib
import secrets

STABLE_ID_HEX_LENGTH = 24


def stable_id(prefix: str, *parts: str) -> str:
    """Deterministic id from ``parts``, e.g. ``prod_<hash>``."""
    digest = hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()
    return f"{prefix}_{digest[:STABLE_ID_HEX_LENGTH]}"


def random_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(12)}"
