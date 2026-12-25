"""Approval Centre — centralized gate for all consequential external actions.

Invariants:
- The model can create approval REQUESTS but can never grant its own approval.
- Approval is bound to the exact canonical payload (sha256).
- Any edit to the payload after approval invalidates it (new approval required).
- Executed actions are recorded once (idempotency) — replays are rejected.
- Approval states: pending → approved → executing → succeeded | failed | outcome_unknown
- Rejected/cancelled/expired are terminal.
- Atomic execution: mark executing BEFORE external call; persist outcome after.
- Human authorization required for approve/reject decisions.
"""
import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select, func, text

from backend.core.configuration import get_settings
from backend.database.models import Approval, ExternalAction
from backend.database.session import session_scope

SETTINGS = get_settings()


class ApprovalError(Exception):
    pass


class ApprovalConflictError(ApprovalError):
    pass


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def payload_hash(payload: dict[str, Any]) -> str:
    # Normalize: drop None values so optional keys (thread_id) don't split hashes.
    canonical_payload = {k: v for k, v in payload.items() if v is not None}
    return hashlib.sha256(_canonical(canonical_payload).encode("utf-8")).hexdigest()


VALID_STATES = {
    "pending", "approved", "executing", "succeeded", "failed",
    "outcome_unknown", "rejected", "cancelled", "expired"
}

TERMINAL_STATES = {"succeeded", "failed", "outcome_unknown", "rejected", "cancelled", "expired"}

FORWARD_TRANSITIONS = {
    "pending": {"approved", "rejected", "cancelled", "expired"},
    "approved": {"executing", "expired", "cancelled"},
    "executing": {"succeeded", "failed", "outcome_unknown"},
}


def _validate_transition(from_state: str, to_state: str) -> None:
    if from_state not in VALID_STATES or to_state not in VALID_STATES:
        raise ApprovalError(f"Invalid state transition: {from_state} -> {to_state}")
    if from_state == to_state:
        return
    if from_state in TERMINAL_STATES:
        raise ApprovalError(f"Cannot transition from terminal state {from_state}")
    allowed = FORWARD_TRANSITIONS.get(from_state, set())
    if to_state not in allowed:
        raise ApprovalError(f"Invalid transition: {from_state} -> {to_state} (allowed: {allowed})")


