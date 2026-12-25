"""Approval binding and route bypass tests with synthetic data and providers."""
import uuid

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.approvals import service
from backend.database.session import init_db


def test_identical_payload_is_bound_to_the_requested_account_and_approval():
    init_db()
    payload = {"to": "recipient@example.test", "body": uuid.uuid4().hex}
    first = service.request_approval("gmail_send", payload, account_email="one@example.test")
    second = service.request_approval("gmail_send", payload, account_email="two@example.test")
    assert first["id"] != second["id"]
    service.decide(first["id"], "approve")
    service.decide(second["id"], "approve")
    with pytest.raises(service.ApprovalError, match="Multiple"):
        service.begin_execution("gmail_send", payload)
    claimed, _ = service.begin_execution("gmail_send", payload, approval_id=second["id"])
    assert claimed == second["id"]
    assert next(a for a in service.list_approvals() if a["id"] == first["id"])["status"] == "approved"
    with pytest.raises(service.ApprovalError, match="already executing"):
        service.begin_execution("gmail_send", payload, approval_id=first["id"])


def test_uncertain_provider_outcome_blocks_repeat():
    init_db()
    payload = {"to": "recipient@example.test", "body": uuid.uuid4().hex}
    approval = service.request_approval("gmail_send", payload, account_email="one@example.test")
    service.decide(approval["id"], "approve")
    aid, record = service.begin_execution("gmail_send", payload, approval_id=approval["id"])
    completed = service.complete_execution(aid, "gmail_send", record["payload_hash"], False,
                                           error="TimeoutError", outcome_unknown=True)
    assert completed["status"] == "outcome_unknown"
    assert service.has_uncertain_outcome(record["payload_hash"])


def test_social_routes_cannot_bypass_approval_even_if_flags_are_on(monkeypatch):
    monkeypatch.setattr(main, "SENDS_ENABLED", True)
    monkeypatch.setattr(main, "PUBLISHES_ENABLED", True)
    def forbidden(*args, **kwargs):
        raise AssertionError("Provider must not be called")
    monkeypatch.setattr(main.social_connect, "whatsapp_send_text", forbidden)
    monkeypatch.setattr(main.social_connect, "linkedin_create_post", forbidden)
    main.HUMAN_AUTH_SESSIONS["synthetic-session"] = {"account_email": "user@example.test"}
    try:
        with TestClient(main.app) as client:
            client.cookies.set("aevrit_human_session", "synthetic-session")
            assert client.post("/api/connect/whatsapp/send", json={"to": "+10000000000", "body": "synthetic"}).status_code in {404, 405}
            assert client.post("/api/connect/linkedin/post", json={"commentary": "synthetic"}).status_code == 403
    finally:
        main.HUMAN_AUTH_SESSIONS.pop("synthetic-session", None)


def test_gmail_timeout_is_unknown_and_cannot_be_replayed(monkeypatch):
    init_db()
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-hmac-key-boundaries-0123456789")
    monkeypatch.setattr(main, "SENDS_ENABLED", True)
    monkeypatch.setattr(
        main.runtime_config_svc,
        "get_runtime_config",
        lambda: {
            "dry_run": False,
            "daily_email_cap": 100,
            "daily_job_app_cap": 100,
            "professor_cooldown_days": 30,
            "followup_delay_days": 10,
            "effective_calendar_writes_enabled": False,
            "effective_linkedin_publishes_enabled": False,
        },
    )
    calls = []
    def timeout(*args, **kwargs):
        calls.append(True)
        raise TimeoutError("synthetic provider timeout")
    monkeypatch.setattr(main.gmail, "send_approved", timeout)
    payload = {"to": "recipient@example.test", "subject": uuid.uuid4().hex, "body": "synthetic", "thread_id": None}
    approval = service.request_approval("gmail_send", payload, account_email="user@example.test")
    service.decide(approval["id"], "approve", actor="user@example.test")
    with pytest.raises(main.HTTPException) as error:
        main.execute_approval(approval["id"], human_session={"account_email": "user@example.test"})
    assert error.value.status_code == 502
    record = next(a for a in service.list_approvals() if a["id"] == approval["id"])
    assert record["status"] == "outcome_unknown"
    retry = service.request_approval("gmail_send", payload, account_email="user@example.test")
    service.decide(retry["id"], "approve", actor="user@example.test")
    with pytest.raises(main.HTTPException) as error:
        main.execute_approval(retry["id"], human_session={"account_email": "user@example.test"})
    assert error.value.status_code == 409
    assert len(calls) == 1
