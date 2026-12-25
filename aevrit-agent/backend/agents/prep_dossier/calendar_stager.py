"""Stage-only Google Calendar prep block creator (`backend/agents/prep_dossier/calendar_stager.py`).

Safety invariants:
- Reuses `CalendarEventDraft` + `calendar_approval_payload(...)` + `approval_service.request_approval(...)`
  (`action_type="calendar_create"`).
- NEVER calls Google Calendar API directly. Respects `DRY_RUN=true` default and the Hard Approval Gate.
- Default scheduling policy:
  - No `event_datetime` (or `< 36h` away): stage **1 focused 90-minute block** (tomorrow 19:00-20:30 local time,
    or earlier future slot if the event is within 24h, never in the past).
  - Future `event_datetime` **>= 36 hours ahead**: stage **2 blocks** (Deep Dive 90m + Mock Q&A 60m), never in the past.
- Deduplicated per dossier: if active (`pending|approved|queued|executing|completed`) approvals already exist on
  `PrepDossier.calendar_approval_ids`, returns them without creating duplicates.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from backend.agents.prep_dossier.generator import safe_zoneinfo
from backend.approvals import service as approval_service
from backend.core.configuration import get_settings
from backend.database.models import Approval, PrepDossier
from backend.database.session import session_scope
from backend.integrations.calendar import service as calendar_service

_ACTIVE_APPROVAL_STATUSES = {"pending", "approved", "queued", "executing", "completed", "succeeded"}


def _active_existing_approval_ids(approval_ids: list[str]) -> list[str]:
    if not approval_ids:
        return []
    active: list[str] = []
    with session_scope() as session:
        for aid in approval_ids:
            row = session.get(Approval, aid)
            if row is not None and row.status in _ACTIVE_APPROVAL_STATUSES:
                active.append(aid)
    return active


def _plan_prep_slots(
    title: str,
    event_dt: datetime | None,
    *,
    tz_name: str,
    now_utc: datetime,
) -> list[dict[str, str]]:
    """Return 1 or 2 future prep block specs (`title`, `event_date`, `start_time`, `end_time`)."""
    tz = safe_zoneinfo(tz_name)
    now_local = now_utc.astimezone(tz)
    tomorrow = now_local.date() + timedelta(days=1)

    short_subject = title.replace("Lab Meeting Prep: ", "").replace("Interview Prep: ", "").strip()[:80]

    if event_dt is None:
        return [
            {
                "title": f"Prep: {short_subject} — Deep Dive",
                "event_date": tomorrow.strftime("%Y-%m-%d"),
                "start_time": "19:00",
                "end_time": "20:30",
            }
        ]

    ev_utc = event_dt if event_dt.tzinfo else event_dt.replace(tzinfo=timezone.utc)
    ev_local = ev_utc.astimezone(tz)
    hours_until = (ev_utc - now_utc).total_seconds() / 3600.0

    if hours_until >= 36.0:
        day_minus_2 = max((ev_local.date() - timedelta(days=2)), tomorrow)
        day_minus_1 = max((ev_local.date() - timedelta(days=1)), day_minus_2 + timedelta(days=1))
        if day_minus_1 >= ev_local.date():
            day_minus_1 = ev_local.date() - timedelta(days=1)
        if day_minus_2 > day_minus_1:
            day_minus_2 = day_minus_1
        slots = [
            {
                "title": f"Prep: {short_subject} — Deep Dive",
                "event_date": day_minus_2.strftime("%Y-%m-%d"),
                "start_time": "19:00",
                "end_time": "20:30",
            },
            {
                "title": f"Prep: {short_subject} — Mock Q&A",
                "event_date": day_minus_1.strftime("%Y-%m-%d"),
                "start_time": "19:00",
                "end_time": "20:00",
            },
        ]
        # Ensure distinct slots never fall in the past
        if day_minus_2 == day_minus_1:
            slots[0]["start_time"] = "17:00"
            slots[0]["end_time"] = "18:30"
        return slots

    # Future event < 36h away (or past event fallback -> tomorrow 19:00-20:30)
    slot_date = ev_local.date() - timedelta(days=1) if hours_until >= 24.0 else tomorrow
    if slot_date < now_local.date() or (slot_date == now_local.date() and now_local.hour >= 18):
        slot_date = tomorrow
    return [
        {
            "title": f"Prep: {short_subject} — Deep Dive",
            "event_date": slot_date.strftime("%Y-%m-%d"),
            "start_time": "19:00",
            "end_time": "20:30",
        }
    ]


def stage_calendar_prep_blocks(
    dossier_id: int,
    *,
    event_datetime: datetime | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Stage pending `calendar_create` approval(s) for a `PrepDossier` (idempotent, never auto-written)."""
    tz_name = get_settings().timezone or "Asia/Kolkata"
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)

    with session_scope() as session:
        dossier = session.get(PrepDossier, dossier_id)
        if dossier is None:
            raise ValueError(f"PrepDossier {dossier_id} not found")
        existing_ids = list(dossier.calendar_approval_ids or [])
        title = dossier.title
        summary = dossier.summary or ""
        md_file = dossier.markdown_filename or ""
        eff_event_dt = event_datetime or dossier.event_datetime

    active_ids = _active_existing_approval_ids(existing_ids)
    if active_ids:
        return {
            "ok": True,
            "dossier_id": dossier_id,
            "staged_count": 0,
            "approval_ids": active_ids,
            "deduplicated": True,
        }

    slots = _plan_prep_slots(title, eff_event_dt, tz_name=tz_name, now_utc=now_utc)
    notes = (
        f"Auto-staged prep block for Prep Dossier #{dossier_id} ({title}).\n"
        f"Markdown: {md_file}\n"
        f"Summary: {summary[:280]}"
    )

    # Bind connected Calendar account_email when available so execute_approval's account check passes.
    account_email: str | None = None
    try:
        status = calendar_service.connection_status()
        if isinstance(status, dict) and status.get("account_email"):
            account_email = str(status["account_email"]).strip()
    except Exception:
        account_email = None

    new_ids: list[str] = []
    for slot in slots:
        draft = calendar_service.draft_create(
            title=slot["title"],
            event_date=slot["event_date"],
            start_time=slot["start_time"],
            end_time=slot["end_time"],
            timezone_name=tz_name,
            notes=notes,
            source_type="prep_dossier",
            source_ref=str(dossier_id),
        )
        payload = calendar_service.calendar_approval_payload(draft["id"])
        approval = approval_service.request_approval(
            action_type="calendar_create",
            payload=payload,
            summary=f"Calendar prep block: {slot['title']} ({slot['event_date']} {slot['start_time']}-{slot['end_time']})",
            recipient="Primary Google Calendar",
            account_email=account_email,
            agent_type="system_action",
            priority="normal",
            source="prep_dossier",
        )
        aid = str(approval.get("id") or "")
        if aid:
            new_ids.append(aid)

    with session_scope() as session:
        dossier = session.get(PrepDossier, dossier_id)
        if dossier is not None:
            dossier.calendar_approval_ids = new_ids
            dossier.updated_at = datetime.now(timezone.utc)

    return {
        "ok": True,
        "dossier_id": dossier_id,
        "staged_count": len(new_ids),
        "approval_ids": new_ids,
        "deduplicated": False,
        "slots": slots,
    }
