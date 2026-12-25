"""Mocked unit tests for Job Hunter read-only Gmail status tracker (Phase 4)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from backend.agents.job_hunter import gmail_tracker
from backend.database.models import Application, EmailCache, Opportunity
from backend.database.session import init_db, session_scope


class _FakeClassifierRouter:
    def __init__(self, label: str):
        self.label = label
        self.calls = 0

    async def complete(self, agent_type: str, messages: list[dict], **kwargs):
        self.calls += 1
        return SimpleNamespace(content=self.label, provider="hermes_ollama", model="hermes3:8b")


@pytest.fixture(autouse=True)
def _clean_db():
    init_db()
    with session_scope() as session:
        session.execute(delete(EmailCache))
        session.execute(delete(Application))
        session.execute(delete(Opportunity))
    yield


@pytest.mark.asyncio
async def test_gmail_tracker_classifies_and_is_idempotent():
    with session_scope() as session:
        opp = Opportunity(
            dedup_key="gmail-track-1",
            company="OpenResearch",
            title="AI Research Intern",
            application_url="https://boards.greenhouse.io/openresearch/jobs/1",
            source="greenhouse",
        )
        session.add(opp)
        session.flush()
        app = Application(opportunity_id=opp.id, status="applied", notes="Initial submit")
        session.add(app)
        session.flush()
        app_id = app.id

    msgs = [
        {
            "id": "msg-abc-123",
            "thread_id": "thr-1",
            "from": "recruiting@openresearch.ai",
            "subject": "Interview Invitation — AI Research Intern",
            "snippet": "We would love to schedule a technical interview at OpenResearch.",
        }
    ]
    router = _FakeClassifierRouter("interview")

    from backend.core import runtime_config
    runtime_config.update_runtime_config({"auto_prep_dossier": False})
    try:
        first = await gmail_tracker.track_gmail_applications(router=router, messages_override=msgs)
    finally:
        runtime_config.update_runtime_config({"auto_prep_dossier": True})
    assert first["checked"] == 1
    assert first["updated"] == 1
    assert first["skipped_duplicates"] == 0
    assert first["events"][0]["new_status"] == "interview_scheduled"
    assert router.calls == 1

    with session_scope() as session:
        app = session.get(Application, app_id)
        assert app.status == "interview_scheduled"
        assert "[gmail:msg-abc-123]" in (app.notes or "")

    # Second run with the same Gmail message_id must be completely idempotent
    second = await gmail_tracker.track_gmail_applications(router=router, messages_override=msgs)
    assert second["checked"] == 1
    assert second["updated"] == 0
    assert second["skipped_duplicates"] == 1
    assert router.calls == 1  # did not re-call LLM
