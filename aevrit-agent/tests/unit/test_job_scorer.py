"""Mocked unit tests for Job Hunter Gemini fit scorer & tailorer (Phase 4)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from backend.agents.job_hunter import scorer
from backend.agents.job_hunter.profile_loader import ResumeUploadError, validate_resume_pdf_upload
from backend.database.models import Application, Approval, ApprovalEvent, Document, JobApplicationRun, Opportunity, OpportunityScore
from backend.database.session import init_db, session_scope


class _FakeRouter:
    def __init__(self, payload: dict):
        self.payload = payload
        self.calls: list[dict] = []

    async def complete(self, agent_type: str, messages: list[dict], **kwargs):
        self.calls.append({"agent_type": agent_type, "messages": messages})
        return SimpleNamespace(
            content=json.dumps(self.payload),
            provider="gemini",
            model="gemini-2.5-flash",
        )


@pytest.fixture(autouse=True)
def _clean_db():
    init_db()
    with session_scope() as session:
        session.execute(delete(JobApplicationRun))
        session.execute(delete(OpportunityScore))
        session.execute(delete(Application))
        session.execute(delete(Document))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(Approval).where(Approval.agent_type == "job_apply"))
        session.execute(delete(Opportunity))
    yield


def _seed_opp(url: str, title: str = "AI Research Intern", company: str = "AcmeAI") -> int:
    with session_scope() as session:
        opp = Opportunity(
            dedup_key=f"test:{url}",
            company=company,
            title=title,
            description="Looking for Python, PyTorch, and LLM agents experience.",
            location="Remote",
            remote=True,
            application_url=url,
            source="greenhouse",
        )
        session.add(opp)
        session.flush()
        return opp.id


def test_validate_resume_pdf_rejects_tex():
    with pytest.raises(ResumeUploadError, match=r"\.tex"):
        validate_resume_pdf_upload("data/master_resume.tex")


@pytest.mark.asyncio
async def test_score_and_stage_high_score_creates_approval(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 dummy")
    opp_id = _seed_opp("https://boards.greenhouse.io/acme/jobs/777")

    fake_router = _FakeRouter(
        {
            "match_score": 88,
            "matched_skills": ["Python", "PyTorch", "LLMs"],
            "missing_gaps": ["CUDA"],
            "rationale": "Strong alignment with LLM agents and PyTorch.",
            "tailored_resume_bullets": ["Built multi-agent LLM pipeline in Python."],
            "cover_letter": "Excited to contribute to AcmeAI's research team.",
            "form_fields": {
                "full_name": "Jane Doe",
                "email": "jane@example.com",
            },
        }
    )

    res = await scorer.score_and_stage_opportunities(
        opportunity_ids=[opp_id],
        min_match_score=70,
        account_email="jane@example.com",
        resume_pdf_path=str(pdf),
        router=fake_router,
    )
    assert res["staged_count"] == 1
    staged = res["staged"][0]
    assert staged["match_score"] == 88.0
    assert staged["model_used"] == "gemini:gemini-2.5-flash"
    assert fake_router.calls[0]["agent_type"] == "job_apply"

    # Re-running skips duplicate URL automatically
    res_dup = await scorer.score_and_stage_opportunities(
        opportunity_ids=[opp_id],
        min_match_score=70,
        resume_pdf_path=str(pdf),
        router=fake_router,
    )
    assert res_dup["staged_count"] == 0
    assert len(res_dup["skipped_duplicates"]) == 1


@pytest.mark.asyncio
async def test_score_and_stage_skips_below_threshold(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 dummy")
    opp_id = _seed_opp("https://boards.greenhouse.io/acme/jobs/111", title="Unrelated Role")

    fake_router = _FakeRouter(
        {
            "match_score": 42,
            "matched_skills": [],
            "missing_gaps": ["COBOL"],
            "rationale": "Low alignment.",
            "tailored_resume_bullets": [],
            "cover_letter": "",
            "form_fields": {},
        }
    )

    res = await scorer.score_and_stage_opportunities(
        opportunity_ids=[opp_id],
        min_match_score=70,
        resume_pdf_path=str(pdf),
        router=fake_router,
    )
    assert res["staged_count"] == 0
    assert len(res["skipped_low_score"]) == 1
    assert res["skipped_low_score"][0]["match_score"] == 42.0


@pytest.mark.asyncio
async def test_score_and_stage_rejects_tex_upload():
    opp_id = _seed_opp("https://boards.greenhouse.io/acme/jobs/222")
    with pytest.raises(ResumeUploadError):
        await scorer.score_and_stage_opportunities(
            opportunity_ids=[opp_id],
            resume_pdf_path="data/master_resume.tex",
            router=_FakeRouter({"match_score": 90}),
        )
