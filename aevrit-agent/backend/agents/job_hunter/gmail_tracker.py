"""Read-only Gmail status tracker for Job Hunter (`backend/agents/job_hunter/gmail_tracker.py`).

- Queries Gmail using read-only scope for messages matching tracked companies/applications.
- Classifies each message (`confirmation | assessment | interview | offer | rejection | other`)
  via `LLMRouter` (`hermes_ollama` / fast model).
- Updates `Application.status` + timeline notes idempotently, deduplicated by Gmail `message_id`
  (stored in `EmailCache` + marker inside `Application.notes`) so repeated runs never duplicate entries.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from sqlalchemy import select

from backend.core.runtime_config import get_runtime_config
from backend.database.models import Application, EmailCache, Opportunity
from backend.database.session import session_scope
from backend.integrations.gmail import service as gmail_service
from backend.llm_router.router import LLMRouter

log = logging.getLogger("aevrit.job_hunter.gmail_tracker")

CLASSIFICATION_LABELS = {
    "confirmation",
    "assessment",
    "interview",
    "offer",
    "rejection",
    "other",
}

LABEL_TO_APP_STATUS = {
    "confirmation": "applied",
    "assessment": "assessment_pending",
    "interview": "interview_scheduled",
    "offer": "offer_received",
    "rejection": "rejected",
}


def _fetch_gmail_messages(query: str, max_results: int = 20) -> list[dict[str, Any]]:
    """Read-only Gmail message header/snippet fetch."""
    svc = gmail_service._service()
    resp = svc.users().messages().list(userId="me", q=query, maxResults=max_results).execute()
    messages: list[dict[str, Any]] = []
    for item in resp.get("messages") or []:
        msg_id = item.get("id")
        if not msg_id:
            continue
        detail = svc.users().messages().get(
            userId="me",
            id=msg_id,
            format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        headers = {
            h.get("name", "").lower(): h.get("value", "")
            for h in (detail.get("payload", {}).get("headers") or [])
        }
        messages.append(
            {
                "id": msg_id,
                "thread_id": detail.get("threadId"),
                "from": headers.get("from", ""),
                "subject": headers.get("subject", ""),
                "date": headers.get("date", ""),
                "snippet": detail.get("snippet", ""),
            }
        )
    return messages


def _parse_classification(raw: str) -> str:
    text = (raw or "").strip().lower()
    if text in CLASSIFICATION_LABELS:
        return text
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            label = str(obj.get("category") or obj.get("label") or "").strip().lower()
            if label in CLASSIFICATION_LABELS:
                return label
    except Exception:
        pass
    for label in ("offer", "interview", "assessment", "rejection", "confirmation", "other"):
        if re.search(rf"\b{label}\b", text):
            return label
    return "other"


async def classify_job_email(
    subject: str,
    snippet: str,
    *,
    sender: str = "",
    router: LLMRouter | None = None,
) -> tuple[str, str]:
    """Classify an application-related email via `LLMRouter` fast/orchestration route."""
    llm = router or LLMRouter()
    messages = [
        {
            "role": "system",
            "content": (
                "Classify this job application email into exactly one label: "
                "confirmation, assessment, interview, offer, rejection, or other. "
                "Reply with ONLY that single word."
            ),
        },
        {
            "role": "user",
            "content": f"From: {sender}\nSubject: {subject}\nSnippet: {snippet}",
        },
    ]
    resp = await llm.complete("orchestration", messages, temperature=0.0, max_tokens=16)
    raw_text = getattr(resp, "text", None)
    if raw_text is None:
        raw_text = getattr(resp, "content", "")
    return _parse_classification(str(raw_text)), f"{resp.provider}:{resp.model}"


async def track_gmail_applications(
    *,
    max_results: int = 20,
    router: LLMRouter | None = None,
    messages_override: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Scan read-only Gmail messages for tracked companies and update `Application` idempotently."""
    with session_scope() as session:
        rows = session.execute(
            select(Application, Opportunity).join(Opportunity, Application.opportunity_id == Opportunity.id)
        ).all()
        tracked = [
            {
                "app_id": app.id,
                "opp_id": opp.id,
                "company": (opp.company or "").strip(),
                "title": opp.title,
                "status": app.status,
                "notes": app.notes or "",
            }
            for app, opp in rows
            if (opp.company or "").strip()
        ]

    if not tracked:
        return {"checked": 0, "updated": 0, "skipped_duplicates": 0, "events": []}

    company_terms = sorted({t["company"] for t in tracked if t["company"]})
    if messages_override is not None:
        raw_messages = messages_override
    else:
        query = " OR ".join(f'"{c}"' for c in company_terms[:10])
        raw_messages = _fetch_gmail_messages(query, max_results=max_results)

    with session_scope() as session:
        seen_ids = {
            gid
            for (gid,) in session.execute(select(EmailCache.gmail_id)).all()
            if gid
        }

    llm = router or LLMRouter()
    checked = 0
    updated = 0
    skipped_duplicates = 0
    events: list[dict[str, Any]] = []

    for msg in raw_messages:
        msg_id = str(msg.get("id") or "").strip()
        if not msg_id:
            continue
        checked += 1
        marker = f"[gmail:{msg_id}]"
        if msg_id in seen_ids:
            skipped_duplicates += 1
            continue

        subject = str(msg.get("subject") or "")
        snippet = str(msg.get("snippet") or "")
        sender = str(msg.get("from") or "")
        haystack = f"{sender} {subject} {snippet}".lower()

        matched_app = next(
            (t for t in tracked if t["company"].lower() in haystack),
            None,
        )
        if not matched_app:
            continue

        if marker in matched_app["notes"]:
            skipped_duplicates += 1
            continue

        label, model_used = await classify_job_email(subject, snippet, sender=sender, router=llm)
        new_status = LABEL_TO_APP_STATUS.get(label)
        note_line = f"{marker} [{label}] {subject[:140]}"

        with session_scope() as session:
            # Record in EmailCache for durable deduplication across runs
            if not session.execute(select(EmailCache).where(EmailCache.gmail_id == msg_id)).scalar_one_or_none():
                session.add(
                    EmailCache(
                        gmail_id=msg_id,
                        thread_id=msg.get("thread_id"),
                        from_addr=sender[:255],
                        subject=subject[:500],
                        category=f"job_{label}"[:64],
                        summary=snippet[:500],
                    )
                )
            app = session.get(Application, matched_app["app_id"])
            if app is not None and marker not in (app.notes or ""):
                app.notes = f"{app.notes}\n{note_line}".strip() if app.notes else note_line
                if new_status:
                    app.status = new_status
                updated += 1
                matched_app["notes"] = app.notes

        seen_ids.add(msg_id)
        dossier_id: int | None = None
        if label in {"interview", "assessment"} and bool(get_runtime_config().get("auto_prep_dossier", True)):
            try:
                from backend.agents.prep_dossier.calendar_stager import stage_calendar_prep_blocks
                from backend.agents.prep_dossier.generator import generate_job_interview_dossier
                from backend.integrations.telegram.bot import TelegramApprovalBot

                dossier = await generate_job_interview_dossier(
                    matched_app["app_id"],
                    trigger_message_id=msg_id,
                    reply_text=f"{subject}\n{snippet}",
                    router=llm,
                )
                dossier_id = dossier.get("id")
                if dossier_id is not None:
                    cal_res = stage_calendar_prep_blocks(int(dossier_id))
                    try:
                        bot = TelegramApprovalBot()
                        if bot.enabled:
                            await bot.send_dossier_ready_alert(dossier, cal_res.get("approval_ids"))
                    except Exception as tg_exc:
                        log.warning("Telegram alert failed for job dossier %s: %s", dossier_id, tg_exc)
            except Exception as exc:
                log.warning("Auto prep dossier trigger failed for app %s: %s", matched_app["app_id"], exc)

        events.append(
            {
                "message_id": msg_id,
                "application_id": matched_app["app_id"],
                "company": matched_app["company"],
                "classification": label,
                "new_status": new_status or matched_app["status"],
                "model_used": model_used,
                "dossier_id": dossier_id,
            }
        )

    return {
        "checked": checked,
        "updated": updated,
        "skipped_duplicates": skipped_duplicates,
        "events": events,
    }
