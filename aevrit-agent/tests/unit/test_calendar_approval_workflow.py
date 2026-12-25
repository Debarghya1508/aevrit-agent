"""Synthetic Calendar approval tests: no production credentials or provider calls."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


@pytest.fixture
def calendar_mocks(monkeypatch):
    from backend import main
    from backend.integrations.calendar import service
    from backend.integrations.calendar import auth
    from backend.database.session import init_db

    init_db()
    monkeypatch.setattr(service, "CALENDAR_WRITES_ENABLED", True)
    monkeypatch.setattr(service, "connection_status", lambda: {
        "connected": True, "can_write_events": True, "account_email": "user@example.test"
    })
    monkeypatch.setattr(auth, "get_credentials", lambda: SimpleNamespace(scopes=[auth.CALENDAR_EVENTS_SCOPE]))
    calls = []

    class Request:
        def execute(self):
            return {"id": "synthetic-event-id"}

    class AccountRequest:
        def execute(self):
            return {"id": "user@example.test"}

    class Calendar:
        def calendars(self):
            return self
        def get(self, **kwargs):
            return AccountRequest()
        def events(self):
            return self
        def insert(self, **kwargs):
            calls.append(kwargs)
            return Request()

    monkeypatch.setattr(service, "_service", lambda: Calendar())
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-hmac-key-calendar-0123456789")
    monkeypatch.setattr(
        main.runtime_config_svc,
        "get_runtime_config",
        lambda: {
            "dry_run": False,
            "daily_email_cap": 100,
            "daily_job_app_cap": 100,
            "professor_cooldown_days": 30,
            "followup_delay_days": 10,
            "effective_calendar_writes_enabled": True,
            "effective_linkedin_publishes_enabled": False,
        },
    )
    return main, service, calls


def test_calendar_event_requires_approval_and_executes_once(calendar_mocks):
    main, service, calls = calendar_mocks
    session = {"account_email": "user@example.test"}
    draft = service.draft_create("Synthetic interview", "2030-04-20")
    with pytest.raises(service.CalendarApprovalRequired):
        service.create_approved_event(draft["id"])
    assert calls == []
    request = main.calendar_drafts_approve_create(draft["id"], human_session=session)
    assert request["created"] is False and request["status"] == "pending"
    with pytest.raises(HTTPException):
        main.execute_approval(request["approval_id"], human_session=session)
    assert calls == []
    main.approvals.decide(request["approval_id"], "approve", actor="user@example.test")
    result = main.execute_approval(request["approval_id"], human_session=session)
    assert result["executed"] is True and len(calls) == 1
    with pytest.raises(HTTPException):
        main.execute_approval(request["approval_id"], human_session=session)
    assert len(calls) == 1


def test_changed_draft_is_not_created(calendar_mocks):
    main, service, calls = calendar_mocks
    session = {"account_email": "user@example.test"}
    draft = service.draft_create("Synthetic changed draft", "2030-04-21")
    request = main.calendar_drafts_approve_create(draft["id"], human_session=session)
    main.approvals.decide(request["approval_id"], "approve", actor="user@example.test")
    service.draft_update(draft["id"], title="Changed after approval")
    with pytest.raises(HTTPException):
        main.execute_approval(request["approval_id"], human_session=session)
    assert calls == []


def test_calendar_request_rejects_account_mismatch(calendar_mocks):
    main, service, calls = calendar_mocks
    draft = service.draft_create("Synthetic account mismatch", "2030-04-22")
    with pytest.raises(HTTPException) as exc:
        main.calendar_drafts_approve_create(draft["id"], human_session={"account_email": "other@example.test"})
    assert exc.value.status_code == 403
    assert calls == []


def test_calendar_request_rejects_missing_scope(calendar_mocks, monkeypatch):
    main, service, calls = calendar_mocks
    monkeypatch.setattr(service, "connection_status", lambda: {
        "connected": True, "can_write_events": False, "account_email": "user@example.test"
    })
    draft = service.draft_create("Synthetic missing scope", "2030-04-23")
    with pytest.raises(HTTPException) as exc:
        main.calendar_drafts_approve_create(draft["id"], human_session={"account_email": "user@example.test"})
    assert exc.value.status_code == 401
    assert calls == []


def test_calendar_request_requires_browser_session(calendar_mocks):
    from fastapi.testclient import TestClient

    main, service, calls = calendar_mocks
    draft = service.draft_create("Synthetic unauthenticated request", "2030-04-24")
    client = TestClient(main.app)
    result = client.post(f"/api/calendar/drafts/{draft['id']}/approve-create")
    assert result.status_code == 401
    assert calls == []


def test_changed_calendar_account_is_not_written(calendar_mocks, monkeypatch):
    main, service, calls = calendar_mocks
    session = {"account_email": "user@example.test"}
    draft = service.draft_create("Synthetic account change", "2030-04-25")
    request = main.calendar_drafts_approve_create(draft["id"], human_session=session)
    main.approvals.decide(request["approval_id"], "approve", actor="user@example.test")

    class DifferentAccount:
        def calendars(self):
            return self
        def get(self, **kwargs):
            return self
        def execute(self):
            return {"id": "different@example.test"}

    monkeypatch.setattr(service, "_service", lambda: DifferentAccount())
    with pytest.raises(HTTPException) as exc:
        main.execute_approval(request["approval_id"], human_session=session)
    assert exc.value.status_code == 409
    assert calls == []


def test_calendar_policy_is_explicit_and_fails_closed(monkeypatch, tmp_path):
    from backend.integrations.calendar import service

    policy = tmp_path / "calendar-policy.json"
    monkeypatch.setattr(service, "CALENDAR_WRITES_ENABLED", False)
    monkeypatch.setattr(service, "get_settings", lambda: SimpleNamespace(calendar_write_policy_file=policy))
    assert service.calendar_writes_enabled() is False
    policy.write_text('{"enabled": true}', encoding="utf-8")
    assert service.calendar_writes_enabled() is True
    policy.write_text('{broken', encoding="utf-8")
    assert service.calendar_writes_enabled() is False
