"""Mocked unit tests for Phase 3 grounded anti-cliché drafter (zero live LLM/emails)."""
from __future__ import annotations

import json
from dataclasses import dataclass

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.agents.prof_outreach import drafter
from backend.approvals.guards import GuardViolationError
from backend.database import session as db_session
from backend.database.models import Base, PaperSource, ProfessorContact
from backend.memory import store as memory_store


@dataclass
class _FakeLLMResponse:
    text: str
    provider: str = "openai"
    model: str = "gpt-4o-mini"


class _FakeRouter:
    def __init__(self, outputs: list[str]) -> None:
        self._outputs = list(outputs)
        self.calls: list[list[dict[str, str]]] = []

    async def complete(self, agent_type: str, messages: list[dict[str, str]], **kwargs):
        self.calls.append(messages)
        text = self._outputs.pop(0)
        return _FakeLLMResponse(text=text)


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_prof_drafter.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    SessionLocal = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(eng)
    monkeypatch.setattr(db_session, "_engine", eng)
    monkeypatch.setattr(db_session, "_SessionLocal", SessionLocal)

    # Seed one verified professor + paper
    with db_session.session_scope() as session:
        prof = ProfessorContact(
            name="Dr. Asha Rao",
            institution="IISc Bengaluru",
            email="asha@iisc.ac.in",
            email_verified=True,
            status="discovered",
        )
        session.add(prof)
        session.flush()
        paper = PaperSource(
            professor_id=prof.id,
            source_api="openalex",
            external_id="https://openalex.org/W12345",
            title="Efficient Inference for Reasoning LLMs",
            year=2025,
            venue="NeurIPS",
            url="https://example.edu/paper1",
            raw_response={"id": "https://openalex.org/W12345"},
        )
        session.add(paper)
        session.flush()
        prof_id = prof.id

    yield {"engine": eng, "prof_id": prof_id, "tmp_path": tmp_path}
    eng.dispose()


def test_tex_attachment_hard_rejected():
    with pytest.raises(drafter.DraftValidationError, match="LaTeX"):
        drafter.validate_resume_attachment("data/master_resume.tex")


def test_cliche_and_word_count_and_hallucinated_citation_rejected(isolated_db):
    valid_paper = [
        {
            "source_api": "openalex",
            "external_id": "https://openalex.org/W12345",
            "title": "Efficient Inference for Reasoning LLMs",
            "year": 2025,
            "url": "https://example.edu/paper1",
        }
    ]
    # Cliché detection
    cliche_issues = drafter.validate_draft_content(
        subject="Research inquiry",
        body="I hope this email finds you well. I read Efficient Inference for Reasoning LLMs.",
        papers=valid_paper,
    )
    assert any("cliché" in i.lower() for i in cliche_issues)

    # Word count >= 180
    long_body = "Efficient Inference for Reasoning LLMs " + ("word " * 190)
    wc_issues = drafter.validate_draft_content(subject="Hi", body=long_body, papers=valid_paper)
    assert any("word limit" in i.lower() for i in wc_issues)

    # Hallucinated citation not in paper_sources
    fake_source = [{"source_api": "openalex", "external_id": "https://openalex.org/FAKE999"}]
    cite_issues = drafter.validate_draft_content(
        subject="Inquiry",
        body="I read Efficient Inference for Reasoning LLMs and had a question on latency.",
        papers=valid_paper,
        grounded_sources=fake_source,
    )
    assert any("citation grounding" in i.lower() for i in cite_issues)


@pytest.mark.asyncio
async def test_drafter_retries_once_on_cliche_and_stages_approval(isolated_db):
    tmp_pdf = isolated_db["tmp_path"] / "resume.pdf"
    tmp_pdf.write_bytes(b"%PDF-1.4\n%mock pdf\n")

    memory_store.upsert_memory(
        category="approved_preference",
        key="prof_feedback_tone",
        value="Keep drafts direct and mention PyTorch benchmarking.",
        tags=["professor_email", "rejection_feedback"],
    )

    bad_draft = json.dumps({
        "subject": "Research inquiry",
        "body": "I hope this email finds you well. I delve into Efficient Inference for Reasoning LLMs.",
    })
    good_draft = json.dumps({
        "subject": "Question on Efficient Inference for Reasoning LLMs",
        "body": (
            "Dr. Rao, I read your NeurIPS 2025 paper \"Efficient Inference for Reasoning LLMs\" "
            "and noticed your token-budget scheduling approach. I built a small PyTorch benchmark "
            "comparing speculative decoding latency on consumer GPUs. Are you taking research interns "
            "this summer? My CV is attached."
        ),
    })
    fake_router = _FakeRouter([bad_draft, good_draft])

    result = await drafter.draft_and_stage_professor_email(
        isolated_db["prof_id"],
        account_email="student@example.edu",
        resume_pdf_path=str(tmp_pdf),
        router=fake_router,
    )

    assert len(fake_router.calls) == 2
    # Memory feedback rule was injected into the prompt.
    assert "PyTorch benchmarking" in fake_router.calls[0][1]["content"]
    assert result["approval"]["status"] == "pending"
    assert result["approval"]["agent_type"] == "professor_email"
    assert result["attachment_warning"] is None
    assert len(result["grounded_sources"]) == 1


@pytest.mark.asyncio
async def test_drafter_blocks_missing_professor_email(isolated_db):
    with db_session.session_scope() as session:
        prof = ProfessorContact(
            name="Dr. No Email",
            institution="IIT Delhi",
            email=None,
            email_verified=False,
            status="discovered",
        )
        session.add(prof)
        session.flush()
        pid = prof.id

    with pytest.raises(drafter.DraftValidationError, match="no valid institutional email"):
        await drafter.draft_and_stage_professor_email(pid, router=_FakeRouter([]))
