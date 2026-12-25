"""Approval Centre — centralized gate for all consequential external actions.

Invariants:
- The model can create approval REQUESTS but can never grant its own approval.
- Approval is bound to the exact canonical payload (sha256).
- Any edit to the payload while pending recomputes payload_hash and invalidates prior tokens.
- Edits to non-pending approvals are rejected (HTTP 409).
- Edit & Approve runs payload update, payload_hash recomputation, status->approved, decided_at,
  and HMAC token issuance inside a single SQLite BEGIN IMMEDIATE transaction.
- Executed actions are recorded once (idempotency) — replays are rejected.
- Expanded state machine:
  pending -> approved -> queued -> executing -> (completed | succeeded | needs_human_handoff | failed | outcome_unknown)
  pending -> rejected | cancelled | expired
- Atomic execution: mark executing BEFORE external call; persist outcome after.
- Human authorization required for approve/reject decisions.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select, text, update

from backend.approvals.executor import approval_destination
from backend.approvals.guards import run_staging_guards
from backend.core.configuration import get_settings
from backend.database.models import Approval, ApprovalEvent, ExternalAction
from backend.database.session import session_scope
from backend.memory.store import upsert_memory
from backend.security.approval_token import issue_execution_token

SETTINGS = get_settings()


class ApprovalError(Exception):
    pass


class ApprovalConflictError(ApprovalError):
    pass


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def payload_hash(payload: dict[str, Any]) -> str:
    # Normalize: drop None values so optional keys (thread_id) don't split hashes.
    canonical_payload = {k: v for k, v in (payload or {}).items() if v is not None}
    return hashlib.sha256(_canonical(canonical_payload).encode("utf-8")).hexdigest()


VALID_STATES = {
    "pending",
    "approved",
    "queued",
    "executing",
    "completed",
    "succeeded",
    "needs_human_handoff",
    "failed",
    "outcome_unknown",
    "rejected",
    "cancelled",
    "expired",
}

TERMINAL_STATES = {
    "completed",
    "succeeded",
    "failed",
    "outcome_unknown",
    "rejected",
    "cancelled",
    "expired",
}

FORWARD_TRANSITIONS = {
    "pending": {"approved", "rejected", "cancelled", "expired"},
    "approved": {"queued", "executing", "expired", "cancelled"},
    "queued": {"executing", "needs_human_handoff", "failed", "cancelled"},
    "executing": {"completed", "succeeded", "needs_human_handoff", "failed", "outcome_unknown"},
    "needs_human_handoff": {"queued", "executing", "completed", "succeeded", "failed", "cancelled"},
}

VALID_AGENT_TYPES = {"job_apply", "professor_email", "followup_email", "system_action"}
VALID_PRIORITIES = {"low", "normal", "high", "urgent"}

# ---------------------------------------------------------------------------
# In-memory pub/sub for live SSE / WebSocket event streaming
# ---------------------------------------------------------------------------
_EVENT_SUBSCRIBERS: dict[str, list[asyncio.Queue[dict[str, Any]]]] = defaultdict(list)
_GLOBAL_SUBSCRIBERS: list[asyncio.Queue[dict[str, Any]]] = []


def subscribe_events(approval_id: str | None = None) -> asyncio.Queue[dict[str, Any]]:
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
    if approval_id:
        _EVENT_SUBSCRIBERS[approval_id].append(q)
    else:
        _GLOBAL_SUBSCRIBERS.append(q)
    return q


def unsubscribe_events(q: asyncio.Queue[dict[str, Any]], approval_id: str | None = None) -> None:
    if approval_id:
        subs = _EVENT_SUBSCRIBERS.get(approval_id)
        if subs and q in subs:
            subs.remove(q)
            if not subs:
                _EVENT_SUBSCRIBERS.pop(approval_id, None)
    elif q in _GLOBAL_SUBSCRIBERS:
        _GLOBAL_SUBSCRIBERS.remove(q)


def _broadcast_event(event: dict[str, Any]) -> None:
    aid = str(event.get("approval_id") or "")
    for q in list(_EVENT_SUBSCRIBERS.get(aid, [])):
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass
    for q in list(_GLOBAL_SUBSCRIBERS):
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass


def _serialize_event(ev: ApprovalEvent) -> dict[str, Any]:
    return {
        "id": ev.id,
        "approval_id": ev.approval_id,
        "level": ev.level,
        "stage": ev.stage,
        "message": ev.message,
        "meta": ev.meta or {},
        "created_at": ev.created_at.isoformat() if ev.created_at else None,
    }


def append_approval_event(
    approval_id: str,
    message: str,
    *,
    level: str = "info",
    stage: str = "lifecycle",
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist an ApprovalEvent row and broadcast it to live SSE/WS subscribers."""
    clean_level = level if level in {"debug", "info", "warning", "error"} else "info"
    with session_scope() as session:
        ev = ApprovalEvent(
            approval_id=approval_id,
            level=clean_level,
            stage=(stage or "lifecycle")[:48],
            message=str(message),
            meta=meta,
            created_at=datetime.now(timezone.utc),
        )
        session.add(ev)
        session.flush()
        data = _serialize_event(ev)
    _broadcast_event(data)
    return data


