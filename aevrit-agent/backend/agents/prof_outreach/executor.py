"""Hard-gated Gmail OAuth2 & DRY_RUN MIME executor for professor outreach emails.

Safety invariants:
- Calls `assert_executable_approval(...)` (status == "approved", non-null decided_at,
  human actor, valid single-use HMAC token, canonical payload hash match).
- Enforces live `RuntimeConfig` daily email cap, 30-day cooldown, and `verify_grounded_citations`.
- Never attaches a raw `.tex` file (only `.pdf`).
- In `DRY_RUN=true`: builds exact RFC 2822 MIME message, hashes attachment, logs full
  headers/recipient/body into `execution_result` (`dry_run: true`) and `ApprovalEvent`,
  and marks `completed` without dispatching via Gmail.
- In `DRY_RUN=false`: dispatches via existing Gmail OAuth2 service, records
  `external_message_id` and `thread_id`, and updates `ProfessorContact` with:
  `status="contacted"`, `last_contacted_at=now`, `cooldown_until=now + cooldown_days`,
  `followup_due_at=now + followup_delay_days`, `last_thread_id=thread_id`.
- NEVER stages a pending `followup_email` Approval immediately upon send (Phase 5 sweep
  checks Gmail for replies first before staging a follow-up approval).
"""
from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from backend.agents.prof_outreach.discovery import is_valid_email
from backend.agents.prof_outreach.drafter import DraftValidationError, validate_resume_attachment
from backend.approvals import service as approval_service
from backend.approvals.executor import assert_executable_approval
from backend.approvals.guards import (
    check_daily_cap,
    check_email_cooldown,
    verify_grounded_citations,
)
from backend.core.runtime_config import get_runtime_config
from backend.database.models import ProfessorContact
from backend.database.session import session_scope
from backend.integrations.gmail import service as gmail_service


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_mime_message(
    *,
    to: str,
    subject: str,
    body: str,
    attachment_path: str | None = None,
    in_reply_to: str | None = None,
) -> tuple[EmailMessage, dict[str, Any]]:
    """Build an RFC 2822 EmailMessage and return (message, attachment_metadata)."""
    if not is_valid_email(to):
        raise ValueError(f"Invalid recipient email syntax: '{to}'.")

    msg = EmailMessage()
    msg["To"] = to.strip()
    msg["Subject"] = (subject or "").strip()
    if in_reply_to:
        msg["In-Reply-To"] = str(in_reply_to).strip()
        msg["References"] = str(in_reply_to).strip()
    msg.set_content(body or "", subtype="plain", charset="utf-8")

    att_meta: dict[str, Any] = {
        "attached": False,
        "path": None,
        "filename": None,
        "sha256": None,
        "warning": None,
    }
    if attachment_path:
        resolved, warning = validate_resume_attachment(attachment_path)
        att_meta["path"] = resolved
        att_meta["warning"] = warning
        if resolved:
            p = Path(resolved)
            if p.exists() and p.is_file():
                data = p.read_bytes()
                msg.add_attachment(
                    data,
                    maintype="application",
                    subtype="pdf",
                    filename=p.name,
                )
                att_meta["attached"] = True
                att_meta["filename"] = p.name
                att_meta["sha256"] = _sha256_file(p)
                att_meta["size_bytes"] = len(data)
    return msg, att_meta


def _dispatch_gmail_mime(msg: EmailMessage, *, thread_id: str | None = None) -> dict[str, Any]:
    """Send raw RFC 2822 MIME message via existing Gmail OAuth2 service."""
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    svc = gmail_service._service()
    body: dict[str, Any] = {"raw": raw}
    if thread_id:
        body["threadId"] = str(thread_id)
    sent = svc.users().messages().send(userId="me", body=body).execute()
    return {
        "sent_message_id": sent["id"],
        "thread_id": sent.get("threadId") or thread_id,
    }


