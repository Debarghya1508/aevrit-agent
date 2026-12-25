"""Phase 1 tests: multi-model LLM router config, failover, cloud-block warnings & SQLite cost logging."""
from __future__ import annotations

import pytest

from backend.llm_router import (
    AgentRouteConfig,
    LLMRouter,
    ModelsConfig,
    ProviderConfig,
    ProviderResponse,
    RateLimitError,
    get_usage_summary,
    load_models_config,
)
from backend.routing.router import complete_with_router


def test_load_repo_models_yaml():
    cfg = load_models_config()
    assert {"hermes_ollama", "gemini", "openai"}.issubset(set(cfg.providers.keys()))
    assert cfg.resolve_chain("job_hunter_scorer")[0] == "gemini"
    assert cfg.resolve_chain("prof_outreach")[0] == "openai"
    assert cfg.resolve_chain("orchestrator")[0] == "hermes_ollama"


@pytest.mark.asyncio
async def test_router_failover_and_cost_logging():
    cfg = ModelsConfig(
        providers={
            "openai": ProviderConfig(
                kind="openai",
                model="gpt-4o-mini",
                api_key_env="AEVRIT_OPENAI_API_KEY",
                cost_per_1k_prompt_usd=0.001,
                cost_per_1k_completion_usd=0.002,
                cloud=True,
            ),
            "gemini": ProviderConfig(
                kind="google_genai",
                model="gemini-2.5-flash",
                api_key_env="AEVRIT_GEMINI_API_KEY",
                cost_per_1k_prompt_usd=0.0005,
                cost_per_1k_completion_usd=0.001,
                cloud=True,
            ),
        },
        agent_routes={
            "prof_outreach": AgentRouteConfig(primary="openai", fallbacks=["gemini"]),
        },
    )

    calls: list[str] = []

    async def fake_invoker(pcfg, messages, **kwargs):
        calls.append(pcfg.model)
        if pcfg.kind == "openai":
            raise RateLimitError("HTTP 429 quota exceeded")
        return ProviderResponse(text="Grounded draft", model=pcfg.model, prompt_tokens=1000, completion_tokens=500)

    router = LLMRouter(config=cfg, invoker=fake_invoker)
    res = await router.complete(
        "prof_outreach",
        [{"role": "user", "content": "Draft email"}],
        allow_cloud_override=True,
    )

    assert res.ok is True
    assert res.provider == "gemini"
    assert res.fallback_used is True
    assert calls == ["gpt-4o-mini", "gemini-2.5-flash"]
    assert res.estimated_cost_usd == pytest.approx(0.001, abs=1e-6)

    summary = get_usage_summary(limit=10)
    assert summary["total_requests"] >= 2
    assert any(r["provider"] == "gemini" and r["fallback_used"] is True for r in summary["recent"])


@pytest.mark.asyncio
async def test_cloud_disabled_logs_explicit_warning_and_falls_back_local():
    cfg = ModelsConfig(
        providers={
            "gemini": ProviderConfig(kind="google_genai", model="gemini-2.5-flash", cloud=True),
            "hermes_ollama": ProviderConfig(kind="local_ollama", model="hermes-local", cloud=False),
        },
        agent_routes={
            "job_hunter_scorer": AgentRouteConfig(primary="gemini", fallbacks=["hermes_ollama"]),
        },
    )

    async def fake_invoker(pcfg, messages, **kwargs):
        assert pcfg.cloud is False
        return ProviderResponse(text='{"score": 82}', model=pcfg.model, prompt_tokens=100, completion_tokens=20)

    router = LLMRouter(config=cfg, invoker=fake_invoker)
    res = await router.complete(
        "job_hunter_scorer",
        [{"role": "user", "content": "Score JD"}],
        allow_cloud_override=False,
    )

    assert res.ok is True
    assert res.provider == "hermes_ollama"
    assert res.cloud_blocked is True
    assert any("AEVRIT_ALLOW_CLOUD_PROCESSING=false" in w for w in res.warnings)


@pytest.mark.asyncio
async def test_routing_facade_delegates_to_llm_router(monkeypatch):
    async def fake_complete(self, agent_type, messages, **kwargs):
        from backend.llm_router import LLMResult
        return LLMResult(ok=True, text="ok", provider="hermes_ollama", model="hermes-3", warnings=[])

    monkeypatch.setattr(LLMRouter, "complete", fake_complete)
    out = await complete_with_router("orchestrator", [{"role": "user", "content": "ping"}])
    assert out["ok"] is True
    assert out["provider"] == "hermes_ollama"