def list_approval_events(approval_id: str, limit: int = 200) -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(
            select(ApprovalEvent)
            .where(ApprovalEvent.approval_id == approval_id)
            .order_by(ApprovalEvent.id.asc())
            .limit(limit)
        ).scalars().all()
        return [_serialize_event(r) for r in rows]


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
    *,
    agent_type: str = "system_action",
    priority: str = "normal",
    match_score: float | None = None,
    model_used: str | None = None,
    summary: str | None = None,
    enforce_guards: bool = False,
) -> dict[str, Any]:
    """Create a pending approval bound to the exact payload. Returns its record."""
    clean_agent = agent_type if agent_type in VALID_AGENT_TYPES else "system_action"
    clean_priority = priority if priority in VALID_PRIORITIES else "normal"

    if enforce_guards:
        run_staging_guards(
            agent_type=clean_agent,
            action_type=action_type,
            payload=payload,
            recipient=recipient,
        )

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
            agent_type=clean_agent,
            priority=clean_priority,
            match_score=match_score,
            model_used=model_used,
            summary=summary,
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
        out = _to_dict(approval)

    append_approval_event(
        out["id"],
        f"Approval requested ({clean_agent}/{action_type}) awaiting human review.",
        stage="requested",
        meta={"priority": clean_priority, "payload_hash": ph},
    )
    return out


def get_approval(approval_id: str) -> dict[str, Any] | None:
    with session_scope() as session:
        approval = session.get(Approval, approval_id)
        if approval is None:
            return None
        return _to_dict(approval)


def edit_approval_payload(
    approval_id: str,
    payload: dict[str, Any],
    *,
    summary: str | None = None,
) -> dict[str, Any]:
    """Inline-edit a pending approval payload, recompute canonical hash, and clear any prior token.

    Raises ApprovalConflictError (HTTP 409) if the approval is not in 'pending' status.
    """
    if not isinstance(payload, dict):
        raise ApprovalError("payload must be a JSON object")

    with session_scope() as session:
        session.execute(text("BEGIN IMMEDIATE"))
        approval = session.get(Approval, approval_id)
        if approval is None:
            raise ApprovalError(f"Approval {approval_id} not found")
        if approval.status != "pending":
            raise ApprovalConflictError(
                f"Cannot edit approval in status '{approval.status}'; only 'pending' approvals may be edited."
            )
        if _aware(approval.expires_at) < datetime.now(timezone.utc):
            approval.status = "expired"
            raise ApprovalConflictError("Approval has expired and cannot be edited.")

        prev_payload = dict(approval.payload or {})
        merged = dict(prev_payload)
        merged.update(payload)
        new_hash = payload_hash(merged)
        old_hash = approval.payload_hash

        before_excerpt = str(prev_payload.get("body") or prev_payload.get("cover_letter") or prev_payload.get("subject") or "")[:600]
        after_excerpt = str(merged.get("body") or merged.get("cover_letter") or merged.get("subject") or "")[:600]

        approval.payload = merged
        approval.payload_hash = new_hash
        # Always invalidate any previously issued token on edit.
        approval.approval_token = None
        if merged.get("to"):
            approval.recipient = str(merged["to"]).strip()
        if summary is not None:
            approval.summary = summary
        session.flush()
        out = _to_dict(approval)

    append_approval_event(
        approval_id,
        "Draft payload edited inline; canonical hash recomputed and prior token invalidated.",
        stage="edit",
        meta={
            "old_hash": old_hash,
            "new_hash": out["payload_hash"],
            "before_excerpt": before_excerpt,
            "after_excerpt": after_excerpt,
        },
    )
    return out


