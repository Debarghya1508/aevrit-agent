"""Phase 1 tests: UUID approval tokens, SQLite-persisted nonces, self-approval & fail-closed HMAC key."""
from __future__ import annotations

import uuid

import pytest

from backend.database.models import UsedApprovalNonce
from backend.database.session import session_scope
from backend.security import approval_token


def test_uuid_token_roundtrip_and_db_replay_block(monkeypatch):
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-only-ephemeral-signing-key-value-123456")
    aid = uuid.uuid4().hex
    payload = {"to": "prof@example.edu", "subject": "Research inquiry", "body": "Hello"}

    issued = approval_token.issue_execution_token(
        approval_id=aid,
        action_type="professor_email",
        destination="prof@example.edu",
        payload=payload,
        actor="rikde-human",
        ttl_seconds=120,
    )
    assert issued["token"].startswith(f"{aid}.")

    # First consumption succeeds and records nonce in SQLite
    ok = approval_token.consume_execution_token(
        issued["token"],
        approval_id=aid,
        action_type="professor_email",
        destination="prof@example.edu",
        payload=payload,
        actor="rikde-human",
    )
    assert ok is True

    with session_scope() as session:
        stored = session.get(UsedApprovalNonce, issued["nonce"])
        assert stored is not None
        assert stored.approval_id == aid

    # Replay MUST fail because nonce is persisted in SQLite
    with pytest.raises(ValueError, match="already consumed"):
        approval_token.consume_execution_token(
            issued["token"],
            approval_id=aid,
            action_type="professor_email",
            destination="prof@example.edu",
            payload=payload,
            actor="rikde-human",
        )


def test_tampered_payload_and_self_approval_rejected(monkeypatch):
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-only-ephemeral-signing-key-value-abcdef")
    aid = uuid.uuid4().hex

    for bad_actor in ("", "agent:job_hunter", "aevrit-core", "JARVIS", "system"):
        with pytest.raises(PermissionError):
            approval_token.issue_execution_token(
                approval_id=aid,
                action_type="job_apply",
                destination="https://example.com/jobs/1",
                payload={"name": "Test"},
                actor=bad_actor,
            )

    issued = approval_token.issue_execution_token(
        approval_id=aid,
        action_type="job_apply",
        destination="https://example.com/jobs/1",
        payload={"name": "Test"},
        actor="rikde-human",
    )
    with pytest.raises(ValueError, match="mismatch"):
        approval_token.consume_execution_token(
            issued["token"],
            approval_id=aid,
            action_type="job_apply",
            destination="https://example.com/jobs/1",
            payload={"name": "Tampered"},
            actor="rikde-human",
        )


def test_live_mode_fails_closed_without_hmac_key(monkeypatch, tmp_path):
    monkeypatch.delenv("AEVRIT_APPROVAL_HMAC_KEY", raising=False)
    monkeypatch.setattr(approval_token, "_KEY_FILE", tmp_path / "missing_hmac.key")

    class FakeLiveSettings:
        dry_run = False
        approval_hmac_key = ""

    monkeypatch.setattr(approval_token, "get_settings", lambda: FakeLiveSettings())

    with pytest.raises(PermissionError, match="AEVRIT_APPROVAL_HMAC_KEY is required"):
        approval_token.issue_execution_token(
            approval_id=uuid.uuid4().hex,
            action_type="professor_email",
            destination="prof@example.edu",
            payload={"subject": "hi"},
            actor="rikde-human",
        )
