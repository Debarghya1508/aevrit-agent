"""Security tests for the Approval Centre — the core external-action gate."""
import uuid

import pytest

from backend.approvals import service as approvals
from backend.approvals.service import ApprovalError


@pytest.fixture(autouse=True)
def _init_db():
    from backend.database.session import init_db
    init_db()


def _payload():
    """Unique payload per call — mirrors reality (each email is distinct) and
    prevents cross-test pollution via hash matches on leftover approvals."""
    return {"to": "test@example.com", "subject": f"Hello {uuid.uuid4().hex[:8]}", "body": "Test body"}


def test_send_blocked_without_approval():
    """A09: unauthorized sending is blocked when no approval exists."""
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", _payload())


def test_send_blocked_when_only_pending():
    """A pending request does NOT authorize sending."""
    payload = _payload()
    approvals.request_approval("gmail_send", payload, source="test")
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", payload)


def test_full_approval_flow_executes_once():
    """Happy path: request -> approve -> execute once; replay blocked."""
    payload = _payload()
    ap = approvals.request_approval("gmail_send", payload, source="test")
    approvals.decide(ap["id"], "approve")
    recorded = approvals.assert_action_recorded("gmail_send", payload)
    assert recorded["status"] == "executed"
    # Replay of the same payload must fail (one-time execution)
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", payload)


def test_modified_payload_requires_new_approval():
    """Editing the message after approval invalidates it (new approval required)."""
    ap = approvals.request_approval("gmail_send", _payload(), source="test")
    approvals.decide(ap["id"], "approve")
    tampered = {**_payload(), "body": "CHANGED BODY"}
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", tampered)


def test_rejected_approval_cannot_execute():
    payload = _payload()
    ap = approvals.request_approval("gmail_send", payload, source="test")
    approvals.decide(ap["id"], "reject")
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", payload)


def test_expired_approval_cannot_execute():
    ap = approvals.request_approval("gmail_send", _payload(), source="test", expiry_minutes=-1)
    # Expired approvals can be neither decided nor executed.
    with pytest.raises(ApprovalError):
        approvals.decide(ap["id"], "approve")
    with pytest.raises(ApprovalError):
        approvals.assert_action_recorded("gmail_send", _payload())


def test_identical_pending_requests_deduplicated():
    """Two requests for the SAME action collapse into one pending approval."""
    payload = _payload()
    a1 = approvals.request_approval("gmail_send", payload, source="test")
    a2 = approvals.request_approval("gmail_send", payload, source="test")
    assert a1["id"] == a2["id"]


def test_payload_hash_binding():
    base = _payload()
    h1 = approvals.payload_hash(base)
    h2 = approvals.payload_hash({**base, "body": "different"})
    assert h1 != h2
    assert h1 == approvals.payload_hash(dict(base))  # key order irrelevant


def test_stale_expired_pending_does_not_block_new_request():
    """An expired pending must not collapse dedup onto itself (regression)."""
    payload = _payload()
    stale = approvals.request_approval("gmail_send", payload, source="test", expiry_minutes=-1)
    fresh = approvals.request_approval("gmail_send", payload, source="test")
    assert stale["id"] != fresh["id"]
    assert fresh["status"] == "pending"
