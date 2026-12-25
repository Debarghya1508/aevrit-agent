"""Google Calendar service — status, read-only events, reminders, editable drafts & guarded writes."""
from datetime import datetime, timedelta, timezone
import re
import json
from typing import Any
from zoneinfo import ZoneInfo

from googleapiclient.discovery import build
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.core.configuration import get_settings
from backend.database.models import Application, CalendarDeadlineDraftMarker, CalendarEventDraft, Opportunity
from backend.database.session import session_scope
from backend.integrations.calendar import auth

CALENDAR_WRITES_ENABLED = get_settings().calendar_writes_enabled


def calendar_writes_enabled() -> bool:
    """Return the explicit local setting; unreadable policy files fail closed."""
    if CALENDAR_WRITES_ENABLED:
        return True
    try:
        policy = json.loads(get_settings().calendar_write_policy_file.read_text(encoding="utf-8"))
        return isinstance(policy, dict) and policy.get("enabled") is True
    except (OSError, ValueError, TypeError):
        return False


class CalendarNotAuthorized(Exception):
    pass


class CalendarWriteDisabled(Exception):
    pass


class CalendarApprovalRequired(Exception):
    pass


def _service():
    creds = auth.get_credentials()
    if creds is None:
        raise CalendarNotAuthorized("Google Calendar is not authorized. Connect Calendar first.")
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def connection_status() -> dict[str, Any]:
    creds = auth.get_credentials()
    if creds is None:
        return {
            "connected": False,
            "reason": "not_authorized",
            "writes_enabled": calendar_writes_enabled(),
            "default_timezone": get_settings().timezone or "Asia/Kolkata",
        }
    try:
        svc = _service()
        cal = svc.calendars().get(calendarId="primary").execute()
        granted_scopes = set(creds.scopes or [])
        required_scopes = set(get_settings().calendar_scope_list)
        missing_scopes = required_scopes - granted_scopes
        return {
            "connected": True,
            "account_email": cal.get("id"),
            "calendar_summary": cal.get("summary"),
            "calendar_timezone": cal.get("timeZone") or "Asia/Kolkata",
            "default_timezone": get_settings().timezone or "Asia/Kolkata",
            "scopes": sorted(granted_scopes),
            "required_scopes": sorted(required_scopes),
            "missing_scopes": sorted(missing_scopes),
            "scope_upgrade_needed": len(missing_scopes) > 0,
            "can_write_events": auth.CALENDAR_EVENTS_SCOPE in granted_scopes and calendar_writes_enabled(),
            "writes_enabled": calendar_writes_enabled(),
        }
    except Exception as exc:
        return {
            "connected": False,
            "reason": f"error: {exc}",
            "writes_enabled": calendar_writes_enabled(),
            "default_timezone": get_settings().timezone or "Asia/Kolkata",
        }


def list_upcoming_events(days: int = 14, timezone_name: str | None = None) -> dict[str, Any]:
    tz_name = timezone_name or get_settings().timezone or "Asia/Kolkata"
    tz = ZoneInfo(tz_name)
    now = datetime.now(tz)
    end = now + timedelta(days=max(1, min(days, 90)))

    svc = _service()
    resp = svc.events().list(
        calendarId="primary",
        timeMin=now.isoformat(),
        timeMax=end.isoformat(),
        timeZone=tz_name,
        singleEvents=True,
        orderBy="startTime",
        maxResults=50,
    ).execute()

    events: list[dict[str, Any]] = []
    for ev in resp.get("items", []):
        summary = ev.get("summary") or "(untitled event)"
        start_raw = (ev.get("start") or {}).get("dateTime") or (ev.get("start") or {}).get("date")
        end_raw = (ev.get("end") or {}).get("dateTime") or (ev.get("end") or {}).get("date")
        lower_sum = f"{summary} {ev.get('description') or ''}".lower()
        is_interview = any(k in lower_sum for k in ("interview", "screening", "coding round", "assessment", "deadline"))
        events.append({
            "id": ev.get("id"),
            "summary": summary,
            "start": start_raw,
            "end": end_raw,
            "timezone": (ev.get("start") or {}).get("timeZone") or tz_name,
            "location": ev.get("location"),
            "description": ev.get("description"),
            "html_link": ev.get("htmlLink"),
            "is_interview": is_interview,
        })
    return {"timezone": tz_name, "days": days, "events": events}


