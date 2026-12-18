"""AEVRIT COMM — Unified Communication Intelligence (AEVRIT 3.5).

Merges real authorized Gmail cache and WhatsApp inbound messages into a
prioritized communication overview with 8-category classification and
privacy-first local smart replies (never fabricates messages or counts).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from backend.core import ollama_client
from backend.database.models import EmailCache, Opportunity
from backend.database.session import session_scope
from backend.integrations.connect import social as social_connect

CATEGORIES = (
    "urgent",
    "important",
    "academic",
    "internship_career",
    "networking",
    "personal",
    "general",
    "promotional",
)

_PRIORITY_RANK = {
    "urgent": 100,
    "internship_career": 90,
    "important": 80,
    "academic": 70,
    "networking": 60,
    "personal": 40,
    "general": 20,
    "promotional": 5,
}

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("urgent", re.compile(r"\b(urgent|asap|immediate|action required|expires today|final notice|deadline today)\b", re.I)),
    ("internship_career", re.compile(r"\b(intern(ship)?|recruiter|interview|offer|application|hiring|fellowship|shortlisted|coding test|assessment)\b", re.I)),
    ("academic", re.compile(r"\b(assignment|exam|lecture|professor|course|syllabus|university|thesis|semester|grade|research paper)\b", re.I)),
    ("networking", re.compile(r"\b(linkedin|connect|coffee chat|mentor|referral|networking|alumni)\b", re.I)),
    ("promotional", re.compile(r"\b(unsubscribe|sale|discount|% off|newsletter|promo|offer ends|deal)\b", re.I)),
    ("important", re.compile(r"\b(important|security|verification|password|invoice|receipt|payment|bank|otp)\b", re.I)),
]

_TONE_INSTRUCTIONS = {
    "professional": "Use a crisp, polite, professional tone.",
    "concise": "Keep the reply brief and direct (2-3 sentences max).",
    "friendly": "Use a warm, approachable, friendly tone.",
    "formal": "Use a formal, respectful tone suitable for senior stakeholders.",
    "academic": "Use a scholarly, courteous academic tone suitable for professors or labs.",
}


def classify_message(
    subject: str = "",
    body: str = "",
    sender: str = "",
    use_local_llm: bool = False,
) -> dict[str, Any]:
    """Classify a communication into one of the 8 AEVRIT COMM categories."""
    text = f"{subject} {body} {sender}".strip()
    if not text:
        return {"category": "general", "priority": _PRIORITY_RANK["general"], "method": "deterministic"}

    for cat, pat in _PATTERNS:
        if pat.search(text):
            return {"category": cat, "priority": _PRIORITY_RANK[cat], "method": "deterministic"}

    if use_local_llm:
        model = ollama_client.select_fast_model()
        if model:
            prompt = (
                f"Classify this message into EXACTLY ONE category from {list(CATEGORIES)}. "
                f"Reply with the category name only.\n\nFrom: {sender}\nSubject: {subject}\nBody: {body[:400]}"
            )
            res = ollama_client.run_chat_stream(
                [{"role": "system", "content": "You are a strict message classifier."}, {"role": "user", "content": prompt}],
                model=model,
                timeout_seconds=15,
            )
            if res.ok:
                low = res.output.strip().lower().replace("-", "_").replace(" ", "_")
                for cat in CATEGORIES:
                    if cat in low:
                        return {"category": cat, "priority": _PRIORITY_RANK[cat], "method": f"ollama:{model}"}

    return {"category": "general", "priority": _PRIORITY_RANK["general"], "method": "deterministic"}


def unified_comm_overview(limit: int = 30) -> dict[str, Any]:
    """Merge real Gmail cached metadata and real WhatsApp inbound messages into a prioritized list."""
    items: list[dict[str, Any]] = []
    counts: dict[str, int] = {c: 0 for c in CATEGORIES}

    with session_scope() as session:
        emails = session.execute(
            select(EmailCache).order_by(EmailCache.id.desc()).limit(limit)
        ).scalars().all()
        for e in emails:
            cls = classify_message(subject=e.subject or "", body=e.summary or "", sender=e.from_addr or "")
            counts[cls["category"]] = counts.get(cls["category"], 0) + 1
            items.append({
                "id": f"gmail:{e.gmail_id}",
                "platform": "gmail",
                "sender": e.from_addr or "Unknown sender",
                "title": e.subject or "(no subject)",
                "preview": (e.summary or "")[:180],
                "category": cls["category"],
                "priority": cls["priority"],
                "timestamp": e.received_at.isoformat() if e.received_at else None,
            })

    wa_msgs = social_connect.inbound_store.recent(limit=limit)
    for w in wa_msgs:
        cls = classify_message(body=str(w.get("body") or ""), sender=str(w.get("profile_name") or w.get("wa_from") or ""))
        counts[cls["category"]] = counts.get(cls["category"], 0) + 1
        items.append({
            "id": f"whatsapp:{w.get('message_id')}",
            "platform": "whatsapp",
            "sender": w.get("profile_name") or w.get("wa_from") or "WhatsApp contact",
            "title": f"WhatsApp ({w.get('msg_type') or 'text'})",
            "preview": str(w.get("body") or "")[:180],
            "category": cls["category"],
            "priority": cls["priority"],
            "timestamp": str(w.get("received_at") or ""),
        })

    items.sort(key=lambda x: (-x["priority"], x.get("timestamp") or ""), reverse=False)
    items.sort(key=lambda x: x["priority"], reverse=True)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_items": len(items),
        "platforms": {
            "gmail_count": sum(1 for i in items if i["platform"] == "gmail"),
            "whatsapp_count": sum(1 for i in items if i["platform"] == "whatsapp"),
        },
        "category_counts": {k: v for k, v in counts.items() if v > 0},
        "important_items": [i for i in items if i["priority"] >= 70][:10],
        "items": items[:limit],
        "note": "No cross-platform identity merging is performed without explicit verified links.",
    }


def generate_smart_reply(
    sender: str,
    subject: str,
    incoming_text: str,
    tone: str = "professional",
    custom_instruction: str = "",
) -> dict[str, Any]:
    """Generate a local, approval-required reply draft (never auto-sends)."""
    clean_tone = (tone or "professional").lower().strip()
    tone_guide = _TONE_INSTRUCTIONS.get(clean_tone, _TONE_INSTRUCTIONS["professional"])

    model = ollama_client.select_fast_model()
    if model:
        prompt = (
            f"Draft a reply to the message below. {tone_guide} "
            f"{custom_instruction}\n"
            "Do not invent facts, dates, or commitments not stated by the user.\n\n"
            f"From: {sender}\nSubject: {subject}\nMessage: {incoming_text[:1200]}"
        )
        res = ollama_client.run_chat_stream(
            [{"role": "system", "content": "You are AEVRIT drafting a helpful reply for human review."}, {"role": "user", "content": prompt}],
            model=model,
            timeout_seconds=25,
        )
        if res.ok and res.output.strip():
            return {
                "draft": res.output.strip(),
                "tone": clean_tone,
                "engine": f"ollama:{model}",
                "requires_human_approval": True,
                "sent": False,
            }

    # Safe deterministic fallback (zero fabricated facts)
    greeting = f"Hi {sender.split('<')[0].strip()}," if sender else "Hello,"
    ref = f" regarding '{subject}'" if subject else ""
    fallback = (
        f"{greeting}\n\n"
        f"Thank you for your message{ref}. I have received your note and will review it shortly.\n\n"
        f"Best regards"
    )
    return {
        "draft": fallback,
        "tone": clean_tone,
        "engine": "deterministic_template",
        "requires_human_approval": True,
        "sent": False,
    }


def generate_evening_briefing() -> dict[str, Any]:
    """Generate a deterministic evening productivity summary from real local SQLite state."""
    from backend.database.models import Application, JobRun, NotificationRecord, TaskPlan
    from backend.integrations.calendar import service as calendar_service

    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    comm = unified_comm_overview(limit=25)
    with session_scope() as session:
        completed_plans = session.execute(
            select(TaskPlan).where(TaskPlan.status == "succeeded")
        ).scalars().all()
        active_plans = session.execute(
            select(TaskPlan).where(TaskPlan.status.in_(["running", "paused", "partially_completed"]))
        ).scalars().all()
        unread_alerts = session.execute(
            select(NotificationRecord).where(NotificationRecord.is_read == False, NotificationRecord.dismissed == False)  # noqa: E712
        ).scalars().all()
        recent_opps = session.execute(
            select(Opportunity).order_by(Opportunity.id.desc()).limit(5)
        ).scalars().all()
        pending_apps = session.execute(
            select(Application).where(Application.status.notin_(["rejected", "withdrawn", "accepted"]))
        ).scalars().all()
        failed_jobs = session.execute(
            select(JobRun).where(JobRun.status == "failed").order_by(JobRun.id.desc()).limit(5)
        ).scalars().all()

    cal_events: list[dict[str, Any]] = []
    try:
        cal_res = calendar_service.upcoming_events(days=2)
        cal_events = cal_res.get("events") or []
    except Exception:
        cal_events = []

    return {
        "generated_at": now.isoformat(),
        "period": "evening",
        "completed_missions": len(completed_plans),
        "pending_missions": len(active_plans),
        "unread_notifications": len(unread_alerts),
        "important_communications_count": len(comm["important_items"]),
        "important_communications": comm["important_items"][:5],
        "new_opportunities": [
            {"id": o.id, "title": o.title, "company": o.company, "deadline": o.deadline.isoformat() if o.deadline else None}
            for o in recent_opps
        ],
        "pending_applications_count": len(pending_apps),
        "upcoming_calendar_events": cal_events[:5],
        "recent_automation_failures": len(failed_jobs),
        "today_anchor": today_start.isoformat(),
    }
