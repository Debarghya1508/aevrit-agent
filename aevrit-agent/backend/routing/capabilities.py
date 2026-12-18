"""AEVRIT INFERENCE — Provider Capability Registry & Local Model Benchmarker (Phase 25)."""
import time
from typing import Any

import httpx

SAFE_VRAM_BUDGET_GB = 5.0  # RTX 3050 6GB minus ~1GB OS/UI headroom

CAPABILITY_REGISTRY: dict[str, dict[str, Any]] = {
    "deterministic_code": {
        "provider": "deterministic_code",
        "privacy_tier": "local_only",
        "supports_tools": False,
        "supports_structured_json": True,
        "max_context_tokens": 1_000_000,
        "est_vram_gb": 0.0,
        "fits_rtx3050_6gb": True,
    },
    "gemini-3.5-flash-lite": {
        "provider": "gemini",
        "privacy_tier": "cloud",
        "supports_tools": True,
        "supports_structured_json": True,
        "max_context_tokens": 1_000_000,
        "est_vram_gb": 0.0,
        "fits_rtx3050_6gb": True,
    },
    "qwen2.5:3b-instruct-q4_K_M": {
        "provider": "ollama",
        "privacy_tier": "local_only",
        "supports_tools": True,
        "supports_structured_json": True,
        "max_context_tokens": 32768,
        "est_vram_gb": 2.4,
        "fits_rtx3050_6gb": True,
    },
    "llama3.2:3b-instruct-q4_K_M": {
        "provider": "ollama",
        "privacy_tier": "local_only",
        "supports_tools": True,
        "supports_structured_json": True,
        "max_context_tokens": 32768,
        "est_vram_gb": 2.3,
        "fits_rtx3050_6gb": True,
    },
    "phi3:mini-4k-instruct-q4": {
        "provider": "ollama",
        "privacy_tier": "local_only",
        "supports_tools": False,
        "supports_structured_json": True,
        "max_context_tokens": 4096,
        "est_vram_gb": 2.6,
        "fits_rtx3050_6gb": True,
    },
    "qwen2.5:14b-instruct-q4_K_M": {
        "provider": "ollama",
        "privacy_tier": "local_only",
        "supports_tools": True,
        "supports_structured_json": True,
        "max_context_tokens": 32768,
        "est_vram_gb": 9.2,
        "fits_rtx3050_6gb": False,
    },
}


def get_model_capabilities(model_name: str, size_gb: float | None = None) -> dict[str, Any]:
    if model_name in CAPABILITY_REGISTRY:
        return dict(CAPABILITY_REGISTRY[model_name])
    est_vram = float(size_gb) if size_gb is not None else 4.0
    return {
        "provider": "ollama",
        "privacy_tier": "local_only",
        "supports_tools": "qwen" in model_name.lower() or "llama3" in model_name.lower(),
        "supports_structured_json": True,
        "max_context_tokens": 8192,
        "est_vram_gb": round(est_vram, 2),
        "fits_rtx3050_6gb": est_vram <= SAFE_VRAM_BUDGET_GB,
    }


def benchmark_local_model(model_name: str, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    """Benchmark a running local Ollama model for load, tokens/s, and JSON reliability."""
    t0 = time.perf_counter()
    prompt = 'Return ONLY valid JSON: {"status": "ok", "sum": 4}'
    try:
        with httpx.Client(timeout=2.5, transport=transport) as client:
            resp = client.post(
                "http://127.0.0.1:11434/api/generate",
                json={"model": model_name, "prompt": prompt, "stream": False},
            )
            if resp.status_code != 200:
                return {"available": False, "model": model_name, "error": f"HTTP {resp.status_code}"}
            data = resp.json()
            eval_count = int(data.get("eval_count") or 0)
            eval_ns = int(data.get("eval_duration") or 1)
            tok_s = round(eval_count / max(1e-6, eval_ns / 1e9), 2)
            raw_out = str(data.get("response") or "")
            json_ok = '"status"' in raw_out and '"ok"' in raw_out
            return {
                "available": True,
                "model": model_name,
                "total_ms": round((time.perf_counter() - t0) * 1000, 2),
                "tokens_per_sec": tok_s,
                "structured_json_ok": json_ok,
                "capabilities": get_model_capabilities(model_name),
            }
    except Exception as exc:
        return {
            "available": False,
            "model": model_name,
            "error": f"Local inference runtime unavailable ({type(exc).__name__})",
        }
