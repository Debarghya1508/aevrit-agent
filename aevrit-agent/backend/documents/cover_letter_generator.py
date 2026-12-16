"""Cover letter generator — personalized from verified facts + actual job description."""
import re
from datetime import datetime
from typing import Any

from sqlalchemy import select

from backend.career.profile import verified_facts_by_category
from backend.database.models import Document, Opportunity
from backend.database.session import session_scope


GENERIC_PHRASES = [
    "i am writing to express my interest",
    "i believe i would be a great fit",
    "i am a hard worker",
    "passionate about technology",
    "team player",
    "think outside the box",
]


def _strip_generic(text: str) -> str:
    out = text
    for phrase in GENERIC_PHRASES:
        out = re.sub(re.escape(phrase), "", out, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", out).strip()


def build_cover_letter(opportunity_id: int | None, job_description: str = "",
                       company: str | None = None, role: str | None = None,
                       user_name: str | None = None,
                       extra_points: list[str] | None = None) -> dict[str, Any]:
    """Studio entry point. When opportunity_id is None, uses company/role/job_description directly."""
    if opportunity_id is None:
        return _cover_letter_from_jd(job_description, company or "your organization",
                                     role or "the open role", user_name=user_name,
                                     extra_points=extra_points)
    return generate_cover_letter(opportunity_id, user_name=user_name, extra_points=extra_points)


def _cover_letter_from_jd(job_description: str, company: str, role: str,
                          user_name: str | None = None,
                          extra_points: list[str] | None = None) -> dict[str, Any]:
    """Generate a cover letter from a pasted job description (no stored opportunity)."""
    facts = verified_facts_by_category()
    if not facts.get("basic") and not facts.get("education"):
        raise ValueError(
            "No verified profile facts found. Confirm facts in Memory Explorer first (A15/A14 guard)."
        )
    basic = facts.get("basic", {})
    education = facts.get("education", {})
    skills = sorted(facts.get("skill", {}).values())
    projects = facts.get("project", {})
    interests = facts.get("preference", {})
    name = user_name or basic.get("name") or "[Your Name]"
    jd_l = (job_description or "").lower()
    relevant_skills = [s for s in skills if s.lower() in jd_l][:6]
    relevant_projects = sorted(
        projects.values(),
        key=lambda p: sum(1 for s in skills if s.lower() in p.lower()),
        reverse=True,
    )[:2]
    interest_line = ""
    for v in interests.values():
        if any(k in (v or "").lower() for k in ("research", "ai", "machine learning", "llm")):
            interest_line = v
            break
    paragraphs: list[str] = []
    paragraphs.append(
        f"Dear Hiring Team at {company},\n\n"
        f"I am applying for the {role} position. "
        + (f"I am currently {education.get('degree', 'a student')}"
           + (f" at {education['institution']}" if education.get("institution") else "")
           + "." if education else "")
    )
    if relevant_skills:
        paragraphs.append(
            "My background includes hands-on work with " + ", ".join(relevant_skills) +
            ", which aligns with the requirements described in the posting."
        )
    if relevant_projects:
        paragraphs.append("Relevant project experience: " + " ".join(relevant_projects))
    if interest_line:
        paragraphs.append(f"My research and career interests: {interest_line}")
    for pt in extra_points or []:
        paragraphs.append(pt)
    paragraphs.append(
        "I would welcome the opportunity to discuss how my experience can contribute to your team. "
        "Thank you for your time and consideration.\n\nSincerely,\n" + name
    )
    body = "\n\n".join(paragraphs)
    body = _strip_generic(body)
    provenance = {
        "sources": ["profile_facts.verified", "pasted_job_description"],
        "skills_used": relevant_skills,
        "projects_used": relevant_projects,
    }
    with session_scope() as session:
        prior = session.execute(
            select(Document).where(Document.doc_type == "cover_letter")
        ).scalars().all()
        version = len(prior) + 1
        record = Document(
            doc_type="cover_letter", opportunity_id=None,
            title=f"Cover letter — {role[:80]}",
            content_markdown=body, version=version, provenance=provenance,
        )
        session.add(record)
        session.flush()
        doc_id = record.id
    return {"document_id": doc_id, "version": version, "content": body, "provenance": provenance}


def generate_cover_letter(opportunity_id: int, user_name: str | None = None,
                          extra_points: list[str] | None = None) -> dict[str, Any]:
    facts = verified_facts_by_category()
    with session_scope() as session:
        opp = session.get(Opportunity, opportunity_id)
        if opp is None:
            raise ValueError(f"Opportunity {opportunity_id} not found")
        company = opp.company or "your organization"
        title = opp.title
        jd = opp.description or ""

    if not facts.get("basic") and not facts.get("education"):
        raise ValueError(
            "No verified profile facts found. Confirm facts in Memory Explorer first (A15/A14 guard)."
        )

    basic = facts.get("basic", {})
    education = facts.get("education", {})
    skills = sorted(facts.get("skill", {}).values())
    projects = facts.get("project", {})
    interests = facts.get("preference", {})

    name = user_name or basic.get("name") or "[Your Name]"

    jd_l = jd.lower()
    relevant_skills = [s for s in skills if s.lower() in jd_l][:6]
    relevant_projects = sorted(
        projects.values(),
        key=lambda p: sum(1 for s in skills if s.lower() in p.lower()),
        reverse=True,
    )[:2]

    interest_line = ""
    for v in interests.values():
        if any(k in (v or "").lower() for k in ("research", "ai", "machine learning", "llm")):
            interest_line = v
            break

    paragraphs: list[str] = []

    paragraphs.append(
        f"Dear Hiring Team at {company},\n\n"
        f"I am applying for the {title} position. "
        + (f"I am currently {education.get('degree', 'a student')}"
           + (f" at {education['institution']}" if education.get("institution") else "")
           + "." if education else "")
    )

    if relevant_skills:
        paragraphs.append(
            "My background includes hands-on work with " + ", ".join(relevant_skills) +
            ", which aligns with the requirements described in the posting."
        )
    if relevant_projects:
        proj_text = " ".join(relevant_projects)
        paragraphs.append(f"Relevant project experience: {proj_text}")
    if interest_line:
        paragraphs.append(f"My research and career interests: {interest_line}")
    for pt in extra_points or []:
        paragraphs.append(pt)

    paragraphs.append(
        "I would welcome the opportunity to discuss how my experience can contribute to your team. "
        "Thank you for your time and consideration.\n\nSincerely,\n" + name
    )

    body = "\n\n".join(paragraphs)
    body = _strip_generic(body)

    provenance = {
        "sources": ["profile_facts.verified", "opportunity." + str(opportunity_id)],
        "skills_used": relevant_skills,
        "projects_used": relevant_projects,
    }

    with session_scope() as session:
        prior = session.execute(
            select(Document).where(Document.doc_type == "cover_letter",
                                   Document.opportunity_id == opportunity_id)
        ).scalars().all()
        version = len(prior) + 1
        record = Document(
            doc_type="cover_letter", opportunity_id=opportunity_id,
            title=f"Cover letter — {title[:80]}",
            content_markdown=body, version=version, provenance=provenance,
        )
        session.add(record)
        session.flush()
        doc_id = record.id

    return {"document_id": doc_id, "version": version, "content": body, "provenance": provenance}
