"""Deterministic Command-Centre brief tool — real data only, never LLM-guessed.

`build_brief()` assembles MAIL / LINKEDIN / WHATSAPP / CALENDAR / DEADLINES /
APPROVALS sections from live sources. Every section states honestly when its
source is disconnected or empty instead of being omitted or fabricated.

`is_brief_request()` is the deterministic router used by the agent service so
words like "brief", "what did I miss" or "my messages" never depend on a 1.5B
model guessing intent.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

# ---------------------------------------------------------------------------
# Deterministic intent router
# ---------------------------------------------------------------------------

_BRIEF_RE = re.compile(
    r"\b(brief|briefing|summary|summaries|inbox|mailbox|mail|emails?|"
    r"messages?|notifications?|unread|updates?)\b"
    r"|what did i miss|did i miss|catch me up|update me\b|my day\b"
    r"|whats new|what's new|good morning|good evening",
    re.IGNORECASE,
)

# Compose/write intents must never be swallowed by the brief tool.
_BRIEF_EXCLUDE_RE = re.compile(
    r"\b(send|draft|compose|write|reply|post|publish|schedule|create|"
    r"delete|translate|summarize this|summarize the)\b",
    re.IGNORECASE,
)


def is_brief_request(message: str) -> bool:
    """True when the user is asking for a status brief (deterministic match)."""
    low = (message or "").strip().lower()
    if not low or len(low) > 200:
        return False
    if _BRIEF_EXCLUDE_RE.search(low):
        return False
    return bool(_BRIEF_RE.search(low))


# ---------------------------------------------------------------------------
# Section builders (each returns {"status": ok|empty|disconnected|error, ...})
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _mail_section() -> dict[str, Any]:
    from backend.comm import intelligence as comm_intel

    try:
        overview = comm_intel.unified_comm_overview(limit=30)
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": str(exc)[:200], "items": []}

    gmail_items = [i for i in overview.get("items", []) if i.get("platform") == "gmail"]
    categories = overview.get("category_counts", {})
    return {
        "status": "ok" if gmail_items else "empty",
        "count": len(gmail_items),
        "important_count": len(overview.get("important_items", [])),
        "categories": categories,
        "top": gmail_items[:5],
        "last_synced": next((i.get("timestamp") for i in gmail_items if i.get("timestamp")), None),
        "note": "Cached Gmail metadata (last sync). Use Sync now for live fetch.",
    }


def _linkedin_section() -> dict[str, Any]:
    from backend.integrations.connect import social as social_connect

    try:
        st = social_connect.linkedin_connection_status()
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": social_connect._redact_secrets(exc)[:200]}

    if not st.get("connected"):
        return {
            "status": "disconnected",
            "connection": st.get("status"),
            "blocker": st.get("blocker", ""),
        }
    scopes = st.get("scopes", [])
    return {
        "status": "ok",
        "account": st.get("account"),
        "scopes": scopes,
        "can_publish": bool(st.get("has_publish_scope")),
        # Honest capability statement — the official API exposes only these.
        "api_limits": (
            "Official LinkedIn API exposes your own profile and posting only; "
            "connection lists, other members' feeds and messaging are not available."
        ),
        "note": "No LinkedIn activity feed is available via the official API.",
    }


def _whatsapp_section() -> dict[str, Any]:
    from backend.comm import intelligence as comm_intel
    from backend.integrations.connect import social as social_connect

    try:
        convos = social_connect.inbound_store.list_conversations(limit=10)
        recent = social_connect.inbound_store.recent(limit=10)
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": str(exc)[:200]}

    webhook = {"connected": False, "status": "unknown"}
    try:
        webhook = social_connect.whatsapp_connection_status()
    except Exception as exc:  # noqa: BLE001
        webhook = {"connected": False, "status": "unknown",
                   "blocker": social_connect._redact_secrets(exc)[:200]}

    classified = []
    for w in recent:
        cls = comm_intel.classify_message(
            body=str(w.get("body") or ""),
            sender=str(w.get("profile_name") or w.get("wa_from") or ""),
        )
        classified.append({
            "message_id": w.get("message_id"),
            "from": w.get("profile_name") or w.get("wa_from"),
            "type": w.get("msg_type"),
            "preview": str(w.get("body") or "")[:120],
            "category": cls["category"],
            "received_at": str(w.get("received_at") or ""),
        })

    if not convos and not webhook.get("connected"):
        return {
            "status": "disconnected",
            "webhook": {"status": webhook.get("status")},
            "blocker": webhook.get("blocker", "No messages received and webhook not connected."),
        }
    return {
        "status": "ok" if recent else "empty",
        "webhook": {"status": webhook.get("status"), "connected": bool(webhook.get("connected"))},
        "conversations": [
            {"from": c.get("wa_from"), "name": c.get("profile_name"),
             "messages": c.get("message_count"), "last": str(c.get("last_received_at") or "")}
            for c in convos
        ],
        "recent": classified,
    }


def _calendar_section() -> dict[str, Any]:
    from backend.integrations.calendar import service as calendar_service

    try:
        res = calendar_service.list_upcoming_events(days=2)
        events = res.get("events") or []
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": str(exc)[:200]}

    if not events:
        return {"status": "empty", "count": 0,
                "note": "No calendar events in the next 2 days."}
    return {
        "status": "ok",
        "count": len(events),
        "events": [
            {"summary": e.get("summary") or "(untitled)",
             "start": str((e.get("start") or {}).get("dateTime") or (e.get("start") or {}).get("date") or ""),
             "end": str((e.get("end") or {}).get("dateTime") or "")}
            for e in events[:5]
        ],
    }


def _deadlines_section() -> dict[str, Any]:
    from sqlalchemy import select

    from backend.database.models import Opportunity
    from backend.database.session import session_scope

    try:
        with session_scope() as session:
            rows = session.execute(
                select(Opportunity)
                .where(Opportunity.deadline.is_not(None))
                .order_by(Opportunity.deadline.asc())
                .limit(5)
            ).scalars().all()
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": str(exc)[:200]}

    if not rows:
        return {"status": "empty", "count": 0}
    return {
        "status": "ok",
        "count": len(rows),
        "items": [
            {"id": o.id, "title": o.title, "company": o.company,
             "deadline": o.deadline.isoformat() if o.deadline else None,
             "source": o.source}
            for o in rows
        ],
    }


def _approvals_section() -> dict[str, Any]:
    from sqlalchemy import select

    from backend.database.models import Approval
    from backend.database.session import session_scope

    try:
        with session_scope() as session:
            rows = session.execute(
                select(Approval).where(Approval.status == "pending")
                .order_by(Approval.created_at.desc()).limit(10)
            ).scalars().all()
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": str(exc)[:200]}

    return {
        "status": "ok",
        "count": len(rows),
        "items": [
            {"id": a.id, "action_type": a.action_type,
             "recipient": a.recipient, "created_at": a.created_at.isoformat() if a.created_at else None}
            for a in rows
        ],
    }


SECTION_BUILDERS: dict[str, Any] = {
    "mail": _mail_section,
    "linkedin": _linkedin_section,
    "whatsapp": _whatsapp_section,
    "calendar": _calendar_section,
    "deadlines": _deadlines_section,
    "approvals": _approvals_section,
}

DEFAULT_SECTIONS = ("mail", "linkedin", "whatsapp", "calendar", "deadlines", "approvals")


def build_brief(sections: list[str] | None = None) -> dict[str, Any]:
    """Assemble the full brief from real sources. Never fabricates."""
    wanted = [s for s in (sections or list(DEFAULT_SECTIONS)) if s in SECTION_BUILDERS]
    out: dict[str, Any] = {
        "kind": "brief",
        "generated_at": _now_iso(),
        "sections": {},
    }
    for name in wanted:
        out["sections"][name] = SECTION_BUILDERS[name]()
    return out


def render_brief_text(brief: dict[str, Any]) -> str:
    """Render the brief as a compact chat-friendly text (real values only)."""
    s = brief.get("sections", {})
    lines: list[str] = ["AEVRIT Brief", ""]

    mail = s.get("mail", {})
    if mail.get("status") == "ok":
        cats = ", ".join(f"{k}: {v}" for k, v in (mail.get("categories") or {}).items())
        lines.append(f"MAIL — {mail.get('count', 0)} recent ({cats or 'uncategorized'})")
        for t in mail.get("top", [])[:5]:
            lines.append(f"  • [{t.get('category')}] {t.get('sender')}: {t.get('title')}")
    elif mail.get("status") == "empty":
        lines.append("MAIL — no cached email data yet. Use Sync now.")
    else:
        lines.append(f"MAIL — unavailable ({mail.get('error', 'disconnected')})")
    lines.append("")

    li = s.get("linkedin", {})
    if li.get("status") == "ok":
        name = (li.get("account") or {}).get("name") or "connected"
        lines.append(f"LINKEDIN — connected as {name} (publish: {'yes' if li.get('can_publish') else 'no'})")
        lines.append(f"  • {li.get('api_limits')}")
    elif li.get("status") == "disconnected":
        lines.append("LINKEDIN — not connected. Connect from Social Connections.")
    else:
        lines.append(f"LINKEDIN — unavailable ({li.get('error', 'unknown')})")
    lines.append("")

    wa = s.get("whatsapp", {})
    if wa.get("status") == "ok":
        web = (wa.get("webhook") or {}).get("status", "unknown")
        lines.append(f"WHATSAPP — webhook {web}; {len(wa.get('conversations', []))} conversation(s)")
        for m in wa.get("recent", [])[:5]:
            lines.append(f"  • [{m.get('category')}] {m.get('from')}: {m.get('preview')}")
    elif wa.get("status") == "empty":
        lines.append("WHATSAPP — connected, but no messages received yet.")
    elif wa.get("status") == "disconnected":
        lines.append("WHATSAPP — webhook not connected (token expired or not set). Stored messages only.")
    else:
        lines.append(f"WHATSAPP — unavailable ({wa.get('error', 'unknown')})")
    lines.append("")

    cal = s.get("calendar", {})
    if cal.get("status") == "ok":
        lines.append(f"CALENDAR — {cal.get('count', 0)} event(s) in next 2 days")
        for e in cal.get("events", [])[:5]:
            lines.append(f"  • {e.get('start')[:16] if e.get('start') else ''} {e.get('summary')}")
    elif cal.get("status") == "empty":
        lines.append("CALENDAR — no events in the next 2 days.")
    else:
        lines.append(f"CALENDAR — unavailable ({cal.get('error', 'disconnected')})")
    lines.append("")

    dl = s.get("deadlines", {})
    if dl.get("status") == "ok":
        lines.append(f"DEADLINES — {dl.get('count', 0)} upcoming")
        for d in dl.get("items", [])[:5]:
            lines.append(f"  • {(d.get('deadline') or '')[:10]} {d.get('company')}: {d.get('title')}")
    elif dl.get("status") == "empty":
        lines.append("DEADLINES — none tracked.")
    else:
        lines.append(f"DEADLINES — unavailable ({dl.get('error', 'unknown')})")
    lines.append("")

    ap = s.get("approvals", {})
    if ap.get("status") == "ok":
        if ap.get("count"):
            lines.append(f"APPROVALS — {ap.get('count')} pending in Approval Centre")
            for a in ap.get("items", [])[:5]:
                lines.append(f"  • {a.get('action_type')} → {a.get('recipient')}")
        else:
            lines.append("APPROVALS — none pending.")
    else:
        lines.append(f"APPROVALS — unavailable ({ap.get('error', 'unknown')})")

    lines.append("")
    lines.append(f"Synced: {brief.get('generated_at', '')[:19]}Z (deterministic — real data only, no model guessing)")
    return "\n".join(lines)
