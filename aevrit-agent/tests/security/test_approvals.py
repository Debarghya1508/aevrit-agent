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
    payload = _payload()
    with pytest.raises(ApprovalError):
        approvals.begin_execution("gmail_send", payload)


def test_send_blocked_when_only_pending():
    """A pending request does NOT authorize sending."""
    payload = _payload()
    approvals.request_approval("gmail_send", payload, source="test")
    with pytest.raises(ApprovalError):
        approvals.begin_execution("gmail_send", payload)


def test_full_approval_flow_executes_once():
    """Happy path: request -> approve -> execute once; replay blocked."""
    payload = _payload()
    ap = approvals.request_approval("gmail_send", payload, source="test")
    approvals.decide(ap["id"], "approve")
    # Begin execution (transitions approved -> executing)
    approval_id, approval = approvals.begin_execution("gmail_send", payload)
    assert approval["status"] == "executing"
    # Complete execution (transitions executing -> succeeded)
    recorded = approvals.complete_execution(
        approval_id, "gmail_send", approval["payload_hash"], True,
        result={"test": "result"}
    )
    assert recorded["status"] == "succeeded"
    # Replay of the same payload must fail (one-time execution)
    with pytest.raises(ApprovalError):
        approvals.begin_execution("gmail_send", payload)


def test_modified_payload_requires_new_approval():
    """Editing the message after approval invalidates it (new approval required)."""
    payload = _payload()
    ap = approvals.request_approval("gmail_send", payload, source="test")
    approvals.decide(ap["id"], "approve")
    tampered = {**payload, "body": "CHANGED BODY"}
    with pytest.raises(ApprovalError):
        approvals.begin_execution("gmail_send", tampered)


def test_rejected_approval_cannot_execute():
    payload = _payload()
    ap = approvals.request_approval("gmail_send", payload, source="test")
    approvals.decide(ap["id"], "reject")
    with pytest.raises(ApprovalError):
        approvals.begin_execution("gmail_send", payload)


def test_expired_approval_cannot_execute():
    ap = approvals.request_approval("gmail_send", _payload(), source="test", expiry_minutes=-1)
    # Expired approvals can be neither decided nor executed.
    with pytest.raises(ApprovalError):
        approvals.decide(ap["id"], "approve")
    with pytest.raises(ApprovalError):
        approvals.begin_execution("gmail_send", _payload())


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


def test_state_transition_validation():
    """Invalid state transitions are rejected."""
    payload = _payload()
    ap = approvals.request_approval("gmail_send", payload, source="test")
    approvals.decide(ap["id"], "approve")
    
    # Can't approve again
    with pytest.raises(ApprovalError):
        approvals.decide(ap["id"], "approve")
    
    # Can't reject after approve
    with pytest.raises(ApprovalError):
        approvals.decide(ap["id"], "reject")
    
    # Begin execution
    approval_id, _ = approvals.begin_execution("gmail_send", payload)
    
    # Can't decide while executing
    with pytest.raises(ApprovalError):
        approvals.decide(ap["id"], "reject")
    
    # Complete execution
    approvals.complete_execution(approval_id, "gmail_send", approvals.payload_hash(payload), True)
    
    # Can't transition from succeeded
    with pytest.raises(ApprovalError):
        # Try to begin execution again
        approvals.begin_execution("gmail_send", payload)


def test_executing_state_persisted():
    """The executing state is persisted before external call."""
    payload = _payload()
    ap = approvals.request_approval("gmail_send", payload, source="test")
    approvals.decide(ap["id"], "approve")
    
    approval_id, approval = approvals.begin_execution("gmail_send", payload)
    assert approval["status"] == "executing"
    
    # Verify it's in DB as executing
    listed = approvals.list_approvals(status="executing")
    assert any(a["id"] == approval_id for a in listed)
    
    # Complete
    approvals.complete_execution(approval_id, "gmail_send", approval["payload_hash"], True)
    
    # Should now be succeeded
    listed = approvals.list_approvals(status="succeeded")
    assert any(a["id"] == approval_id for a in listed)