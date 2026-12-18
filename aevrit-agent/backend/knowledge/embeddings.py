"""Lightweight local semantic embedding & cosine similarity (zero VRAM, sub-millisecond).

Uses deterministic L2-normalized hashed subword (char 3/4-grams) + word unigram/bigram
projections into a compact 128-dimensional dense vector. Requires zero model downloads
and zero GPU memory, preserving RTX 3050 6GB VRAM for Hermes / local inference.
"""
import math
import re
import zlib

VECTOR_DIM = 128
_TOKEN_RE = re.compile(r"[a-z0-9_\+\#]{2,}")


def embed_text(text: str, dim: int = VECTOR_DIM) -> list[float]:
    """Compute a normalized dense feature vector for `text`."""
    vec = [0.0] * dim
    cleaned = (text or "").lower()
    words = _TOKEN_RE.findall(cleaned)
    if not words:
        return vec

    # Word unigrams (weight 1.5) and bigrams (weight 1.2)
    for i, w in enumerate(words):
        idx = zlib.crc32(f"w:{w}".encode("utf-8")) % dim
        sign = 1.0 if (zlib.crc32(f"s:{w}".encode("utf-8")) & 1) == 0 else -1.0
        vec[idx] += 1.5 * sign

        if i + 1 < len(words):
            bg = f"{w}_{words[i + 1]}"
            b_idx = zlib.crc32(f"b:{bg}".encode("utf-8")) % dim
            b_sign = 1.0 if (zlib.crc32(f"bs:{bg}".encode("utf-8")) & 1) == 0 else -1.0
            vec[b_idx] += 1.2 * b_sign

        # Character 3-grams and 4-grams for morphological/fuzzy matching
        if len(w) >= 3:
            for n in (3, 4):
                if len(w) >= n:
                    for j in range(len(w) - n + 1):
                        ng = w[j : j + n]
                        g_idx = zlib.crc32(f"g{n}:{ng}".encode("utf-8")) % dim
                        g_sign = 1.0 if (zlib.crc32(f"gs{n}:{ng}".encode("utf-8")) & 1) == 0 else -1.0
                        vec[g_idx] += 0.45 * g_sign

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        inv = 1.0 / norm
        vec = [round(v * inv, 6) for v in vec]
    return vec


def cosine_similarity(a: list[float] | None, b: list[float] | None) -> float:
    """Cosine similarity for two L2-normalized vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))
