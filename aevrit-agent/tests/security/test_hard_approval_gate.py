"""Security tests for the hard approval gate (backend/approvals/executor.py)."""
from __future__ import annotations

import pytest

from backend.approvals import service as approvals
from backend.approvals.executor import assert_executable_approval
from backend.database.models import Approval
from backend.database.session import init_db, session_scope


@pytest.fixture(autouse=True)
def _clean_db(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from backend.core.configuration import get_settings
    import backend.database.session as db_session

    db_file = tmp_path / "gate_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("AEVRIT_DATABASE_URL", db_url)
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-hmac-key-for-hard-gate-suite-0123456789")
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


def _stage_gmail_approval(to: str = "prof@mit.edu") -> dict:
    return approvals.request_approval(
        action_type="gmail_send",
        agent_type="system_action",
        payload={"to": to, "subject": "Hello", "body": "Test body"},
        source="pytest",
        account_email="user@example.com",
        recipient=to,
    )


def test_gate_rejects_pending_approval():
    req = _stage_gmail_approval()
    with pytest.raises(PermissionError, match="expected 'approved'"):
        assert_executable_approval(req["id"], actor="user@example.com", consume_token=False)


@pytest.mark.parametrize("bad_actor", ["", "   ", "agent:jarvis", "aevrit", "JARVIS", "system"])
def test_gate_rejects_non_human_actor(bad_actor):
    req = _stage_gmail_approval()
    approvals.decide(req["id"], "approve", actor="user@example.com")
    with pytest.raises(PermissionError, match="human actor"):
        assert_executable_approval(req["id"], actor=bad_actor, consume_token=False)


def test_gate_rejects_null_decided_at():
    req = _stage_gmail_approval()
    approvals.decide(req["id"], "approve", actor="user@example.com")
    with session_scope() as session:
        row = session.get(Approval, req["id"])
        row.decided_at = None
    with pytest.raises(PermissionError, match="decided_at"):
        assert_executable_approval(req["id"], actor="user@example.com", consume_token=False)


def test_gate_rejects_missing_token():
    req = _stage_gmail_approval()
    # Approve without issuing an actor-bound token
    approvals.decide(req["id"], "approve", actor=None)
    with pytest.raises(PermissionError, match="approval_token"):
        assert_executable_approval(req["id"], actor="user@example.com", consume_token=False)


def test_gate_rejects_mutated_payload_and_stale_hash():
    req = _stage_gmail_approval()
    approvals.decide(req["id"], "approve", actor="user@example.com")
    tampered = {"to": "prof@mit.edu", "subject": "Hello", "body": "TAMPERED BODY"}
    with pytest.raises(PermissionError, match="hash mismatch"):
        assert_executable_approval(
            req["id"],
            actor="user@example.com",
            payload=tampered,
            consume_token=False,
        )


def test_gate_accepts_valid_token_once_and_blocks_replay():
    req = _stage_gmail_approval()
    approvals.decide(req["id"], "approve", actor="user@example.com")

    snap = assert_executable_approval(req["id"], actor="user@example.com", consume_token=True)
    assert snap["id"] == req["id"]
    assert snap["status"] == "approved"

    # Second consumption of same token/nonce MUST fail closed
    with pytest.raises(PermissionError, match="already consumed|replay"):
        assert_executable_approval(req["id"], actor="user@example.com", consume_token=True)
