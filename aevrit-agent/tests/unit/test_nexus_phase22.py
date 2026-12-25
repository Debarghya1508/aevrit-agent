"""Unit tests for Phase 22: AEVRIT NEXUS 7-agent registry, model-driven specialists, privacy guard, and benchmark."""
from fastapi.testclient import TestClient

from backend.agents import coordinator, registry
from backend.core import configuration, hermes_client
from backend.core.hermes_client import HermesResult
from backend.database.session import init_db
from backend.main import app


def test_seven_agents_have_distinct_system_instructions():
    agents = registry.list_agents()
    assert len(agents) == 11
    instructions = {a["system_instructions"] for a in agents}
    assert len(instructions) == 11
    assert registry.is_tool_permitted("knowledge", "knowledge_query") is True
    assert registry.is_tool_permitted("knowledge", "local_draft_create") is False


def test_model_driven_privacy_guard_and_invocation(monkeypatch):
    init_db()
    settings = configuration.get_settings()
    orig_cloud = settings.allow_cloud_processing

    try:
        # 1. With allow_cloud_processing=False, private specialists must not call cloud model
        settings.allow_cloud_processing = False
        called = {"n": 0}
        monkeypatch.setattr(hermes_client, "run_prompt", lambda *a, **kw: called.__setitem__("n", called["n"] + 1) or HermesResult(ok=True, output="x"))
        res_priv = coordinator._execute_specialist("knowledge", "Find notes", depth=1, use_model=True)
        assert res_priv["output"]["privacy_guarded"] is True
        assert res_priv["output"]["model_invoked"] is False
        assert called["n"] == 0

        # 2. With allow_cloud_processing=True, specialist invokes Hermes with its system_instructions
        settings.allow_cloud_processing = True
        monkeypatch.setattr(
            hermes_client,
            "run_prompt",
            lambda prompt, **kw: HermesResult(ok=True, output=f"Synthesized with: {prompt[:25]}", duration_ms=55),
        )
        res_mod = coordinator._execute_specialist("knowledge", "Find notes", depth=1, use_model=True)
        assert res_mod["output"]["execution_mode"] == "model_driven"
        assert res_mod["output"]["model_invoked"] is True
        assert "AEVRIT KNOWLEDGE" in res_mod["output"]["model_analysis"]
    finally:
        settings.allow_cloud_processing = orig_cloud


def test_single_vs_multi_agent_benchmark_api():
    init_db()
    with TestClient(app) as client:
        res = client.post(
            "/api/agents/benchmark",
            json={"objective": "Find AI/ML internships, search knowledge docs, and prepare drafts", "use_model": False},
        )
        assert res.status_code == 200
        b = res.json()
        assert b["single_agent"]["agent"] == "research"
        assert len(b["multi_agent"]["agents"]) >= 3
        assert b["domain_coverage_gain"] >= 2
