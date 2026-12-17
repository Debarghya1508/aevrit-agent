"""Phase 4 unit + API workflow tests for Career Autopilot (isolated DB & docs dir)."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.career import discovery as career_discovery
from backend.career import eligibility, profile as career_profile, ranking
from backend.database.models import (
    Application, Document, FeedbackEvent, LocalDraft, Opportunity, OpportunityScore, ProfileFact, UserPreference
)
from backend.database.session import init_db, session_scope
from backend.main import SENDS_ENABLED, app


@pytest.fixture(autouse=True)
def _clean_db():
    init_db()
    with session_scope() as s:
        s.query(Document).delete()
        s.query(Application).delete()
        s.query(OpportunityScore).delete()
        s.query(FeedbackEvent).delete()
        s.query(UserPreference).delete()
        s.query(LocalDraft).delete()
        s.query(ProfileFact).delete()
        s.query(Opportunity).delete()
    yield


def test_discovery_dedup_across_sources_and_public_feeds(monkeypatch):
    greenhouse_payload = json.dumps({
        "jobs": [
            {
                "title": "LLM Agent Research Intern",
                "location": {"name": "Remote"},
                "absolute_url": "https://boards.greenhouse.io/lab/jobs/123?utm_source=feed",
                "content": "<p>Build agentic AI with Python, PyTorch, and RAG.</p>",
            },
            {
                "title": "Office Receptionist",
                "location": {"name": "Onsite"},
                "absolute_url": "https://boards.greenhouse.io/lab/jobs/999",
                "content": "<p>Front desk support.</p>",
            },
        ]
    }).encode("utf-8")

    class _FakeResp:
        def __init__(self, data: bytes):
            self._data = data
        def read(self, _limit=-1):
            return self._data
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        career_discovery.urllib.request,
        "urlopen",
        lambda req, timeout=8: _FakeResp(greenhouse_payload),
    )

    # Restricted LinkedIn feed rejected; Greenhouse AI role discovered & skills extracted
    res = career_discovery.discover_from_public_feeds(feeds=[
        {"label": "Blocked LinkedIn", "url": "https://www.linkedin.com/jobs/feed"},
        {"label": "Synthetic AI Lab", "url": "https://boards-api.greenhouse.io/v1/boards/lab/jobs"},
    ])
    assert res["ok"] is True
    assert res["stored"] == 1  # Non-AI receptionist ignored
    assert len(res["errors"]) == 1 and "LinkedIn" in res["errors"][0]["error"]

    # Manual re-add with normalized URL / different tracking param deduplicates across sources!
    dup = career_discovery.add_manual_opportunity(
        title="LLM Agent Research Intern",
        company="Synthetic AI Lab",
        url="https://boards.greenhouse.io/lab/jobs/123?gh_src=manual",
        description="Duplicate check",
    )
    assert dup["duplicate"] is True

    opps = career_discovery.list_opportunities()
    assert len(opps) == 1
    assert set(["Python", "PyTorch", "LLMs", "RAG", "Agentic AI"]).issubset(set(opps[0]["required_skills"]))


def test_mandatory_eligibility_uncertainties_and_ranking():
    prof = {
        "skills": ["python", "pytorch", "llms", "rag", "nlp"],
        "interests": ranking.DEFAULT_INTERESTS,
        "preferred_locations": ["remote"],
        "experience_keywords": ["agentic", "transformers"],
        "education": {"degree": "B.Tech CSE", "graduation_year": "2027", "final_year": False},
    }

    eligible_ai = {
        "id": 1,
        "title": "Agentic AI & LLM Research Intern",
        "description": "Open to B.Tech 2027 students. Work with Python, PyTorch, LLMs, RAG, NLP.",
        "required_skills": ["python", "pytorch", "llms", "rag"],
        "eligibility": "B.Tech 2027 batch",
        "eligibility_confirmed": True,
        "location": "Remote",
        "remote": True,
    }
    ineligible_phd = {
        "id": 2,
        "title": "LLM Research Scientist Intern",
        "description": "PhD candidates only. Python and PyTorch.",
        "required_skills": ["python", "pytorch"],
        "eligibility": "PhD candidates only",
        "location": "Remote",
        "remote": True,
    }
    uncertain_opp = {
        "id": 3,
        "title": "Computer Vision Intern",
        "description": "Work on Vision models and Python.",
        "required_skills": ["python", "opencv"],
    }

    e_ok = eligibility.evaluate(eligible_ai, prof)
    e_no = eligibility.evaluate(ineligible_phd, prof)
    e_unk = eligibility.evaluate(uncertain_opp, prof)
    assert e_ok["eligible"] is True
    assert e_no["eligible"] is False and "PhD" in e_no["blockers"][0]
    assert e_unk["eligible"] is None and len(e_unk["uncertainties"]) >= 1

    ranked = ranking.rank([uncertain_opp, ineligible_phd, eligible_ai], prof)
    assert ranked[0]["id"] == 1
    assert ranked[0]["score"]["eligible"] is True
    assert "opencv" in ranked[1]["score"]["missing_skills"] or "opencv" in ranked[2]["score"]["missing_skills"]


def test_end_to_end_api_career_workflow_a14_and_feedback():
    assert SENDS_ENABLED is False
    client = TestClient(app)

    # 1. Seed opportunity first; document generation must fail WITHOUT verified profile (A14 guard)
    created = client.post("/api/career/opportunities", json={
        "title": "Synthetic LLM & Agentic AI Intern",
        "company": "SynthAI Labs",
        "location": "Remote",
        "deadline": "2027-02-15",
        "eligibility": "B.Tech 2027 AI/ML students",
        "eligibility_confirmed": True,
        "source": "synthetic_fixture",
        "description": "Work on Python, PyTorch, LLMs, RAG, NLP, Computer Vision.",
    }).json()
    opp_id = created["opportunity_id"]

    blocked_doc = client.post("/api/documents/resume", json={"opportunity_id": opp_id})
    assert blocked_doc.status_code == 400
    assert "A14" in blocked_doc.json()["detail"]

    # 2. Import unverified resume text -> STILL excluded from verified_profile()
    client.post("/api/profile/import-resume", json={
        "text": "Skills: SecretUnverifiedSkill, Python\nhttps://unverified.example"
    })
    assert career_profile.verified_profile() == {}

    # 3. Verify only explicit user-confirmed facts
    f1 = client.post("/api/profile/facts", json={
        "category": "basic", "key": "name", "value": "Ada Synth", "verified": True
    }).json()
    client.post("/api/profile/facts", json={
        "category": "education", "key": "degree", "value": "B.Tech CSE 2027", "verified": True
    })
    client.post("/api/profile/facts", json={
        "category": "skill", "key": "pytorch", "value": "PyTorch", "verified": True
    })
    client.post("/api/profile/facts", json={
        "category": "skill", "key": "llms", "value": "LLMs", "verified": True
    })

    # Verify delete_fact works (regression test for unreachable dead-code fix)
    temp_fact = client.post("/api/profile/facts", json={
        "category": "skill", "key": "temp", "value": "TempSkill", "verified": True
    }).json()
    assert client.delete(f"/api/profile/facts/{temp_fact['id']}").json()["deleted"] is True

    # 4. Generate tailored resume & cover letter -> only verified facts appear (no SecretUnverifiedSkill!)
    res_doc = client.post("/api/documents/resume", json={"opportunity_id": opp_id})
    assert res_doc.status_code == 200
    res_data = res_doc.json()
    assert "Ada Synth" in res_data["content"]
    assert "PyTorch" in res_data["content"]
    assert "SecretUnverifiedSkill" not in res_data["content"]
    assert Path(res_data["file_path"]).exists()

    cov_doc = client.post("/api/documents/cover-letter", json={"opportunity_id": opp_id})
    assert cov_doc.status_code == 200
    assert "SynthAI Labs" in cov_doc.json()["content"]
    assert "SecretUnverifiedSkill" not in cov_doc.json()["content"]

    # 5. Edit document -> saves NEW version v2 linked to opportunity, preserves v1
    edit_res = client.post(f"/api/documents/{res_data['document_id']}/edit", json={
        "content": res_data["content"] + "\n[Edited note: verified AI portfolio]"
    })
    assert edit_res.status_code == 200
    assert edit_res.json()["version"] == 2

    vers = client.get(f"/api/documents?opportunity_id={opp_id}").json()["documents"]
    assert len(vers) == 3  # resume v2, cover_letter v1, resume v1
    dl = client.get(f"/api/documents/{edit_res.json()['document_id']}/download?format=md")
    assert dl.status_code == 200 and "[Edited note: verified AI portfolio]" in dl.text

    # 6. Shortlist + negative/positive feedback adjusts ranking weights cleanly
    client.post("/api/career/ranking/weights/reset")
    w_before = client.get("/api/career/ranking/weights").json()["weights"]
    fb_neg = client.post("/api/career/feedback", json={
        "target_type": "opportunity", "target_id": opp_id, "feedback": "not_interested"
    })
    assert fb_neg.status_code == 200
    assert fb_neg.json()["weight_adjustments"]  # non-empty even without pre-cached OpportunityScore
    # At least one delta was negative before renormalization
    assert any(v < 0 for v in fb_neg.json()["weight_adjustments"].values())
    w_after = client.get("/api/career/ranking/weights").json()["weights"]
    assert abs(sum(w_after.values()) - 1.0) < 0.01
    assert w_after != w_before
    client.post("/api/career/ranking/weights/reset")

    # 7. Application tracker + follow-up LocalDraft (private SQLite, never Gmail, never sent)
    app_res = client.post("/api/career/applications", json={
        "opportunity_id": opp_id, "status": "shortlisted",
        "notes": "Confirmed eligible", "follow_up_at": "2027-02-01T09:00:00+00:00",
    })
    assert app_res.status_code == 200

    fu_res = client.post(f"/api/career/opportunities/{opp_id}/followup-draft", json={
        "recipient": "careers@synthai.example",
        "custom_note": "Sharing my PyTorch project.",
    })
    assert fu_res.status_code == 200
    draft = fu_res.json()["draft"]
    assert draft["is_gmail_draft"] is False
    assert "Ada Synth" in draft["body"]
    assert "Synthetic LLM & Agentic AI Intern" in draft["body"]
    assert draft["id"] == f1["id"] or draft["id"] >= 1
