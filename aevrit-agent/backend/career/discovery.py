"""Opportunity discovery from permitted sources (A10) — Gmail alerts + manual URLs."""
import re
from datetime import datetime
from typing import Any

from sqlalchemy import select

from backend.career.dedup import compute_dedup_key
from backend.database.models import Opportunity
from backend.database.session import session_scope

TITLE_PATTERNS = [
    r"(?:internship|intern(?:ship)?\s+(?:opening|position|role)|research intern)[^\n:;]{0,120}",
    r"(?:job|position|opening|opportunity|vacancy)[^\n:;]{0,120}",
    r"[^\n:;]{0,80}(?:is hiring|are hiring|we're hiring|recruiting)[^\n:;]{0,80}",
]
NOISE_PATTERNS = [
    r"weekly digest", r"newsletter", r"job alert digest \(\d+\)", r"\d+\s+new jobs?",
]


def _guess_title(subject: str | None, snippet: str | None) -> str | None:
    text = f"{subject or ''} {snippet or ''}".strip()
    for noise in NOISE_PATTERNS:
        if re.search(noise, text, flags=re.IGNORECASE):
            return None
    for pattern in TITLE_PATTERNS:
        m = re.search(pattern, text, flags=re.IGNORECASE)
        if m:
            return m.group(0).strip()[:200]
    return None


def _extract_company(from_addr: str | None) -> str | None:
    if not from_addr:
        return None
    display = from_addr.split("<")[0].strip().strip('"')
    if display and "@" not in display:
        cleaned = re.sub(r"\b(careers?|jobs?|hr|talent|recruit\w*|team|noreply|no-reply|at)\b",
                         "", display, flags=re.IGNORECASE).strip(" -|,")
        if 1 < len(cleaned) <= 120:
            return cleaned
    m = re.search(r"@([\w\-]+)\.", from_addr)
    if m and m.group(1).lower() not in {"gmail", "googlemail", "outlook", "yahoo", "hotmail", "linkedin"}:
        return m.group(1).capitalize()
    return None


def discover_from_gmail(max_results: int = 25) -> dict[str, Any]:
    """Scan authorized Gmail for internship/job emails; persist NEW opportunities only."""
    from backend.integrations.gmail import service as gmail
    queries = [
        'subject:(internship OR "research intern") newer_than:30d -category:promotions',
        'subject:("job opening" OR hiring OR "apply by" OR deadline) newer_than:30d -category:promotions',
    ]
    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []
    for q in queries:
        try:
            msgs, _ = gmail.list_messages(query=q, max_results=max_results)
        except gmail.GmailNotAuthorized as e:
            return {"ok": False, "error": "gmail_not_authorized", "detail": str(e)}
        for m in msgs:
            if m.id in seen:
                continue
            seen.add(m.id)
            title = _guess_title(m.subject, m.snippet)
            if not title:
                continue
            candidates.append({
                "title": title, "company": _extract_company(m.from_addr),
                "description": m.snippet or "", "source": "gmail", "source_ref": m.id,
                "discovered_at": m.internal_date or datetime.utcnow(),
            })

    stored: list[int] = []
    duplicates = 0
    with session_scope() as session:
        for c in candidates:
            key = compute_dedup_key(c["title"], c.get("company"), c["discovered_at"])
            if session.execute(select(Opportunity).where(Opportunity.dedup_key == key)).scalar_one_or_none():
                duplicates += 1
                continue
            opp = Opportunity(
                dedup_key=key, title=c["title"][:250], company=c.get("company"),
                description=c["description"], source="gmail", source_ref=c["source_ref"],
                discovered_at=c["discovered_at"],
            )
            session.add(opp)
            session.flush()
            stored.append(opp.id)
    return {"ok": True, "discovered": len(candidates), "stored": len(stored), "duplicates_skipped": duplicates}


def add_manual_opportunity(title: str, company: str | None = None, url: str | None = None,
                           description: str | None = None, deadline: datetime | None = None) -> dict[str, Any]:
    """User-provided listing (always permitted)."""
    key = compute_dedup_key(title, company, None, url)
    with session_scope() as session:
        existing = session.execute(select(Opportunity).where(Opportunity.dedup_key == key)).scalar_one_or_none()
        if existing:
            return {"ok": True, "duplicate": True, "opportunity_id": existing.id}
        opp = Opportunity(
            dedup_key=key, title=title[:250], company=company, description=description,
            deadline=deadline, application_url=url, source="manual",
        )
        session.add(opp)
        session.flush()
        return {"ok": True, "duplicate": False, "opportunity_id": opp.id}


def list_opportunities(limit: int = 100, source: str | None = None) -> list[dict[str, Any]]:
    with session_scope() as session:
        stmt = select(Opportunity).order_by(Opportunity.discovered_at.desc()).limit(limit)
        if source:
            stmt = stmt.where(Opportunity.source == source)
        return [{
            "id": o.id, "title": o.title, "company": o.company, "description": o.description,
            "location": o.location, "remote": o.remote, "deadline": o.deadline.isoformat() if o.deadline else None,
            "application_url": o.application_url, "source": o.source, "source_ref": o.source_ref,
            "discovered_at": o.discovered_at.isoformat() if o.discovered_at else None,
        } for o in session.execute(stmt).scalars()]
