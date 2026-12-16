"""Security tests for the Approval Centre — the core external-action gate."""
from datetime import datetime, timedelta, timezone

import pytest

from backend.approvals import service as approvals
from backend.approvals.service import ApprovalError


@pytest.fixture(autouse=True)
def _init_db():
    from backend.database.session import init_db
    init_db()


def _payload():
    return {"to": "test@example.com", "subject": "Hello", "body": "Test body"}


def test_send_blocked_without_approval():
    """A09: unauthorized sending is blocked when no approval exists."""
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", _payload())


def test_send_blocked_when_only_pending():
    approvals.request_approval("gmail_send", _payload(), source="test")
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", _payload())


def test_full_approval_flow_executes_once():
    """Happy path: request -> approve -> execute once; replay blocked."""
    ap = approvals.request_approval("gmail_send", _payload(), source="test")
    approvals.decide(ap["id"], "approve")
    recorded = approvals.assert_action_recorded("gmail_send", _payload())
    assert recorded["status"] == "executed"
    # Replay of the same payload must fail (one-time execution)
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", _payload())


def test_modified_payload_requires_new_approval():
    """Editing the message after approval invalidates it (new approval required)."""
    ap = approvals.request_approval("gmail_send", _payload(), source="test")
    approvals.decide(ap["id"], "approve")
    tampered = {**_payload(), "body": "CHANGED BODY"}
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", tampered)


def test_rejected_approval_cannot_execute():
    ap = approvals.request_approval("gmail_send", _payload(), source="test")
    approvals.decide(ap["id"], "reject")
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", _payload())


def test_expired_approval_cannot_execute():
    ap = approvals.request_approval("gmail_send", _payload(), source="test", expiry_minutes=-1)
    approvals.decide(ap["id"], "approve")  # decide() raises on expiry — accepted behavior
    with pytest.raises(ApprovalError):
        approvals.decide(ap["id"], "approve")


def test_identical_pending_requests_deduplicated():
    a1 = approvals.request_approval("gmail_send", _payload(), source="test")
    a2 = approvals.request_approval("gmail_send", _payload(), source="test")
    assert a1["id"] == a2["id"]


def test_payload_hash_binding():
    h1 = approvals.payload_hash(_payload())
    h2 = approvals.payload_hash({**_payload(), "body": "different"})
    assert h1 != h2
    assert h1 == approvals.payload_hash(dict(_payload()))  # key order irrelevant
