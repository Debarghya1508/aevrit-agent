"""ATS-friendly resume tailoring from VERIFIED profile facts only (A14).

Reorders/rephrases verified content for a role; never invents achievements.
Every emitted section cites the provenance of its source facts.
"""
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
from sqlalchemy import select

from backend.career.profile import verified_facts_by_category
from backend.database.models import Document, Opportunity
from backend.database.session import session_scope


def extract_keywords(job_description: str, top_n: int = 25) -> list[str]:
    """Deterministic keyword extraction (frequency-based, no LLM dependency)."""
    stop = {
        "the", "and", "for", "with", "you", "your", "our", "will", "are", "have", "this",
        "that", "from", "who", "was", "not", "but", "all", "can", "has", "had", "one",
        "may", "out", "use", "any", "work", "team", "role", "job", "etc", "via", "per",
    }
    words = re.findall(r"[a-zA-Z][a-zA-Z0-9\+\#\.]{1,}", (job_description or "").lower())
    freq: dict[str, int] = {}
    for w in words:
        if w in stop or len(w) < 3:
            continue
        freq[w] = freq.get(w, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda kv: kv[1], reverse=True)[:top_n]]


def select_relevant_skills(job_description: str, facts: dict[str, dict[str, str]]) -> list[str]:
    skills = sorted(facts.get("skill", {}).values())
    if not skills:
        return []
    jd_l = (job_description or "").lower()
    ranked = sorted(skills, key=lambda s: (0 if s.lower() in jd_l else 1, s))
    return ranked


def _as_cv_skill(s: str) -> str:
    return s


