"""Unit tests for Phase 12: Multi-Agent Registry, delegation guards, and supervisor-worker missions."""
from fastapi.testclient import TestClient

from backend.agents import coordinator, registry
from backend.database.models import Opportunity
from backend.database.session import init_db, session_scope
from backend.main import app


def test_agent_registry_and_tool_guards():
    """All 6 logical agents are registered with strict tool permission enforcement."""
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

    assert registry.is_tool_permitted("career", "career_rank_opportunities") is True
    assert registry.is_tool_permitted("watch", "documents_generate_resume") is False
    assert registry.is_tool_permitted("research", "local_draft_create") is False

    blocked = coordinator._execute_specialist("research", "recursive attempt", depth=2)
    assert blocked["status"] == "blocked"
    assert "MAX_DELEGATION_DEPTH" in blocked["error"]


def test_multi_agent_career_research_comm_mission():
    """Acceptance workflow coordinates Career, Research, and Comm with real recorded delegations."""
    init_db()
    with session_scope() as session:
        session.add(
            Opportunity(
                dedup_key="vectorlabs_aiml_intern",
                source="synthetic",
                title="AI/ML Research Intern",
                company="VectorLabs",
                location="Bengaluru",
                description="Python PyTorch LLM evaluation",
            )
        )

    objective = (
        "Find relevant AI/ML internships, evaluate them against my verified profile, "
        "prepare a shortlist, and generate suitable application drafts."
    )

    with TestClient(app) as client:
        reg_res = client.get("/api/agents")
        assert reg_res.status_code == 200
        assert len(reg_res.json()["agents"]) == 11

        m_res = client.post("/api/agents/missions", json={"objective": objective})
        assert m_res.status_code == 200
        mission = m_res.json()
        assert mission["status"] == "completed"
        assert set(["career", "research", "comm"]).issubset(set(mission["selected_agents"]))

        delegated_ids = {d["agent_id"] for d in mission["delegations"]}
        assert {"career", "research", "comm"}.issubset(delegated_ids)
        assert all(d["depth"] == 1 for d in mission["delegations"])
        assert all(d["status"] == "completed" for d in mission["delegations"])

        list_res = client.get("/api/agents/missions")
        assert list_res.status_code == 200
        assert any(m["id"] == mission["id"] for m in list_res.json()["missions"])
