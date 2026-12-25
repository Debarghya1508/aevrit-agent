"""Mocked unit tests for Phase 3 professor email executor (DRY_RUN vs live, cooldown, no premature follow-up)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.agents.prof_outreach import executor as prof_executor
from backend.approvals import service as approval_service
from backend.approvals.guards import GuardViolationError
from backend.core import runtime_config
from backend.database import session as db_session
from backend.database.models import Approval, Base, PaperSource, ProfessorContact


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-phase3-hmac-key-do-not-use-in-prod-123456")
    db_file = tmp_path / "test_prof_exec.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    SessionLocal = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(eng)
    monkeypatch.setattr(db_session, "_engine", eng)
    monkeypatch.setattr(db_session, "_SessionLocal", SessionLocal)

    pdf_path = tmp_path / "cv.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n%test cv bytes\n")

    with db_session.session_scope() as session:
        prof = ProfessorContact(
            name="Dr. Asha Rao",
            institution="IISc Bengaluru",
            email="asha@iisc.ac.in",
            email_verified=True,
            status="drafted",
        )
        session.add(prof)
        session.flush()
        session.add(
            PaperSource(
                professor_id=prof.id,
                source_api="openalex",
                external_id="https://openalex.org/W12345",
                title="Efficient Inference for Reasoning LLMs",
                year=2025,
                raw_response={"id": "https://openalex.org/W12345"},
            )
        )
        prof_id = prof.id

    payload = {
        "to": "asha@iisc.ac.in",
        "subject": "Question on Efficient Inference for Reasoning LLMs",
        "body": "Dr. Rao, I read Efficient Inference for Reasoning LLMs and had a quick question.",
        "professor_id": prof_id,
        "grounded_sources": [
            {"source_api": "openalex", "external_id": "https://openalex.org/W12345"}
        ],
        "attachment_path": str(pdf_path),
    }
    yield {"prof_id": prof_id, "payload": payload, "pdf_path": pdf_path}
    eng.dispose()


def test_dry_run_builds_mime_hashes_pdf_and_does_not_dispatch(isolated_env):
    runtime_config.update_runtime_config({"dry_run": True})
    appr = approval_service.request_approval(
        action_type="professor_email",
        payload=isolated_env["payload"],
        account_email="student@example.edu",
        recipient="asha@iisc.ac.in",
        agent_type="professor_email",
        enforce_guards=True,
    )
    approval_service.decide(appr["id"], "approve", actor="student@example.edu")

    with patch.object(prof_executor, "_dispatch_gmail_mime") as mock_send:
        out = prof_executor.execute_professor_email_approval(appr["id"], actor="student@example.edu")

    mock_send.assert_not_called()
    assert out["executed"] is True
    assert out["dry_run"] is True
    assert out["result"]["attachment"]["attached"] is True
    assert len(out["result"]["attachment"]["sha256"]) == 64
    assert out["result"]["headers"]["To"] == "asha@iisc.ac.in"

    # No premature followup_email approval staged.
    with db_session.session_scope() as session:
        followups = session.query(Approval).filter(Approval.agent_type == "followup_email").all()
        assert followups == []


def test_live_dispatch_updates_crm_without_staging_followup(isolated_env):
    runtime_config.update_runtime_config({"dry_run": False, "professor_cooldown_days": 30, "followup_delay_days": 10})
    appr = approval_service.request_approval(
        action_type="professor_email",
        payload=isolated_env["payload"],
        account_email="student@example.edu",
        recipient="asha@iisc.ac.in",
        agent_type="professor_email",
        enforce_guards=True,
    )
    approval_service.decide(appr["id"], "approve", actor="student@example.edu")

    with patch.object(
        prof_executor,
        "_dispatch_gmail_mime",
        return_value={"sent_message_id": "msg_123", "thread_id": "thr_456"},
    ) as mock_send:
        out = prof_executor.execute_professor_email_approval(appr["id"], actor="student@example.edu")

    mock_send.assert_called_once()
    assert out["dry_run"] is False
    assert out["result"]["external_message_id"] == "msg_123"
    assert out["result"]["thread_id"] == "thr_456"

    with db_session.session_scope() as session:
        prof = session.get(ProfessorContact, isolated_env["prof_id"])
        assert prof.status == "contacted"
        assert prof.last_contacted_at is not None
        assert prof.cooldown_until is not None
        assert prof.followup_due_at is not None
        assert prof.last_thread_id == "thr_456"

        # Verify NO premature followup_email Approval was created.
        followups = session.query(Approval).filter(Approval.agent_type == "followup_email").all()
        assert followups == []


def test_cooldown_blocks_second_email_within_30_days(isolated_env):
    now = datetime.now(timezone.utc)
    with db_session.session_scope() as session:
        prof = session.get(ProfessorContact, isolated_env["prof_id"])
        prof.last_contacted_at = now - timedelta(days=5)
        prof.cooldown_until = now + timedelta(days=25)

    with pytest.raises(GuardViolationError) as exc_info:
        approval_service.request_approval(
            action_type="professor_email",
            payload=isolated_env["payload"],
            account_email="student@example.edu",
            recipient="asha@iisc.ac.in",
            agent_type="professor_email",
            enforce_guards=True,
        )
    assert exc_info.value.code == "professor_cooldown"
