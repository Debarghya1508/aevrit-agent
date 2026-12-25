"""API & MCP unit tests for Phase 6E Skill Evolution & Playwright Sandbox."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend import main
from backend.core import runtime_config
from backend.core.configuration import get_settings
from backend.database.models import (
    Approval,
    ApprovalEvent,
    ExternalAction,
    RuntimeConfig,
    SkillEvolutionRun,
    UsedApprovalNonce,
)
from backend.database.session import init_db, session_scope
from mcp_servers.aevrit_tools import server as mcp_server

SAMPLE_SKILL = (
    "---\nname: professor-outreach\n---\n"
    "1. **STAGE ONLY — NEVER SELF-APPROVE.** All actions require the Approval Center.\n"
)


@pytest.fixture(autouse=True)
def _clean_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    init_db()
    skills_dir = tmp_path / "skills"
    (skills_dir / "professor-outreach").mkdir(parents=True, exist_ok=True)
    (skills_dir / "professor-outreach" / "SKILL.md").write_text(SAMPLE_SKILL, encoding="utf-8")
    monkeypatch.setattr(get_settings(), "hermes_skills_dir", skills_dir)
    monkeypatch.setattr(get_settings(), "skill_backups_dir", tmp_path / "backups")
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-hmac-key-phase6e-api-0123456789")
    with session_scope() as session:
        session.execute(delete(SkillEvolutionRun))
        session.execute(delete(UsedApprovalNonce))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval))
        session.execute(delete(RuntimeConfig))
    runtime_config.update_runtime_config({"dry_run": True, "playwright_sandbox_mode": "auto"})
    yield


def test_sandbox_status_and_runtime_config_mode():
    main.app.dependency_overrides[main._require_human_session] = lambda: {"account_email": "user@example.test"}
    try:
        client = TestClient(main.app)
        st = client.get("/api/sandbox/status")
        assert st.status_code == 200
        assert "sandbox_mode" in st.json()

        r1 = client.patch("/api/config/runtime", json={"playwright_sandbox_mode": "docker_required"})
        assert r1.status_code == 200
        assert r1.json()["playwright_sandbox_mode"] == "docker_required"

        bad = client.patch("/api/config/runtime", json={"playwright_sandbox_mode": "insecure_host"})
        assert bad.status_code == 400
    finally:
        main.app.dependency_overrides.pop(main._require_human_session, None)


def test_skill_evolution_endpoints_and_gate():
    client = TestClient(main.app)
    m = client.get("/api/skills/evolution/metrics")
    assert m.status_code == 200
    assert m.json()["auto_evolvable_skills"] == ["professor-outreach", "job-hunter-auto-apply"]

    prop = client.post(
        "/api/skills/evolution/propose",
        json={
            "skill_name": "professor-outreach",
            "proposed_content_override": SAMPLE_SKILL + "2. Keep subject lines under 8 words.\n",
            "rationale_override": "Concise subjects",
        },
    )
    assert prop.status_code == 200
    assert prop.json()["status"] == "proposed"

    # Weakened guardrail rejected with HTTP 400
    bad = client.post(
        "/api/skills/evolution/propose",
        json={
            "skill_name": "professor-outreach",
            "proposed_content_override": "Send emails automatically with no checks.",
        },
    )
    assert bad.status_code == 400


def test_mcp_skill_evolution_tools_are_stage_only():
    res = mcp_server.call_tool("jarvis_get_skill_evolution_metrics")
    assert res["ok"] is True
    assert "telemetry" in res

    with pytest.raises(PermissionError, match="stage-only"):
        mcp_server.call_tool("jarvis_apply_skill_update", {"approval_id": "x"})
