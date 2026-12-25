"""Intelligent Model Router enforcing privacy boundaries, deterministic-first routing, and RTX 3050 6GB limits."""
import os
import time
from typing import Any

import httpx
from sqlalchemy import select

from backend.core import hermes_client
from backend.core.configuration import get_settings
from backend.database.models import ModelRouteLog
from backend.database.session import session_scope
from backend.routing.capabilities import CAPABILITY_REGISTRY, get_model_capabilities

RTX_3050_VRAM_GB = 6.0
SAFE_VRAM_BUDGET_GB = 5.0  # Reserve ~1GB for OS, browser & UI


def probe_local_ollama(timeout_seconds: float = 0.6) -> dict[str, Any]:
    """Probe local Ollama daemon on loopback; returns real installed models or offline status."""
    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            resp = client.get("http://127.0.0.1:11434/api/tags")
            if resp.status_code != 200:
                return {
                    "available": False,
                    "models": [],
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                    "reason": f"Ollama returned HTTP {resp.status_code}",
                }
            data = resp.json()
            raw_models = data.get("models") or []
            qualified: list[dict[str, Any]] = []
            for m in raw_models:
                size_bytes = int(m.get("size") or 0)
                size_gb = round(size_bytes / (1024 ** 3), 2)
                fits_vram = size_gb <= SAFE_VRAM_BUDGET_GB
                qualified.append({
                    "name": m.get("name"),
                    "size_gb": size_gb,
                    "fits_rtx3050_6gb": fits_vram,
                    "qualification": "qualified_local" if fits_vram else "exceeds_vram_budget",
                })
            return {
                "available": len(qualified) > 0,
                "models": qualified,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "reason": "Ollama online" if qualified else "Ollama online but no local models pulled",
            }
    except Exception as exc:
        return {
            "available": False,
            "models": [],
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            "reason": f"Ollama not reachable on 127.0.0.1:11434 ({type(exc).__name__})",
        }


def get_providers_status() -> dict[str, Any]:
    """Return genuine status of configured cloud & local providers."""
    settings = get_settings()
    ollama = probe_local_ollama()

    providers = [
        {
            "id": "deterministic_code",
            "name": "Deterministic Application Code",
            "kind": "local_code",
            "configured": True,
            "available": True,
            "models": ["none (zero-LLM)"],
        },
        {
            "id": "gemini",
            "name": "Google AI Studio (Gemini via Hermes)",
            "kind": "cloud",
            "configured": True,
            "available": True,
            "allow_cloud_processing": bool(settings.allow_cloud_processing),
            "models": [settings.hermes_default_model or "gemini-3.5-flash-lite"],
        },
        {
            "id": "ollama",
            "name": "Ollama (Local RTX 3050 6GB)",
            "kind": "local_llm",
            "configured": True,
            "available": ollama["available"],
            "models": ollama["models"],
            "note": ollama["reason"],
        },
        {
            "id": "openrouter",
            "name": "OpenRouter",
            "kind": "cloud",
            "configured": bool(os.environ.get("OPENROUTER_API_KEY")),
            "available": bool(os.environ.get("OPENROUTER_API_KEY")),
            "models": [],
        },
        {
            "id": "openai",
            "name": "OpenAI",
            "kind": "cloud",
            "configured": bool(os.environ.get("OPENAI_API_KEY")),
            "available": bool(os.environ.get("OPENAI_API_KEY")),
            "models": [],
        },
        {
            "id": "anthropic",
            "name": "Anthropic",
            "kind": "cloud",
            "configured": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "available": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "models": [],
        },
    ]

    return {
        "hardware": {"gpu": "NVIDIA RTX 3050", "vram_gb": RTX_3050_VRAM_GB, "safe_budget_gb": SAFE_VRAM_BUDGET_GB},
        "allow_cloud_processing": bool(settings.allow_cloud_processing),
        "providers": providers,
    }


