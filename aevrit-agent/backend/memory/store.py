"""User-controlled persistent memory store with secret scrubbing and relevant retrieval."""
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from backend.database.models import MemoryEntry, ProfileFact, UserPreference
from backend.database.session import session_scope

VALID_MEMORY_CATEGORIES = {
    "approved_preference",
    "inferred_preference",
    "task_outcome",
    "reusable_procedure",
}

_SECRET_PATTERNS = [
    (re.compile(r"\bya29\.[A-Za-z0-9\-_]{12,}"), "[REDACTED_OAUTH_TOKEN]"),
    (re.compile(r"\b1//[A-Za-z0-9\-_]{12,}"), "[REDACTED_REFRESH_TOKEN]"),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9\-_]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}"), "[REDACTED_TOKEN]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9\-\._~\+\/]+=*"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)(client_secret|refresh_token|access_token|api_key|password)\s*[:=]\s*\S+"), r"\1=[REDACTED]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
]


def sanitize_memory_text(text: str) -> str:
    """Remove credentials, OAuth tokens, and sensitive secret patterns before storage."""
    out = text or ""
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def _serialize_entry(m: MemoryEntry) -> dict[str, Any]:
    return {
        "id": m.id,
        "category": m.category,
        "key": m.key,
        "value": m.value,
        "provenance": m.provenance,
        "approved": bool(m.approved),
        "tags": m.tags or [],
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "updated_at": m.updated_at.isoformat() if m.updated_at else None,
    }