def execute_professor_email_approval(
    approval_id: str,
    *,
    actor: str,
    token: str | None = None,
    consume_token: bool = True,
    gate_already_consumed: bool = False,
) -> dict[str, Any]:
    """Execute an approved `professor_email` or `followup_email` under the hard gate & live RuntimeConfig."""
    rt_cfg = get_runtime_config()
    dry_run = bool(rt_cfg["dry_run"])
    cooldown_days = int(rt_cfg["professor_cooldown_days"])
    followup_delay_days = int(rt_cfg["followup_delay_days"])

    if not gate_already_consumed:
        snapshot = assert_executable_approval(
            approval_id,
            actor=actor,
            token=token,
            consume_token=consume_token,
            enforce_guards=False,
        )
        payload = snapshot["payload"]
        payload_hash = snapshot["payload_hash"]
        action_type = snapshot.get("action_type") or "professor_email"
        agent_type = snapshot.get("agent_type") or action_type
    else:
        item = approval_service.get_approval(approval_id)
        if item is None:
            raise PermissionError(f"Hard approval gate violation: approval '{approval_id}' not found.")
        payload = dict(item.get("payload") or {})
        payload_hash = item.get("payload_hash") or ""
        action_type = item.get("action_type") or "professor_email"
        agent_type = item.get("agent_type") or action_type

    is_followup = (agent_type == "followup_email") or (action_type == "followup_email")
    eff_action = "followup_email" if is_followup else "professor_email"
    thread_id_hint = str(payload.get("thread_id") or "").strip() or None

    recipient = str(payload.get("to") or "").strip().lower()
    if not is_valid_email(recipient):
        raise ValueError(f"Cannot execute {eff_action}: missing or invalid recipient '{recipient}'.")

    # Enforce live RuntimeConfig guards immediately before execution.
    check_daily_cap(eff_action, action_type=eff_action, exclude_approval_id=approval_id)
    check_email_cooldown(recipient, agent_type=eff_action, exclude_approval_id=approval_id)
    verified_citations = verify_grounded_citations(payload, require_non_empty=not is_followup)

    # Validate attachment (.tex rejected) and build exact MIME message.
    try:
        mime_msg, att_meta = build_mime_message(
            to=recipient,
            subject=str(payload.get("subject") or ""),
            body=str(payload.get("body") or ""),
            attachment_path=payload.get("attachment_path"),
            in_reply_to=payload.get("in_reply_to"),
        )
    except DraftValidationError:
        raise

    headers = {k: v for k, v in mime_msg.items()}
    exec_id, _ = approval_service.begin_execution(eff_action, payload, approval_id=approval_id)

    if dry_run:
        result: dict[str, Any] = {
            "dry_run": True,
            "simulated": True,
            "action_type": eff_action,
            "recipient": recipient,
            "subject": str(payload.get("subject") or ""),
            "body": str(payload.get("body") or ""),
            "thread_id": thread_id_hint,
            "headers": headers,
            "attachment": att_meta,
            "grounded_sources_count": len(verified_citations),
            "payload_hash": payload_hash,
            "message": f"DRY_RUN=true: built MIME message for {eff_action}; no email dispatched.",
        }
        approval_service.append_approval_event(
            exec_id,
            f"DRY_RUN {eff_action} simulated for {recipient} (attachment_attached={att_meta['attached']}).",
            stage="dry_run",
            meta={
                "recipient": recipient,
                "thread_id": thread_id_hint,
                "headers": headers,
                "attachment": att_meta,
                "grounded_sources_count": len(verified_citations),
            },
        )
        approval_service.complete_execution(exec_id, eff_action, payload_hash, True, result)
        return {"executed": True, "dry_run": True, "result": result}

    # LIVE DISPATCH (DRY_RUN=false)
    try:
        send_resp = _dispatch_gmail_mime(mime_msg, thread_id=thread_id_hint)
    except Exception as exc:
        approval_service.append_approval_event(
            exec_id,
            f"Gmail dispatch failed for {recipient}: {type(exc).__name__}",
            level="error",
            stage="dispatch",
        )
        approval_service.complete_execution(
            exec_id,
            eff_action,
            payload_hash,
            False,
            error=type(exc).__name__,
            outcome_unknown=True,
        )
        raise

    now = datetime.now(timezone.utc)
    cooldown_until = now + timedelta(days=cooldown_days)
    followup_due_at = now + timedelta(days=followup_delay_days)
    msg_id = send_resp.get("sent_message_id")
    thread_id = send_resp.get("thread_id") or thread_id_hint

    prof_id = payload.get("professor_id")
    with session_scope() as session:
        prof = session.get(ProfessorContact, int(prof_id)) if prof_id is not None else None
        if prof is not None:
            if is_followup:
                prof.status = "followed_up"
                prof.followup_due_at = None
                prof.last_thread_id = thread_id or prof.last_thread_id
            else:
                prof.status = "contacted"
                prof.last_contacted_at = now
                prof.cooldown_until = cooldown_until
                prof.followup_due_at = followup_due_at
                prof.last_thread_id = thread_id

    result = {
        "dry_run": False,
        "action_type": eff_action,
        "external_message_id": msg_id,
        "thread_id": thread_id,
        "recipient": recipient,
        "headers": headers,
        "attachment": att_meta,
        "cooldown_until": None if is_followup else cooldown_until.isoformat(),
        "followup_due_at": None if is_followup else followup_due_at.isoformat(),
    }
    approval_service.append_approval_event(
        exec_id,
        f"Dispatched {eff_action} to {recipient} (msg_id={msg_id}, thread_id={thread_id}).",
        stage="dispatch",
        meta={"external_message_id": msg_id, "thread_id": thread_id},
    )
    approval_service.complete_execution(exec_id, eff_action, payload_hash, True, result)
    return {"executed": True, "dry_run": False, "result": result}
