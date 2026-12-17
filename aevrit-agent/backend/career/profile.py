"""Aevrit Career — verified profile with provenance (A14: no fabricated qualifications)."""
from typing import Any

from sqlalchemy import select

from backend.database.models import ProfileFact
from backend.database.session import session_scope

VALID_CATEGORIES = {"education", "skill", "experience", "project", "publication",
                    "certification", "preference", "objective", "link", "basic"}


def upsert_fact(category: str, key: str, value: str, provenance: str = "user_confirmed",
                verified: bool = True) -> dict[str, Any]:
    """Create or update a profile fact. Verified facts can never be silently
    downgraded by inferred/LLM data."""
    if category not in VALID_CATEGORIES:
        raise ValueError(f"Invalid category: {category}")
    with session_scope() as session:
        fact = session.execute(
            select(ProfileFact).where(ProfileFact.category == category, ProfileFact.key == key)
        ).scalar_one_or_none()
        if fact is None:
            fact = ProfileFact(category=category, key=key, value=value,
                               provenance=provenance, is_verified=verified)
            session.add(fact)
        elif fact.is_verified and provenance in {"inferred", "llm", "resume_import"} and not verified:
            return {"id": fact.id, "category": fact.category, "key": fact.key, "value": fact.value,
                    "provenance": fact.provenance, "is_verified": True, "rejected_unverified_overwrite": True}
        else:
            fact.value = value
            fact.provenance = provenance
            fact.is_verified = verified
        session.flush()
        return {"id": fact.id, "category": fact.category, "key": fact.key, "value": fact.value,
                "provenance": fact.provenance, "is_verified": fact.is_verified}


def get_facts(category: str | None = None) -> list[dict[str, Any]]:
    with session_scope() as session:
        stmt = select(ProfileFact).order_by(ProfileFact.category, ProfileFact.key)
        if category:
            stmt = stmt.where(ProfileFact.category == category)
        return [{"id": f.id, "category": f.category, "key": f.key, "value": f.value,
                 "provenance": f.provenance, "is_verified": f.is_verified}
                for f in session.execute(stmt).scalars()]


def verified_profile() -> dict[str, dict[str, str]]:
    """Only verified facts — the single source for document generation (A14)."""
    out: dict[str, dict[str, str]] = {}
    for f in get_facts():
        if f["is_verified"]:
            out.setdefault(f["category"], {})[f["key"]] = f["value"]
    return out


def verified_facts_by_category() -> dict[str, dict[str, str]]:
    """Only verified facts — the single source for document generation (A14)."""
    return verified_profile()


def delete_fact(fact_id: int) -> bool:
    """Delete a profile fact by ID."""
    with session_scope() as session:
        fact = session.get(ProfileFact, fact_id)
        if fact is None:
            return False
        session.delete(fact)
        return True


def import_resume_text(text: str) -> dict[str, int]:
    """Deterministic resume import — everything lands UNVERIFIED until user confirms.

    Heuristics only; unmatched lines are ignored; nothing is invented.
    """
    imported = {"education": 0, "skill": 0, "link": 0}
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    in_skills = False
    for line in lines:
        lower = line.lower()
        if lower.startswith(("skills", "technical skills")):
            in_skills = True
            rest = line.split(":", 1)[1] if ":" in line else ""
            for token in _split_skills(rest):
                upsert_fact("skill", token.lower(), token, provenance="resume_import", verified=False)
                imported["skill"] += 1
            continue
        if in_skills:
            if lower.endswith(":") or (":" in line and "," not in line):
                in_skills = False
                continue
            for token in _split_skills(line):
                upsert_fact("skill", token.lower(), token, provenance="resume_import", verified=False)
                imported["skill"] += 1
            continue
        if any(w in lower for w in ("institute", "university", "college")) and len(line) > 8:
            upsert_fact("education", line[:80], line, provenance="resume_import", verified=False)
            imported["education"] += 1
        if line.startswith(("http://", "https://", "www.")):
            upsert_fact("link", line[:80], line, provenance="resume_import", verified=False)
            imported["link"] += 1
    return imported


def _split_skills(text: str) -> list[str]:
    return [t.strip() for t in text.replace(";", ",").split(",") if 1 < len(t.strip()) <= 60]
