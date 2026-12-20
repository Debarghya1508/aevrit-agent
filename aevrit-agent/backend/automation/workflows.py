"""Deterministic scheduled workflows — no LLM when there is nothing new,
duplicate-safe, privacy-preserving, and never auto-sending emails/events.
"""
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select

from backend.database.models import ActivityLog, Application, EmailCache, LocalDraft, Opportunity
from backend.database.session import session_scope


def check_important_emails() -> dict[str, Any]:
    """Fetch unread emails, classify new IDs only, skip already-cached messages."""
    from backend.integrations.gmail import service as gmail
    try:
        messages, _ = gmail.list_messages(query="is:unread newer_than:1d", max_results=20)
    except gmail.GmailNotAuthorized as e:
        return {"ok": False, "transient": False, "error": "gmail_not_authorized", "detail": str(e)}
    except Exception as e:
        msg = str(e)
        is_transient = any(k in msg.lower() for k in ("ratelimit", "429", "timeout", "temporarily", "connection"))
        return {"ok": False, "transient": is_transient, "error": f"gmail_error: {msg}"}

    new_count, important = 0, []
    with session_scope() as session:
        known = {r[0] for r in session.execute(select(EmailCache.gmail_id)).all()}
        for m in messages:
            if m.id in known:
                continue
            cat = gmail.classify(m.from_addr, m.subject, m.snippet)
            session.add(EmailCache(
                gmail_id=m.id,
                thread_id=m.thread_id,
                from_addr=(m.from_addr or "")[:250],
                subject=(m.subject or "")[:490],
                category=cat,
                received_at=m.internal_date,
                processed_at=datetime.now(timezone.utc),
            ))
            new_count += 1
            if cat in {"recruiter", "interview", "deadline", "professor"}:
                important.append({"id": m.id, "from": m.from_addr, "subject": m.subject, "category": cat})
        session.add(ActivityLog(
            module="mail",
            event="scheduled_email_check",
            detail={"new": new_count, "important": len(important)},
        ))
    return {"ok": True, "llm_invoked": False, "new_emails": new_count, "important": important}


def discover_opportunities() -> dict[str, Any]:
    """Gmail-based discovery with dedup (deterministic, no LLM)."""
    from backend.career import discovery
    result = discovery.discover_from_gmail(max_results=25)
    with session_scope() as session:
        session.add(ActivityLog(
            module="career",
            event="scheduled_discovery",
            detail={"ok": result.get("ok"), "stored": result.get("stored", 0)},
        ))
    return {**result, "llm_invoked": False}


def morning_briefing() -> dict[str, Any]:
    """Morning brief — unread summary, deadlines, Calendar reminders, approvals, shortlisted."""
    from backend.approvals import service as approvals
    from backend.integrations.calendar import service as calendar_service

    try:
        inbox = _safe_inbox_summary()
    except Exception:
        inbox = {"error": "gmail_unavailable"}

    cal_reminders = calendar_service.get_reminders(days=7)
    deadlines = _upcoming_deadlines(days=7)
    with session_scope() as session:
        pending_apps = session.execute(
            select(func.count()).select_from(Application).where(
                Application.status.in_(["shortlisted", "interested", "preparing_application", "ready_for_review"])
            )
        ).scalar_one()
    pending_approvals = len(approvals.list_approvals(status="pending"))
    brief = {
        "ok": True,
        "llm_invoked": False,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "inbox": inbox,
        "deadlines_next_7_days": deadlines,
        "calendar_connected": cal_reminders["calendar_connected"],
        "calendar_reminders": cal_reminders["reminders"],
        "active_applications": pending_apps,
        "pending_approvals": pending_approvals,
    }
    with session_scope() as session:
        session.add(ActivityLog(module="flow", event="morning_briefing", detail=brief))
    return brief


def check_deadlines() -> dict[str, Any]:
    """Deadlines in next 3 days + due follow-ups + Calendar reminders."""
    from backend.career.applications import due_follow_ups
    from backend.integrations.calendar import service as calendar_service

    upcoming = _upcoming_deadlines(days=3)
    followups = due_follow_ups()
    cal_rem = calendar_service.get_reminders(days=3)
    return {
        "ok": True,
        "llm_invoked": False,
        "deadlines_next_3_days": upcoming,
        "due_follow_ups": len(followups),
        "calendar_connected": cal_rem["calendar_connected"],
        "calendar_reminders": cal_rem["reminders"],
    }


