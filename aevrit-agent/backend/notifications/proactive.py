"""Proactive event-driven intelligence, deduplicated notifications, and deterministic daily briefing (Phase 15)."""
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select

from backend.database.models import (
    Approval,
    CalendarEventDraft,
    EventWatermark,
    JobRun,
    LocalDraft,
    NotificationRecord,
    Opportunity,
)
from backend.database.session import session_scope

EVENT_DEFAULTS: dict[str, tuple[str, str]] = {
    "important_email": ("high", "inbox"),
    "recruiter_response": ("critical", "inbox"),
    "upcoming_interview": ("critical", "calendar"),
    "deadline_approaching": ("high", "career"),
    "new_opportunity": ("medium", "career"),
    "calendar_conflict": ("high", "calendar"),
    "followup_reminder": ("medium", "approvals"),
    "automation_failure": ("critical", "flow"),
}


def _serialize_notif(n: NotificationRecord) -> dict[str, Any]:
    return {
        "id": n.id,
        "dedup_key": n.dedup_key,
        "event_type": n.event_type,
        "priority": n.priority,
        "title": n.title,
        "body": n.body,
        "deep_link": n.deep_link,
        "recommended_action": n.recommended_action,
        "is_read": bool(n.is_read),
        "dismissed": bool(n.dismissed),
        "snoozed_until": n.snoozed_until.isoformat() if n.snoozed_until else None,
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


def ingest_event(
    event_type: str,
    title: str,
    body: str,
    dedup_key: str,
    priority: str | None = None,
    deep_link: str | None = None,
    recommended_action: str | None = None,
    cursor_source: str | None = None,
    cursor_value: str | None = None,
) -> dict[str, Any]:
    """Ingest a proactive event with strict deduplication & optional restart watermark."""
    default_prio, default_link = EVENT_DEFAULTS.get(event_type, ("medium", "overview"))
    eff_prio = priority if priority in ("critical", "high", "medium", "low") else default_prio
    eff_link = deep_link or default_link
    clean_key = (dedup_key or "").strip()[:255]
    if not clean_key:
        raise ValueError("dedup_key cannot be empty")

    with session_scope() as session:
        if cursor_source and cursor_value is not None:
            wm = session.get(EventWatermark, cursor_source)
            if wm is None:
                session.add(EventWatermark(source_key=cursor_source, last_cursor=str(cursor_value)))
            else:
                wm.last_cursor = str(cursor_value)
                wm.updated_at = datetime.now(timezone.utc)

        existing = session.execute(
            select(NotificationRecord).where(NotificationRecord.dedup_key == clean_key)
        ).scalar_one_or_none()
        if existing is not None:
            return {"created": False, "deduplicated": True, "notification": _serialize_notif(existing)}

        rec = NotificationRecord(
            dedup_key=clean_key,
            event_type=event_type,
            priority=eff_prio,
            title=title.strip()[:255],
            body=body.strip(),
            deep_link=eff_link,
            recommended_action=recommended_action,
        )
        session.add(rec)
        session.flush()
        return {"created": True, "deduplicated": False, "notification": _serialize_notif(rec)}


def get_watermark(source_key: str) -> str | None:
    with session_scope() as session:
        wm = session.get(EventWatermark, source_key)
        return wm.last_cursor if wm else None


def scan_proactive_signals() -> dict[str, int]:
    """Scan local state for actionable events (deadlines, job failures, pending approvals)."""
    created = 0
    deduped = 0
    now = datetime.now(timezone.utc)

    with session_scope() as session:
        failed_jobs = session.execute(
            select(JobRun).where(JobRun.status == "failed").order_by(JobRun.id.desc()).limit(5)
        ).scalars().all()
        opps = session.execute(
            select(Opportunity).where(Opportunity.deadline.is_not(None)).limit(15)
        ).scalars().all()
        pending_approvals = session.execute(
            select(Approval).where(Approval.status == "pending").limit(10)
        ).scalars().all()

        signals: list[dict[str, Any]] = []
        for jr in failed_jobs:
            signals.append({
                "event_type": "automation_failure",
                "title": f"Automation job #{jr.job_id} failed",
                "body": (jr.error or "Scheduled run reported an error.")[:400],
                "dedup_key": f"job_run_fail:{jr.id}",
                "recommended_action": "Inspect Automation logs and retry or pause job.",
            })

        soon_dt = now + timedelta(days=7)
        for opp in opps:
            dl = opp.deadline
            if dl is None:
                continue
            dl_dt = dl.replace(tzinfo=timezone.utc) if isinstance(dl, datetime) and dl.tzinfo is None else dl
            if isinstance(dl_dt, datetime):
                in_window = now <= dl_dt <= soon_dt
                dl_label = dl_dt.strftime("%Y-%m-%d")
            else:
                dl_label = str(dl_dt)
                in_window = now.strftime("%Y-%m-%d") <= dl_label <= soon_dt.strftime("%Y-%m-%d")
            if in_window:
                signals.append({
                    "event_type": "deadline_approaching",
                    "title": f"Deadline approaching: {opp.title} @ {opp.company}",
                    "body": f"Application deadline is {dl_label}. Review shortlist & prepare tailored draft.",
                    "dedup_key": f"opp_deadline:{opp.id}:{dl_label}",
                    "recommended_action": "Open Career Intelligence to prepare application.",
                })

        for ap in pending_approvals:
            signals.append({
                "event_type": "followup_reminder",
                "title": f"Approval pending: {ap.action_type}",
                "body": f"External action awaiting human review in Approval Centre (id: {ap.id[:10]}...).",
                "dedup_key": f"approval_pending:{ap.id}",
                "recommended_action": "Review and approve/reject in Approvals.",
            })

    for sig in signals:
        res = ingest_event(**sig)
        if res["created"]:
            created += 1
        else:
            deduped += 1

    return {"created": created, "deduplicated": deduped}


def list_notifications(include_dismissed: bool = False, limit: int = 40) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        stmt = select(NotificationRecord).order_by(NotificationRecord.created_at.desc(), NotificationRecord.id.desc())
        if not include_dismissed:
            stmt = stmt.where(NotificationRecord.dismissed == False)  # noqa: E712
        rows = session.execute(stmt.limit(limit)).scalars().all()
        out: list[dict[str, Any]] = []
        for r in rows:
            if not include_dismissed and r.snoozed_until is not None:
                if r.snoozed_until.replace(tzinfo=timezone.utc) > now:
                    continue
            out.append(_serialize_notif(r))
        return out


def mark_read(notif_id: int) -> dict[str, Any] | None:
    with session_scope() as session:
        rec = session.get(NotificationRecord, notif_id)
        if rec is None:
            return None
        rec.is_read = True
        session.flush()
        return _serialize_notif(rec)


def snooze_notification(notif_id: int, minutes: int = 60) -> dict[str, Any] | None:
    with session_scope() as session:
        rec = session.get(NotificationRecord, notif_id)
        if rec is None:
            return None
        rec.snoozed_until = datetime.now(timezone.utc) + timedelta(minutes=max(1, minutes))
        session.flush()
        return _serialize_notif(rec)


def dismiss_notification(notif_id: int) -> dict[str, Any] | None:
    with session_scope() as session:
        rec = session.get(NotificationRecord, notif_id)
        if rec is None:
            return None
        rec.dismissed = True
        rec.is_read = True
        session.flush()
        return _serialize_notif(rec)


def generate_daily_briefing() -> dict[str, Any]:
    """Deterministic daily intelligence briefing aggregating real local state."""
    scan_proactive_signals()
    now = datetime.now(timezone.utc)
    today_str = now.strftime("%Y-%m-%d")

    with session_scope() as session:
        notifs = list_notifications(include_dismissed=False, limit=10)
        opps = session.execute(select(Opportunity).order_by(Opportunity.id.desc()).limit(5)).scalars().all()
        cal_drafts = session.execute(select(CalendarEventDraft).order_by(CalendarEventDraft.event_date.asc()).limit(5)).scalars().all()
        local_drafts = session.execute(select(LocalDraft).order_by(LocalDraft.id.desc()).limit(5)).scalars().all()
        pending_approvals = session.execute(select(Approval).where(Approval.status == "pending")).scalars().all()

        recommendations: list[str] = []
        if pending_approvals:
            recommendations.append(f"Review {len(pending_approvals)} pending external action(s) in Approval Centre.")
        if local_drafts:
            recommendations.append(f"Review or promote {len(local_drafts)} saved local draft(s).")
        if opps:
            recommendations.append(f"Evaluate {len(opps)} recent career opportunity(ies) in Career Intelligence.")
        if not recommendations:
            recommendations.append("All queues clear. Run inbox scan or ask AEVRIT in Agent Workspace.")

        return {
            "generated_at": now.isoformat(),
            "date": today_str,
            "unread_notifications": len([n for n in notifs if not n["is_read"]]),
            "notifications": notifs,
            "upcoming_deadlines": [
                {"id": o.id, "title": o.title, "company": o.company, "deadline": o.deadline}
                for o in opps
                if o.deadline
            ],
            "calendar_drafts": [
                {"id": c.id, "title": c.title, "date": c.event_date, "start_time": c.start_time}
                for c in cal_drafts
            ],
            "pending_drafts_count": len(local_drafts),
            "pending_approvals_count": len(pending_approvals),
            "recommended_actions": recommendations,
            "synthesized_by": "deterministic_aggregator",
        }
