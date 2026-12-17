"""Deterministic scheduled workflows — no LLM when there is nothing new.

Each workflow performs cheap checks first and short-circuits when the world
hasn't changed (prevents repeated processing of the same emails/opportunities).
"""
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, func

from backend.database.models import Opportunity, EmailCache, Application, ActivityLog
from backend.database.session import session_scope


def check_important_emails() -> dict[str, Any]:
    """Every 30 min: fetch new messages, classify, store NEW ids only, notify on important."""
    from backend.integrations.gmail import service as gmail
    try:
        messages, _ = gmail.list_messages(query="is:unread newer_than:1d", max_results=20)
    except gmail.GmailNotAuthorized as e:
        return {"ok": False, "error": "gmail_not_authorized", "detail": str(e)}

    new_count, important = 0, []
    with session_scope() as session:
        known = {r[0] for r in session.execute(select(EmailCache.gmail_id)).all()}
        for m in messages:
            if m.id in known:
                continue
            cat = gmail.classify(m.from_addr, m.subject, m.snippet)
            session.add(EmailCache(
                gmail_id=m.id, thread_id=m.thread_id, from_addr=(m.from_addr or "")[:250],
                subject=(m.subject or "")[:490], category=cat,
                received_at=m.internal_date, processed_at=datetime.utcnow(),
            ))
            new_count += 1
            if cat in {"recruiter", "interview", "deadline", "professor"}:
                important.append({"id": m.id, "from": m.from_addr, "subject": m.subject, "category": cat})
        session.add(ActivityLog(module="mail", event="scheduled_email_check",
                                detail={"new": new_count, "important": len(important)}))
    return {"ok": True, "new_emails": new_count, "important": important}


def discover_opportunities() -> dict[str, Any]:
    """Every 3 h: Gmail-based discovery with dedup (deterministic, no LLM)."""
    from backend.career import discovery
    result = discovery.discover_from_gmail(max_results=25)
    with session_scope() as session:
        session.add(ActivityLog(module="career", event="scheduled_discovery",
                                detail={"ok": result.get("ok"), "stored": result.get("stored", 0)}))
    return result


def morning_briefing() -> dict[str, Any]:
    """08:00: deterministic brief — unread counts, deadlines, pending approvals, shortlisted."""
    from backend.approvals import service as approvals
    try:
        inbox = _safe_inbox_summary()
    except Exception:
        inbox = {"error": "gmail_unavailable"}
    deadlines = _upcoming_deadlines(days=7)
    with session_scope() as session:
        pending_apps = session.execute(
            select(func.count()).select_from(Application).where(
                Application.status.in_(["shortlisted", "interested", "preparing_application", "ready_for_review"]))
        ).scalar_one()
    pending_approvals = len(approvals.list_approvals(status="pending"))
    brief = {
        "ok": True, "generated_at": datetime.utcnow().isoformat(),
        "inbox": inbox, "deadlines_next_7_days": deadlines,
        "active_applications": pending_apps, "pending_approvals": pending_approvals,
    }
    with session_scope() as session:
        session.add(ActivityLog(module="flow", event="morning_briefing", detail=brief))
    return brief


def check_deadlines() -> dict[str, Any]:
    """12:00: opportunities with deadlines in the next 3 days + due follow-ups."""
    from backend.career.applications import due_follow_ups
    upcoming = _upcoming_deadlines(days=3)
    followups = due_follow_ups()
    return {"ok": True, "deadlines_next_3_days": upcoming, "due_follow_ups": len(followups)}


def prepare_follow_up_drafts() -> dict[str, Any]:
    """18:00: list applications needing follow-up and prepare draft message text (drafts prepared, NOT sent)."""
    from backend.career.applications import due_follow_ups
    from backend.career.profile import verified_facts_by_category
    from datetime import datetime, timezone
    
    items = due_follow_ups()
    drafts = []
    facts = verified_facts_by_category()
    name = facts.get('basic', {}).get('name', 'Candidate')
    
    for i in items:
        opp = i.get('opportunity', {})
        company = opp.get('company', 'your organization')
        role = opp.get('title', 'the open role')
        deadline = opp.get('deadline', '')
        
        # Generate draft follow-up message text
        paragraphs = []
        paragraphs.append(f"Dear {company} team,")
        paragraphs.append('')
        paragraphs.append(f'I wanted to follow up on my application for the {role} position. I remain very interested in this opportunity and would welcome any update on the application status.')
        if deadline:
            try:
                dt = datetime.fromisoformat(deadline.replace('Z', '+00:00'))
                days = (dt - datetime.now(timezone.utc)).days
                if days > 0:
                    paragraphs.append(f'With the deadline of {dt.strftime("%B %d, %Y")} approaching, I wanted to ensure my application was being considered.')
            except:
                pass
        paragraphs.append('')
        paragraphs.append(f'Thank you for your time and consideration. I look forward to hearing from you.')
        paragraphs.append('')
        paragraphs.append(f'Best regards,')
        paragraphs.append(name)
        
        draft_text = '\n\n'.join(paragraphs)
        drafts.append({
            "application_id": i['id'], 
            "opportunity": i['opportunity']['title'],
            "status": i['status'],
            "draft_text": draft_text
        })
    
    return {"ok": True, "draft_follow_ups": drafts, "note": "Drafts only — sending requires approval."}


def daily_productivity_summary() -> dict[str, Any]:
    """21:00: counts from local DB only (no external calls)."""
    with session_scope() as session:
        opps = session.execute(select(func.count()).select_from(Opportunity)).scalar_one()
        apps = session.execute(select(func.count()).select_from(Application)).scalar_one()
        emails = session.execute(select(func.count()).select_from(EmailCache)).scalar_one()
    return {"ok": True, "opportunities_total": opps, "applications_total": apps, "emails_cached": emails}


def weekly_career_report() -> dict[str, Any]:
    """Sunday 10:00: weekly deltas from local DB."""
    week_ago = datetime.utcnow() - timedelta(days=7)
    with session_scope() as session:
        new_opps = session.execute(
            select(func.count()).select_from(Opportunity).where(Opportunity.discovered_at >= week_ago)
        ).scalar_one()
        apps_updated = session.execute(
            select(func.count()).select_from(Application).where(Application.updated_at >= week_ago)
        ).scalar_one()
    return {"ok": True, "new_opportunities_this_week": new_opps, "applications_updated_this_week": apps_updated}


# ---------------------------------------------------------------------------

def register_all() -> None:
    """Register all deterministic workflows with the Aevrit Flow scheduler."""
    from backend.automation.scheduler import register_workflow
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
    horizon = datetime.utcnow() + timedelta(days=days)
    with session_scope() as session:
        rows = session.execute(
            select(Opportunity).where(
                Opportunity.deadline.is_not(None),
                Opportunity.deadline <= horizon,
                Opportunity.deadline >= datetime.utcnow(),
            ).order_by(Opportunity.deadline.asc())
        ).scalars().all()
        return [{"id": o.id, "title": o.title, "company": o.company,
                 "deadline": o.deadline.isoformat() if o.deadline else None} for o in rows]
