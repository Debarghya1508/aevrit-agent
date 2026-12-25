"""Citation-grounded, anti-cliché professor outreach email drafter.

Enforces:
- Professor must have a syntactically valid email (blocks staging missing/invalid emails).
- Selects 2–3 recent verified `PaperSource` rows for grounding.
- Injects matching `professor_email` feedback rules from `backend/memory/store.py`.
- Routes generation through `LLMRouter` (`openai` primary, `gemini`/`hermes_ollama` fallback).
- Post-generation validators (with max 1 automatic rewrite retry on failure):
  1. Strictly under 180 words.
  2. Anti-cliché blocklist (zero generic AI fluff).
  3. Hard citation grounding: body must reference at least one stored `PaperSource` paper,
     and every item in `payload["grounded_sources"]` must pass `verify_grounded_citations`.
- Resume attachment safety: NEVER attach a raw `.tex` file; validate `.pdf` extension
  and attach a clear warning in the payload if the compiled PDF does not exist yet.
- Runs `check_email_cooldown` and stages an independent `Approval` (`agent_type="professor_email"`).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select

from backend.agents.prof_outreach.discovery import is_valid_email, load_user_profile
from backend.approvals import service as approval_service
from backend.approvals.guards import (
    GuardViolationError,
    check_email_cooldown,
    verify_grounded_citations,
)
from backend.core.configuration import BASE_DIR
from backend.database.models import PaperSource, ProfessorContact
from backend.database.session import session_scope
from backend.llm_router import LLMRouter
from backend.memory import store as memory_store

MAX_EMAIL_WORDS = 180

CLICHE_BLOCKLIST: tuple[str, ...] = (
    "i hope this email finds you well",
    "i am writing to express",
    "delve",
    "esteemed",
    "cutting-edge",
    "groundbreaking",
    "passionate about",
    "synergy",
)


class DraftValidationError(ValueError):
    """Raised when a draft or attachment violates Phase 3 outreach quality/safety rules."""

    def __init__(self, issues: list[str]) -> None:
        self.issues = list(issues)
        super().__init__("Draft validation failed: " + "; ".join(self.issues))


def count_words(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


def validate_resume_attachment(attachment_path: str | None) -> tuple[str | None, str | None]:
    """Validate resume attachment path for professor emails.

    Normalizes Windows/POSIX `file:///` URIs cleanly.
    Returns (resolved_path_or_none, warning_or_none).
    Hard-rejects `.tex` source files.
    """
    if not attachment_path or not str(attachment_path).strip():
        return None, "No resume PDF path configured in data/user_profile.yaml."

    from backend.documents.latex_compiler import normalize_resume_path

    raw = normalize_resume_path(str(attachment_path).strip()) or ""
    if raw.lower().endswith(".tex"):
        raise DraftValidationError(
            [f"Raw LaTeX file '{raw}' cannot be attached to a professor email. Compile it to PDF first."]
        )
    if not raw.lower().endswith(".pdf"):
        raise DraftValidationError(
            [f"Resume attachment '{raw}' must be a .pdf file."]
        )

    p = Path(raw)
    if not p.is_absolute():
        p = BASE_DIR / p
    if not p.exists():
        return str(p), f"Compiled resume PDF not found at {p}. Compile before live dispatch."
    return str(p), None


def _paper_reference_matched(body: str, papers: list[dict[str, Any]]) -> bool:
    """Return True if the draft body explicitly references at least one stored paper."""
    low = (body or "").lower()
    if not low:
        return False
    for p in papers:
        title = str(p.get("title") or "").strip().lower()
        if not title:
            continue
        if title in low:
            return True
        # Also allow strong title token match (first 4 significant words, or >=60% overlap of title words >=4 chars).
        sig_words = [w for w in re.findall(r"[a-z0-9]+", title) if len(w) >= 4]
        if len(sig_words) >= 2:
            prefix = " ".join(sig_words[:3])
            if prefix in low:
                return True
            hits = sum(1 for w in sig_words if w in low)
            if hits >= max(2, int(len(sig_words) * 0.55)):
                return True
        ext_id = str(p.get("external_id") or "").strip().lower()
        if ext_id and len(ext_id) >= 6 and ext_id in low:
            return True
    return False


def validate_draft_content(
    *,
    subject: str,
    body: str,
    papers: list[dict[str, Any]],
    grounded_sources: list[dict[str, Any]] | None = None,
    max_words: int = MAX_EMAIL_WORDS,
) -> list[str]:
    """Run strict Phase 3 post-generation validators; return list of violation messages."""
    issues: list[str] = []
    clean_body = (body or "").strip()
    if not (subject or "").strip():
        issues.append("Subject line is empty.")
    if not clean_body:
        issues.append("Email body is empty.")
        return issues

    wc = count_words(clean_body)
    limit = min(int(max_words), MAX_EMAIL_WORDS)
    if wc >= limit:
        issues.append(f"Body exceeds strict word limit ({wc} words >= {limit} words).")

    low = clean_body.lower()
    for phrase in CLICHE_BLOCKLIST:
        if phrase in low:
            issues.append(f"Contains banned AI cliché phrase: '{phrase}'.")

    if not _paper_reference_matched(clean_body, papers):
        issues.append("Draft does not reference any verified paper from paper_sources.")

    effective_sources = grounded_sources if grounded_sources is not None else [
        {
            "source_api": p["source_api"],
            "external_id": p["external_id"],
            "title": p.get("title"),
            "year": p.get("year"),
            "url": p.get("url"),
        }
        for p in papers
    ]
    try:
        verify_grounded_citations({"grounded_sources": effective_sources}, require_non_empty=True)
    except GuardViolationError as exc:
        issues.append(f"Citation grounding check failed: {exc.message}")

    return issues


def _load_professor_feedback_rules(limit: int = 8) -> list[str]:
    """Retrieve matching `professor_email` teaching rules via the Hermes Core Bridge."""
    from backend.hermes_core.bridge import get_agent_feedback_rules

    return get_agent_feedback_rules("professor_email", limit=limit)


def _parse_llm_email(text: str, fallback_subject: str) -> tuple[str, str]:
    raw = (text or "").strip()
    if raw.startswith("{") and raw.endswith("}"):
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict) and obj.get("body"):
                return str(obj.get("subject") or fallback_subject).strip(), str(obj["body"]).strip()
        except Exception:
            pass
    # Try JSON fenced block
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    if m:
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict) and obj.get("body"):
                return str(obj.get("subject") or fallback_subject).strip(), str(obj["body"]).strip()
        except Exception:
            pass
    # Parse "Subject: ...\n\nBody"
    subj_match = re.match(r"^Subject:\s*(.+?)\s*\r?\n\r?\n(.+)$", raw, flags=re.DOTALL | re.IGNORECASE)
    if subj_match:
        return subj_match.group(1).strip(), subj_match.group(2).strip()
    return fallback_subject, raw


def _build_prompts(
    *,
    prof: dict[str, Any],
    papers: list[dict[str, Any]],
    profile: dict[str, Any],
    feedback_rules: list[str],
    retry_issues: list[str] | None = None,
    extra_research_context: str | None = None,
) -> list[dict[str, str]]:
    user_info = profile.get("profile") or {}
    skills = profile.get("skills") or {}
    paper_lines = [
        f"- [{p['source_api']}:{p['external_id']}] \"{p['title']}\" ({p.get('year') or 'n.d.'}) {p.get('url') or ''}"
        for p in papers
    ]
    extra_block = ""
    if extra_research_context and extra_research_context.strip():
        extra_block = (
            "\nGrounded technical overlap from the paper PDF:\n"
            + extra_research_context.strip()[:1200]
        )
    rules_block = ""
    if feedback_rules:
        rules_block = "\nUser feedback rules to obey strictly:\n" + "\n".join(f"- {r}" for r in feedback_rules)
    retry_block = ""
    if retry_issues:
        retry_block = (
            "\nPREVIOUS DRAFT FAILED VALIDATION. Fix ALL of these issues:\n"
            + "\n".join(f"- {iss}" for iss in retry_issues)
        )

    system_msg = (
        "You write concise, direct, technically specific cold research emails to professors. "
        "Hard rules:\n"
        "1. Strictly under 180 words.\n"
        "2. Zero clichés: never use 'I hope this email finds you well', 'I am writing to express', "
        "'delve', 'esteemed', 'cutting-edge', 'groundbreaking', 'passionate about', or 'synergy'.\n"
        "3. Reference at least one of the listed verified papers by exact title.\n"
        "4. Never invent papers, metrics, or citations not provided.\n"
        "5. Respond strictly as JSON: {\"subject\": \"...\", \"body\": \"...\"}."
    )
    user_msg = (
        f"Student: {user_info.get('full_name', 'Applicant')} "
        f"({user_info.get('degree', '')}, {user_info.get('university', '')}, graduating {user_info.get('graduation_year', '')})\n"
        f"Skills: {', '.join((skills.get('ml_ai') or []) + (skills.get('systems') or [])[:6])}\n"
        f"Professor: {prof['name']} ({prof.get('institution') or 'Unknown Institution'})\n"
        f"Verified recent papers:\n" + "\n".join(paper_lines)
        + extra_block
        + rules_block
        + retry_block
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


async def draft_and_stage_professor_email(
    professor_id: int,
    *,
    account_email: str | None = None,
    resume_pdf_path: str | None = None,
    paper_count: int | None = None,
    focus_paper_ids: list[int] | None = None,
    extra_research_context: str | None = None,
    router: LLMRouter | None = None,
) -> dict[str, Any]:
    """Generate a grounded anti-cliché draft and stage an independent Approval record."""
    profile = load_user_profile()
    outreach_cfg = profile.get("prof_outreach") or {}
    resume_cfg = profile.get("resume") or {}
    target_papers = max(1, min(int(paper_count or outreach_cfg.get("papers_per_email") or 2), 3))
    max_words = min(int(outreach_cfg.get("max_email_words") or MAX_EMAIL_WORDS), MAX_EMAIL_WORDS)

    # Validate resume attachment early (hard-rejects .tex files).
    configured_pdf = (
        resume_pdf_path
        if resume_pdf_path is not None
        else (resume_cfg.get("resume_pdf_path") or resume_cfg.get("master_pdf_path"))
    )
    resolved_pdf, attachment_warning = validate_resume_attachment(configured_pdf)

    with session_scope() as session:
        prof = session.get(ProfessorContact, professor_id)
        if prof is None:
            raise LookupError(f"Professor {professor_id} not found.")
        if not prof.email or not is_valid_email(prof.email):
            raise DraftValidationError(
                [
                    f"Professor '{prof.name}' has no valid institutional email address. "
                    "Add and verify an email in Professor CRM before staging a draft."
                ]
            )
        # Pin explicitly requested focus papers first (e.g. from Phase 6B 48h arXiv Radar bridge).
        paper_rows: list[PaperSource] = []
        seen_ids: set[int] = set()
        if focus_paper_ids:
            focused = session.execute(
                select(PaperSource).where(
                    PaperSource.professor_id == prof.id,
                    PaperSource.id.in_([int(pid) for pid in focus_paper_ids]),
                )
            ).scalars().all()
            focused_by_id = {p.id: p for p in focused}
            for fpid in focus_paper_ids:
                row = focused_by_id.get(int(fpid))
                if row is not None and row.id not in seen_ids:
                    paper_rows.append(row)
                    seen_ids.add(row.id)

        remaining = max(0, target_papers - len(paper_rows))
        if remaining > 0:
            recent_rows = session.execute(
                select(PaperSource)
                .where(PaperSource.professor_id == prof.id)
                .order_by(PaperSource.year.desc().nullslast(), PaperSource.id.desc())
                .limit(target_papers + len(seen_ids))
            ).scalars().all()
            for row in recent_rows:
                if row.id not in seen_ids:
                    paper_rows.append(row)
                    seen_ids.add(row.id)
                if len(paper_rows) >= target_papers:
                    break
        if not paper_rows:
            raise DraftValidationError(
                [f"Professor '{prof.name}' has no verified papers stored in paper_sources."]
            )
        prof_dict = {
            "id": prof.id,
            "name": prof.name,
            "institution": prof.institution,
            "email": prof.email,
            "email_verified": bool(prof.email_verified),
        }
        papers = [
            {
                "id": p.id,
                "source_api": p.source_api,
                "external_id": p.external_id,
                "title": p.title,
                "year": p.year,
                "venue": p.venue,
                "url": p.url,
            }
            for p in paper_rows
        ]

    # Enforce 30-day cooldown before spending LLM tokens.
    check_email_cooldown(prof_dict["email"])

    grounded_sources = [
        {
            "source_api": p["source_api"],
            "external_id": p["external_id"],
            "title": p["title"],
            "year": p["year"],
            "url": p["url"],
        }
        for p in papers
    ]
    feedback_rules = _load_professor_feedback_rules()
    llm = router or LLMRouter()
    fallback_subject = f"Research inquiry: {papers[0]['title'][:60]}"

    issues: list[str] = []
    subject = fallback_subject
    body = ""
    model_used = "unknown"

    # Max 1 automatic rewrite retry on validator failure.
    for attempt in range(2):
        messages = _build_prompts(
            prof=prof_dict,
            papers=papers,
            profile=profile,
            feedback_rules=feedback_rules,
            retry_issues=issues if attempt == 1 else None,
            extra_research_context=extra_research_context,
        )
        llm_resp = await llm.complete("professor_email", messages, max_tokens=450, temperature=0.4)
        model_used = f"{llm_resp.provider}/{llm_resp.model}"
        subject, body = _parse_llm_email(llm_resp.text, fallback_subject)
        issues = validate_draft_content(
            subject=subject,
            body=body,
            papers=papers,
            grounded_sources=grounded_sources,
            max_words=max_words,
        )
        if not issues:
            break

    if issues:
        raise DraftValidationError(issues)

    # Dynamic 1-page LaTeX resume tailoring (gracefully falls back to base PDF).
    from backend.documents.latex_compiler import tailor_resume_for_target

    papers_context = "\n".join(
        f"- {p['title']} ({p.get('year') or 'n.d.'}) [{p['source_api']}:{p['external_id']}]"
        for p in papers
    )
    tailoring = await tailor_resume_for_target(
        target_type="professor_email",
        slug=f"prof_{prof_dict['id']}_{prof_dict['name']}",
        target_context=(
            f"Professor: {prof_dict['name']} ({prof_dict.get('institution') or ''})\n"
            f"Research papers:\n{papers_context}\n\nDraft email:\n{body}"
        ),
        profile=profile,
        base_pdf_path=resolved_pdf,
        router=llm,
    )
    final_attachment_path = (
        tailoring["pdf_path"]
        if tailoring.get("using_tailored_pdf") and tailoring.get("pdf_path")
        else resolved_pdf
    )

    payload: dict[str, Any] = {
        "to": prof_dict["email"],
        "subject": subject,
        "body": body,
        "professor_id": prof_dict["id"],
        "professor_name": prof_dict["name"],
        "institution": prof_dict["institution"],
        "email_verified": prof_dict["email_verified"],
        "grounded_sources": grounded_sources,
        "attachment_path": final_attachment_path,
        "attachment_warning": attachment_warning,
        "resume_tailoring": tailoring,
        "word_count": count_words(body),
    }

    summary = f"Cold email to {prof_dict['name']} ({prof_dict['institution'] or 'faculty'}) — {subject}"
    approval = approval_service.request_approval(
        action_type="professor_email",
        payload=payload,
        source="prof_outreach",
        account_email=account_email,
        recipient=prof_dict["email"],
        agent_type="professor_email",
        priority="normal",
        model_used=model_used,
        summary=summary[:250],
        enforce_guards=True,
    )

    with session_scope() as session:
        prof = session.get(ProfessorContact, prof_dict["id"])
        if prof is not None and prof.status == "discovered":
            prof.status = "drafted"

    return {
        "approval": approval,
        "professor": prof_dict,
        "grounded_sources": grounded_sources,
        "model_used": model_used,
        "attachment_warning": attachment_warning,
    }
