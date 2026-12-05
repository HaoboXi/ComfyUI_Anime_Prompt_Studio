"""Stable field streams independent of Python's randomized hash()."""

import hashlib
import json
import secrets

from ..config import ENGINE_VERSION, MAX_SEED
from .schema import integer


def actual_seed(seed):
    integer(seed, "seed", -1)
    return secrets.randbelow(MAX_SEED + 1) if seed == -1 else seed


def draw(seed, field_id, counter=0, stream_id="candidate"):
    payload = json.dumps([ENGINE_VERSION, seed, field_id, counter, stream_id],
                         ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    # A SHA-derived integer also avoids changes to random.Random sampling methods.
    return (int.from_bytes(hashlib.sha256(payload).digest()[:8], "big") >> 11) / 2**53
