"""Grounded Prep Dossier Generator (`backend/agents/prep_dossier/generator.py`).

Generates structured JSON + Windows-safe Markdown dossiers for:
- `lab_meeting`: grounded strictly in persisted `PaperSource` / `ArxivPreprint` rows
  (supplements via OpenAlex/arXiv if < 3 papers cached; strips any unverified/hallucinated
  paper from BOTH `grounded_sources` AND `structured_content["key_papers_breakdown"]`).
- `job_interview`: grounded strictly in persisted `Application`, `Opportunity` JD,
  optional `JobApplicationRun`, and `data/user_profile.yaml`.

Read-only with respect to external systems: never sends emails or writes to Google Calendar.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import desc, select

from backend.agents.prof_outreach.discovery import (
    fetch_arxiv_papers,
    fetch_openalex_works,
    load_user_profile,
)
from backend.core.configuration import get_settings
from backend.database.models import (
    Application,
    ArxivPreprint,
    JobApplicationRun,
    Opportunity,
    PaperSource,
    PrepDossier,
    PreprintChunk,
    ProfessorContact,
)
from backend.database.session import session_scope
from backend.llm_router.router import LLMRouter

log = logging.getLogger("aevrit.prep_dossier.generator")

_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def safe_zoneinfo(tz_name: str | None = None) -> tzinfo:
    """Return a ZoneInfo object with Windows-safe fallback when `tzdata` is absent."""
    name = (tz_name or get_settings().timezone or "Asia/Kolkata").strip()
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        if name.lower() in {"asia/kolkata", "asia/calcutta", "ist"}:
            return timezone(timedelta(hours=5, minutes=30), name="IST")
        return timezone.utc


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_title(title: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def _safe_markdown_filename(slug_base: str, seed: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", (slug_base or "dossier").strip().lower()).strip("_")
    slug = (slug[:48] or "dossier").strip("_")
    short_hash = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8]
    return f"{slug}_{short_hash}.md"


def _parse_time_component(raw_hour: str, raw_min: str | None, ampm: str | None) -> tuple[int, int]:
    hour = int(raw_hour)
    minute = int(raw_min or 0)
    if ampm:
        ap = ampm.lower()
        if ap == "pm" and hour != 12:
            hour += 12
        elif ap == "am" and hour == 12:
            hour = 0
    hour = max(0, min(hour, 23))
    minute = max(0, min(minute, 59))
    return hour, minute


def extract_event_datetime(text: str | None, *, tz_name: str | None = None) -> datetime | None:
    """Extract a proposed meeting/interview datetime from reply text as tz-aware UTC.

    Returns None when no confident date is present.
    """
    if not text or not text.strip():
        return None
    tz = safe_zoneinfo(tz_name)
    now_local = datetime.now(tz)

    # 1. Explicit ISO date or datetime: 2026-12-28 or 2026-12-28T14:30 or 2026-12-28 14:30
    iso_match = re.search(
        r"\b(20\d{2})-(\d{2})-(\d{2})(?:[T\s]+(\d{1,2}):(\d{2})(?:\s*(am|pm))?)?",
        text,
        re.IGNORECASE,
    )
    if iso_match:
        year, month, day = int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3))
        hour, minute = (
            _parse_time_component(iso_match.group(4), iso_match.group(5), iso_match.group(6))
            if iso_match.group(4)
            else (10, 0)
        )
        try:
            return datetime(year, month, day, hour, minute, tzinfo=tz).astimezone(timezone.utc)
        except ValueError:
            pass

    # 2. Month name + day (+ optional year) (+ optional time)
    month_pat = (
        r"\b(" + "|".join(sorted(_MONTH_MAP.keys(), key=len, reverse=True)) + r")\.?\s+"
        r"(\d{1,2})(?:st|nd|rd|th)?"
        r"(?:,?\s*(20\d{2}))?"
        r"(?:(?:\s+at|\s*,)?\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?)?"
    )
    m = re.search(month_pat, text, re.IGNORECASE)
    if m:
        month = _MONTH_MAP[m.group(1).lower()]
        day = int(m.group(2))
        year = int(m.group(3)) if m.group(3) else now_local.year
        hour, minute = (
            _parse_time_component(m.group(4), m.group(5), m.group(6))
            if m.group(4)
            else (10, 0)
        )
        try:
            candidate = datetime(year, month, day, hour, minute, tzinfo=tz)
            if not m.group(3) and candidate < now_local - timedelta(days=1):
                candidate = datetime(year + 1, month, day, hour, minute, tzinfo=tz)
            return candidate.astimezone(timezone.utc)
        except ValueError:
            pass

    return None


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    return text


def serialize_dossier(row: PrepDossier) -> dict[str, Any]:
    """Convert a `PrepDossier` SQLAlchemy model to a JSON-serializable dict."""
    return {
        "id": row.id,
        "dossier_type": row.dossier_type,
        "professor_id": row.professor_id,
        "application_id": row.application_id,
        "opportunity_id": row.opportunity_id,
        "trigger_message_id": row.trigger_message_id,
        "title": row.title,
        "event_datetime": _as_utc(row.event_datetime).isoformat() if row.event_datetime else None,
        "summary": row.summary or "",
        "structured_content": row.structured_content or {},
        "grounded_sources": row.grounded_sources or [],
        "markdown_filename": row.markdown_filename,
        "calendar_approval_ids": list(row.calendar_approval_ids or []),
        "model_used": row.model_used,
        "status": row.status,
        "created_at": _as_utc(row.created_at).isoformat() if row.created_at else None,
        "updated_at": _as_utc(row.updated_at).isoformat() if row.updated_at else None,
    }


def _find_existing_dossier(
    dossier_type: str,
    *,
    professor_id: int | None = None,
    application_id: int | None = None,
    trigger_message_id: str | None = None,
) -> PrepDossier | None:
    if not trigger_message_id:
        return None
    with session_scope() as session:
        stmt = select(PrepDossier).where(
            PrepDossier.dossier_type == dossier_type,
            PrepDossier.trigger_message_id == trigger_message_id,
        )
        if dossier_type == "lab_meeting" and professor_id is not None:
            stmt = stmt.where(PrepDossier.professor_id == professor_id)
        elif dossier_type == "job_interview" and application_id is not None:
            stmt = stmt.where(PrepDossier.application_id == application_id)
        return session.execute(stmt.limit(1)).scalar_one_or_none()


def _render_markdown(dossier: dict[str, Any]) -> str:
    sc = dossier.get("structured_content") or {}
    lines: list[str] = [
        f"# {dossier['title']}",
        "",
        f"- **Type:** `{dossier['dossier_type']}`",
        f"- **Status:** `{dossier['status']}`",
    ]
    if dossier.get("event_datetime"):
        lines.append(f"- **Event Time (UTC):** `{dossier['event_datetime']}`")
    if dossier.get("model_used"):
        lines.append(f"- **Model Used:** `{dossier['model_used']}`")
    lines.extend(["", "## Executive Brief", "", str(sc.get("executive_brief") or dossier.get("summary") or ""), ""])

    if dossier["dossier_type"] == "lab_meeting":
        papers = sc.get("key_papers_breakdown") or []
        if papers:
            lines.extend(["## Key Verified Papers", ""])
            for p in papers:
                if not isinstance(p, dict):
                    continue
                lines.append(f"### {p.get('title', 'Untitled Paper')}")
                if p.get("url"):
                    lines.append(f"- **Source:** {p['url']} (`{p.get('source_api', 'verified')}`)")
                if p.get("core_method"):
                    lines.append(f"- **Core Method:** {p['core_method']}")
                if p.get("key_limitation"):
                    lines.append(f"- **Key Limitation:** {p['key_limitation']}")
                if p.get("talking_point"):
                    lines.append(f"- **Talking Point:** {p['talking_point']}")
                lines.append("")
    else:
        role_info = sc.get("role_and_stack_breakdown")
        if role_info:
            lines.extend(["## Role & Stack Breakdown", ""])
            if isinstance(role_info, list):
                for item in role_info:
                    lines.append(f"- {item}")
            elif isinstance(role_info, dict):
                for k, v in role_info.items():
                    lines.append(f"- **{k}:** {v}")
            else:
                lines.append(str(role_info))
            lines.append("")

    overlap = sc.get("project_overlap_map") or []
    if overlap:
        lines.extend(["## Project Overlap Map", ""])
        for item in overlap:
            if isinstance(item, dict):
                lines.append(f"- **{item.get('project', 'Project')}**: {item.get('connection', item)}")
            else:
                lines.append(f"- {item}")
        lines.append("")

    likely_qs = sc.get("likely_technical_questions") or []
    if likely_qs:
        lines.extend(["## Likely Technical & Research Questions", ""])
        for idx, q in enumerate(likely_qs, 1):
            if isinstance(q, dict):
                lines.append(f"{idx}. **{q.get('question', '')}**")
                if q.get("answer_framework"):
                    lines.append(f"   - *Framework:* {q['answer_framework']}")
            else:
                lines.append(f"{idx}. {q}")
        lines.append("")

    ask_qs = sc.get("smart_questions_to_ask") or []
    if ask_qs:
        lines.extend(["## Smart Questions to Ask", ""])
        for q in ask_qs:
            lines.append(f"- {q}")
        lines.append("")

    checklist = sc.get("prep_checklist_48h") or []
    if checklist:
        lines.extend(["## 48-Hour Prep Checklist", ""])
        for task in checklist:
            lines.append(f"- [ ] {task}")
        lines.append("")

    sources = dossier.get("grounded_sources") or []
    if sources:
        lines.extend(["## Grounded Sources", ""])
        for s in sources:
            if not isinstance(s, dict):
                continue
            label = s.get("title") or s.get("company") or s.get("external_id") or "Source"
            api = s.get("source_api") or s.get("source_type") or "verified"
            url = s.get("url") or ""
            lines.append(f"- [{api}] **{label}**" + (f" — {url}" if url else ""))
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def _write_markdown_file(filename: str, content: str) -> str:
    dossiers_dir: Path = get_settings().dossiers_dir
    dossiers_dir.mkdir(parents=True, exist_ok=True)
    target = (dossiers_dir / filename).resolve()
    if dossiers_dir.resolve() not in target.parents:
        raise ValueError(f"Unsafe dossier filename rejected: {filename}")
    target.write_text(content, encoding="utf-8")
    return filename


def _build_verified_paper_index(
    papers: list[dict[str, Any]],
) -> tuple[dict[int, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_id: dict[int, dict[str, Any]] = {}
    by_ext: dict[str, dict[str, Any]] = {}
    by_title: dict[str, dict[str, Any]] = {}
    for p in papers:
        pid = p.get("paper_source_id")
        if isinstance(pid, int):
            by_id[pid] = p
        ext = str(p.get("external_id") or "").strip().lower()
        if ext:
            by_ext[ext] = p
        nt = _normalize_title(p.get("title"))
        if nt:
            by_title[nt] = p
    return by_id, by_ext, by_title


def _match_verified_paper(
    candidate: dict[str, Any],
    by_id: dict[int, dict[str, Any]],
    by_ext: dict[str, dict[str, Any]],
    by_title: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    raw_id = candidate.get("paper_source_id") or candidate.get("id")
    if isinstance(raw_id, int) and raw_id in by_id:
        return by_id[raw_id]
    ext = str(candidate.get("external_id") or "").strip().lower()
    if ext and ext in by_ext:
        return by_ext[ext]
    nt = _normalize_title(candidate.get("title"))
    if nt and nt in by_title:
        return by_title[nt]
    return None


def _supplement_professor_papers_sync_persist(prof_id: int, new_records: list[dict[str, Any]]) -> None:
    with session_scope() as session:
        existing_ext = {
            ext
            for (ext,) in session.execute(
                select(PaperSource.external_id).where(PaperSource.professor_id == prof_id)
            ).all()
        }
        for rec in new_records:
            ext_id = str(rec.get("external_id") or "").strip()
            if not ext_id or ext_id in existing_ext:
                continue
            session.add(
                PaperSource(
                    professor_id=prof_id,
                    source_api=str(rec.get("source_api") or "openalex"),
                    external_id=ext_id[:255],
                    title=str(rec.get("title") or "")[:512],
                    year=rec.get("year"),
                    venue=rec.get("venue"),
                    url=rec.get("url"),
                    abstract_snippet=rec.get("abstract_snippet"),
                    raw_response=rec.get("raw_response") or {},
                )
            )
            existing_ext.add(ext_id)


async def generate_lab_meeting_dossier(
    professor_id: int,
    *,
    trigger_message_id: str | None = None,
    reply_text: str | None = None,
    event_datetime: datetime | None = None,
    router: LLMRouter | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Generate (or return cached) strictly paper-grounded lab-meeting prep dossier."""
    if not force:
        existing = _find_existing_dossier(
            "lab_meeting", professor_id=professor_id, trigger_message_id=trigger_message_id
        )
        if existing is not None:
            return {**serialize_dossier(existing), "deduplicated": True}

    with session_scope() as session:
        prof = session.get(ProfessorContact, professor_id)
        if prof is None:
            raise ValueError(f"ProfessorContact {professor_id} not found")
        prof_data = {
            "id": prof.id,
            "name": prof.name,
            "institution": prof.institution or "",
            "department": prof.department or "",
            "research_topics": list(prof.research_topics or []),
            "email": prof.email,
        }
        paper_rows = session.execute(
            select(PaperSource)
            .where(PaperSource.professor_id == professor_id)
            .order_by(PaperSource.year.desc().nullslast(), PaperSource.id.desc())
            .limit(5)
        ).scalars().all()

    # Supplement via OpenAlex / arXiv if fewer than 3 verified papers exist.
    if len(paper_rows) < 3:
        query_topic = (
            prof_data["research_topics"][0]
            if prof_data["research_topics"]
            else prof_data["name"]
        )
        fetched: list[dict[str, Any]] = []
        try:
            fetched.extend(
                await fetch_openalex_works(
                    query_topic, institution=prof_data["institution"] or None, per_page=5
                )
            )
        except Exception as exc:
            log.warning("OpenAlex supplement failed for prof %s: %s", professor_id, exc)
        if len(paper_rows) + len(fetched) < 3:
            try:
                fetched.extend(
                    await fetch_arxiv_papers(
                        query_topic, institution=prof_data["institution"] or None, max_results=5
                    )
                )
            except Exception as exc:
                log.warning("arXiv supplement failed for prof %s: %s", professor_id, exc)
        if fetched:
            _supplement_professor_papers_sync_persist(professor_id, fetched[:5])
            with session_scope() as session:
                paper_rows = session.execute(
                    select(PaperSource)
                    .where(PaperSource.professor_id == professor_id)
                    .order_by(PaperSource.year.desc().nullslast(), PaperSource.id.desc())
                    .limit(5)
                ).scalars().all()

    verified_papers: list[dict[str, Any]] = [
        {
            "paper_source_id": p.id,
            "source_api": p.source_api,
            "external_id": p.external_id,
            "title": p.title,
            "year": p.year,
            "venue": p.venue,
            "url": p.url,
            "abstract_snippet": (p.abstract_snippet or "")[:500],
        }
        for p in paper_rows
    ]

    # Best-effort Phase 6B PreprintChunk RAG enrichment matching verified arXiv titles/IDs.
    rag_snippets: list[str] = []
    if verified_papers:
        with session_scope() as session:
            for vp in verified_papers:
                ap = session.execute(
                    select(ArxivPreprint).where(
                        (ArxivPreprint.arxiv_id == vp["external_id"])
                        | (ArxivPreprint.title == vp["title"])
                    )
                ).scalar_one_or_none()
                if ap is not None:
                    chunks = session.execute(
                        select(PreprintChunk)
                        .where(PreprintChunk.preprint_id == ap.id)
                        .order_by(PreprintChunk.page_number.asc(), PreprintChunk.chunk_index.asc())
                        .limit(2)
                    ).scalars().all()
                    for ch in chunks:
                        rag_snippets.append(f"[{ap.arxiv_id} p.{ch.page_number}] {ch.content[:280]}")

    profile = load_user_profile()
    parsed_dt = _as_utc(event_datetime) or extract_event_datetime(reply_text)
    llm = router or LLMRouter()
    system_prompt = (
        "You are JARVIS preparing a concise, deeply technical lab-meeting prep dossier. "
        "CRITICAL GROUNDING RULE: In `key_papers_breakdown` and `grounded_sources`, ONLY cite papers "
        "from the VERIFIED_PAPERS JSON provided below using their exact `paper_source_id`, `external_id`, "
        "and `title`. NEVER invent papers, authors, or metrics.\n"
        "Respond strictly with JSON containing keys: "
        "executive_brief (str), key_papers_breakdown (list of {paper_source_id, external_id, title, core_method, key_limitation, talking_point}), "
        "project_overlap_map (list of {project, connection}), "
        "likely_technical_questions (list of {question, answer_framework}), "
        "smart_questions_to_ask (list of str), prep_checklist_48h (list of str), "
        "grounded_sources (list of {paper_source_id, external_id, title})."
    )
    user_prompt = json.dumps(
        {
            "professor": prof_data,
            "reply_text": (reply_text or "")[:1200],
            "VERIFIED_PAPERS": verified_papers,
            "rag_snippets": rag_snippets[:6],
            "candidate_profile": profile,
        },
        ensure_ascii=False,
    )

    model_used = "deterministic:fallback"
    parsed_sc: dict[str, Any] = {}
    try:
        resp = await llm.complete(
            "prep_dossier",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=1600,
        )
        if resp.ok and resp.text.strip():
            model_used = f"{resp.provider}:{resp.model}"
            obj = json.loads(_strip_json_fences(resp.text))
            if isinstance(obj, dict):
                parsed_sc = obj
    except Exception as exc:
        log.warning("LLM lab_meeting dossier generation failed, using grounded fallback: %s", exc)

    # STRICT GROUNDING: strip any unverified/hallucinated paper from BOTH key_papers_breakdown and grounded_sources.
    by_id, by_ext, by_title = _build_verified_paper_index(verified_papers)

    raw_breakdown = parsed_sc.get("key_papers_breakdown")
    verified_breakdown: list[dict[str, Any]] = []
    if isinstance(raw_breakdown, list):
        for item in raw_breakdown:
            if not isinstance(item, dict):
                continue
            matched = _match_verified_paper(item, by_id, by_ext, by_title)
            if matched is None:
                log.warning("Stripped unverified paper from key_papers_breakdown: %s", item.get("title"))
                continue
            verified_breakdown.append(
                {
                    "paper_source_id": matched["paper_source_id"],
                    "source_api": matched["source_api"],
                    "external_id": matched["external_id"],
                    "title": matched["title"],
                    "year": matched.get("year"),
                    "url": matched.get("url"),
                    "core_method": str(item.get("core_method") or matched.get("abstract_snippet") or "")[:500],
                    "key_limitation": str(item.get("key_limitation") or "Discuss trade-offs and assumptions during meeting.")[:300],
                    "talking_point": str(item.get("talking_point") or "")[:300],
                }
            )
    if not verified_breakdown and verified_papers:
        for vp in verified_papers[:3]:
            verified_breakdown.append(
                {
                    "paper_source_id": vp["paper_source_id"],
                    "source_api": vp["source_api"],
                    "external_id": vp["external_id"],
                    "title": vp["title"],
                    "year": vp.get("year"),
                    "url": vp.get("url"),
                    "core_method": (vp.get("abstract_snippet") or "See verified abstract/source.")[:400],
                    "key_limitation": "Review methodology and evaluation scope before the call.",
                    "talking_point": f"Ask about future directions building on {vp['title']}.",
                }
            )

    raw_sources = parsed_sc.get("grounded_sources")
    clean_sources: list[dict[str, Any]] = []
    seen_ext: set[str] = set()
    if isinstance(raw_sources, list):
        for s in raw_sources:
            if not isinstance(s, dict):
                continue
            matched = _match_verified_paper(s, by_id, by_ext, by_title)
            if matched is not None and matched["external_id"] not in seen_ext:
                clean_sources.append(matched)
                seen_ext.add(matched["external_id"])
    # Ensure all verified papers referenced in breakdown are present in grounded_sources.
    for vp in verified_breakdown:
        if vp["external_id"] not in seen_ext:
            matched = by_ext.get(vp["external_id"].lower()) or vp
            clean_sources.append(matched)
            seen_ext.add(vp["external_id"])

    title = f"Lab Meeting Prep: {prof_data['name']}" + (
        f" ({prof_data['institution']})" if prof_data["institution"] else ""
    )
    exec_brief = str(
        parsed_sc.get("executive_brief")
        or f"Preparation dossier for meeting with {prof_data['name']} grounded in {len(clean_sources)} verified paper(s)."
    )
    structured_content = {
        "executive_brief": exec_brief,
        "key_papers_breakdown": verified_breakdown,
        "project_overlap_map": list(parsed_sc.get("project_overlap_map") or [])[:8],
        "likely_technical_questions": list(parsed_sc.get("likely_technical_questions") or [])[:10],
        "smart_questions_to_ask": [str(q) for q in (parsed_sc.get("smart_questions_to_ask") or [])[:5]],
        "prep_checklist_48h": [str(t) for t in (parsed_sc.get("prep_checklist_48h") or [])[:8]],
    }

    filename = _safe_markdown_filename(
        f"lab_{prof_data['name']}",
        f"lab_meeting:{professor_id}:{trigger_message_id or datetime.now(timezone.utc).isoformat()}",
    )
    temp_dict = {
        "dossier_type": "lab_meeting",
        "title": title,
        "status": "ready",
        "event_datetime": parsed_dt.isoformat() if parsed_dt else None,
        "model_used": model_used,
        "summary": exec_brief[:400],
        "structured_content": structured_content,
        "grounded_sources": clean_sources,
    }
    _write_markdown_file(filename, _render_markdown(temp_dict))

    with session_scope() as session:
        row = PrepDossier(
            dossier_type="lab_meeting",
            professor_id=professor_id,
            application_id=None,
            opportunity_id=None,
            trigger_message_id=trigger_message_id,
            title=title[:255],
            event_datetime=parsed_dt,
            summary=exec_brief[:400],
            structured_content=structured_content,
            grounded_sources=clean_sources,
            markdown_filename=filename,
            calendar_approval_ids=[],
            model_used=model_used[:128],
            status="ready",
        )
        session.add(row)
        session.flush()
        result = serialize_dossier(row)
    return {**result, "deduplicated": False}


