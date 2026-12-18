"""Unit tests for Phase 21: AEVRIT Cognition schemas, deterministic validation, repair, and API."""
import json
import pytest
from fastapi.testclient import TestClient

from backend.cognition import planner, validator
from backend.cognition.schemas import CognitivePlan, CognitiveTask, ExecutionBudget
from backend.core import hermes_client
from backend.core.hermes_client import HermesResult
from backend.main import app


def test_deterministic_validator_rejects_cycles_and_unauthorized_tools():
    """Validator must block cycles, unknown/unauthorized tools, and budget overruns."""
    # Unauthorized tool for watch
    bad_tool_plan = CognitivePlan(
        objective="Bad tool",
        intent_summary="Test",
        tasks=[
            CognitiveTask(
                step_key="s1",
                title="Try send",
                description="Attempt unauthorized tool",
                assigned_agent="watch",
                required_tools=["gmail_send"],
                completion_criteria="Done",
            )
        ],
    )
    with pytest.raises(validator.PlanValidationError, match="not permitted"):
        validator.validate_cognitive_plan(bad_tool_plan)

    # Cycle
    cyclic_plan = CognitivePlan(
        objective="Cyclic",
        intent_summary="Test",
        tasks=[
            CognitiveTask(
                step_key="step_a",
                title="Step A",
                description="Step A work",
                depends_on=["step_b"],
                assigned_agent="research",
                required_tools=["knowledge_query"],
                completion_criteria="Done",
            ),
            CognitiveTask(
                step_key="step_b",
                title="Step B",
                description="Step B work",
                depends_on=["step_a"],
                assigned_agent="research",
                required_tools=["knowledge_query"],
                completion_criteria="Done",
            ),
        ],
    )
    with pytest.raises(validator.PlanValidationError, match="cycle"):
        validator.validate_cognitive_plan(cyclic_plan)

    # Budget overrun
    over_budget = CognitivePlan(
        objective="Over",
        intent_summary="Test",
        execution_budget=ExecutionBudget(max_steps=1, max_tool_calls=5),
        tasks=[
            CognitiveTask(step_key="s1", title="Step 1", description="Work 1", assigned_agent="watch", required_tools=["system_health"], completion_criteria="Done"),
            CognitiveTask(step_key="s2", title="Step 2", description="Work 2", assigned_agent="watch", required_tools=["agent_list_runs"], completion_criteria="Done"),
        ],
    )
    with pytest.raises(validator.PlanValidationError, match="exceeding max_steps"):
        validator.validate_cognitive_plan(over_budget)


def test_dynamic_planner_bounded_repair_and_fallback(monkeypatch):
    """LLM planner repairs an invalid proposal once; falls back cleanly when Hermes fails."""
    calls = {"n": 0}

    def fake_hermes(prompt: str, model: str = "gemini-3.5-flash-lite", timeout_seconds: int = 45):
        calls["n"] += 1
        if calls["n"] == 1:
            # First attempt proposes an unauthorized tool
            bad = {
                "objective": "Audit health",
                "intent_summary": "Audit",
                "tasks": [{
                    "step_key": "bad_step",
                    "title": "Bad",
                    "description": "Bad",
                    "assigned_agent": "watch",
                    "required_tools": ["rm_rf_everything"],
                    "completion_criteria": "Done",
                }],
            }
            return HermesResult(ok=True, output=json.dumps(bad), duration_ms=100)
        # Second attempt fixes it
        good = {
            "objective": "Audit health",
            "intent_summary": "Audit system & scheduler health",
            "constraints": ["Read-only audit"],
            "tasks": [{
                "step_key": "check_health",
                "title": "Inspect run health",
                "description": "Check recent runs and failures",
                "assigned_agent": "watch",
                "required_tools": ["agent_list_runs"],
                "expected_artifacts": ["health_report"],
                "completion_criteria": "Health checked",
            }],
        }
        return HermesResult(ok=True, output=f"```json\n{json.dumps(good)}\n```", duration_ms=120)

    from backend.core.configuration import get_settings
    monkeypatch.setattr(get_settings(), "allow_cloud_processing", True)
    monkeypatch.setattr(hermes_client, "run_prompt", fake_hermes)
    res = planner.generate_cognitive_plan("Audit system health", mode="dynamic")
    assert res["planner_source"] == "hermes_dynamic_llm"
    assert res["attempts"] == 2
    assert res["plan"]["tasks"][0]["step_key"] == "check_health"

    # Now simulate Hermes failure -> safe deterministic fallback
    monkeypatch.setattr(hermes_client, "run_prompt", lambda *a, **kw: HermesResult(ok=False, error="Hermes offline"))
    fb = planner.generate_cognitive_plan("Check career shortlist", mode="dynamic")
    assert fb["planner_source"] == "deterministic_fallback"
    assert fb["validated"] is True


def test_cognition_api_endpoints():
    with TestClient(app) as client:
        tools_res = client.get("/api/cognition/tools")
        assert tools_res.status_code == 200
        assert "research" in tools_res.json()["catalog"]

        det_res = client.post("/api/cognition/plan", json={"goal": "Research AI papers", "mode": "deterministic"})
        assert det_res.status_code == 200
        assert det_res.json()["validated"] is True
