"""Cover letter generator — personalized from verified facts + actual job description (A14)."""
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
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


def _compose_cover_letter(
    opportunity_id: int | None,
    job_description: str,
    company: str,
    title: str,
    user_name: str | None = None,
    extra_points: list[str] | None = None,
    source_tag: str = "pasted_job_description",
) -> dict[str, Any]:
    facts = verified_facts_by_category()
    if not facts.get("basic") and not facts.get("education"):
        raise ValueError(
            "No verified profile facts found. Confirm facts in Memory Explorer first (A14 guard)."
        )

    basic = facts.get("basic", {})
    education = facts.get("education", {})
    skills = sorted(facts.get("skill", {}).values())
    projects = facts.get("project", {})
    interests = facts.get("preference", {})

    name = user_name or basic.get("name") or "[Your Name]"
    jd_l = (job_description or "").lower()
    relevant_skills = [s for s in skills if s.lower() in jd_l][:6] or skills[:4]
    relevant_projects = sorted(
        projects.values(),
        key=lambda p: sum(1 for s in skills if s.lower() in p.lower()),
        reverse=True,
    )[:2]

    interest_line = ""
    for v in interests.values():
        if any(k in (v or "").lower() for k in ("research", "ai", "machine learning", "llm", "nlp", "vision")):
            interest_line = v
            break

    edu_summary = education.get("degree") or (next(iter(education.values()), "") if education else "")
    inst = education.get("institution")

    paragraphs: list[str] = []
    paragraphs.append(
        f"Dear Hiring Team at {company},\n\n"
        f"I am applying for the {title} position. "
        + (f"I am currently {edu_summary}" + (f" at {inst}" if inst else "") + "." if edu_summary else "")
    )

    if relevant_skills:
        paragraphs.append(
            "My verified background includes work with "
            + ", ".join(relevant_skills)
            + ", which aligns with the technical requirements described in the posting."
        )
    if relevant_projects:
        paragraphs.append("Relevant project experience: " + " ".join(relevant_projects))
    if interest_line:
        paragraphs.append(f"Research and career focus: {interest_line}")
    for pt in extra_points or []:
        paragraphs.append(pt)

    paragraphs.append(
        "I would welcome the opportunity to discuss how my verified experience can contribute to your team. "
        "Thank you for your time and consideration.\n\nSincerely,\n" + name
    )

    body = _strip_generic("\n\n".join(paragraphs))
    provenance = {
        "sources": ["profile_facts.verified", source_tag],
        "skills_used": relevant_skills,
        "projects_used": relevant_projects,
        "education_used": sorted(education.keys()),
    }

    from backend.core.configuration import get_settings
    out_dir = Path(get_settings().documents_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = f"opp{opportunity_id}" if opportunity_id else "general"

    with session_scope() as session:
        prior = session.execute(
            select(Document).where(
                Document.doc_type == "cover_letter",
                Document.opportunity_id == opportunity_id,
            )
        ).scalars().all()
        version = max((d.version for d in prior), default=0) + 1

        out_path = out_dir / f"cover_letter_{suffix}_v{version}_{int(datetime.utcnow().timestamp())}.docx"
        docx_obj = DocxDocument()
        for para in body.split("\n\n"):
            docx_obj.add_paragraph(para)
        docx_obj.save(str(out_path))

        record = Document(
            doc_type="cover_letter",
            opportunity_id=opportunity_id,
            title=f"Cover letter — {title[:80]}",
            content_markdown=body,
            file_path=str(out_path),
            version=version,
            provenance=provenance,
        )
        session.add(record)
        session.flush()
        doc_id = record.id

    return {
        "document_id": doc_id,
        "version": version,
        "file_path": str(out_path),
        "content": body,
        "provenance": provenance,
    }


def build_cover_letter(
    opportunity_id: int | None,
    job_description: str = "",
    company: str | None = None,
    role: str | None = None,
    user_name: str | None = None,
    extra_points: list[str] | None = None,
) -> dict[str, Any]:
    """Studio entry point."""
    if opportunity_id is None:
        return _compose_cover_letter(
            None,
            job_description,
            company or "your organization",
            role or "the open role",
            user_name=user_name,
            extra_points=extra_points,
            source_tag="pasted_job_description",
        )
    return generate_cover_letter(opportunity_id, user_name=user_name, extra_points=extra_points, override_jd=job_description)


def generate_cover_letter(
    opportunity_id: int,
    user_name: str | None = None,
    extra_points: list[str] | None = None,
    override_jd: str = "",
) -> dict[str, Any]:
    with session_scope() as session:
        opp = session.get(Opportunity, opportunity_id)
        if opp is None:
            raise ValueError(f"Opportunity {opportunity_id} not found")
        company = opp.company or "your organization"
        title = opp.title
        jd = override_jd or opp.description or ""

    return _compose_cover_letter(
        opportunity_id,
        jd,
        company,
        title,
        user_name=user_name,
        extra_points=extra_points,
        source_tag=f"opportunity.{opportunity_id}",
    )