def get_reminders(days: int = 14, timezone_name: str | None = None) -> dict[str, Any]:
    """Combine upcoming Calendar interview events with local Career deadlines & follow-ups."""
    tz_name = timezone_name or get_settings().timezone or "Asia/Kolkata"
    tz = ZoneInfo(tz_name)
    now = datetime.now(tz)
    horizon = now + timedelta(days=max(1, min(days, 90)))

    calendar_connected = False
    calendar_error: str | None = None
    reminders: list[dict[str, Any]] = []

    try:
        ev_res = list_upcoming_events(days=days, timezone_name=tz_name)
        calendar_connected = True
        for ev in ev_res["events"]:
            if ev["is_interview"]:
                reminders.append({
                    "kind": "calendar_interview",
                    "title": ev["summary"],
                    "when": ev["start"],
                    "timezone": ev["timezone"],
                    "source": "google_calendar",
                    "source_ref": ev["id"],
                })
    except CalendarNotAuthorized:
        calendar_connected = False
    except Exception as exc:
        calendar_connected = False
        calendar_error = str(exc)

    with session_scope() as session:
        opps = session.execute(
            select(Opportunity).where(Opportunity.deadline.is_not(None)).order_by(Opportunity.deadline.asc())
        ).scalars().all()
        for o in opps:
            dl = o.deadline
            if dl and dl.tzinfo is None:
                dl = dl.replace(tzinfo=timezone.utc)
            if dl and now.astimezone(timezone.utc) - timedelta(days=1) <= dl <= horizon.astimezone(timezone.utc):
                reminders.append({
                    "kind": "application_deadline",
                    "title": f"Deadline: {o.title}" + (f" ({o.company})" if o.company else ""),
                    "when": dl.astimezone(tz).isoformat(),
                    "timezone": tz_name,
                    "source": "career_opportunity",
                    "source_ref": str(o.id),
                })

        apps = session.execute(
            select(Application, Opportunity)
            .join(Opportunity, Application.opportunity_id == Opportunity.id)
            .where(Application.follow_up_at.is_not(None))
            .order_by(Application.follow_up_at.asc())
        ).all()
        for app, opp in apps:
            fu = app.follow_up_at
            if fu and fu.tzinfo is None:
                fu = fu.replace(tzinfo=timezone.utc)
            if fu and now.astimezone(timezone.utc) - timedelta(days=2) <= fu <= horizon.astimezone(timezone.utc):
                reminders.append({
                    "kind": "followup_reminder",
                    "title": f"Follow up: {opp.title}" + (f" ({opp.company})" if opp.company else ""),
                    "when": fu.astimezone(tz).isoformat(),
                    "timezone": tz_name,
                    "source": "career_application",
                    "source_ref": str(opp.id),
                })

    reminders.sort(key=lambda r: str(r.get("when") or ""))
    return {
        "timezone": tz_name,
        "calendar_connected": calendar_connected,
        "calendar_error": calendar_error,
        "reminders": reminders,
    }


def _serialize_draft(d: CalendarEventDraft) -> dict[str, Any]:
    return {
        "id": d.id,
        "title": d.title,
        "event_date": d.event_date,
        "start_time": d.start_time,
        "end_time": d.end_time,
        "timezone": d.timezone,
        "notes": d.notes,
        "source_type": d.source_type,
        "source_ref": d.source_ref,
        "status": d.status,
        "google_event_id": d.google_event_id,
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }


def draft_create(
    title: str,
    event_date: str,
    start_time: str = "10:00",
    end_time: str = "11:00",
    timezone_name: str = "Asia/Kolkata",
    notes: str | None = None,
    source_type: str = "manual",
    source_ref: str | None = None,
) -> dict[str, Any]:
    ZoneInfo(timezone_name)  # validate timezone name
    with session_scope() as session:
        d = CalendarEventDraft(
            title=title.strip()[:250],
            event_date=event_date.strip()[:16],
            start_time=start_time.strip()[:8],
            end_time=end_time.strip()[:8],
            timezone=timezone_name,
            notes=notes,
            source_type=source_type,
            source_ref=source_ref,
            status="draft",
        )
        session.add(d)
        session.flush()
        return _serialize_draft(d)


