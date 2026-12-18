"""Unit tests for Phase 24: AEVRIT MISSION artifacts (resume, cover letter, drafts, calendar) & bounded replanning."""
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.database.models import Opportunity, ProfileFact
from backend.database.session import init_db, session_scope
from backend.main import app
from backend.tasks import planner


def test_mission_generates_real_career_and_calendar_artifacts():
    """Mission Board produces real .docx resume/cover letter, LocalDraft, and CalendarEventDraft."""
    init_db()
    with session_scope() as session:
        session.add(
            ProfileFact(
                category="basic",
                key="name",
                value="Test Candidate",
                provenance="user_verified",
                is_verified=True,
            )
        )
        session.add(
            ProfileFact(
                category="skill",
                key="python",
                value="Python, PyTorch, FastAPI",
                provenance="user_verified",
                is_verified=True,
            )
        )
        session.add(
            Opportunity(
                dedup_key="phase24_ai_intern",
                source="synthetic",
                title="AI Research Intern",
                company="CortexLabs",
                description="Python PyTorch LLM research",
            )
        )

    goal = (
        "Find suitable AI research internships, evaluate them against my profile, "
        "prepare tailored applications, and organize follow-ups."
    )
    with TestClient(app) as client:
        res = client.post(
            "/api/tasks/plans",
            json={"goal": goal, "background": False, "planning_mode": "deterministic"},
        )
        assert res.status_code == 200
        plan = res.json()
        assert plan["status"] == "succeeded"

        arts_res = client.get(f"/api/tasks/plans/{plan['id']}/artifacts")
        assert arts_res.status_code == 200
        arts = arts_res.json()["artifacts"]
        art_types = {a["type"] for a in arts}
        assert {"resume_docx", "cover_letter_docx", "local_follow_up_drafts", "calendar_event_draft"}.issubset(art_types)

        for a in arts:
            if a["type"] in ("resume_docx", "cover_letter_docx"):
                assert Path(a["file_path"]).exists()


def test_bounded_replanning_limit():
    """Replanning is recorded and strictly capped at max_replans."""
    init_db()
    created = planner.create_plan("Test bounded replan")
    pid = created["id"]

    r1 = planner.replan_plan(pid, reason="source_timeout_1")
    assert r1 is not None and r1["replan_count"] == 1
    assert len(r1["replan_history"]) == 1

    r2 = planner.replan_plan(pid, reason="source_timeout_2")
    assert r2 is not None and r2["replan_count"] == 2

    with pytest.raises(ValueError, match="Bounded replan limit reached"):
        planner.replan_plan(pid, reason="exceed_limit")
