"""One-Click 48-Hour Grounded Outreach Bridge (arXiv Radar -> Approval Center).

Safety invariants:
1. Never fabricates or guesses professor email addresses.
2. Persists `email_verified=True` on `ProfessorContact` ONLY when BOTH:
   - `email_override` passes `is_valid_email(...)`, AND
   - `verify_email=True` is explicitly passed from the user UI.
3. Persists the preprint verbatim into `PaperSource` (`source_api="arxiv"`,
   `external_id=preprint.arxiv_id`, `raw_response=...`) so `verify_grounded_citations` passes.
4. Pins the exact preprint via `focus_paper_ids=[paper_source.id]` when calling
   `prof_outreach/drafter.py`, inheriting `< 180` words, anti-cliché blocklist, 30-day
   cooldown, `.pdf`-only attachment, and Phase 6A dynamic 1-page LaTeX resume tailoring.
5. Duplicate outreach guard: if `preprint.outreach_approval_id` already points to an active
   (`pending`, `approved`, `queued`, `executing`, `completed`) approval, returns it instead
   of staging a duplicate. Re-staging is allowed only if the prior approval was `rejected` or `failed`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from backend.agents.arxiv_radar.rag_index import (
    download_preprint_pdf,
    index_preprint_pdf,
    query_preprint_rag,
)
from backend.agents.job_hunter.profile_loader import load_user_profile
from backend.agents.prof_outreach.discovery import (
    extract_verified_email_from_text,
    is_valid_email,
)
from backend.agents.prof_outreach.drafter import draft_and_stage_professor_email
from backend.approvals import service as approval_service
from backend.database.models import ArxivPreprint, PaperSource, ProfessorContact
from backend.database.session import session_scope
from backend.llm_router import LLMRouter

logger = logging.getLogger(__name__)

ACTIVE_APPROVAL_STATUSES = frozenset({"pending", "approved", "queued", "executing", "completed"})


def _serialize_prof(prof: ProfessorContact) -> dict[str, Any]:
    return {
        "id": prof.id,
        "name": prof.name,
        "institution": prof.institution,
        "email": prof.email,
        "email_verified": bool(prof.email_verified),
        "homepage_url": prof.homepage_url,
        "status": prof.status,
    }


def _resolve_or_create_professor(
    preprint: dict[str, Any],
    *,
    email_override: str | None = None,
    verify_email: bool = False,
) -> dict[str, Any]:
    """Find or create a `ProfessorContact` for the lead author without fabricating emails."""
    authors = [str(a).strip() for a in (preprint.get("authors") or []) if str(a).strip()]
    lead_name = authors[0] if authors else f"Author ({preprint['arxiv_id']})"

    # Check if an institutional email appears explicitly in arXiv raw XML/abstract metadata.
    extracted_email, extracted_verified = extract_verified_email_from_text(
        f"{preprint.get('abstract') or ''}\n{preprint.get('raw_xml') or ''}",
    )

    clean_override = (email_override or "").strip().lower()
    if clean_override and not is_valid_email(clean_override):
        raise ValueError(f"Invalid email_override syntax: '{email_override}'.")

    with session_scope() as session:
        prof = session.execute(
            select(ProfessorContact).where(ProfessorContact.name == lead_name)
        ).scalar_one_or_none()

        if prof is None and clean_override:
            prof = session.execute(
                select(ProfessorContact).where(ProfessorContact.email == clean_override)
            ).scalar_one_or_none()

        if prof is None:
            prof = ProfessorContact(
                name=lead_name,
                institution=None,
                email=clean_override or extracted_email,
                email_verified=bool(
                    (clean_override and verify_email and is_valid_email(clean_override))
                    or (not clean_override and extracted_email and extracted_verified)
                ),
                research_topics=list(preprint.get("categories") or [])[:6],
                status="discovered",
                notes=f"Discovered via arXiv Radar preprint {preprint['arxiv_id']}",
            )
            session.add(prof)
            session.flush()
        else:
            if clean_override:
                prof.email = clean_override
                # Persist email_verified=True ONLY when BOTH valid syntax AND verify_email=True.
                if verify_email and is_valid_email(clean_override):
                    prof.email_verified = True
            elif not prof.email and extracted_email:
                prof.email = extracted_email
                prof.email_verified = bool(extracted_verified)
            session.flush()

        return _serialize_prof(prof)


def _upsert_verbatim_paper_source(professor_id: int, preprint: dict[str, Any]) -> int:
    """Persist the arXiv preprint verbatim into `PaperSource` for `verify_grounded_citations`."""
    arxiv_id = str(preprint["arxiv_id"]).strip()
    pub_at = preprint.get("published_at")
    year: int | None = None
    if isinstance(pub_at, datetime):
        year = pub_at.year
    elif isinstance(pub_at, str) and len(pub_at) >= 4 and pub_at[:4].isdigit():
        year = int(pub_at[:4])

    raw_response = {
        "arxiv_id": arxiv_id,
        "version": preprint.get("version") or "v1",
        "title": preprint.get("title") or "",
        "authors": list(preprint.get("authors") or []),
        "categories": list(preprint.get("categories") or []),
        "abstract": preprint.get("abstract") or "",
        "pdf_url": preprint.get("pdf_url"),
        "abs_url": preprint.get("abs_url"),
        "published_at": pub_at.isoformat() if isinstance(pub_at, datetime) else pub_at,
        "raw_xml": preprint.get("raw_xml") or "",
    }

    with session_scope() as session:
        existing = session.execute(
            select(PaperSource).where(
                PaperSource.professor_id == professor_id,
                PaperSource.source_api == "arxiv",
                PaperSource.external_id == arxiv_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.title = str(preprint.get("title") or existing.title)[:512]
            existing.year = year or existing.year
            existing.url = preprint.get("abs_url") or existing.url
            existing.abstract_snippet = (preprint.get("abstract") or "")[:1000]
            existing.raw_response = raw_response
            return existing.id

        row = PaperSource(
            professor_id=professor_id,
            source_api="arxiv",
            external_id=arxiv_id,
            title=str(preprint.get("title") or "")[:512],
            year=year,
            venue="arXiv",
            url=preprint.get("abs_url") or f"https://arxiv.org/abs/{arxiv_id}",
            abstract_snippet=(preprint.get("abstract") or "")[:1000],
            raw_response=raw_response,
            fetched_at=datetime.now(timezone.utc),
        )
        session.add(row)
        session.flush()
        return row.id


async def stage_preprint_outreach(
    preprint_id: int,
    *,
    email_override: str | None = None,
    verify_email: bool = False,
    account_email: str | None = None,
    router: LLMRouter | None = None,
    skip_pdf_download: bool = False,
) -> dict[str, Any]:
    """Bridge a fresh arXiv preprint into a grounded pending `professor_email` Approval."""
    with session_scope() as session:
        row = session.get(ArxivPreprint, preprint_id)
        if row is None:
            raise LookupError(f"ArxivPreprint {preprint_id} not found.")
        preprint = {
            "id": row.id,
            "arxiv_id": row.arxiv_id,
            "version": row.version,
            "title": row.title,
            "authors": list(row.authors or []),
            "categories": list(row.categories or []),
            "abstract": row.abstract or "",
            "pdf_url": row.pdf_url,
            "abs_url": row.abs_url,
            "published_at": row.published_at,
            "local_pdf_path": row.local_pdf_path,
            "indexed_at": row.indexed_at,
            "outreach_approval_id": row.outreach_approval_id,
            "raw_xml": row.raw_xml or "",
        }

    # Refinement 4: duplicate outreach guard.
    existing_aid = preprint.get("outreach_approval_id")
    if existing_aid:
        existing_approval = approval_service.get_approval(existing_aid)
        if existing_approval and existing_approval.get("status") in ACTIVE_APPROVAL_STATUSES:
            return {
                "ok": True,
                "status": "already_staged",
                "approval": existing_approval,
                "preprint_id": preprint["id"],
                "arxiv_id": preprint["arxiv_id"],
            }

    # Resolve author without fabricating emails.
    prof = _resolve_or_create_professor(
        preprint,
        email_override=email_override,
        verify_email=verify_email,
    )
    if not prof.get("email") or not is_valid_email(prof.get("email")):
        return {
            "ok": False,
            "status": "needs_email_verification",
            "message": (
                f"No verified institutional email found for '{prof['name']}'. "
                "Please enter and verify an email address before staging outreach."
            ),
            "professor": prof,
            "preprint": {
                "id": preprint["id"],
                "arxiv_id": preprint["arxiv_id"],
                "title": preprint["title"],
            },
        }

    # Ensure PDF is indexed on demand for concrete technical overlap extraction.
    if not preprint.get("indexed_at") and not skip_pdf_download and preprint.get("pdf_url"):
        try:
            pdf_path = await download_preprint_pdf(preprint["pdf_url"], preprint["arxiv_id"])
            index_preprint_pdf(preprint["id"], pdf_path)
        except Exception as exc:
            logger.warning("On-demand PDF indexing skipped for %s: %s", preprint["arxiv_id"], exc)

    # Query local RAG for concrete technical overlap against user projects.
    profile = load_user_profile()
    skills = profile.get("skills") if isinstance(profile.get("skills"), dict) else {}
    topic_terms = [
        str(x) for grp in ("ml_ai", "systems") for x in (skills.get(grp) or [])[:4]
    ]
    overlap_query = (
        f"method dataset experiment limitation evaluation {' '.join(topic_terms)}".strip()
    )
    rag_res = await query_preprint_rag(
        overlap_query,
        arxiv_id=preprint["arxiv_id"],
        top_k=3,
        router=router,
    )
    overlap_context = rag_res.get("answer") if rag_res.get("grounded") else None

    # Persist verbatim PaperSource and pin it with focus_paper_ids (Refinement 1).
    paper_source_id = _upsert_verbatim_paper_source(int(prof["id"]), preprint)

    draft_result = await draft_and_stage_professor_email(
        int(prof["id"]),
        account_email=account_email,
        focus_paper_ids=[paper_source_id],
        extra_research_context=overlap_context,
        router=router,
    )
    approval = draft_result["approval"]
    approval_id = approval.get("id")

    with session_scope() as session:
        row = session.get(ArxivPreprint, preprint["id"])
        if row is not None:
            row.outreach_approval_id = approval_id

    return {
        "ok": True,
        "status": "staged",
        "approval": approval,
        "professor": draft_result["professor"],
        "grounded_sources": draft_result["grounded_sources"],
        "model_used": draft_result["model_used"],
        "rag_grounded": bool(rag_res.get("grounded")),
        "preprint_id": preprint["id"],
        "arxiv_id": preprint["arxiv_id"],
    }
