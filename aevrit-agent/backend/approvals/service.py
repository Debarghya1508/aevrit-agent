"""Approval Centre — centralized gate for all consequential external actions.

Invariants:
- The model can create approval REQUESTS but can never grant its own approval.
- Approval is bound to the exact canonical payload (sha256).
- Any edit to the payload after approval invalidates it (new approval required).
- Executed actions are recorded once (idempotency) — replays are rejected.
"""
import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select

from backend.core.configuration import get_settings
from backend.database.models import Approval, ExternalAction
from backend.database.session import session_scope

SETTINGS = get_settings()


class ApprovalError(Exception):
    pass


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def payload_hash(payload: dict[str, Any]) -> str:
    # Normalize: drop None values so optional keys (thread_id) don't split hashes.
    canonical_payload = {k: v for k, v in payload.items() if v is not None}
    return hashlib.sha256(_canonical(canonical_payload).encode("utf-8")).hexdigest()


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
        # Collapse identical pending requests
        existing = session.execute(
            select(Approval).where(
                Approval.action_type == action_type,
                Approval.payload_hash == ph,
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


def _aware(dt: datetime) -> datetime:
    """SQLite loses tzinfo on round-trip; treat stored naive datetimes as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def decide(approval_id: str, decision: str) -> dict[str, Any]:
    """Human decides: approve | reject | cancel. Only a human call path may invoke this."""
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
        approval.status = {"approve": "approved", "reject": "rejected", "cancel": "cancelled"}[decision]
        approval.decided_at = datetime.now(timezone.utc)
        return _to_dict(approval)


def assert_action_recorded(action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Called by the executor immediately before performing the action.

    Verifies an approval exists, is approved, unexpired, and matches the payload
    hash exactly. Marks it executed (one-time). Raises ApprovalError otherwise.
    """
    ph = payload_hash(payload)
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        approval = session.execute(
            select(Approval).where(
                Approval.action_type == action_type,
                Approval.payload_hash == ph,
                Approval.status == "approved",
            )
        ).scalar_one_or_none()
        if approval is None:
            raise ApprovalError(
                "No approved authorization matches this exact action. "
                "Request approval and have the user approve it first."
            )
        if _aware(approval.expires_at) < now:
            approval.status = "expired"
            raise ApprovalError("Approval expired before execution")
        approval.status = "executed"
        approval.executed_at = now
        return _to_dict(approval)


def record_action(
    approval_id: str, action_type: str, payload_hash_value: str,
    success: bool, result: dict[str, Any] | None = None, error: str | None = None,
) -> None:
    with session_scope() as session:
        session.add(ExternalAction(
            approval_id=approval_id, action_type=action_type,
            payload_hash=payload_hash_value, success=success,
            result=result, error=error,
        ))


def has_executed(payload_hash_value: str) -> bool:
    """Idempotency check — has this exact action already been performed?"""
    with session_scope() as session:
        found = session.execute(
            select(ExternalAction).where(
                ExternalAction.payload_hash == payload_hash_value,
                ExternalAction.success == True,  # noqa: E712
            )
        ).scalar_one_or_none()
        return found is not None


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
        "id": a.id, "action_type": a.action_type, "payload": a.payload,
        "payload_hash": a.payload_hash, "status": a.status, "source": a.source,
        "account_email": a.account_email, "recipient": a.recipient,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "expires_at": a.expires_at.isoformat() if a.expires_at else None,
        "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        "executed_at": a.executed_at.isoformat() if a.executed_at else None,
    }
