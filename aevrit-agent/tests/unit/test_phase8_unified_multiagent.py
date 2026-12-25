"""Phase 8 unit & API tests — Unified Multi-Agent Supervisor (PRIME <-> Phase 3-6E)."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.agents import coordinator, registry
from backend.database.models import Approval
from backend.database.session import init_db, session_scope
from backend.main import app


FORBIDDEN_APPROVAL_WORDS = ("approve", "execute", "send_email", "submit_application")


def test_all_11_agents_registered_and_stage_only():
    agents = registry.list_agents()
    ids = {a["id"] for a in agents}
    assert ids == {
        "prime",
        "career",
        "comm",
        "research",
        "knowledge",
        "flow",
        "watch",
        "job_hunter",
        "prof_outreach",
        "arxiv_radar",
        "prep_dossier",
    }
    for agent in agents:
        if agent["id"] != "prime":
            assert agent["can_delegate"] is False
        for tool in agent["permitted_tools"]:
            low = tool.lower()
            for forbidden in FORBIDDEN_APPROVAL_WORDS:
                assert forbidden not in low, f"Forbidden tool '{tool}' on agent '{agent['id']}'"


def test_select_specialists_and_sequential_downgrade_when_staging():
    obj = "Scan arXiv preprints, run professor outreach follow-up sweep, and check ATS job hunter"
    selected = coordinator.select_specialists(obj)
    assert {"arxiv_radar", "prof_outreach", "job_hunter"}.issubset(set(selected))

    prep_selected = coordinator.select_specialists("Prepare interview prep dossier for lab meeting")
    assert "prep_dossier" in prep_selected

    mode_read = coordinator.select_execution_mode(obj, allow_model=True, allow_stage_approvals=False)
    assert mode_read["mode"] == "supervisor_multi_agent"

    mode_stage = coordinator.select_execution_mode(obj, allow_model=True, allow_stage_approvals=True)
    assert mode_stage["mode"] == "sequential_specialists"
    assert "SQLite write-lock" in mode_stage["reason"]


def test_run_mission_read_only_stages_zero_approvals():
    init_db()
    res = coordinator.run_mission(
        "Review arXiv preprints, professor outreach, job hunter ATS status, and prep dossier",
        requested_agents=["arxiv_radar", "prof_outreach", "job_hunter", "prep_dossier"],
        use_model=False,
        allow_stage_approvals=False,
    )
    assert res["status"] == "completed"
    assert res["allow_stage_approvals"] is False
    assert res["staged_approval_ids"] == []
    assert len(res["delegations"]) == 4
    for d in res["delegations"]:
        assert d["depth"] == 1
        assert d["status"] == "completed"
        assert d["output"].get("approval_gated") is True
        assert d["output"].get("staged_approval_ids") == []
        assert len(d["permitted_tools_used"]) >= 1


def test_run_mission_stage_only_persists_pending_ids_and_sequential_mode(monkeypatch):
    init_db()
    aid = str(uuid4())
    with session_scope() as session:
        session.add(
            Approval(
                id=aid,
                action_type="professor_email",
                agent_type="professor_email",
                status="pending",
                payload_hash="test_payload_hash",
                payload={"to": "prof@mit.edu"},
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
            )
        )

    async def _fake_discover_jobs():
        return {"discovered": 2, "stored": 2}

    async def _fake_score_and_stage():
        return {"staged_approval_ids": [aid]}

    async def _fake_discover_profs(per_source_limit=5):
        return {"discovered_professors": 1, "new_papers": 2}

    async def _fake_sweep():
        return {"staged_approval_ids": []}

    import backend.agents.job_hunter.discovery as jh_disc
    import backend.agents.job_hunter.scorer as jh_scorer
    import backend.agents.prof_outreach.discovery as po_disc
    import backend.automation.workflows as wf

    monkeypatch.setattr(jh_disc, "discover_jobs", _fake_discover_jobs)
    monkeypatch.setattr(jh_scorer, "score_and_stage_opportunities", _fake_score_and_stage)
    monkeypatch.setattr(po_disc, "discover_professors", _fake_discover_profs)
    monkeypatch.setattr(wf, "run_professor_followup_sweep_async", _fake_sweep)

    res = coordinator.run_mission(
        "Run ATS job hunter and professor outreach",
        requested_agents=["job_hunter", "prof_outreach"],
        use_model=False,
        execution_mode="parallel_specialists",
        allow_stage_approvals=True,
    )
    assert res["status"] == "completed"
    assert res["execution_mode_used"] == "sequential_specialists"
    assert res["allow_stage_approvals"] is True
    assert res["staged_approval_ids"] == [aid]

    # Verify Approval row remains strictly pending (zero auto-approve / HMAC mutation)
    with session_scope() as session:
        row = session.get(Approval, aid)
        assert row is not None
        assert row.status == "pending"
        assert row.decided_at is None
        assert row.approval_token is None


def test_run_mission_partial_failure_does_not_crash_siblings(monkeypatch):
    init_db()

    def _fake_exec(agent_id, *args, **kwargs):
        if agent_id == "job_hunter":
            raise RuntimeError("Synthetic ATS timeout")
        return {
            "status": "completed",
            "error": None,
            "tools_used": ["prep_dossier_list"],
            "output": {"staged_approval_ids": [], "approval_gated": True, "summary": "OK"},
            "duration_ms": 2,
        }

    monkeypatch.setattr(coordinator, "_execute_specialist", _fake_exec)
    res = coordinator.run_mission(
        "Check job hunter and prep dossier",
        requested_agents=["job_hunter", "prep_dossier"],
        use_model=False,
    )
    assert res["status"] == "partial"
    by_id = {d["agent_id"]: d for d in res["delegations"]}
    assert by_id["job_hunter"]["status"] == "failed"
    assert "Synthetic ATS timeout" in (by_id["job_hunter"]["error"] or "")
    assert by_id["prep_dossier"]["status"] == "completed"


def test_mission_api_endpoints_and_preview():
    init_db()
    with TestClient(app) as client:
        prev = client.post(
            "/api/agents/missions/preview",
            json={
                "objective": "Scan arXiv preprints and run professor outreach",
                "use_model": True,
                "allow_stage_approvals": True,
            },
        )
        assert prev.status_code == 200
        assert prev.json()["mode"] == "sequential_specialists"

        run_res = client.post(
            "/api/agents/missions",
            json={
                "objective": "Review arXiv radar and prep dossier",
                "agents": ["arxiv_radar", "prep_dossier"],
                "use_model": False,
                "allow_stage_approvals": False,
            },
        )
        assert run_res.status_code == 200
        body = run_res.json()
        assert body["status"] == "completed"
        assert body["allow_stage_approvals"] is False
        assert body["staged_approval_ids"] == []
