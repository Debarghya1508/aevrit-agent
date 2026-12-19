"""Regression tests for the deterministic Command-Centre brief tool (audit A2)."""
from __future__ import annotations

import pytest

from backend.brief.tool import build_brief, is_brief_request, render_brief_text


@pytest.mark.parametrize(
    "message,expected",
    [
        ("brief", True),
        ("Brief", True),
        ("give me my morning brief", True),
        ("evening briefing", True),
        ("summary", True),
        ("what did I miss", True),
        ("What did I miss?", True),
        ("my mail", True),
        ("my messages", True),
        ("WhatsApp update", True),
        ("LinkedIn update", True),
        ("any notifications?", True),
        ("catch me up", True),
        ("What needs my attention today?", True),
        ("Summarize my recent communications", True),
        ("Show my latest emails and WhatsApp messages", True),
        ("brief please", True),
        # Write intents must NOT route to the brief tool.
        ("send a brief email to John", False),
        ("draft a reply", False),
        ("summarize this document", False),
        ("summarize the attached PDF", False),
        ("", False),
    ],
)
def test_is_brief_request(message: str, expected: bool) -> None:
    assert is_brief_request(message) is expected


def test_build_brief_sections_are_honest() -> None:
    brief = build_brief()
    assert brief["kind"] == "brief"
    assert set(brief["sections"].keys()) == {
        "mail", "linkedin", "whatsapp", "calendar", "deadlines", "approvals",
    }
    for name, section in brief["sections"].items():
        assert section["status"] in {"ok", "empty", "disconnected", "error"}, (name, section)


def test_render_brief_text_contains_all_sections() -> None:
    brief = build_brief()
    text = render_brief_text(brief)
    for header in ("MAIL", "LINKEDIN", "WHATSAPP", "CALENDAR", "DEADLINES", "APPROVALS"):
        assert header in text
    assert "Synced:" in text


def test_brief_no_fabricated_content() -> None:
    """Sections must never contain lorem/demo markers — real data or honest states only."""
    brief = build_brief()
    text = render_brief_text(brief).lower()
    for marker in ("lorem", "ipsum", "sample data", "demo data", "mock", "fake"):
        assert marker not in text


def test_whatsapp_section_reports_disconnected() -> None:
    """With webhook disconnected, section must say so (not omit or invent)."""
    section = build_brief(["whatsapp"])["sections"]["whatsapp"]
    assert section["status"] in {"disconnected", "ok", "empty", "error"}
    if section["status"] == "disconnected":
        assert "blocker" in section or "not connected" in render_brief_text(
            build_brief(["whatsapp"])
        ).lower()


def test_calendar_uses_normalized_service_dates(monkeypatch) -> None:
    from backend.integrations.calendar import service

    monkeypatch.setattr(service, "list_upcoming_events", lambda **_: {
        "events": [{"summary": "Synthetic meeting", "start": "2030-04-01T10:00:00Z", "end": "2030-04-01T11:00:00Z"}]
    })
    section = build_brief(["calendar"])["sections"]["calendar"]
    assert section["status"] == "ok"
    assert section["events"][0]["start"] == "2030-04-01T10:00:00Z"


def test_calendar_link_is_restricted_to_google_calendar():
    from backend.brief.tool import _calendar_source_url
    assert _calendar_source_url("https://calendar.google.com/calendar/event?eid=synthetic")
    assert _calendar_source_url("https://calendar.google.com.evil.test/event") is None
    assert _calendar_source_url("javascript:alert(1)") is None


def test_brief_isolates_section_failure(monkeypatch) -> None:
    from backend.brief import tool

    def fail():
        raise RuntimeError("private provider error")

    monkeypatch.setitem(tool.SECTION_BUILDERS, "mail", fail)
    monkeypatch.setitem(tool.SECTION_BUILDERS, "calendar", lambda: {"status": "empty"})
    brief = build_brief(["mail", "calendar"])
    assert brief["sections"]["mail"]["status"] == "error"
    assert "private provider error" not in str(brief)
    assert brief["sections"]["calendar"]["status"] == "empty"


def test_brief_gmail_uses_actual_bounded_metadata(monkeypatch) -> None:
    from backend.integrations.gmail import service

    calls = []
    def list_messages(**kwargs):
        calls.append(kwargs)
        return [service.GmailMessage(id="synthetic-id", from_addr="sender@example.test", subject="Interview")], None

    monkeypatch.setattr(service, "list_messages", list_messages)
    section = build_brief(["mail"])["sections"]["mail"]
    assert calls == [{"max_results": 20}]
    assert section["top"][0]["title"] == "Interview"
    assert section["important_count"] == 1


def test_failed_gmail_metadata_is_not_reported_as_empty(monkeypatch) -> None:
    from backend.integrations.gmail import service

    class Request:
        def execute(self):
            return {"messages": [{"id": "synthetic-id"}]}

    class Messages:
        def list(self, **kwargs):
            return Request()
        def get(self, **kwargs):
            return object()

    class Users:
        def messages(self):
            return Messages()

    class Api:
        def users(self):
            return Users()
        def new_batch_http_request(self):
            return Batch()

    class Batch:
        def add(self, request, callback):
            self.callback = callback
        def execute(self, **kwargs):
            self.callback("1", None, RuntimeError("private provider failure"))

    monkeypatch.setattr(service, "_service", lambda: Api())
    section = build_brief(["mail"])["sections"]["mail"]
    assert section["status"] == "error"
    assert "private provider failure" not in str(section)