def _aware(dt: datetime) -> datetime:
    """SQLite loses tzinfo on round-trip; treat stored naive datetimes as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def request_approval(
    action_type: str,
    payload: dict[str, Any],
    source: str | None = None,
    account_email: str | None = None,
    recipient: str | None = None,
    expiry_minutes: int | None = None,
) -> dict[str, Any]:
    """Create a pending approval bound to the exact payload. Returns its record."""
    ph = payload_hash(payload)
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        # Expire stale pendings first so dedup never collapses onto a dead request.
        for a in session.execute(
            select(Approval).where(Approval.status == "pending")
        ).scalars():
            if _aware(a.expires_at) < now:
                a.status = "expired"
        # Collapse identical pending requests (same action_type + payload_hash)
        existing = session.execute(
            select(Approval).where(
                Approval.action_type == action_type,
                Approval.payload_hash == ph,
                Approval.account_email == account_email,
                Approval.status == "pending",
            )
        ).scalar_one_or_none()
        if existing:
            return _to_dict(existing)
        approval = Approval(
            id=uuid.uuid4().hex,
            action_type=action_type,
            payload_hash=ph,
            payload=payload,
            account_email=account_email,
            recipient=recipient,
            source=source,
            status="pending",
            created_at=now,
            expires_at=now + timedelta(minutes=expiry_minutes or SETTINGS.approval_expiry_minutes),
        )
        session.add(approval)
        session.flush()
        return _to_dict(approval)


def decide(approval_id: str, decision: str, requester_ip: Optional[str] = None) -> dict[str, Any]:
    """Human decides: approve | reject | cancel. Only a human call path may invoke this.
    
    Additional security:
    - Validates state transition
    - Requires approval to be pending and unexpired
    - requester_ip can be used for audit logging / rate limiting
    """
    if decision not in {"approve", "reject", "cancel"}:
        raise ApprovalError(f"Invalid decision: {decision}")
    with session_scope() as session:
        approval = session.get(Approval, approval_id)
        if approval is None:
            raise ApprovalError(f"Approval {approval_id} not found")
        if approval.status != "pending":
            raise ApprovalError(f"Approval is not pending (status={approval.status})")
        if _aware(approval.expires_at) < datetime.now(timezone.utc):
            approval.status = "expired"
            raise ApprovalError("Approval has expired; request a new one")
        new_status = {"approve": "approved", "reject": "rejected", "cancel": "cancelled"}[decision]
        _validate_transition(approval.status, new_status)
        approval.status = new_status
        approval.decided_at = datetime.now(timezone.utc)
        return _to_dict(approval)


def begin_execution(action_type: str, payload: dict[str, Any], *, approval_id: str | None = None) -> tuple[str, dict[str, Any]]:
    """Called by the executor immediately BEFORE performing the external action.
    
    Atomically transitions approved -> executing and returns (approval_id, approval_dict).
    Raises ApprovalError if no valid approved approval matches the exact payload.
    
    This is the ONLY place where status becomes 'executing'.
    
    Implementation note: Uses conditional UPDATE for atomicity. Returns rows affected
    to detect concurrent execution attempts.
    """
    from sqlalchemy import update
    
    ph = payload_hash(payload)
    now = datetime.now(timezone.utc)
    
    with session_scope() as session:
        # SQLite does not implement SELECT FOR UPDATE. Serialize the admission
        # decision with other processes before checking duplicate payloads.
        session.execute(text("BEGIN IMMEDIATE"))
        conflict = session.execute(select(Approval.id).where(
            Approval.action_type == action_type,
            Approval.payload_hash == ph,
            Approval.status.in_(("executing", "succeeded", "outcome_unknown")),
        ).limit(1)).first()
        if conflict:
            raise ApprovalError("Concurrent execution detected: this action is already executing, succeeded, or has an uncertain outcome")
        statement = select(Approval).where(
                Approval.action_type == action_type,
                Approval.payload_hash == ph,
                Approval.status == "approved",
            )
        if approval_id is not None:
            statement = statement.where(Approval.id == approval_id)
        matches = session.execute(statement.with_for_update()).scalars().all()
        if len(matches) > 1:
            raise ApprovalError("Multiple approvals match; specify the exact approval")
        approval = matches[0] if matches else None
        
        if approval is None:
            raise ApprovalError(
                "No approved authorization matches this exact action. "
                "Request approval and have the user approve it first."
            )
        if _aware(approval.expires_at) < now:
            approval.status = "expired"
            raise ApprovalError("Approval expired before execution")
        
        # Atomic transition: only update if still approved
        # This prevents race conditions with concurrent executions
        result = session.execute(
            update(Approval)
            .where(
                Approval.id == approval.id,
                Approval.status == "approved",  # Double-check condition
            )
            .values(status="executing")
        )
        
        if result.rowcount == 0:
            # Another thread already began execution
            raise ApprovalError(
                "Concurrent execution detected. Another process already began executing this approval."
            )
        
        session.flush()
        return approval.id, _to_dict(approval)


def complete_execution(
    approval_id: str,
    action_type: str,
    payload_hash_value: str,
    success: bool,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    *, outcome_unknown: bool = False,
) -> dict[str, Any]:
    """Called by the executor AFTER the external action completes.
    
    Transitions executing -> succeeded | failed | outcome_unknown.
    Records ExternalAction for audit trail.
    """
    with session_scope() as session:
        approval = session.get(Approval, approval_id)
        if approval is None:
            raise ApprovalError(f"Approval {approval_id} not found")
        if approval.status != "executing":
            raise ApprovalError(f"Approval not in executing state (status={approval.status})")
        if approval.payload_hash != payload_hash_value:
            raise ApprovalError("Payload hash mismatch on completion")
        if approval.action_type != action_type:
            raise ApprovalError("Action type mismatch on completion")
        
        if success and outcome_unknown:
            raise ApprovalError("Successful execution cannot have unknown outcome")
        new_status = "succeeded" if success else "outcome_unknown" if outcome_unknown else "failed"
        _validate_transition(approval.status, new_status)
        approval.status = new_status
        approval.executed_at = datetime.now(timezone.utc)
        
        # Record external action
        session.add(ExternalAction(
            approval_id=approval_id,
            action_type=action_type,
            payload_hash=payload_hash_value,
            success=success,
            result=result,
            error=error,
        ))
        session.flush()
        return _to_dict(approval)


def record_action(
    approval_id: str,
    action_type: str,
    payload_hash_value: str,
    success: bool,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    """Legacy wrapper for backward compatibility. Use complete_execution instead."""
    complete_execution(approval_id, action_type, payload_hash_value, success, result, error)


def has_executed(payload_hash_value: str) -> bool:
    """Return whether this payload has a recorded successful execution."""
    with session_scope() as session:
        found = session.execute(
            select(ExternalAction).where(
                ExternalAction.payload_hash == payload_hash_value,
                ExternalAction.success == True,  # noqa: E712
            )
        ).scalar_one_or_none()
        return found is not None


def has_uncertain_outcome(payload_hash_value: str) -> bool:
    """Require review instead of repeating a possibly completed action."""
    with session_scope() as session:
        return session.execute(
            select(Approval.id).where(Approval.payload_hash == payload_hash_value,
                                      Approval.status == "outcome_unknown").limit(1)
        ).first() is not None


def list_approvals(status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    with session_scope() as session:
        stmt = select(Approval).order_by(Approval.created_at.desc()).limit(limit)
        if status:
            stmt = stmt.where(Approval.status == status)
        return [_to_dict(a) for a in session.execute(stmt).scalars()]


def expire_stale() -> int:
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        pending = session.execute(select(Approval).where(Approval.status == "pending")).scalars()
        n = 0
        for a in pending:
            if _aware(a.expires_at) < now:
                a.status = "expired"
                n += 1
        return n


def _to_dict(a: Approval) -> dict[str, Any]:
    return {
        "id": a.id,
        "action_type": a.action_type,
        "payload": a.payload,
        "payload_hash": a.payload_hash,
        "status": a.status,
        "source": a.source,
        "account_email": a.account_email,
        "recipient": a.recipient,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "expires_at": a.expires_at.isoformat() if a.expires_at else None,
        "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        "executed_at": a.executed_at.isoformat() if a.executed_at else None,
    }
