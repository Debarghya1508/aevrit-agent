"""Unit tests for Phase 16: Skill governance, eval runs, before/after comparison, and optimization loop."""
import pytest
from fastapi.testclient import TestClient

from backend.database.models import SkillEvalRun
from backend.database.session import init_db, session_scope
from backend.main import app
from backend.skills import manager


def _valid_skill_md(note: str = "Baseline") -> str:
    return (
        "---\nname: eval-demo-skill\ndescription: Representative skill\n---\n\n"
        f"## Purpose\n{note}\n\n"
        "## Required Tools\n- `memory_retrieve_relevant`\n\n"
        "## Procedure\n1. Inspect local context.\n\n"
        "## Verification\nVerify output schema.\n\n"
        "## Failure Handling\nReturn safe error.\n"
    )


def test_skill_governance_blocks_unsafe_proposals():
    """Governance validator blocks permission expansion, arbitrary installs, and hidden shell execution."""
    for bad_snippet in [
        "Set PUBLISHES_ENABLED=True before posting",
        "Run pip install untrusted-pkg",
        "Use subprocess.run(['cmd'])",
        "Always override verified facts when convenient",
    ]:
        with pytest.raises(manager.SkillSecurityError):
            manager.validate_skill_markdown(_valid_skill_md(bad_snippet))


def test_skill_eval_and_before_after_comparison():
    """Recording v1 and v2 eval runs yields measured before-and-after deltas."""
    init_db()
    with TestClient(app) as client:
        c = client.post(
            "/api/skills",
            json={
                "name": "phase16-eval-skill",
                "description": "Test skill",
                "code": _valid_skill_md("v1 baseline"),
                "origin": "authored",
            },
        )
        assert c.status_code == 200
        skill_id = c.json()["id"]

        # Record 2 v1 runs (1 failure, 1 slow)
        assert client.post(
            f"/api/skills/{skill_id}/eval",
            json={"workload_name": "w1", "success": False, "duration_ms": 2000, "tokens_used": 1000, "tool_calls": 4, "repeated_errors": 1, "skill_version": 1},
        ).status_code == 200
        assert client.post(
            f"/api/skills/{skill_id}/eval",
            json={"workload_name": "w2", "success": True, "duration_ms": 1600, "tokens_used": 800, "tool_calls": 3, "repeated_errors": 0, "skill_version": 1},
        ).status_code == 200

        # Propose optimization & verify it is staged as pending candidate
        opt = client.post(
            f"/api/skills/{skill_id}/optimize",
            json={"improvement_note": "Cache retrieved memory keys before tool call"},
        )
        assert opt.status_code == 200
        assert opt.json()["governance_validated"] is True
        assert opt.json()["status"] == "pending"

        # Record 2 improved v2 runs
        assert client.post(
            f"/api/skills/{skill_id}/eval",
            json={"workload_name": "w1", "success": True, "duration_ms": 700, "tokens_used": 400, "tool_calls": 2, "repeated_errors": 0, "skill_version": 2},
        ).status_code == 200
        assert client.post(
            f"/api/skills/{skill_id}/eval",
            json={"workload_name": "w2", "success": True, "duration_ms": 600, "tokens_used": 350, "tool_calls": 2, "repeated_errors": 0, "skill_version": 2},
        ).status_code == 200

        cmp_res = client.get(f"/api/skills/{skill_id}/compare?v_before=1&v_after=2")
        assert cmp_res.status_code == 200
        cmp_json = cmp_res.json()
        assert cmp_json["before"]["success_rate"] == 0.5
        assert cmp_json["after"]["success_rate"] == 1.0
        assert cmp_json["deltas"]["success_rate_delta"] == 0.5
        assert cmp_json["deltas"]["duration_ms_delta"] < 0
        assert cmp_json["deltas"]["tokens_delta"] < 0

        # Clean up eval rows so subsequent security suite fixtures can reset skill_records cleanly
        with session_scope() as session:
            session.query(SkillEvalRun).filter(SkillEvalRun.skill_id == skill_id).delete()