def edit_and_approve(
    approval_id: str,
    *,
    actor: str,
    payload: dict[str, Any] | None = None,
    summary: str | None = None,
    ttl_seconds: int = 3600,
) -> dict[str, Any]:
    """Atomically edit payload (optional), recompute hash, transition to approved, set decided_at,
    and issue a fresh HMAC approval token inside a single SQLite BEGIN IMMEDIATE transaction.
    """
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        session.execute(text("BEGIN IMMEDIATE"))
        approval = session.get(Approval, approval_id)
        if approval is None:
            raise ApprovalError(f"Approval {approval_id} not found")
        if approval.status != "pending":
            raise ApprovalConflictError(
                f"Cannot edit & approve in status '{approval.status}'; only 'pending' approvals are eligible."
            )
        if _aware(approval.expires_at) < now:
            approval.status = "expired"
            raise ApprovalConflictError("Approval has expired; request a new one.")

        merged = dict(approval.payload or {})
        if payload:
            merged.update(payload)
        new_hash = payload_hash(merged)
        old_hash = approval.payload_hash

        approval.payload = merged
        approval.payload_hash = new_hash
        if merged.get("to"):
            approval.recipient = str(merged["to"]).strip()
        if summary is not None:
            approval.summary = summary

        dest = approval_destination(approval)
        issued = issue_execution_token(
            approval_id=approval.id,
            action_type=approval.action_type,
            destination=dest,
            payload=merged,
            actor=actor,
            ttl_seconds=ttl_seconds,
        )

        _validate_transition(approval.status, "approved")
        approval.status = "approved"
        approval.decided_at = now
        approval.approval_token = issued["token"]
        session.flush()
        out = _to_dict(approval)

    append_approval_event(
        approval_id,
        f"Edited and approved by {actor}; fresh HMAC token issued for updated hash.",
        stage="approved",
        meta={"old_hash": old_hash, "new_hash": out["payload_hash"], "actor": actor},
    )
    return out


def decide(
    approval_id: str,
    decision: str,
    requester_ip: Optional[str] = None,
    *,
    actor: str | None = None,
    user_feedback: str | None = None,
    teach_agent: bool = False,
    ttl_seconds: int = 3600,
) -> dict[str, Any]:
    """Human decides: approve | reject | cancel. Only a human call path may invoke this."""
    if decision not in {"approve", "reject", "cancel"}:
        raise ApprovalError(f"Invalid decision: {decision}")

    now = datetime.now(timezone.utc)
    memory_entry: dict[str, Any] | None = None
    agent_type = "system_action"

    with session_scope() as session:
        session.execute(text("BEGIN IMMEDIATE"))
        approval = session.get(Approval, approval_id)
        if approval is None:
            raise ApprovalError(f"Approval {approval_id} not found")
        if approval.status != "pending":
            raise ApprovalError(f"Approval is not pending (status={approval.status})")
        if _aware(approval.expires_at) < now:
            approval.status = "expired"
            raise ApprovalError("Approval has expired; request a new one")

        new_status = {"approve": "approved", "reject": "rejected", "cancel": "cancelled"}[decision]
        _validate_transition(approval.status, new_status)

        approval.status = new_status
        approval.decided_at = now
        agent_type = approval.agent_type or "system_action"
        if user_feedback is not None and user_feedback.strip():
            approval.user_feedback = user_feedback.strip()

        if decision == "approve" and actor:
            dest = approval_destination(approval)
            issued = issue_execution_token(
                approval_id=approval.id,
                action_type=approval.action_type,
                destination=dest,
                payload=dict(approval.payload or {}),
                actor=actor,
                ttl_seconds=ttl_seconds,
            )
            approval.approval_token = issued["token"]
        elif decision in {"reject", "cancel"}:
            approval.approval_token = None
            if decision == "reject" and approval.action_type == "skill_update":
                from backend.database.models import SkillEvolutionRun

                run_rows = session.execute(
                    select(SkillEvolutionRun).where(SkillEvolutionRun.approval_id == approval.id)
                ).scalars().all()
                for rr in run_rows:
                    rr.status = "rejected"

        session.flush()
        out = _to_dict(approval)

    # Reject + Teach Agent: persist preference into memory store tagged by agent_type
    if decision == "reject" and teach_agent and user_feedback and user_feedback.strip():
        mem_key = f"feedback:{agent_type}:{approval_id[:8]}"
        memory_entry = upsert_memory(
            category="approved_preference",
            key=mem_key,
            value=user_feedback.strip(),
            provenance=f"approval_rejection:{approval_id}",
            approved=True,
            tags=[agent_type, "rejection_feedback", "approval_center"],
        )
        out["learned_memory"] = memory_entry

    append_approval_event(
        approval_id,
        f"Decision recorded: {decision}"
        + (f" by {actor}" if actor else "")
        + (" (feedback saved to memory)" if memory_entry else ""),
        level="warning" if decision == "reject" else "info",
        stage="decision",
        meta={
            "decision": decision,
            "requester_ip": requester_ip,
            "teach_agent": bool(teach_agent),
            "memory_id": memory_entry["id"] if memory_entry else None,
        },
    )
    return out