async def generate_job_interview_dossier(
    application_id: int,
    *,
    trigger_message_id: str | None = None,
    reply_text: str | None = None,
    event_datetime: datetime | None = None,
    router: LLMRouter | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Generate (or return cached) JD-grounded job-interview prep dossier."""
    if not force:
        existing = _find_existing_dossier(
            "job_interview", application_id=application_id, trigger_message_id=trigger_message_id
        )
        if existing is not None:
            return {**serialize_dossier(existing), "deduplicated": True}

    with session_scope() as session:
        app = session.get(Application, application_id)
        if app is None:
            raise ValueError(f"Application {application_id} not found")
        opp = session.get(Opportunity, app.opportunity_id)
        if opp is None:
            raise ValueError(f"Opportunity {app.opportunity_id} not found for Application {application_id}")
        latest_run = session.execute(
            select(JobApplicationRun)
            .where(JobApplicationRun.opportunity_id == opp.id)
            .order_by(desc(JobApplicationRun.started_at), desc(JobApplicationRun.id))
            .limit(1)
        ).scalar_one_or_none()
        opp_data = {
            "opportunity_id": opp.id,
            "company": opp.company or "Company",
            "title": opp.title,
            "source": opp.source,
            "application_url": opp.application_url,
            "description": (opp.description or "")[:3500],
            "required_skills": list(opp.required_skills or []),
            "preferred_skills": list(opp.preferred_skills or []),
        }
        app_data = {
            "application_id": app.id,
            "status": app.status,
            "notes": (app.notes or "")[:1000],
        }
        run_info = (
            {"ats_type": latest_run.ats_type, "form_fields": latest_run.form_fields or {}}
            if latest_run is not None
            else None
        )

    profile = load_user_profile()
    parsed_dt = _as_utc(event_datetime) or extract_event_datetime(reply_text)
    llm = router or LLMRouter()

    system_prompt = (
        "You are JARVIS preparing a concise, grounded job-interview prep dossier. "
        "ONLY reference facts from the provided opportunity JD, application, and candidate profile.\n"
        "Respond strictly with JSON containing keys: "
        "executive_brief (str), role_and_stack_breakdown (list of str), "
        "project_overlap_map (list of {project, connection}), "
        "likely_technical_questions (list of {question, answer_framework}), "
        "smart_questions_to_ask (list of str), prep_checklist_48h (list of str)."
    )
    user_prompt = json.dumps(
        {
            "opportunity": opp_data,
            "application": app_data,
            "latest_run": run_info,
            "reply_text": (reply_text or "")[:1200],
            "candidate_profile": profile,
        },
        ensure_ascii=False,
    )

    model_used = "deterministic:fallback"
    parsed_sc: dict[str, Any] = {}
    try:
        resp = await llm.complete(
            "prep_dossier",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=1600,
        )
        if resp.ok and resp.text.strip():
            model_used = f"{resp.provider}:{resp.model}"
            obj = json.loads(_strip_json_fences(resp.text))
            if isinstance(obj, dict):
                parsed_sc = obj
    except Exception as exc:
        log.warning("LLM job_interview dossier generation failed, using grounded fallback: %s", exc)

    clean_sources = [
        {
            "source_type": "opportunity",
            "opportunity_id": opp_data["opportunity_id"],
            "application_id": app_data["application_id"],
            "company": opp_data["company"],
            "title": opp_data["title"],
            "url": opp_data["application_url"],
            "source_api": opp_data["source"],
        }
    ]
    title = f"Interview Prep: {opp_data['title']} ({opp_data['company']})"
    exec_brief = str(
        parsed_sc.get("executive_brief")
        or f"Interview preparation dossier for {opp_data['title']} at {opp_data['company']}."
    )
    structured_content = {
        "executive_brief": exec_brief,
        "role_and_stack_breakdown": [str(x) for x in (parsed_sc.get("role_and_stack_breakdown") or [])[:10]],
        "project_overlap_map": list(parsed_sc.get("project_overlap_map") or [])[:8],
        "likely_technical_questions": list(parsed_sc.get("likely_technical_questions") or [])[:10],
        "smart_questions_to_ask": [str(q) for q in (parsed_sc.get("smart_questions_to_ask") or [])[:5]],
        "prep_checklist_48h": [str(t) for t in (parsed_sc.get("prep_checklist_48h") or [])[:8]],
    }

    filename = _safe_markdown_filename(
        f"job_{opp_data['company']}_{opp_data['title']}",
        f"job_interview:{application_id}:{trigger_message_id or datetime.now(timezone.utc).isoformat()}",
    )
    temp_dict = {
        "dossier_type": "job_interview",
        "title": title,
        "status": "ready",
        "event_datetime": parsed_dt.isoformat() if parsed_dt else None,
        "model_used": model_used,
        "summary": exec_brief[:400],
        "structured_content": structured_content,
        "grounded_sources": clean_sources,
    }
    _write_markdown_file(filename, _render_markdown(temp_dict))

    with session_scope() as session:
        row = PrepDossier(
            dossier_type="job_interview",
            professor_id=None,
            application_id=application_id,
            opportunity_id=opp_data["opportunity_id"],
            trigger_message_id=trigger_message_id,
            title=title[:255],
            event_datetime=parsed_dt,
            summary=exec_brief[:400],
            structured_content=structured_content,
            grounded_sources=clean_sources,
            markdown_filename=filename,
            calendar_approval_ids=[],
            model_used=model_used[:128],
            status="ready",
        )
        session.add(row)
        session.flush()
        result = serialize_dossier(row)
    return {**result, "deduplicated": False}