def draft_list() -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(
            select(CalendarEventDraft).order_by(CalendarEventDraft.event_date.asc(), CalendarEventDraft.id.desc())
        ).scalars().all()
        return [_serialize_draft(d) for d in rows]


def prepare_internship_deadline_drafts() -> dict[str, Any]:
    """Create local, editable drafts once per saved internship; never write to Google."""
    tz_name = get_settings().timezone or "Asia/Kolkata"
    tz = ZoneInfo(tz_name)
    now = datetime.now(timezone.utc)
    created = 0
    with session_scope() as session:
        opportunities = session.execute(select(Opportunity).where(
            Opportunity.deadline.is_not(None), Opportunity.source != "synthetic_fixture"
        )).scalars().all()
        for opp in opportunities:
            if not re.search(r"\bintern(?:ship|s)?\b", opp.title or "", re.IGNORECASE):
                continue
            deadline = opp.deadline
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            if deadline <= now:
                continue
            if session.get(CalendarDeadlineDraftMarker, opp.id):
                continue
            # Respect existing manually suggested drafts, including previously created events.
            existing = session.execute(select(CalendarEventDraft.id).where(
                CalendarEventDraft.source_type == "opportunity",
                CalendarEventDraft.source_ref == str(opp.id),
            ).limit(1)).first()
            try:
                with session.begin_nested():
                    session.add(CalendarDeadlineDraftMarker(opportunity_id=opp.id))
                    session.flush()
                    if not existing:
                        session.add(CalendarEventDraft(
                            title=(f"Application deadline: {opp.title}" + (f" ({opp.company})" if opp.company else ""))[:250],
                            event_date=deadline.astimezone(tz).strftime("%Y-%m-%d"),
                            start_time="10:00", end_time="10:30", timezone=tz_name,
                            notes=(f"Saved Career opportunity #{opp.id}. Deadline: {deadline.isoformat()}. "
                                   "The draft time is a placeholder; check the deadline and edit before approval."),
                            source_type="opportunity", source_ref=str(opp.id), status="draft",
                        ))
                        session.flush()
                        created += 1
            except IntegrityError:
                # Another scheduler already claimed this opportunity.
                continue
    return {"ok": True, "created": created, "external_writes": False}


def draft_update(draft_id: int, **fields) -> dict[str, Any] | None:
    if "timezone" in fields and fields["timezone"]:
        ZoneInfo(fields["timezone"])
    with session_scope() as session:
        d = session.get(CalendarEventDraft, draft_id)
        if d is None:
            return None
        for key in ("title", "event_date", "start_time", "end_time", "timezone", "notes"):
            if key in fields and fields[key] is not None:
                setattr(d, key, fields[key])
        d.updated_at = datetime.now(timezone.utc)
        session.flush()
        return _serialize_draft(d)


def draft_delete(draft_id: int) -> bool:
    with session_scope() as session:
        d = session.get(CalendarEventDraft, draft_id)
        if d is None:
            return False
        session.delete(d)
        return True


def suggest_event_draft(source_type: str, source_id: str, timezone_name: str = "Asia/Kolkata") -> dict[str, Any]:
    """Suggest an editable event draft from an opportunity or email."""
    tz = ZoneInfo(timezone_name)
    default_date = (datetime.now(tz) + timedelta(days=1)).strftime("%Y-%m-%d")

    if source_type == "opportunity":
        with session_scope() as session:
            opp = session.get(Opportunity, int(source_id))
            if opp is None:
                raise ValueError(f"Opportunity {source_id} not found")
            ev_date = opp.deadline.astimezone(tz).strftime("%Y-%m-%d") if opp.deadline else default_date
            title = f"Application / Prep: {opp.title}" + (f" ({opp.company})" if opp.company else "")
            notes = f"Source: Career opportunity #{opp.id}\nURL: {opp.application_url or 'not specified'}"
            return draft_create(
                title=title, event_date=ev_date, start_time="10:00", end_time="10:30",
                timezone_name=timezone_name, notes=notes, source_type="opportunity", source_ref=str(opp.id),
            )

    if source_type == "email":
        from backend.integrations.gmail import service as gmail
        msg = gmail.get_message(source_id)
        subj = msg.get("subject") or "Email Follow-up"
        title = f"Follow-up: {subj}"[:250]
        notes = f"From: {msg.get('from') or 'unknown'}\nMessage ID: {source_id}\nSnippet: {(msg.get('snippet') or '')[:200]}"
        return draft_create(
            title=title, event_date=default_date, start_time="11:00", end_time="11:30",
            timezone_name=timezone_name, notes=notes, source_type="email", source_ref=source_id,
        )

    raise ValueError("source_type must be 'opportunity' or 'email'")