def transition_status(
    approval_id: str,
    new_status: str,
    *,
    execution_result: dict[str, Any] | None = None,
    stage: str = "execution",
    message: str | None = None,
    level: str = "info",
) -> dict[str, Any]:
    """Transition an approval through lifecycle states (queued/executing/completed/needs_human_handoff/failed)."""
    with session_scope() as session:
        approval = session.get(Approval, approval_id)
        if approval is None:
            raise ApprovalError(f"Approval {approval_id} not found")
        _validate_transition(approval.status, new_status)
        approval.status = new_status
        if execution_result is not None:
            approval.execution_result = execution_result
        if new_status in {"completed", "succeeded", "failed", "outcome_unknown"}:
            approval.executed_at = datetime.now(timezone.utc)
        session.flush()
        out = _to_dict(approval)

    append_approval_event(
        approval_id,
        message or f"Status transitioned to '{new_status}'.",
        level=level,
        stage=stage,
        meta={"status": new_status},
    )
    return out


def begin_execution(
    action_type: str,
    payload: dict[str, Any],
    *,
    approval_id: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Called by the executor immediately BEFORE performing the external action.

    Atomically transitions approved (or queued) -> executing and returns (approval_id, approval_dict).
    Raises ApprovalError if no valid approved approval matches the exact payload.
    """
    ph = payload_hash(payload)
    now = datetime.now(timezone.utc)

    with session_scope() as session:
        session.execute(text("BEGIN IMMEDIATE"))
        conflict = session.execute(
            select(Approval.id).where(
                Approval.action_type == action_type,
                Approval.payload_hash == ph,
                Approval.status.in_(("executing", "succeeded", "completed", "outcome_unknown")),
            ).limit(1)
        ).first()
        if conflict:
            raise ApprovalError(
                "Concurrent execution detected: this action is already executing, succeeded, or has an uncertain outcome"
            )
        statement = select(Approval).where(
            Approval.action_type == action_type,
            Approval.payload_hash == ph,
            Approval.status.in_(("approved", "queued")),
        )
        if approval_id is not None:
            statement = statement.where(Approval.id == approval_id)
        matches = session.execute(statement).scalars().all()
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

        result = session.execute(
            update(Approval)
            .where(
                Approval.id == approval.id,
                Approval.status.in_(("approved", "queued")),
            )
            .values(status="executing")
        )
        if result.rowcount == 0:
            raise ApprovalError(
                "Concurrent execution detected. Another process already began executing this approval."
            )

        session.flush()
        aid = approval.id
        out = _to_dict(approval)

    append_approval_event(aid, "Execution started (status=executing).", stage="executing")
    return aid, out


def complete_execution(
    approval_id: str,
    action_type: str,
    payload_hash_value: str,
    success: bool,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    *,
    outcome_unknown: bool = False,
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
        approval.execution_result = result if result is not None else ({"error": error} if error else None)

        session.add(
            ExternalAction(
                approval_id=approval_id,
                action_type=action_type,
                payload_hash=payload_hash_value,
                success=success,
                result=result,
                error=error,
            )
        )
        session.flush()
        out = _to_dict(approval)

    append_approval_event(
        approval_id,
        f"Execution finished: {new_status}" + (f" ({error})" if error else ""),
        level="info" if success else "error",
        stage="completed",
        meta={"success": success, "outcome_unknown": outcome_unknown},
    )
    return out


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
        return (
            session.execute(
                select(Approval.id)
                .where(
                    Approval.payload_hash == payload_hash_value,
                    Approval.status == "outcome_unknown",
                )
                .limit(1)
            ).first()
            is not None
        )


def list_approvals(
    status: str | None = None,
    limit: int = 50,
    *,
    agent_type: str | None = None,
    priority: str | None = None,
) -> list[dict[str, Any]]:
    with session_scope() as session:
        stmt = select(Approval).order_by(Approval.created_at.desc()).limit(limit)
        if status:
            stmt = stmt.where(Approval.status == status)
        if agent_type:
            stmt = stmt.where(Approval.agent_type == agent_type)
        if priority:
            stmt = stmt.where(Approval.priority == priority)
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
        "agent_type": a.agent_type or "system_action",
        "priority": a.priority or "normal",
        "match_score": a.match_score,
        "model_used": a.model_used,
        "summary": a.summary,
        "payload": a.payload,
        "payload_hash": a.payload_hash,
        "has_approval_token": bool(a.approval_token),
        "execution_result": a.execution_result,
        "user_feedback": a.user_feedback,
        "status": a.status,
        "source": a.source,
        "account_email": a.account_email,
        "recipient": a.recipient,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "expires_at": a.expires_at.isoformat() if a.expires_at else None,
        "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        "executed_at": a.executed_at.isoformat() if a.executed_at else None,
    }