def test_gmail_uses_discovered_batch_endpoint_and_authorized_transport(monkeypatch) -> None:
    from backend.integrations.gmail import service
    transport = object()
    observed = {}

    class Request:
        def execute(self):
            return {"messages": [{"id": "synthetic-id"}]}

    class Messages:
        def list(self, **kwargs):
            return Request()
        def get(self, **kwargs):
            return object()

    class Batch:
        def add(self, request, callback):
            self.callback = callback
        def execute(self, **kwargs):
            observed.update(kwargs)
            self.callback("1", {"id": "synthetic-id", "threadId": "thread-1"}, None)

    class Api:
        _http = transport
        def users(self):
            return self
        def messages(self):
            return Messages()
        def new_batch_http_request(self):
            observed["discovered"] = True
            return Batch()

    monkeypatch.setattr(service, "_service", lambda: Api())
    messages, _ = service.list_messages(max_results=1)
    assert observed == {"discovered": True, "http": transport}
    assert messages[0].thread_id == "thread-1"


def test_partial_gmail_results_remain_visible_and_labeled(monkeypatch) -> None:
    from backend.integrations.gmail import service
    from backend.main import gmail_messages

    def partial(**kwargs):
        raise service.GmailPartialFetchError(
            [service.GmailMessage(id="synthetic-id", thread_id="synthetic-thread", subject="Synthetic interview")],
            "synthetic-next", 2,
        )

    monkeypatch.setattr(service, "list_messages", partial)
    section = build_brief(["mail"])["sections"]["mail"]
    assert section["status"] == "ok"
    assert section["top"][0]["thread_id"] == "synthetic-thread"
    assert "Partial results: 2" in section["note"]
    response = gmail_messages()
    assert response["partial"] is True and response["failed_count"] == 2
    assert response["messages"][0]["id"] == "synthetic-id"


def test_deadlines_include_followups_but_exclude_demo_and_past_deadlines(monkeypatch) -> None:
    from contextlib import contextmanager
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from backend.database import session as db
    from backend.database.models import Application, Base, Opportunity

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        real = Opportunity(dedup_key="synthetic-test-user-record", title="User entry", source="manual",
                           deadline=now + timedelta(days=3))
        demo = Opportunity(dedup_key="synthetic-test-fixture", title="Demo", source="synthetic_fixture",
                           deadline=now + timedelta(days=1))
        past = Opportunity(dedup_key="synthetic-test-past", title="Expired", source="manual",
                           deadline=now - timedelta(days=1))
        session.add_all([real, demo, past])
        session.flush()
        session.add(Application(opportunity_id=real.id, follow_up_at=now + timedelta(days=2)))
        session.commit()

    @contextmanager
    def isolated_session():
        with Session(engine, expire_on_commit=False) as session:
            yield session

    monkeypatch.setattr(db, "session_scope", isolated_session)
    section = build_brief(["deadlines"])["sections"]["deadlines"]
    assert {item["kind"] for item in section["items"]} == {"deadline", "follow-up"}
    assert all(item["title"] == "User entry" for item in section["items"])


def test_missing_chat_session_does_not_fetch_private_sources(monkeypatch) -> None:
    from backend.brief import tool
    from backend.core import agent_service

    monkeypatch.setattr(agent_service, "get_session", lambda _: None)
    monkeypatch.setattr(tool, "build_brief", lambda: pytest.fail("sources must not be read"))
    with pytest.raises(agent_service.AgentServiceError):
        agent_service.start_run("missing", "Give me my brief")


def test_slow_source_does_not_erase_other_results(monkeypatch) -> None:
    import threading
    from backend.brief import tool

    release = threading.Event()
    finished = threading.Event()
    def slow():
        try:
            release.wait(2)
            return {"status": "ok"}
        finally:
            finished.set()

    monkeypatch.setattr(tool, "_SOURCE_TIMEOUT_SECONDS", 0.1)
    monkeypatch.setitem(tool.SECTION_BUILDERS, "mail", slow)
    monkeypatch.setitem(tool.SECTION_BUILDERS, "calendar", lambda: {"status": "empty"})
    try:
        brief = build_brief(["mail", "calendar"])
        assert brief["sections"]["mail"]["status"] == "error"
        assert "timed out" in brief["sections"]["mail"]["error"]
        assert brief["sections"]["calendar"]["status"] == "empty"
        retry = build_brief(["mail", "calendar"])
        assert "busy" in retry["sections"]["mail"]["error"]
        assert retry["sections"]["calendar"]["status"] == "empty"
    finally:
        release.set()
        assert finished.wait(2)


def test_brief_does_not_bypass_approval_access(monkeypatch) -> None:
    from backend.database import session as db
    monkeypatch.setattr(db, "session_scope", lambda: pytest.fail("approval table must not be read"))
    section = build_brief(["approvals"])["sections"]["approvals"]
    assert section["status"] == "error"
    assert "Approval Centre" in section["error"]
    assert "items" not in section
