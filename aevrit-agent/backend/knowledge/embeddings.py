"""AEVRIT CORTEX Embeddings — Local transformer embeddings (BAAI/bge-small-en-v1.5) with hashed fallback.

Primary: 384-dim CPU-friendly ONNX `BAAI/bge-small-en-v1.5` via fastembed (0 MB GPU VRAM).
Fallback: 128-dim deterministic hashed subword/word projection (`hashed-subword-128d`) when
explicitly requested or if fastembed cannot initialize.
"""
import math
import re
import threading
import zlib

TRANSFORMER_MODEL_NAME = "BAAI/bge-small-en-v1.5"
HASHED_MODEL_NAME = "hashed-subword-128d"
VECTOR_DIM = 128

_TOKEN_RE = re.compile(r"[a-z0-9_\+\#]{2,}")
_MODEL_LOCK = threading.Lock()
_CACHED_MODEL = None
_MODEL_LOAD_FAILED = False


def _get_transformer_model():
    global _CACHED_MODEL, _MODEL_LOAD_FAILED
    if _CACHED_MODEL is not None:
        return _CACHED_MODEL
    if _MODEL_LOAD_FAILED:
        return None
    with _MODEL_LOCK:
        if _CACHED_MODEL is not None:
            return _CACHED_MODEL
        if _MODEL_LOAD_FAILED:
            return None
        try:
            from fastembed import TextEmbedding

            _CACHED_MODEL = TextEmbedding(model_name=TRANSFORMER_MODEL_NAME)
            return _CACHED_MODEL
        except Exception:
            _MODEL_LOAD_FAILED = True
            return None


def embed_hashed(text: str, dim: int = VECTOR_DIM) -> list[float]:
    """Deterministic L2-normalized hashed feature projection (fallback / lexical-morphological)."""
    vec = [0.0] * dim
    cleaned = (text or "").lower()
    words = _TOKEN_RE.findall(cleaned)
    if not words:
        return vec

    for i, w in enumerate(words):
        idx = zlib.crc32(f"w:{w}".encode("utf-8")) % dim
        sign = 1.0 if (zlib.crc32(f"s:{w}".encode("utf-8")) & 1) == 0 else -1.0
        vec[idx] += 1.5 * sign

        if i + 1 < len(words):
            bg = f"{w}_{words[i + 1]}"
            b_idx = zlib.crc32(f"b:{bg}".encode("utf-8")) % dim
            b_sign = 1.0 if (zlib.crc32(f"bs:{bg}".encode("utf-8")) & 1) == 0 else -1.0
            vec[b_idx] += 1.2 * b_sign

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


def embed_text_with_model(text: str, mode: str = "auto") -> tuple[list[float], str]:
    """Return (embedding_vector, model_name). Uses BGE-small unless mode='hashed' or unavailable."""
    if mode != "hashed":
        model = _get_transformer_model()
        if model is not None:
            vec = list(next(model.embed([text or ""])))
            return [round(float(x), 6) for x in vec], TRANSFORMER_MODEL_NAME
    return embed_hashed(text), HASHED_MODEL_NAME


def embed_batch(texts: list[str], mode: str = "auto") -> tuple[list[list[float]], str]:
    """Batch embed texts for fast document ingestion."""
    if not texts:
        return [], TRANSFORMER_MODEL_NAME
    if mode != "hashed":
        model = _get_transformer_model()
        if model is not None:
            vecs = [[round(float(x), 6) for x in v] for v in model.embed(texts)]
            return vecs, TRANSFORMER_MODEL_NAME
    return [embed_hashed(t) for t in texts], HASHED_MODEL_NAME


def embed_text(text: str) -> list[float]:
    vec, _ = embed_text_with_model(text, mode="auto")
    return vec


def cosine_similarity(a: list[float] | None, b: list[float] | None) -> float:
    """Cosine similarity for two L2-normalized vectors of matching dimension."""
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))
