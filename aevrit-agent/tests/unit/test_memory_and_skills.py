"""Phase 5 tests: user-controlled memory, real Hermes SKILL.md lifecycle, governed learning & concurrency."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.core import agent_service
from backend.database.models import (
    ActivityLog,
    Application,
    ChatMessage,
    ChatSession,
    Document,
    MemoryEntry,
    Opportunity,
    OpportunityScore,
    ProfileFact,
    SkillCandidateRecord,
    SkillRecord,
    SkillVersion,
    UserPreference,
)
from backend.database.session import init_db, session_scope
from backend.main import SENDS_ENABLED, app
from backend.memory import store as memory_store
from backend.skills import manager as skills_manager


@pytest.fixture(autouse=True)
def _clean_state():
    init_db()
    with session_scope() as s:
        s.query(SkillVersion).delete()
        s.query(SkillCandidateRecord).delete()
        s.query(SkillRecord).delete()
        s.query(MemoryEntry).delete()
        s.query(UserPreference).delete()
        s.query(Document).delete()
        s.query(Application).delete()
        s.query(OpportunityScore).delete()
        s.query(ProfileFact).delete()
        s.query(Opportunity).delete()
        s.query(ChatMessage).delete()
        s.query(ChatSession).delete()
        s.query(ActivityLog).delete()
    yield


def test_memory_categories_scrubbing_retrieval_and_deletion():
    # Secrets & tokens are scrubbed before persistence
    saved = memory_store.upsert_memory(
        category="approved_preference",
        key="career_pref_interest_areas",
        value="AI/ML, LLMs, Agentic AI token=ya29.secret123456789012345",
        provenance="user_approved",
    )
    assert "ya29.secret" not in saved["value"]
    assert "[REDACTED_OAUTH_TOKEN]" in saved["value"]
    assert saved["approved"] is True

    # Inferred preferences stay unapproved & excluded from default retrieval
    inf = memory_store.upsert_memory(
        category="inferred_preference",
        key="inferred_city",
        value="Assumed city Zurich",
        provenance="inferred",
        approved=True,  # even if caller tries, inferred stays approved=False
    )
    assert inf["approved"] is False

    rel = memory_store.retrieve_relevant("AI LLMs Zurich")
    assert any(e["key"] == "career_pref_interest_areas" for e in rel["entries"])
    assert all(e["key"] != "inferred_city" for e in rel["entries"])

    # Export works cleanly
    exported = memory_store.export_memory()
    assert exported["counts"]["memory_entries"] == 2

    # Deletion prevents future retrieval and cleans UserPreference mirror
    assert memory_store.delete_memory(saved["id"]) is True
    rel_after = memory_store.retrieve_relevant("AI LLMs")
    assert all(e["key"] != "career_pref_interest_areas" for e in rel_after["entries"])


def test_real_hermes_skills_execute_version_rollback_and_delete():
    created = skills_manager.ensure_default_skills()
    assert set(created) >= {
        "internship-opportunity-assessment",
        "verified-profile-resume-tailoring",
        "professional-followup-drafting",
        "email-triage-permitted",
    }

    skills = skills_manager.sync_skills_from_disk()
    assess = next(s for s in skills if s["name"] == "internship-opportunity-assessment")
    assert assess["file_exists"] is True
    assert Path(assess["file_path"]).exists()

    # Seed approved career preference + synthetic opportunity and execute real skill
    client = TestClient(app)
    client.post("/api/memory", json={
        "category": "approved_preference",
        "key": "career_pref_interest_areas",
        "value": "Agentic AI, LLMs, RAG",
        "provenance": "user_approved",
    })
    client.post("/api/career/opportunities", json={
        "title": "Synthetic Agentic AI Intern",
        "company": "SynthLab",
        "location": "Remote",
        "source": "synthetic_fixture",
        "description": "Work on Agentic AI, LLMs, and RAG.",
    })

    run_res = client.post(f"/api/skills/{assess['id']}/execute", json={})
    assert run_res.status_code == 200
    body = run_res.json()
    assert body["ok"] is True
    assert body["result"]["assessed_count"] >= 1
    assert "career_pref_interest_areas" in body["result"]["memory_applied"]

    # Edit skill -> creates v2 on disk; rollback -> creates v3 restoring v1 content
    v1_content = assess["content"]
    v2_content = v1_content + "\n<!-- v2 note -->\n"
    upd = client.patch(f"/api/skills/{assess['id']}", json={"code": v2_content})
    assert upd.status_code == 200 and upd.json()["version"] == 2
    assert "<!-- v2 note -->" in Path(assess["file_path"]).read_text(encoding="utf-8")

    rb = client.post(f"/api/skills/{assess['id']}/rollback", json={"version": 1})
    assert rb.status_code == 200 and rb.json()["version"] == 3
    assert "<!-- v2 note -->" not in Path(assess["file_path"]).read_text(encoding="utf-8")

    # Disabling blocks execution
    client.patch(f"/api/skills/{assess['id']}", json={"status": "disabled"})
    blocked = client.post(f"/api/skills/{assess['id']}/execute", json={})
    assert blocked.status_code == 403

    # Deletion removes DB row and SKILL.md directory
    del_res = client.delete(f"/api/skills/{assess['id']}")
    assert del_res.status_code == 200
    assert not Path(assess["file_path"]).exists()


def test_governed_learning_workflow_and_session_isolation():
    assert SENDS_ENABLED is False
    client = TestClient(app)

    # Propose candidate from task outcome (secrets scrubbed)
    cand = client.post("/api/skills/candidates/propose", json={
        "name": "ai-internship-screening",
        "description": "Screen AI/ML internships with ya29.secret9999999999999",
        "source_task": "assessment",
        "procedure_steps": ["Check B.Tech eligibility.", "Score AI/ML skills."],
    })
    assert cand.status_code == 200
    cdata = cand.json()
    assert cdata["status"] == "pending"
    assert "ya29.secret" not in cdata["content"]

    # Approve & activate
    rev = client.post(f"/api/skills/candidates/{cdata['id']}/review", json={"decision": "approve"})
    assert rev.status_code == 200
    assert rev.json()["approved"] is True
    skill_id = rev.json()["skill"]["id"]

    # Learned skill is active and recorded in reusable_procedure memory
    skills = client.get("/api/skills").json()["skills"]
    assert any(s["id"] == skill_id and s["origin"] == "learned" and s["status"] == "active" for s in skills)
    procs = client.get("/api/memory?category=reusable_procedure").json()["entries"]
    assert any(p["key"] == "skill:ai-internship-screening" for p in procs)

    # Session isolation check
    s1 = agent_service.create_session("Session One")["id"]
    s2 = agent_service.create_session("Session Two")["id"]
    with session_scope() as session:
        session.add(ChatMessage(session_id=s1, role="user", content="SECRET_S1_ONLY"))
        session.add(ChatMessage(session_id=s2, role="user", content="SECRET_S2_ONLY"))
    m1 = agent_service.get_messages(s1)
    m2 = agent_service.get_messages(s2)
    assert [m["content"] for m in m1] == ["SECRET_S1_ONLY"]
    assert [m["content"] for m in m2] == ["SECRET_S2_ONLY"]


def test_concurrent_memory_writes():
    def _write(i: int):
        return memory_store.upsert_memory(
            category="task_outcome",
            key=f"concurrent_task_{i}",
            value=f"Outcome {i}",
            provenance="concurrency_test",
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_write, range(8)))
    assert len(results) == 8
    listed = memory_store.list_memory(category="task_outcome")
    assert len(listed) >= 8
