"""Unit tests for reply-checked 10-day follow-up sweep & cooldown alignment (Phase 5)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete

from backend.approvals import service as approval_service
from backend.approvals.guards import GuardViolationError, check_email_cooldown
from backend.automation.workflows import run_professor_followup_sweep
from backend.database.models import (
    Approval,
    ApprovalEvent,
    ExternalAction,
    PaperSource,
    ProfessorContact,
    UsedApprovalNonce,
)
from backend.database.session import init_db, session_scope


@pytest.fixture(autouse=True)
def _clean_db():
    init_db()
    with session_scope() as session:
        session.execute(delete(UsedApprovalNonce))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval))
        session.execute(delete(PaperSource))
        session.execute(delete(ProfessorContact))
    yield
    with session_scope() as session:
        session.execute(delete(UsedApprovalNonce))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval))
        session.execute(delete(PaperSource))
        session.execute(delete(ProfessorContact))


def _seed_contacted_professor(
    *,
    name: str,
    email: str,
    thread_id: str,
    days_ago: int = 12,
) -> int:
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        prof = ProfessorContact(
            name=name,
            email=email,
            institution="Example Univ",
            email_verified=True,
            status="contacted",
            last_contacted_at=now - timedelta(days=days_ago),
            cooldown_until=now + timedelta(days=30 - days_ago),
            followup_due_at=now - timedelta(hours=2),
            last_thread_id=thread_id,
        )
        session.add(prof)
        session.flush()
        pid = prof.id
        session.add(
            PaperSource(
                professor_id=pid,
                source_api="arxiv",
                external_id=f"2501.{pid:05d}",
                title="Grounded Reasoning Systems",
                year=2025,
                url=f"https://arxiv.org/abs/2501.{pid:05d}",
                raw_response={"id": f"2501.{pid:05d}"},
            )
        )
    return pid


def test_reply_detected_marks_replied_and_skips_followup():
    pid = _seed_contacted_professor(
        name="Prof. Replied",
        email="replied@example.edu",
        thread_id="thread-replied",
    )
    res = run_professor_followup_sweep(
        reply_checker=lambda tid, em: True,
        dossier_trigger=lambda *a, **kw: None,
    )
    assert res["ok"] is True
    assert res["replied_skipped"] == [pid]
    assert res["staged_followups"] == []

    with session_scope() as session:
        prof = session.get(ProfessorContact, pid)
        assert prof.status == "replied"
        assert prof.followup_due_at is None
    assert approval_service.list_approvals(status="pending") == []


def test_no_reply_stages_followup_and_clears_due_date():
    pid = _seed_contacted_professor(
        name="Prof. Silent",
        email="silent@example.edu",
        thread_id="thread-silent",
    )
    res = run_professor_followup_sweep(reply_checker=lambda tid, em: False)
    assert res["ok"] is True
    assert len(res["staged_followups"]) == 1
    approval_id = res["staged_followups"][0]["approval_id"]

    ap = approval_service.get_approval(approval_id)
    assert ap["agent_type"] == "followup_email"
    assert ap["status"] == "pending"
    assert ap["payload"]["thread_id"] == "thread-silent"
    assert len(ap["payload"]["body"].split()) < 100

    with session_scope() as session:
        prof = session.get(ProfessorContact, pid)
        assert prof.followup_due_at is None

    # Running sweep again never duplicates the follow-up
    res2 = run_professor_followup_sweep(reply_checker=lambda tid, em: False)
    assert res2["checked"] == 0
    assert res2["staged_followups"] == []


def test_max_one_followup_allowed_while_cold_email_stays_blocked_30_days():
    _seed_contacted_professor(
        name="Prof. Cap",
        email="cap@example.edu",
        thread_id="thread-cap",
        days_ago=12,
    )

    # Cold professor_email MUST still be blocked by 30-day cooldown
    with pytest.raises(GuardViolationError) as exc_cold:
        check_email_cooldown("cap@example.edu", agent_type="professor_email")
    assert exc_cold.value.code == "professor_cooldown"

    # First follow-up after 12 days (>= 10-day delay) is ALLOWED
    check_email_cooldown("cap@example.edu", agent_type="followup_email")

    # Stage that single follow-up
    approval_service.request_approval(
        action_type="followup_email",
        payload={"to": "cap@example.edu", "subject": "Follow-up", "body": "Hi", "thread_id": "thread-cap"},
        summary="Follow-up #1",
        recipient="cap@example.edu",
        agent_type="followup_email",
    )

    # Second follow-up MUST be rejected (max 1 follow-up per contact)
    with pytest.raises(GuardViolationError) as exc_dup:
        check_email_cooldown("cap@example.edu", agent_type="followup_email")
    assert exc_dup.value.code == "followup_limit"