def upsert_memory(
    category: str,
    key: str,
    value: str,
    provenance: str = "user",
    approved: bool | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    if category not in VALID_MEMORY_CATEGORIES:
        raise ValueError(f"Invalid memory category '{category}'. Must be one of {sorted(VALID_MEMORY_CATEGORIES)}")

    clean_key = sanitize_memory_text(key).strip()[:250]
    clean_val = sanitize_memory_text(value).strip()
    if not clean_key or not clean_val:
        raise ValueError("Memory key and value cannot be empty")

    # Inferred preferences are ALWAYS unapproved until the user explicitly promotes them.
    effective_approved = False if category == "inferred_preference" else (True if approved is None else bool(approved))

    with session_scope() as session:
        existing = session.execute(
            select(MemoryEntry).where(MemoryEntry.category == category, MemoryEntry.key == clean_key)
        ).scalar_one_or_none()
        if existing is None:
            entry = MemoryEntry(
                category=category,
                key=clean_key,
                value=clean_val,
                provenance=provenance,
                approved=effective_approved,
                tags=tags or [],
            )
            session.add(entry)
            session.flush()
            saved = _serialize_entry(entry)
        else:
            existing.value = clean_val
            existing.provenance = provenance
            existing.approved = effective_approved
            if tags is not None:
                existing.tags = tags
            existing.updated_at = datetime.now(timezone.utc)
            session.flush()
            saved = _serialize_entry(existing)

        # Mirror approved preferences to UserPreference so career ranking picks them up automatically
        if category == "approved_preference" and effective_approved:
            pref = session.execute(
                select(UserPreference).where(UserPreference.key == clean_key)
            ).scalar_one_or_none()
            if pref is None:
                session.add(UserPreference(key=clean_key, value=clean_val, learned_from=provenance, approved=True))
            else:
                pref.value = clean_val
                pref.learned_from = provenance
                pref.approved = True

        return saved


def list_memory(category: str | None = None, search: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    with session_scope() as session:
        stmt = select(MemoryEntry).order_by(MemoryEntry.updated_at.desc(), MemoryEntry.id.desc())
        if category:
            stmt = stmt.where(MemoryEntry.category == category)
        rows = session.execute(stmt.limit(limit * 2)).scalars().all()
        items = [_serialize_entry(r) for r in rows]

    if search:
        q = search.strip().lower()
        items = [
            it for it in items
            if q in it["key"].lower()
            or q in it["value"].lower()
            or q in it["provenance"].lower()
            or any(q in str(t).lower() for t in it["tags"])
        ]
    return items[:limit]


def update_memory(
    entry_id: int,
    value: str | None = None,
    approved: bool | None = None,
    category: str | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any] | None:
    with session_scope() as session:
        entry = session.get(MemoryEntry, entry_id)
        if entry is None:
            return None
        if category is not None:
            if category not in VALID_MEMORY_CATEGORIES:
                raise ValueError(f"Invalid memory category: {category}")
            entry.category = category
        if value is not None:
            entry.value = sanitize_memory_text(value).strip()
        if approved is not None:
            entry.approved = False if entry.category == "inferred_preference" else bool(approved)
        if tags is not None:
            entry.tags = tags
        entry.updated_at = datetime.now(timezone.utc)
        session.flush()

        pref = session.execute(
            select(UserPreference).where(UserPreference.key == entry.key)
        ).scalar_one_or_none()
        if entry.category == "approved_preference" and entry.approved:
            if pref is None:
                session.add(UserPreference(key=entry.key, value=entry.value, learned_from=entry.provenance, approved=True))
            else:
                pref.value = entry.value
                pref.learned_from = entry.provenance
                pref.approved = True
        elif pref is not None:
            # Unapproved or demoted to inferred_preference -> remove mirrored active preference
            session.delete(pref)

        return _serialize_entry(entry)


def delete_memory(entry_id: int) -> bool:
    with session_scope() as session:
        entry = session.get(MemoryEntry, entry_id)
        if entry is None:
            return False
        if entry.category == "approved_preference":
            pref = session.execute(
                select(UserPreference).where(UserPreference.key == entry.key)
            ).scalar_one_or_none()
            if pref is not None:
                session.delete(pref)
        session.delete(entry)
        return True


def retrieve_relevant(query: str, limit: int = 5, include_inferred: bool = False) -> dict[str, Any]:
    """Retrieve only relevant verified facts, approved preferences, outcomes, and procedures."""
    tokens = {t for t in re.findall(r"[a-z0-9\+\#]{2,}", (query or "").lower())}

    with session_scope() as session:
        entries = session.execute(select(MemoryEntry).order_by(MemoryEntry.updated_at.desc())).scalars().all()
        facts = session.execute(
            select(ProfileFact).where(ProfileFact.is_verified == True)  # noqa: E712
        ).scalars().all()

        scored_entries: list[tuple[int, dict[str, Any]]] = []
        for e in entries:
            if e.category == "inferred_preference" and not include_inferred:
                continue
            if e.category == "approved_preference" and not e.approved:
                continue
            hay = f"{e.key} {e.value} {' '.join(e.tags or [])}".lower()
            hits = sum(1 for tok in tokens if tok in hay) if tokens else 1
            if hits > 0 or (e.category == "approved_preference" and not tokens):
                scored_entries.append((hits, _serialize_entry(e)))

        scored_entries.sort(key=lambda pair: pair[0], reverse=True)

        scored_facts: list[tuple[int, dict[str, Any]]] = []
        for f in facts:
            hay = f"{f.category} {f.key} {f.value}".lower()
            hits = sum(1 for tok in tokens if tok in hay) if tokens else 1
            if hits > 0:
                scored_facts.append((hits, {
                    "id": f.id,
                    "category": "verified_fact",
                    "fact_category": f.category,
                    "key": f.key,
                    "value": f.value,
                    "provenance": f.provenance,
                    "is_verified": True,
                }))
        scored_facts.sort(key=lambda pair: pair[0], reverse=True)

    return {
        "query": query,
        "entries": [item for _, item in scored_entries[:limit]],
        "verified_facts": [item for _, item in scored_facts[:limit]],
    }


def export_memory() -> dict[str, Any]:
    """Export all user-controlled memory (profile facts + memory entries) as clean JSON."""
    entries = list_memory(limit=500)
    with session_scope() as session:
        facts = session.execute(select(ProfileFact).order_by(ProfileFact.category, ProfileFact.key)).scalars().all()
        fact_list = [{
            "id": f.id,
            "category": f.category,
            "key": f.key,
            "value": f.value,
            "provenance": f.provenance,
            "is_verified": bool(f.is_verified),
            "created_at": f.created_at.isoformat() if f.created_at else None,
        } for f in facts]
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "counts": {"memory_entries": len(entries), "profile_facts": len(fact_list)},
        "memory_entries": entries,
        "profile_facts": fact_list,
    }