def build_tailored_resume(opportunity_id: int | None, job_description: str,
                          created_by: str = "aevrit") -> dict[str, Any]:
    facts = verified_facts_by_category()
    if not facts.get("basic") and not facts.get("education"):
        raise ValueError(
            "No verified profile facts found. Import your resume and confirm facts in "
            "Aevrit Studio > Memory Explorer before generating documents (A14 guard)."
        )

    basic = facts.get("basic", {})
    education = facts.get("education", {})
    skills = select_relevant_skills(job_description, facts)
    projects = facts.get("project", {})
    experiences = facts.get("experience", {})
    certs = facts.get("certification", {})
    links = facts.get("link", {})
    objective = facts.get("objective", {}).get("summary", "")

    keywords = extract_keywords(job_description)

    name = basic.get("name", "[Your Name]")
    lines: list[str] = []
    provenance: dict[str, list[str]] = {}

    lines.append(name)
    contact_bits = [basic.get(k) for k in ("email", "phone") if basic.get(k)]
    if contact_bits:
        lines.append(" | ".join(contact_bits))
    if links:
        lines.append(" | ".join(links.values()))
    lines.append("")

    if objective:
        lines.append("OBJECTIVE")
        lines.append(objective)
        provenance["objective"] = ["objective.summary"]
        lines.append("")

    if education:
        lines.append("EDUCATION")
        for k in sorted(education):
            lines.append(f"- {education[k]}")
        provenance["education"] = sorted(education.keys())
        lines.append("")

    if skills:
        lines.append("TECHNICAL SKILLS")
        lines.append(", ".join(_as_cv_skill(s) for s in skills))
        provenance["skills"] = [f"skill.{s}" for s in skills]
        lines.append("")

    if experiences:
        lines.append("EXPERIENCE")
        for k in sorted(experiences):
            lines.append(f"- {experiences[k]}")
        provenance["experience"] = sorted(experiences.keys())
        lines.append("")

    if projects:
        lines.append("PROJECTS")
        # Prioritize projects whose text overlaps the job description
        jd_l = job_description.lower()
        ordered = sorted(
            projects.items(),
            key=lambda kv: sum(1 for kw in keywords if kw in kv[1].lower()),
            reverse=True,
        )
        for _, v in ordered:
            lines.append(f"- {v}")
        provenance["projects"] = sorted(projects.keys())
        lines.append("")

    if certs:
        lines.append("CERTIFICATIONS")
        for v in sorted(certs.values()):
            lines.append(f"- {v}")
        provenance["certifications"] = sorted(certs.keys())
        lines.append("")

    content = "\n".join(lines).rstrip() + "\n"

    # DOCX export
    doc = DocxDocument()
    doc.add_heading(name, level=0)
    if contact_bits:
        doc.add_paragraph(" | ".join(contact_bits))
    section_map = [
        ("OBJECTIVE", objective and [objective]),
        ("EDUCATION", [education[k] for k in sorted(education)]),
        ("TECHNICAL SKILLS", [", ".join(_as_cv_skill(s) for s in skills)]),
        ("EXPERIENCE", [experiences[k] for k in sorted(experiences)]),
        ("PROJECTS", [projects[k] for k in sorted(projects)]),
        ("CERTIFICATIONS", [certs[k] for k in sorted(certs)]),
    ]
    for title, items in section_map:
        if items:
            doc.add_heading(title, level=1)
            for item in items:
                doc.add_paragraph(item, style="List Bullet" if title not in {"TECHNICAL SKILLS"} else None)

    from backend.core.configuration import get_settings
    out_dir = Path(get_settings().documents_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = f"opp{opportunity_id}" if opportunity_id else "general"
    out_path = out_dir / f"resume_{suffix}_v{int(datetime.utcnow().timestamp())}.docx"
    doc.save(str(out_path))

    # Version history in DB
    with session_scope() as session:
        if opportunity_id is not None:
            exists = session.get(Opportunity, opportunity_id)
            if exists is None:
                raise ValueError(f"Opportunity {opportunity_id} not found")
        prior = session.execute(
            select(Document).where(Document.doc_type == "resume", Document.opportunity_id == opportunity_id)
        ).scalars().all()
        version = max((d.version for d in prior), default=0) + 1
        record = Document(
            doc_type="resume", opportunity_id=opportunity_id,
            title=f"Tailored resume ({suffix})", content_markdown=content,
            file_path=str(out_path), version=version, provenance=provenance,
        )
        session.add(record)
        session.flush()
        doc_id = record.id

    return {
        "document_id": doc_id, "version": version, "file_path": str(out_path),
        "content": content, "provenance": provenance,
        "keywords_used": keywords[:10],
    }


def generate(opportunity_id: int) -> dict[str, Any]:
    with session_scope() as session:
        opp = session.get(Opportunity, opportunity_id)
        if not opp:
            raise ValueError(f"Opportunity {opportunity_id} not found")
        jd = f"{opp.title} {opp.description or ''}"
    return build_tailored_resume(opportunity_id, jd)


def list_versions(opportunity_id: int | None = None) -> list[dict[str, Any]]:
    """List saved document versions (newest first), optionally scoped to an opportunity."""
    with session_scope() as session:
        stmt = select(Document).order_by(Document.created_at.desc(), Document.version.desc())
        if opportunity_id is not None:
            stmt = stmt.where(Document.opportunity_id == opportunity_id)
        docs = session.execute(stmt.limit(100)).scalars().all()
        return [{
            "id": d.id,
            "doc_type": d.doc_type,
            "opportunity_id": d.opportunity_id,
            "title": d.title,
            "version": d.version,
            "file_path": d.file_path,
            "content": d.content_markdown,
            "provenance": d.provenance,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        } for d in docs]


def get_document(document_id: int) -> dict[str, Any] | None:
    with session_scope() as session:
        d = session.get(Document, document_id)
        if d is None:
            return None
        return {
            "id": d.id,
            "doc_type": d.doc_type,
            "opportunity_id": d.opportunity_id,
            "title": d.title,
            "version": d.version,
            "file_path": d.file_path,
            "content": d.content_markdown,
            "provenance": d.provenance,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }


def save_edited_version(document_id: int, content: str, title: str | None = None) -> dict[str, Any]:
    """Save an edited document as a NEW version linked to the same opportunity (never overwrites history)."""
    from backend.core.configuration import get_settings

    with session_scope() as session:
        orig = session.get(Document, document_id)
        if orig is None:
            raise ValueError(f"Document {document_id} not found")
        prior = session.execute(
            select(Document).where(
                Document.doc_type == orig.doc_type,
                Document.opportunity_id == orig.opportunity_id,
            )
        ).scalars().all()
        next_ver = max((d.version for d in prior), default=0) + 1

        out_dir = Path(get_settings().documents_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        suffix = f"opp{orig.opportunity_id}" if orig.opportunity_id else "general"
        out_path = out_dir / f"{orig.doc_type}_{suffix}_v{next_ver}_{int(datetime.utcnow().timestamp())}.docx"
        docx_obj = DocxDocument()
        for para in content.splitlines():
            docx_obj.add_paragraph(para)
        docx_obj.save(str(out_path))

        new_prov = {
            "edited_by_user": True,
            "based_on_document_id": orig.id,
            "based_on_version": orig.version,
            "parent_provenance": orig.provenance,
        }
        record = Document(
            doc_type=orig.doc_type,
            opportunity_id=orig.opportunity_id,
            title=title or f"{orig.title} (edited v{next_ver})",
            content_markdown=content,
            file_path=str(out_path),
            version=next_ver,
            provenance=new_prov,
        )
        session.add(record)
        session.flush()
        return {
            "document_id": record.id,
            "doc_type": record.doc_type,
            "opportunity_id": record.opportunity_id,
            "title": record.title,
            "version": record.version,
            "file_path": record.file_path,
            "content": record.content_markdown,
            "provenance": record.provenance,
        }

