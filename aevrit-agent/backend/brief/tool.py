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
import queue
import threading
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

# ---------------------------------------------------------------------------
# Deterministic intent router
# ---------------------------------------------------------------------------

_BRIEF_RE = re.compile(
    r"\b(brief|briefing|summary|summaries|inbox|mailbox|mail|emails?|"
    r"messages?|notifications?|unread|updates?)\b"
    r"|what did i miss|did i miss|catch me up|update me\b|my day\b"
    r"|whats new|what's new|good morning|good evening|needs my attention"
    r"|summarize my recent communications",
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


def _calendar_source_url(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme == "https" and parsed.hostname == "calendar.google.com" and not parsed.username and not parsed.password:
            return value
    except ValueError:
        pass
    return None


def _mail_section() -> dict[str, Any]:
    from backend.comm import intelligence as comm_intel
    from backend.integrations.gmail import service as gmail_service

    failed_count = 0
    try:
        messages, next_page = gmail_service.list_messages(max_results=20)
    except gmail_service.GmailNotAuthorized:
        return {"status": "disconnected", "blocker": "Connect Gmail to see recent messages."}
    except gmail_service.GmailPartialFetchError as exc:
        messages, next_page, failed_count = exc.messages, exc.next_page_token, exc.failed_count
        if not messages:
            return {"status": "error", "error": "Gmail message details could not be retrieved. Please retry."}
    except Exception:  # noqa: BLE001
        return {"status": "error", "error": "Gmail could not be read. Check the connection and try again."}

    gmail_items = []
    categories: dict[str, int] = {}
    for message in messages:
        cls = comm_intel.classify_message(subject=message.subject or "", sender=message.from_addr or "")
        categories[cls["category"]] = categories.get(cls["category"], 0) + 1
        gmail_items.append({"id": message.id, "sender": message.from_addr,
                            "thread_id": message.thread_id,
                            "title": message.subject or "(no subject)",
                            "category": cls["category"], "priority": cls["priority"],
                            "timestamp": message.internal_date.isoformat() if message.internal_date else None})
    gmail_items.sort(key=lambda item: item["timestamp"] or "", reverse=True)
    return {
        "status": "ok" if gmail_items else "empty",
        "count": len(gmail_items),
        "important_count": sum(1 for item in gmail_items if item["priority"] >= 70),
        "categories": categories,
        "top": gmail_items[:5],
        "note": "Recent Gmail metadata fetched for this brief (up to 20 messages)." + (f" Partial results: {failed_count} message(s) could not be loaded." if failed_count else "") + (" More messages are available in Gmail." if next_page else ""),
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
        "api_limits": (
            "This integration verified account profile access. It does not provide "
            "an inbox, notifications, job search, or an activity feed."
        ),
        "note": "Posting requires separate permission and remains subject to application write restrictions.",
    }


def _whatsapp_section() -> dict[str, Any]:
    from backend.comm import intelligence as comm_intel
    from backend.integrations.connect import social as social_connect

    try:
        convos = social_connect.inbound_store.list_conversations(limit=10)
        recent = social_connect.inbound_store.recent(limit=10)
    except Exception:  # noqa: BLE001
        return {"status": "error", "error": "Stored WhatsApp messages could not be read."}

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
        "note": f"Stored WhatsApp Business messages. Account status: {webhook.get('status', 'unknown')}; webhook reachability is not verified.",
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
    except calendar_service.CalendarNotAuthorized:
        return {"status": "disconnected", "blocker": "Connect Google Calendar to see upcoming events."}
    except Exception:  # noqa: BLE001
        return {"status": "error", "error": "Calendar could not be read. Check the connection and try again."}

    if not events:
        return {"status": "empty", "count": 0,
                "note": "No calendar events in the next 2 days. Results may be cached for up to 30 seconds."}
    return {
        "status": "ok",
        "count": len(events),
        "note": "Calendar results may be cached for up to 30 seconds.",
        "events": [
            {"summary": e.get("summary") or "(untitled)",
             "start": str(e.get("start") or ""),
             "end": str(e.get("end") or ""),
             "source_url": _calendar_source_url(e.get("html_link"))}
            for e in events[:5]
        ],
    }


def _deadlines_section() -> dict[str, Any]:
    from sqlalchemy import select

    from backend.database.models import Application, Opportunity
    from backend.database.session import session_scope

    try:
        with session_scope() as session:
            rows = session.execute(
                select(Opportunity)
                .where(Opportunity.deadline.is_not(None), Opportunity.deadline >= datetime.now(timezone.utc),
                       Opportunity.source != "synthetic_fixture")
                .order_by(Opportunity.deadline.asc())
                .limit(5)
            ).scalars().all()
            follow_ups = session.execute(
                select(Application, Opportunity)
                .join(Opportunity, Application.opportunity_id == Opportunity.id)
                .where(Application.follow_up_at.is_not(None),
                       Opportunity.source != "synthetic_fixture")
                .order_by(Application.follow_up_at.asc()).limit(5)
            ).all()
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": str(exc)[:200]}

    if not rows and not follow_ups:
        return {"status": "empty", "count": 0}
    items = [
        {"id": o.id, "title": o.title, "company": o.company,
         "deadline": o.deadline.isoformat() if o.deadline else None,
         "source": o.source, "kind": "deadline"}
        for o in rows
    ] + [
        {"id": a.id, "title": o.title, "company": o.company,
         "deadline": a.follow_up_at.isoformat() if a.follow_up_at else None,
         "source": o.source, "kind": "follow-up"}
        for a, o in follow_ups
    ]
    items.sort(key=lambda item: item["deadline"] or "")
    return {
        "status": "ok",
        "count": len(items),
        "items": items[:5],
    }


def _approvals_section() -> dict[str, Any]:
    # Agent runs do not carry the Approval Centre session. Reading the table
    # here would bypass the access check applied to the approval API.
    return {"status": "error", "error": "Open Approval Centre to check pending approvals."}


SECTION_BUILDERS: dict[str, Any] = {
    "mail": _mail_section,
    "linkedin": _linkedin_section,
    "whatsapp": _whatsapp_section,
    "calendar": _calendar_section,
    "deadlines": _deadlines_section,
    "approvals": _approvals_section,
}

DEFAULT_SECTIONS = ("mail", "linkedin", "whatsapp", "calendar", "deadlines", "approvals")
_SOURCE_SLOTS = threading.BoundedSemaphore(6)
_SOURCE_BUSY = {name: threading.BoundedSemaphore(1) for name in DEFAULT_SECTIONS}
_SOURCE_TIMEOUT_SECONDS = 8.0


def build_brief(sections: list[str] | None = None) -> dict[str, Any]:
    """Assemble the full brief from real sources. Never fabricates."""
    wanted = [s for s in (sections or list(DEFAULT_SECTIONS)) if s in SECTION_BUILDERS]
    out: dict[str, Any] = {
        "kind": "brief",
        "generated_at": _now_iso(),
        "sections": {},
    }
    # Daemon workers allow a slow provider to time out without holding up the
    # other sources. A process-wide limit prevents repeated requests from
    # accumulating an unbounded number of stuck provider calls.
    results: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue()
    pending: set[str] = set()

    def collect(name: str) -> None:
        try:
            result = SECTION_BUILDERS[name]()
        except Exception:  # noqa: BLE001 - never expose provider details
            result = {"status": "error", "error": "Source unavailable. Try again later."}
        finally:
            _SOURCE_BUSY[name].release()
            _SOURCE_SLOTS.release()
        results.put((name, result))

    for name in dict.fromkeys(wanted):
        if not _SOURCE_BUSY[name].acquire(blocking=False):
            out["sections"][name] = {"status": "error", "error": "Source is busy. Try again later."}
            continue
        if not _SOURCE_SLOTS.acquire(blocking=False):
            _SOURCE_BUSY[name].release()
            out["sections"][name] = {"status": "error", "error": "Source is busy. Try again later."}
            continue
        pending.add(name)
        threading.Thread(target=collect, args=(name,), daemon=True, name=f"brief-{name}").start()

    deadline = time.monotonic() + _SOURCE_TIMEOUT_SECONDS
    while pending:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            name, result = results.get(timeout=remaining)
        except queue.Empty:
            break
        if name in pending:
            out["sections"][name] = result
            pending.remove(name)
    for name in pending:
        out["sections"][name] = {"status": "error", "error": "Source timed out. Try again later."}
    out["sections"] = {name: out["sections"][name] for name in dict.fromkeys(wanted)}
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
        lines.append("MAIL — no recent messages returned by Gmail.")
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
        lines.append(f"WHATSAPP — account status {web}; webhook reachability unknown; {len(wa.get('conversations', []))} stored conversation(s)")
        for m in wa.get("recent", [])[:5]:
            lines.append(f"  • [{m.get('category')}] {m.get('from')}: {m.get('preview')}")
    elif wa.get("status") == "empty":
        lines.append("WHATSAPP — no stored messages; webhook reachability is unknown.")
    elif wa.get("status") == "disconnected":
        lines.append("WHATSAPP — account not connected; webhook reachability unknown.")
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
        lines.append(f"DEADLINES AND FOLLOW-UPS — {dl.get('count', 0)} tracked")
        for d in dl.get("items", [])[:5]:
            lines.append(f"  • {(d.get('deadline') or '')[:10]} {d.get('kind', 'deadline')} — {d.get('company')}: {d.get('title')}")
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
    lines.append(f"Synced: brief generated {brief.get('generated_at', '')[:19]}Z; individual source freshness varies.")
    return "\n".join(lines)