def draft_export_ics(draft_id: int) -> tuple[str, str]:
    """Return (filename, RFC 5545 .ics text) for manual calendar import."""
    with session_scope() as session:
        d = session.get(CalendarEventDraft, draft_id)
        if d is None:
            raise ValueError("Calendar draft not found")
        dt_start = d.event_date.replace("-", "") + "T" + d.start_time.replace(":", "") + "00"
        dt_end = d.event_date.replace("-", "") + "T" + d.end_time.replace(":", "") + "00"
        notes_escaped = (d.notes or "").replace("\n", "\\n")
        ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//AEVRIT//Calendar Draft//EN\r\n"
            "BEGIN:VEVENT\r\n"
            f"UID:aevrit-draft-{d.id}@localhost\r\n"
            f"DTSTART;TZID={d.timezone}:{dt_start}\r\n"
            f"DTEND;TZID={d.timezone}:{dt_end}\r\n"
            f"SUMMARY:{d.title}\r\n"
            f"DESCRIPTION:{notes_escaped}\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        return f"aevrit_event_{d.id}.ics", ics


def calendar_approval_payload(draft_id: int) -> dict[str, Any]:
    """Snapshot the exact event for review before any external write."""
    with session_scope() as session:
        d = session.get(CalendarEventDraft, draft_id)
        if d is None:
            raise ValueError("Calendar draft not found")
        if d.status != "draft":
            raise ValueError("Calendar draft is not available for creation")
        event = {
            "summary": d.title,
            "description": d.notes or "",
            "start": {"dateTime": f"{d.event_date}T{d.start_time}:00", "timeZone": d.timezone},
            "end": {"dateTime": f"{d.event_date}T{d.end_time}:00", "timeZone": d.timezone},
        }
        return {"draft_id": d.id, "subject": d.title, "to": "Primary Google Calendar",
                "body": f"{d.event_date} {d.start_time}–{d.end_time} ({d.timezone})\n{d.notes or ''}",
                "event": event}


def create_approved_event(draft_id: int, *, approval_id: str | None = None) -> dict[str, Any]:
    """Create only the exact event bound to an executing Approval Centre record."""
    if not calendar_writes_enabled():
        raise CalendarWriteDisabled(
            "Google Calendar writes are disabled. Export the .ics draft or add the event manually."
        )
    from backend.approvals.service import payload_hash
    from backend.database.models import Approval

    with session_scope() as session:
        approval = session.get(Approval, approval_id) if approval_id else None
        if (approval is None or approval.status != "executing" or
                approval.action_type != "calendar_create" or
                approval.payload.get("draft_id") != draft_id or
                approval.payload_hash != payload_hash(approval.payload)):
            raise CalendarApprovalRequired("An executing Approval Centre authorization is required.")
        approved = dict(approval.payload)
        event_id = approval.payload_hash
        approved_account = approval.account_email
    if calendar_approval_payload(draft_id) != approved:
        raise CalendarApprovalRequired("The draft changed after approval; request a new approval.")
    creds = auth.get_credentials()
    if creds is None:
        raise CalendarNotAuthorized("Google Calendar is not authorized.")
    if auth.CALENDAR_EVENTS_SCOPE not in set(creds.scopes or []):
        raise CalendarNotAuthorized("Calendar write scope (calendar.events) not granted.")
    with session_scope() as session:
        d = session.get(CalendarEventDraft, draft_id)
        if d is None:
            raise ValueError("Calendar draft not found")
        svc = _service()
        current_account = svc.calendars().get(calendarId="primary").execute().get("id")
        if not current_account or current_account != approved_account:
            raise CalendarApprovalRequired("Calendar account changed after approval; request a new approval.")
        body = {**approved["event"], "id": event_id}
        created = svc.events().insert(calendarId="primary", body=body).execute()
        d.status = "created"
        d.google_event_id = created.get("id")
        return {"created": True, "google_event_id": d.google_event_id, "html_link": created.get("htmlLink")}
