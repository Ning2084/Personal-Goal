from __future__ import annotations

import hashlib
import math
import re
from typing import Sequence

from goalos.config import settings

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_\u4e00-\u9fff]+")


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text or "") if t]


def embed_text(text: str, dims: int | None = None) -> list[float]:
    """Deterministic hashing embedder (no external model required for harness demos)."""
    d = dims or settings.embedding_dims
    vec = [0.0] * d
    toks = tokenize(text)
    if not toks:
        return vec
    for tok in toks:
        h = int(hashlib.sha256(tok.encode("utf-8")).hexdigest(), 16)
        idx = h % d
        sign = 1.0 if (h >> 8) % 2 == 0 else -1.0
        vec[idx] += sign
    # L2 normalize
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return float(sum(x * y for x, y in zip(a, b)))