def route_task(
    task_label: str,
    complexity: str = "lightweight",
    sensitivity: str = "private",
    requires_tools: bool = False,
    requires_structured_json: bool = False,
    context_chars: int = 0,
    allow_cloud_override: bool | None = None,
    local_models_override: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Select an execution route enforcing deterministic-first, capability, privacy-first, and safe-refusal rules."""
    t0 = time.perf_counter()
    settings = get_settings()
    cloud_allowed = settings.allow_cloud_processing if allow_cloud_override is None else bool(allow_cloud_override)
    clean_comp = complexity if complexity in ("deterministic", "lightweight", "complex_reasoning") else "lightweight"
    clean_sens = sensitivity if sensitivity in ("public", "private", "restricted") else "private"
    est_tokens = max(0, int(context_chars // 4))

    if clean_comp == "deterministic":
        decision = "deterministic"
        provider = "deterministic_code"
        model = "none"
        allowed = True
        reason = "Deterministic task routed to application code without invoking an LLM."
    else:
        if local_models_override is not None:
            local_models = local_models_override
        else:
            local_models = probe_local_ollama()["models"]

        qualified_local = []
        for m in local_models:
            caps = get_model_capabilities(str(m.get("name") or ""), m.get("size_gb"))
            if not m.get("fits_rtx3050_6gb", caps["fits_rtx3050_6gb"]):
                continue
            if requires_tools and not m.get("supports_tools", caps["supports_tools"]):
                continue
            if requires_structured_json and not m.get("supports_structured_json", caps["supports_structured_json"]):
                continue
            if est_tokens > int(m.get("max_context_tokens", caps["max_context_tokens"])):
                continue
            qualified_local.append(m)

        if clean_sens in ("private", "restricted"):
            if qualified_local:
                decision = "local_ollama"
                provider = "ollama"
                model = str(qualified_local[0]["name"])
                allowed = True
                reason = f"Private/restricted data routed strictly to qualified local model '{model}' (no cloud egress)."
            elif cloud_allowed:
                decision = "authorized_cloud"
                provider = "gemini"
                model = str(hermes_client.runtime_status().get("configured_model") or "gemini-3.5-flash-lite")
                allowed = True
                reason = "No local model available; cloud processing is explicitly authorized by user policy."
            else:
                decision = "refused_no_compliant_provider"
                provider = "none"
                model = "none"
                allowed = False
                reason = (
                    "Safe refusal: task involves private/restricted data, no qualified local model is running, "
                    "and allow_cloud_processing=False prohibits cloud fallback."
                )
        else:
            # Public data
            if clean_comp == "lightweight" and qualified_local:
                decision = "local_ollama"
                provider = "ollama"
                model = str(qualified_local[0]["name"])
                allowed = True
                reason = f"Public lightweight task routed to local model '{model}'."
            else:
                decision = "authorized_cloud"
                provider = "gemini"
                model = str(hermes_client.runtime_status().get("configured_model") or "gemini-3.5-flash-lite")
                allowed = True
                reason = f"Public {clean_comp} task routed to configured Hermes provider '{model}'."

    latency_ms = round((time.perf_counter() - t0) * 1000, 2)

    with session_scope() as session:
        rec = ModelRouteLog(
            task_label=(task_label or "unnamed_task").strip()[:128],
            complexity=clean_comp,
            sensitivity=clean_sens,
            decision=decision,
            provider=provider,
            model=model,
            allowed=allowed,
            reason=reason,
            latency_ms=latency_ms,
        )
        session.add(rec)
        session.flush()
        return {
            "id": rec.id,
            "task_label": rec.task_label,
            "complexity": rec.complexity,
            "sensitivity": rec.sensitivity,
            "decision": rec.decision,
            "provider": rec.provider,
            "model": rec.model,
            "allowed": bool(rec.allowed),
            "reason": rec.reason,
            "latency_ms": rec.latency_ms,
            "created_at": rec.created_at.isoformat() if rec.created_at else None,
        }


def list_route_logs(limit: int = 30) -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(
            select(ModelRouteLog).order_by(ModelRouteLog.id.desc()).limit(limit)
        ).scalars().all()
        return [
            {
                "id": r.id,
                "task_label": r.task_label,
                "complexity": r.complexity,
                "sensitivity": r.sensitivity,
                "decision": r.decision,
                "provider": r.provider,
                "model": r.model,
                "allowed": bool(r.allowed),
                "reason": r.reason,
                "latency_ms": r.latency_ms,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]


async def complete_with_router(
    agent_type: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    response_json: bool = False,
    allow_cloud_override: bool | None = None,
) -> dict[str, Any]:
    """Single routing facade delegating completion requests to backend/llm_router/."""
    from backend.llm_router import LLMRouter

    result = await LLMRouter().complete(
        agent_type,
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
        response_json=response_json,
        allow_cloud_override=allow_cloud_override,
    )
    return {
        "ok": result.ok,
        "text": result.text,
        "provider": result.provider,
        "model": result.model,
        "prompt_tokens": result.prompt_tokens,
        "completion_tokens": result.completion_tokens,
        "estimated_cost_usd": result.estimated_cost_usd,
        "latency_ms": result.latency_ms,
        "fallback_used": result.fallback_used,
        "error": result.error,
        "warnings": result.warnings,
        "cloud_blocked": result.cloud_blocked,
    }


def get_llm_usage_summary(limit: int = 50) -> dict[str, Any]:
    """Delegate usage/cost aggregation to backend/llm_router/."""
    from backend.llm_router import get_usage_summary

    return get_usage_summary(limit=limit)
