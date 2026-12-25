"""Mocked unit tests for Phase 6D Prep Dossier Generator."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import delete, select

from backend.agents.prep_dossier import generator
from backend.core.configuration import get_settings
from backend.database.models import (
    Application,
    Approval,
    ApprovalEvent,
    CalendarEventDraft,
    Document,
    ExternalAction,
    JobApplicationRun,
    Opportunity,
    OpportunityScore,
    PaperSource,
    PrepDossier,
    ProfessorContact,
    UsedApprovalNonce,
)
from backend.database.session import init_db, session_scope
from backend.llm_router.router import LLMResult


class _FakeRouter:
    def __init__(self, payload: dict, provider: str = "gemini", model: str = "gemini-2.5-flash"):
        self.payload = payload
        self.provider = provider
        self.model = model
        self.calls: list[str] = []

    async def complete(self, agent_type: str, messages, **kwargs):
        self.calls.append(agent_type)
        return LLMResult(
            ok=True,
            text=json.dumps(self.payload),
            provider=self.provider,
            model=self.model,
        )


@pytest.fixture(autouse=True)
def _clean_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    init_db()
    monkeypatch.setattr(get_settings(), "dossiers_dir", tmp_path / "dossiers")
    with session_scope() as session:
        session.execute(delete(PrepDossier))
        session.execute(delete(CalendarEventDraft))
        session.execute(delete(JobApplicationRun))
        session.execute(delete(Document))
        session.execute(delete(OpportunityScore))
        session.execute(delete(UsedApprovalNonce))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval))
        session.execute(delete(PaperSource))
        session.execute(delete(ProfessorContact))
        session.execute(delete(Application))
        session.execute(delete(Opportunity))
    yield


def test_safe_zoneinfo_falls_back_on_missing_tzdata(monkeypatch: pytest.MonkeyPatch):
    from zoneinfo import ZoneInfoNotFoundError

    def _boom(_name: str):
        raise ZoneInfoNotFoundError("no tzdata")

    monkeypatch.setattr(generator, "ZoneInfo", _boom)
    ist = generator.safe_zoneinfo("Asia/Kolkata")
    assert ist.utcoffset(datetime.now(timezone.utc)).total_seconds() == 5.5 * 3600
    utc = generator.safe_zoneinfo("America/NonExistent")
    assert utc == timezone.utc


def test_extract_event_datetime_iso_and_natural():
    dt1 = generator.extract_event_datetime("Let's meet on 2027-01-15 14:30 IST.", tz_name="Asia/Kolkata")
    assert dt1 is not None and dt1.tzinfo == timezone.utc
    assert dt1.year == 2027 and dt1.month == 1 and dt1.day == 15

    dt2 = generator.extract_event_datetime("Available January 20, 2027 at 10:00 AM", tz_name="Asia/Kolkata")
    assert dt2 is not None and dt2.month == 1 and dt2.day == 20

    assert generator.extract_event_datetime("Thanks for reaching out!") is None


@pytest.mark.asyncio
async def test_lab_meeting_dossier_strips_hallucinated_papers_from_both_fields():
    with session_scope() as session:
        prof = ProfessorContact(
            name="Dr. Ada Lovelace",
            institution="IISc Bengaluru",
            email="ada@iisc.ac.in",
            email_verified=True,
            research_topics=["LLM reasoning"],
            status="replied",
        )
        session.add(prof)
        session.flush()
        pid = prof.id
        p_ids = []
        for i in range(3):
            ps = PaperSource(
                professor_id=pid,
                source_api="openalex",
                external_id=f"https://openalex.org/W100{i}",
                title=f"Verified Paper {i} on Neural Agents",
                year=2025,
                venue="NeurIPS",
                url=f"https://example.org/p{i}",
                abstract_snippet=f"Method {i} improves reasoning.",
                raw_response={"id": f"W100{i}"},
            )
            session.add(ps)
            session.flush()
            p_ids.append(ps.id)

    fake_llm = _FakeRouter(
        {
            "executive_brief": "Strong fit for agentic reasoning lab.",
            "key_papers_breakdown": [
                {
                    "paper_source_id": p_ids[0],
                    "external_id": "https://openalex.org/W1000",
                    "title": "Verified Paper 0 on Neural Agents",
                    "core_method": "Tree-of-Thought planning",
                    "key_limitation": "Compute overhead",
                    "talking_point": "Pruning heuristics",
                },
                {
                    "paper_source_id": 999999,
                    "external_id": "https://arxiv.org/abs/9999.99999",
                    "title": "HALLUCINATED FAKE PAPER 2026",
                    "core_method": "Magic",
                },
            ],
            "project_overlap_map": [{"project": "AEVRIT", "connection": "Multi-agent routing"}],
            "likely_technical_questions": [{"question": "Explain pruning", "answer_framework": "Beam search"}],
            "smart_questions_to_ask": ["How do you bound branching factor?"],
            "prep_checklist_48h": ["Re-read Paper 0 section 3"],
            "grounded_sources": [
                {"paper_source_id": p_ids[0], "external_id": "https://openalex.org/W1000"},
                {"paper_source_id": 888888, "external_id": "fake:123", "title": "Fake Source"},
            ],
        }
    )

    dossier = await generator.generate_lab_meeting_dossier(
        pid,
        trigger_message_id="msg-lab-1",
        reply_text="Let's chat on 2027-02-10 15:00 about your research.",
        router=fake_llm,
    )
    assert dossier["dossier_type"] == "lab_meeting"
    assert dossier["deduplicated"] is False
    assert fake_llm.calls == ["prep_dossier"]

    # Hallucinated paper MUST be stripped from BOTH key_papers_breakdown and grounded_sources
    breakdown = dossier["structured_content"]["key_papers_breakdown"]
    assert len(breakdown) == 1
    assert breakdown[0]["external_id"] == "https://openalex.org/W1000"
    assert "HALLUCINATED" not in json.dumps(dossier["structured_content"])
    assert len(dossier["grounded_sources"]) == 1
    assert dossier["grounded_sources"][0]["external_id"] == "https://openalex.org/W1000"

    # Markdown written inside dossiers_dir without hallucinated paper
    md_path = get_settings().dossiers_dir / dossier["markdown_filename"]
    assert md_path.exists()
    md_text = md_path.read_text(encoding="utf-8")
    assert "Verified Paper 0 on Neural Agents" in md_text
    assert "HALLUCINATED" not in md_text

    # Idempotency check on (dossier_type, professor_id, trigger_message_id)
    dup = await generator.generate_lab_meeting_dossier(
        pid, trigger_message_id="msg-lab-1", router=fake_llm
    )
    assert dup["deduplicated"] is True
    assert dup["id"] == dossier["id"]
    assert len(fake_llm.calls) == 1  # LLM NOT called a second time


@pytest.mark.asyncio
async def test_lab_meeting_dossier_supplements_when_fewer_than_3_papers(monkeypatch: pytest.MonkeyPatch):
    with session_scope() as session:
        prof = ProfessorContact(
            name="Dr. Alan Turing",
            institution="Cambridge",
            research_topics=["computability"],
            status="replied",
        )
        session.add(prof)
        session.flush()
        pid = prof.id

    async def _fake_openalex(topic: str, **kwargs):
        return [
            {
                "source_api": "openalex",
                "external_id": f"W-SUP-{i}",
                "title": f"Supplemented Paper {i}",
                "year": 2025,
                "venue": "ICML",
                "url": f"https://example.org/sup/{i}",
                "abstract_snippet": "Verified abstract.",
                "raw_response": {"id": f"W-SUP-{i}"},
            }
            for i in range(3)
        ]

    monkeypatch.setattr(generator, "fetch_openalex_works", _fake_openalex)

    fake_llm = _FakeRouter({"executive_brief": "Supplemented brief."})
    dossier = await generator.generate_lab_meeting_dossier(pid, router=fake_llm)
    assert len(dossier["grounded_sources"]) >= 1
    with session_scope() as session:
        stored = session.execute(select(PaperSource).where(PaperSource.professor_id == pid)).scalars().all()
        assert len(stored) == 3


@pytest.mark.asyncio
async def test_job_interview_dossier_grounded_in_opportunity():
    with session_scope() as session:
        opp = Opportunity(
            dedup_key="test:acme:ml-intern",
            company="Acme AI",
            title="ML Engineering Intern",
            description="Build PyTorch evaluation pipelines and RAG services.",
            required_skills=["Python", "PyTorch"],
            application_url="https://jobs.example.org/acme-ml",
            source="greenhouse",
        )
        session.add(opp)
        session.flush()
        app = Application(opportunity_id=opp.id, status="interview_scheduled")
        session.add(app)
        session.flush()
        app_id = app.id

    fake_llm = _FakeRouter(
        {
            "executive_brief": "Focus on PyTorch evals and RAG.",
            "role_and_stack_breakdown": ["PyTorch training", "RAG retrieval"],
            "project_overlap_map": [{"project": "JARVIS", "connection": "FTS5 RAG"}],
            "likely_technical_questions": [{"question": "RAG latency?", "answer_framework": "Hybrid BM25"}],
            "smart_questions_to_ask": ["How do you evaluate hallucinations?"],
            "prep_checklist_48h": ["Review PyTorch AMP"],
        }
    )
    dossier = await generator.generate_job_interview_dossier(
        app_id, trigger_message_id="msg-job-1", router=fake_llm
    )
    assert dossier["dossier_type"] == "job_interview"
    assert dossier["grounded_sources"][0]["company"] == "Acme AI"
    assert (get_settings().dossiers_dir / dossier["markdown_filename"]).exists()
