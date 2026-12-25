"""Unit tests for inline edit, atomic Edit & Approve, Reject + Teach Agent, events & usage API."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.approvals import service as approvals
from backend.approvals.executor import assert_executable_approval
from backend.database.session import init_db
from backend.memory import store as memory_store


@pytest.fixture(autouse=True)
def _setup_app(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from backend.core.configuration import get_settings
    import backend.database.session as db_session

    db_file = tmp_path / "sse_edit_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("AEVRIT_DATABASE_URL", db_url)
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-hmac-key-sse-edit-suite-0123456789")
    monkeypatch.setenv("AEVRIT_DRY_RUN", "true")
    get_settings.cache_clear()

    eng = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
    sl = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    monkeypatch.setattr(db_session, "_engine", eng)
    monkeypatch.setattr(db_session, "_SessionLocal", sl)
    init_db()
    yield
    eng.dispose()
    get_settings.cache_clear()


def _authed_client() -> tuple[TestClient, str]:
    import backend.main as main_mod

    client = TestClient(main_mod.app)
    token = "test-session-sse-edit"
    main_mod.HUMAN_AUTH_SESSIONS[token] = {
        "account_email": "human@example.com",
        "created_at": datetime.now(timezone.utc).timestamp(),
    }
    client.cookies.set("human_session", token)
    return client, token


def test_inline_edit_recomputes_hash_and_rejects_non_pending():
    import backend.main as main_mod

    client, token = _authed_client()
    try:
        req = approvals.request_approval(
            action_type="gmail_send",
            agent_type="professor_email",
            payload={"to": "prof@cmu.edu", "subject": "Original", "body": "Draft v1"},
            account_email="human@example.com",
            recipient="prof@cmu.edu",
        )
        orig_hash = req["payload_hash"]

        patch_res = client.patch(
            f"/api/approvals/{req['id']}",
            json={"payload": {"body": "Draft v2 edited inline"}},
        )
        assert patch_res.status_code == 200
        edited = patch_res.json()
        assert edited["payload_hash"] != orig_hash
        assert edited["has_approval_token"] is False

        # Approve, then verify further edits are rejected with HTTP 409
        dec_res = client.post(
            f"/api/approvals/{req['id']}/decision",
            json={"decision": "approve"},
        )
        assert dec_res.status_code == 200

        blocked = client.patch(
            f"/api/approvals/{req['id']}",
            json={"payload": {"body": "Illegal post-approval edit"}},
        )
        assert blocked.status_code == 409
    finally:
        main_mod.HUMAN_AUTH_SESSIONS.pop(token, None)


def test_atomic_edit_and_approve_rejects_stale_hash():
    import backend.main as main_mod

    client, token = _authed_client()
    try:
        orig_payload = {"to": "lab@ethz.ch", "subject": "Old Subject", "body": "Old body"}
        req = approvals.request_approval(
            action_type="gmail_send",
            agent_type="system_action",
            payload=orig_payload,
            account_email="human@example.com",
            recipient="lab@ethz.ch",
        )

        res = client.post(
            f"/api/approvals/{req['id']}/edit-and-approve",
            json={"payload": {"subject": "Updated Subject", "body": "Updated body"}},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "approved"
        assert data["has_approval_token"] is True
        assert data["payload_hash"] != req["payload_hash"]

        # Original pre-edit payload MUST fail hard gate due to stale hash
        with pytest.raises(PermissionError, match="hash mismatch"):
            assert_executable_approval(
                req["id"],
                actor="human@example.com",
                payload=orig_payload,
                consume_token=False,
            )

        # Updated payload succeeds cleanly
        snap = assert_executable_approval(
            req["id"],
            actor="human@example.com",
            payload=data["payload"],
            consume_token=True,
        )
        assert snap["id"] == req["id"]
    finally:
        main_mod.HUMAN_AUTH_SESSIONS.pop(token, None)


def test_reject_and_teach_agent_persists_memory_and_events():
    import backend.main as main_mod

    client, token = _authed_client()
    try:
        req = approvals.request_approval(
            action_type="gmail_send",
            agent_type="professor_email",
            payload={"to": "prof@iitb.ac.in", "subject": "Collab", "body": "Too long generic draft"},
            account_email="human@example.com",
            recipient="prof@iitb.ac.in",
        )

        res = client.post(
            f"/api/approvals/{req['id']}/decision",
            json={
                "decision": "reject",
                "user_feedback": "Keep professor emails under 140 words and avoid generic openers.",
                "teach_agent": True,
            },
        )
        assert res.status_code == 200
        out = res.json()
        assert out["status"] == "rejected"
        assert out["user_feedback"] == "Keep professor emails under 140 words and avoid generic openers."
        assert out.get("learned_memory") is not None

        entries = memory_store.list_memory(search="140 words")
        assert any("professor_email" in (e.get("tags") or []) for e in entries)

        ev_res = client.get(f"/api/approvals/{req['id']}/events")
        assert ev_res.status_code == 200
        events = ev_res.json()["events"]
        assert len(events) >= 2

        usage_res = client.get("/api/models/usage")
        assert usage_res.status_code == 200
        assert "total_requests" in usage_res.json()
    finally:
        main_mod.HUMAN_AUTH_SESSIONS.pop(token, None)