def prepare_follow_up_drafts() -> dict[str, Any]:
    """Save follow-up drafts for due applications as LocalDrafts (duplicate-safe, never auto-sent)."""
    from backend.career.applications import due_follow_ups
    from backend.career.profile import verified_facts_by_category
    from backend.integrations.gmail import service as gmail

    items = due_follow_ups()
    facts = verified_facts_by_category()
    name = facts.get("basic", {}).get("name", "[Your Name]")

    created_drafts: list[dict[str, Any]] = []
    duplicates_skipped = 0

    for item in items:
        opp = item.get("opportunity", {})
        company = opp.get("company") or "your organization"
        role = opp.get("title") or "the open role"
        deadline = opp.get("deadline") or ""
        subject = f"Follow-up: {role}"

        with session_scope() as session:
            existing = session.execute(
                select(LocalDraft).where(LocalDraft.subject == subject)
            ).scalar_one_or_none()
            if existing is not None:
                duplicates_skipped += 1
                continue

        paragraphs = [
            f"Dear {company} team,",
            f"I wanted to follow up on my application for the {role} position. I remain very interested and would welcome any update.",
        ]
        if deadline:
            try:
                dt = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if (dt - datetime.now(timezone.utc)).days > 0:
                    paragraphs.append(f"With the timeline around {dt.strftime('%B %d, %Y')}, I wanted to check on next steps.")
            except ValueError:
                pass
        paragraphs.extend(["Thank you for your time and consideration.", f"Best regards,\n{name}"])
        draft_text = "\n\n".join(paragraphs)

        saved = gmail.local_draft_create(
            to=f"careers@{company.lower().replace(' ', '')}.example",
            subject=subject,
            body=draft_text,
        )
        created_drafts.append({
            "local_draft_id": saved["id"],
            "draft_type": "local_sqlite_draft",
            "is_gmail_draft": False,
            "application_id": item["id"],
            "opportunity": role,
            "status": item["status"],
        })

    return {
        "ok": True,
        "llm_invoked": False,
        "draft_follow_ups": created_drafts,
        "duplicates_skipped": duplicates_skipped,
        "note": "Saved as Local Drafts in SQLite only (NOT Gmail drafts, never auto-sent).",
    }


def daily_productivity_summary() -> dict[str, Any]:
    """Counts from local DB only (no external calls, no LLM)."""
    with session_scope() as session:
        opps = session.execute(select(func.count()).select_from(Opportunity)).scalar_one()
        apps = session.execute(select(func.count()).select_from(Application)).scalar_one()
        emails = session.execute(select(func.count()).select_from(EmailCache)).scalar_one()
        drafts = session.execute(select(func.count()).select_from(LocalDraft)).scalar_one()
    return {
        "ok": True,
        "llm_invoked": False,
        "opportunities_total": opps,
        "applications_total": apps,
        "emails_cached": emails,
        "local_drafts_total": drafts,
    }


def weekly_career_report() -> dict[str, Any]:
    """Weekly deltas from local DB (no external calls, no LLM)."""
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    with session_scope() as session:
        new_opps = session.execute(
            select(func.count()).select_from(Opportunity).where(Opportunity.discovered_at >= week_ago)
        ).scalar_one()
        apps_updated = session.execute(
            select(func.count()).select_from(Application).where(Application.updated_at >= week_ago)
        ).scalar_one()
    return {
        "ok": True,
        "llm_invoked": False,
        "new_opportunities_this_week": new_opps,
        "applications_updated_this_week": apps_updated,
    }


def register_all() -> None:
    """Register all deterministic workflows with the Aevrit Flow scheduler."""
    from backend.automation.scheduler import register_workflow
    from backend.integrations.calendar.service import prepare_internship_deadline_drafts
    register_workflow("prepare_internship_calendar_drafts", prepare_internship_deadline_drafts)
    register_workflow("check_important_emails", check_important_emails)
    register_workflow("discover_opportunities", discover_opportunities)
    register_workflow("morning_briefing", morning_briefing)
    register_workflow("check_deadlines", check_deadlines)
    register_workflow("prepare_follow_up_drafts", prepare_follow_up_drafts)
    register_workflow("daily_productivity_summary", daily_productivity_summary)
    register_workflow("weekly_career_report", weekly_career_report)


def _safe_inbox_summary() -> dict[str, Any]:
    from backend.integrations.gmail import service as gmail
    return gmail.summarize_inbox(max_results=10)


def _upcoming_deadlines(days: int) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=days)
    with session_scope() as session:
        rows = session.execute(
            select(Opportunity).where(
                Opportunity.deadline.is_not(None),
                Opportunity.deadline <= horizon,
                Opportunity.deadline >= now,
            ).order_by(Opportunity.deadline.asc())
        ).scalars().all()
        return [{
            "id": o.id,
            "title": o.title,
            "company": o.company,
            "deadline": o.deadline.isoformat() if o.deadline else None,
        } for o in rows]
