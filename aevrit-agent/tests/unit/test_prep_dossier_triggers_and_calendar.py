"""Mocked unit tests for Phase 6D reply triggers, Calendar staging (DRY_RUN parity), Telegram & Voice."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete

from backend.agents.job_hunter import gmail_tracker
from backend.agents.prep_dossier import calendar_stager, generator
from backend.approvals import service as approval_service
from backend.automation import workflows
from backend.core import runtime_config
from backend.core.configuration import get_settings
from backend.database.models import (
    Application,
    Approval,
    ApprovalEvent,
    CalendarEventDraft,
    Document,
    EmailCache,
    ExternalAction,
    JobApplicationRun,
    Opportunity,
    OpportunityScore,
    PaperSource,
    PrepDossier,
    ProfessorContact,
    RuntimeConfig,
    UsedApprovalNonce,
)
from backend.database.session import init_db, session_scope
from backend.integrations.telegram.bot import TelegramApprovalBot, build_callback_data
from backend.llm_router.router import LLMResult
from backend.voice import intent_router


class _ClassifyRouter:
    def __init__(self, label: str = "interview"):
        self.label = label

    async def complete(self, agent_type: str, messages, **kwargs):
        if agent_type == "prep_dossier":
            return LLMResult(
                ok=True,
                text=json.dumps({"executive_brief": "Mocked dossier brief."}),
                provider="gemini",
                model="gemini-2.5-flash",
            )
        return LLMResult(ok=True, text=self.label, provider="hermes_ollama", model="hermes3")


@pytest.fixture(autouse=True)
def _clean_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    init_db()
    monkeypatch.setattr(get_settings(), "dossiers_dir", tmp_path / "dossiers")
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-hmac-key-phase6d-0123456789abcdef")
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
        session.execute(delete(EmailCache))
        session.execute(delete(PaperSource))
        session.execute(delete(ProfessorContact))
        session.execute(delete(Application))
        session.execute(delete(Opportunity))
        session.execute(delete(RuntimeConfig))
    runtime_config.update_runtime_config({"dry_run": True, "auto_prep_dossier": True})
    yield


def _create_sample_dossier(event_dt: datetime | None = None) -> int:
    with session_scope() as session:
        row = PrepDossier(
            dossier_type="job_interview",
            title="Interview Prep: ML Intern (Acme AI)",
            event_datetime=event_dt,
            summary="Review PyTorch and RAG.",
            structured_content={"executive_brief": "Review PyTorch and RAG."},
            grounded_sources=[],
            markdown_filename="job_acme_12345678.md",
            calendar_approval_ids=[],
            status="ready",
        )
        session.add(row)
        session.flush()
        return row.id


def test_calendar_stager_1_block_default_and_2_blocks_when_36h_ahead():
    now = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)

    # No event_datetime -> 1 focused 90-min block (tomorrow 19:00-20:30)
    d1 = _create_sample_dossier(event_dt=None)
    res1 = calendar_stager.stage_calendar_prep_blocks(d1, now=now)
    assert res1["staged_count"] == 1
    assert len(res1["approval_ids"]) == 1
    assert res1["slots"][0]["start_time"] == "19:00"
    assert res1["slots"][0]["end_time"] == "20:30"

    # Duplicate call returns existing active approval without creating another
    dup = calendar_stager.stage_calendar_prep_blocks(d1, now=now)
    assert dup["deduplicated"] is True
    assert dup["approval_ids"] == res1["approval_ids"]

    # Event >= 36h ahead -> 2 blocks (Deep Dive + Mock Q&A)
    d2 = _create_sample_dossier(event_dt=now + timedelta(days=4))
    res2 = calendar_stager.stage_calendar_prep_blocks(d2, now=now)
    assert res2["staged_count"] == 2
    assert len(res2["approval_ids"]) == 2
    assert "Deep Dive" in res2["slots"][0]["title"]
    assert "Mock Q&A" in res2["slots"][1]["title"]


def test_staged_calendar_approval_executes_cleanly_in_dry_run(monkeypatch: pytest.MonkeyPatch):
    from backend import main
    from backend.integrations.calendar import service as cal_svc

    called_google = []
    monkeypatch.setattr(cal_svc, "_service", lambda: called_google.append("hit"))
    monkeypatch.setattr(
        cal_svc,
        "connection_status",
        lambda: {"connected": True, "can_write_events": False, "account_email": "user@example.test"},
    )

    d_id = _create_sample_dossier(event_dt=None)
    staged = calendar_stager.stage_calendar_prep_blocks(d_id)
    aid = staged["approval_ids"][0]

    approval = approval_service.get_approval(aid)
    assert approval is not None
    assert approval["action_type"] == "calendar_create"
    assert approval["status"] == "pending"
    assert "event" in approval["payload"]
    assert "start" in approval["payload"]["event"]
    assert "end" in approval["payload"]["event"]

    approval_service.decide(aid, "approve", actor="user@example.test")
    exec_res = main.execute_approval(aid, human_session={"account_email": "user@example.test"})
    assert exec_res["executed"] is True
    assert exec_res["dry_run"] is True
    assert called_google == []  # Zero direct Google Calendar API calls in DRY_RUN


@pytest.mark.asyncio
async def test_gmail_tracker_interview_triggers_dossier_and_respects_opt_out():
    with session_scope() as session:
        opp = Opportunity(
            dedup_key="test:beta:ai",
            company="BetaCorp",
            title="AI Intern",
            description="LLMs and FastAPI",
            source="lever",
        )
        session.add(opp)
        session.flush()
        app = Application(opportunity_id=opp.id, status="applied")
        session.add(app)
        session.flush()
        app_id = app.id

    # Auto-trigger ON
    res = await gmail_tracker.track_gmail_applications(
        router=_ClassifyRouter("interview"),
        messages_override=[
            {
                "id": "gm-int-1",
                "thread_id": "th-1",
                "from": "recruiter@betacorp.example",
                "subject": "Interview invitation for AI Intern",
                "snippet": "Can we talk on 2027-01-10 11:00?",
            }
        ],
    )
    assert res["updated"] == 1
    assert res["events"][0]["dossier_id"] is not None

    with session_scope() as session:
        d = session.get(PrepDossier, res["events"][0]["dossier_id"])
        assert d is not None
        assert d.application_id == app_id
        assert len(d.calendar_approval_ids or []) >= 1

    # Opt-out: auto_prep_dossier=False
    runtime_config.update_runtime_config({"auto_prep_dossier": False})
    res2 = await gmail_tracker.track_gmail_applications(
        router=_ClassifyRouter("assessment"),
        messages_override=[
            {
                "id": "gm-int-2",
                "thread_id": "th-2",
                "from": "recruiter@betacorp.example",
                "subject": "Coding assessment link",
                "snippet": "Please complete in 48 hours.",
            }
        ],
    )
    assert res2["events"][0]["dossier_id"] is None


@pytest.mark.asyncio
async def test_professor_reply_sweep_async_triggers_lab_dossier():
    past = datetime.now(timezone.utc) - timedelta(days=1)
    with session_scope() as session:
        prof = ProfessorContact(
            name="Dr. Grace Hopper",
            institution="MIT",
            email="grace@mit.edu",
            email_verified=True,
            status="contacted",
            last_thread_id="th-grace-1",
            followup_due_at=past,
        )
        session.add(prof)
        session.flush()
        pid = prof.id
        session.add(
            PaperSource(
                professor_id=pid,
                source_api="arxiv",
                external_id="2501.00001",
                title="Compilers for AI",
                year=2025,
                raw_response={"id": "2501.00001"},
            )
        )

    res = await workflows.run_professor_followup_sweep_async(
        reply_checker=lambda tid, em: {
            "message_id": "reply-grace-1",
            "subject": "Re: Research internship",
            "snippet": "Happy to meet next week!",
        }
    )
    assert pid in res["replied_skipped"]
    assert res["staged_followups"] == []
    assert len(res["dossiers_created"]) == 1


@pytest.mark.asyncio
async def test_telegram_dossier_alert_fail_closed_and_callback_limit():
    d_id = _create_sample_dossier()
    staged = calendar_stager.stage_calendar_prep_blocks(d_id)
    aid = staged["approval_ids"][0]
    assert len(build_callback_data("approve", aid).encode("utf-8")) < 64

    # Empty allowlist -> fail-closed
    disabled_bot = TelegramApprovalBot(bot_token="tok", allowed_chat_ids=[])
    r_disabled = await disabled_bot.send_dossier_ready_alert({"id": d_id, "title": "T"}, [aid])
    assert r_disabled["sent"] is False
    assert r_disabled["reason"] == "bot_disabled_fail_closed"

    # Configured bot sends text + card
    enabled_bot = TelegramApprovalBot(bot_token="tok", allowed_chat_ids=["12345"])
    mock_send = AsyncMock(return_value={"ok": True})
    enabled_bot.send_text_message = mock_send  # type: ignore[method-assign]
    r_ok = await enabled_bot.send_dossier_ready_alert({"id": d_id, "title": "Interview Prep", "dossier_type": "job_interview"}, [aid])
    assert r_ok["sent"] is True
    assert r_ok["cards_sent"] == 1
    assert mock_send.await_count == 2


def test_voice_morning_briefing_mentions_ready_prep_dossiers():
    _create_sample_dossier()
    text, _ids = intent_router._build_morning_briefing_text()
    assert "prep dossier" in text.lower()
    assert "Acme AI" in text
