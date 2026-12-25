"""Academic professor & paper discovery via OpenAlex, Semantic Scholar, and arXiv.

Real-world API hygiene:
- OpenAlex: sends polite User-Agent and optional `mailto` parameter.
- Semantic Scholar: sends optional `x-api-key` from `AEVRIT_SEMANTIC_SCHOLAR_API_KEY` and
  handles HTTP 429 gracefully by falling back to OpenAlex + arXiv so discovery never crashes.
- arXiv: parses Atom XML feed directly (no external feedparser dependency required).
- Verbatim storage: every fetched paper response is persisted in `paper_sources.raw_response`.
- Email safety: NEVER fabricate or guess professor emails. Only extract emails explicitly
  present on an official institutional homepage or arXiv metadata, verified for domain alignment.
"""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import yaml
from sqlalchemy import select

from backend.core.configuration import get_settings
from backend.database.models import PaperSource, ProfessorContact
from backend.database.session import session_scope

logger = logging.getLogger(__name__)

EMAIL_REGEX = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")

# Common institutional domain hints so we can verify email alignment without guessing.
INSTITUTION_DOMAIN_HINTS: dict[str, tuple[str, ...]] = {
    "iisc": ("iisc.ac.in",),
    "iisc bengaluru": ("iisc.ac.in",),
    "iit bombay": ("iitb.ac.in",),
    "iit delhi": ("iitd.ac.in",),
    "iit madras": ("iitm.ac.in",),
    "iit kanpur": ("iitk.ac.in",),
    "iit kharagpur": ("iitkgp.ac.in",),
    "iit roorkee": ("iitr.ac.in",),
    "iit guwahati": ("iitg.ac.in",),
    "iit hyderabad": ("iith.ac.in",),
    "iiit hyderabad": ("iiit.ac.in",),
    "mit": ("mit.edu",),
    "stanford": ("stanford.edu",),
    "cmu": ("cmu.edu",),
    "carnegie mellon": ("cmu.edu",),
    "berkeley": ("berkeley.edu",),
    "uc berkeley": ("berkeley.edu",),
    "eth zurich": ("ethz.ch",),
    "oxford": ("ox.ac.uk",),
    "cambridge": ("cam.ac.uk",),
    "nus": ("nus.edu.sg",),
}

_ARXIV_NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def is_valid_email(email: str | None) -> bool:
    """Validate basic email syntax strictly."""
    if not email or not isinstance(email, str):
        return False
    cleaned = email.strip()
    if " " in cleaned or len(cleaned) > 254:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", cleaned))


def email_matches_institution(
    email: str,
    institution: str | None = None,
    homepage_url: str | None = None,
) -> bool:
    """Verify that an extracted email domain aligns with the institution or homepage domain."""
    if not is_valid_email(email):
        return False
    domain = email.strip().lower().split("@", 1)[1]

    # Reject consumer webmail domains for automated institutional verification.
    if domain in {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "proton.me", "protonmail.com"}:
        return False

    if homepage_url:
        hp_host = (urlparse(homepage_url).hostname or "").lower().removeprefix("www.")
        if hp_host and (domain == hp_host or domain.endswith(f".{hp_host}") or hp_host.endswith(f".{domain}")):
            return True

    if institution:
        inst_low = institution.strip().lower()
        for key, domains in INSTITUTION_DOMAIN_HINTS.items():
            if key in inst_low:
                return any(domain == d or domain.endswith(f".{d}") for d in domains)
        # Fallback: check if significant institution tokens appear in domain label.
        tokens = [t for t in re.findall(r"[a-z]{3,}", inst_low) if t not in {"the", "university", "institute", "technology", "college", "school", "of", "and"}]
        if tokens and any(t in domain for t in tokens):
            return True

    return False


def extract_verified_email_from_text(
    text: str | None,
    *,
    institution: str | None = None,
    homepage_url: str | None = None,
) -> tuple[str | None, bool]:
    """Extract an explicitly published institutional email from homepage/metadata text.

    Never fabricates or guesses. Returns (email, True) only if explicitly present AND
    domain-aligned; otherwise (None, False).
    """
    if not text:
        return None, False
    for match in EMAIL_REGEX.findall(text):
        candidate = match.strip().lower()
        if email_matches_institution(candidate, institution=institution, homepage_url=homepage_url):
            return candidate, True
    return None, False


def load_user_profile(profile_path: Path | None = None) -> dict[str, Any]:
    path = profile_path or get_settings().user_profile_file
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return raw if isinstance(raw, dict) else {}


def _openalex_headers() -> tuple[dict[str, str], dict[str, str]]:
    settings = get_settings()
    mailto = (settings.openalex_mailto or "").strip()
    if not mailto:
        prof = load_user_profile().get("profile", {})
        if isinstance(prof, dict) and is_valid_email(prof.get("email")):
            candidate = str(prof["email"]).strip()
            if candidate != "you@example.com":
                mailto = candidate
    ua = f"AEVRIT-JARVIS/1.0 (mailto:{mailto})" if mailto else "AEVRIT-JARVIS/1.0 (academic-outreach)"
    headers = {"User-Agent": ua, "Accept": "application/json"}
    params: dict[str, str] = {}
    if mailto:
        params["mailto"] = mailto
    return headers, params


def _reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    if not isinstance(inverted_index, dict) or not inverted_index:
        return ""
    words: dict[int, str] = {}
    for token, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int):
                words[pos] = token
    if not words:
        return ""
    return " ".join(words[i] for i in sorted(words.keys()))[:800]


async def fetch_openalex_works(
    topic: str,
    *,
    institution: str | None = None,
    per_page: int = 8,
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Query OpenAlex works API and normalize faculty + paper records."""
    headers, base_params = _openalex_headers()
    query = f"{topic} {institution}".strip() if institution else topic.strip()
    params = {**base_params, "search": query, "per-page": str(min(max(per_page, 1), 25)), "sort": "publication_date:desc"}
    url = "https://api.openalex.org/works"

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await http.get(url, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    finally:
        if owns_client:
            await http.aclose()

    results = data.get("results") or []
    records: list[dict[str, Any]] = []
    for work in results:
        if not isinstance(work, dict):
            continue
        work_id = str(work.get("id") or "").strip()
        title = str(work.get("title") or "").strip()
        if not work_id or not title:
            continue
        year = work.get("publication_year")
        primary_loc = work.get("primary_location") or {}
        source_obj = primary_loc.get("source") or {}
        venue = source_obj.get("display_name")
        paper_url = primary_loc.get("landing_page_url") or work.get("doi") or work_id
        abstract = _reconstruct_openalex_abstract(work.get("abstract_inverted_index"))

        authorships = work.get("authorships") or []
        authors: list[dict[str, Any]] = []
        for auth in authorships:
            author = (auth or {}).get("author") or {}
            name = str(author.get("display_name") or "").strip()
            if not name:
                continue
            insts = (auth or {}).get("institutions") or []
            inst_name = str(insts[0].get("display_name") or "").strip() if insts and isinstance(insts[0], dict) else institution
            authors.append({
                "name": name,
                "institution": inst_name or institution,
                "openalex_id": str(author.get("id") or "").strip() or None,
                "semantic_scholar_id": None,
                "homepage_url": None,
                "email": None,
                "email_verified": False,
            })

        records.append({
            "source_api": "openalex",
            "external_id": work_id,
            "title": title[:512],
            "year": int(year) if isinstance(year, int) else None,
            "venue": str(venue)[:255] if venue else None,
            "url": str(paper_url)[:1024] if paper_url else None,
            "abstract_snippet": abstract or None,
            "raw_response": work,
            "authors": authors,
            "topics": [topic],
        })
    return records


async def fetch_semantic_scholar_papers(
    topic: str,
    *,
    institution: str | None = None,
    limit: int = 8,
    client: httpx.AsyncClient | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Query Semantic Scholar Graph API.

    Returns (records, rate_limited). On HTTP 429, logs a warning and returns ([], True)
    so discovery gracefully falls back to OpenAlex + arXiv without crashing.
    """
    settings = get_settings()
    headers = {"Accept": "application/json", "User-Agent": "AEVRIT-JARVIS/1.0"}
    api_key = (settings.semantic_scholar_api_key or "").strip()
    if api_key:
        headers["x-api-key"] = api_key

    query = f"{topic} {institution}".strip() if institution else topic.strip()
    params = {
        "query": query,
        "limit": str(min(max(limit, 1), 20)),
        "fields": "paperId,title,year,venue,url,abstract,authors.authorId,authors.name,authors.affiliations",
    }
    url = "https://api.semanticscholar.org/graph/v1/paper/search"

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await http.get(url, params=params, headers=headers)
        if resp.status_code == 429:
            logger.warning("Semantic Scholar returned HTTP 429 (rate limited); falling back to OpenAlex + arXiv.")
            return [], True
        resp.raise_for_status()
        data = resp.json()
    finally:
        if owns_client:
            await http.aclose()

    records: list[dict[str, Any]] = []
    for paper in data.get("data") or []:
        if not isinstance(paper, dict):
            continue
        paper_id = str(paper.get("paperId") or "").strip()
        title = str(paper.get("title") or "").strip()
        if not paper_id or not title:
            continue
        authors: list[dict[str, Any]] = []
        for auth in paper.get("authors") or []:
            name = str((auth or {}).get("name") or "").strip()
            if not name:
                continue
            affs = (auth or {}).get("affiliations") or []
            inst_name = str(affs[0]).strip() if affs else institution
            authors.append({
                "name": name,
                "institution": inst_name or institution,
                "openalex_id": None,
                "semantic_scholar_id": str(auth.get("authorId") or "").strip() or None,
                "homepage_url": None,
                "email": None,
                "email_verified": False,
            })
        records.append({
            "source_api": "semantic_scholar",
            "external_id": paper_id,
            "title": title[:512],
            "year": int(paper["year"]) if isinstance(paper.get("year"), int) else None,
            "venue": str(paper["venue"])[:255] if paper.get("venue") else None,
            "url": str(paper.get("url") or f"https://www.semanticscholar.org/paper/{paper_id}")[:1024],
            "abstract_snippet": (str(paper["abstract"])[:800] if paper.get("abstract") else None),
            "raw_response": paper,
            "authors": authors,
            "topics": [topic],
        })
    return records, False


async def fetch_arxiv_papers(
    topic: str,
    *,
    institution: str | None = None,
    max_results: int = 8,
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Query arXiv Atom XML API and extract any explicitly published author emails."""
    search_terms = f'all:"{topic.strip()}"'
    if institution:
        search_terms = f'{search_terms} AND all:"{institution.strip()}"'
    params = {
        "search_query": search_terms,
        "start": "0",
        "max_results": str(min(max(max_results, 1), 25)),
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    url = "https://export.arxiv.org/api/query"

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await http.get(url, params=params, headers={"User-Agent": "AEVRIT-JARVIS/1.0"})
        resp.raise_for_status()
        xml_text = resp.text
    finally:
        if owns_client:
            await http.aclose()

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        logger.warning("Failed to parse arXiv XML response: %s", exc)
        return []

    records: list[dict[str, Any]] = []
    for entry in root.findall("atom:entry", _ARXIV_NS):
        ext_id = (entry.findtext("atom:id", default="", namespaces=_ARXIV_NS) or "").strip()
        title_raw = (entry.findtext("atom:title", default="", namespaces=_ARXIV_NS) or "").strip()
        title = re.sub(r"\s+", " ", title_raw)
        if not ext_id or not title:
            continue
        summary_raw = (entry.findtext("atom:summary", default="", namespaces=_ARXIV_NS) or "").strip()
        summary = re.sub(r"\s+", " ", summary_raw)[:800]
        published = (entry.findtext("atom:published", default="", namespaces=_ARXIV_NS) or "").strip()
        year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else None
        comment = (entry.findtext("arxiv:comment", default="", namespaces=_ARXIV_NS) or "").strip()

        raw_authors: list[dict[str, Any]] = []
        authors: list[dict[str, Any]] = []
        for a_el in entry.findall("atom:author", _ARXIV_NS):
            name = (a_el.findtext("atom:name", default="", namespaces=_ARXIV_NS) or "").strip()
            aff = (a_el.findtext("arxiv:affiliation", default="", namespaces=_ARXIV_NS) or "").strip() or institution
            if not name:
                continue
            # Only extract explicitly published email from arXiv affiliation/comment if domain matches.
            email, verified = extract_verified_email_from_text(
                f"{name} {aff or ''} {comment}",
                institution=aff,
            )
            authors.append({
                "name": name,
                "institution": aff,
                "openalex_id": None,
                "semantic_scholar_id": None,
                "homepage_url": None,
                "email": email,
                "email_verified": verified,
            })
            raw_authors.append({"name": name, "affiliation": aff, "email_found": bool(email)})

        raw_entry = {
            "id": ext_id,
            "title": title,
            "summary": summary,
            "published": published,
            "comment": comment,
            "authors": raw_authors,
        }
        records.append({
            "source_api": "arxiv",
            "external_id": ext_id,
            "title": title[:512],
            "year": year,
            "venue": "arXiv",
            "url": ext_id[:1024],
            "abstract_snippet": summary or None,
            "raw_response": raw_entry,
            "authors": authors,
            "topics": [topic],
        })
    return records


def _upsert_professor_and_paper(record: dict[str, Any]) -> tuple[int, int]:
    """Persist one discovered paper and its matching faculty record(s) in SQLite.

    Returns (new_professors_count, new_papers_count).
    """
    new_profs = 0
    new_papers = 0
    authors = record.get("authors") or []
    if not authors:
        return 0, 0

    # Treat the senior/last author (and first author if distinct) as outreach candidates.
    candidate_authors: list[dict[str, Any]] = []
    if len(authors) == 1:
        candidate_authors.append(authors[0])
    else:
        candidate_authors.append(authors[-1])
        if authors[0].get("name") != authors[-1].get("name"):
            candidate_authors.append(authors[0])

    with session_scope() as session:
        for author in candidate_authors:
            name = (author.get("name") or "").strip()
            if not name:
                continue
            inst = (author.get("institution") or "").strip() or None
            oa_id = author.get("openalex_id")
            s2_id = author.get("semantic_scholar_id")
            raw_email = (author.get("email") or "").strip().lower() or None
            email = raw_email if (raw_email and is_valid_email(raw_email)) else None
            email_verified = bool(author.get("email_verified") and email)

            prof = None
            if oa_id:
                prof = session.execute(
                    select(ProfessorContact).where(ProfessorContact.openalex_id == oa_id)
                ).scalar_one_or_none()
            if prof is None and s2_id:
                prof = session.execute(
                    select(ProfessorContact).where(ProfessorContact.semantic_scholar_id == s2_id)
                ).scalar_one_or_none()
            if prof is None and email:
                prof = session.execute(
                    select(ProfessorContact).where(ProfessorContact.email == email)
                ).scalar_one_or_none()
            if prof is None:
                prof = session.execute(
                    select(ProfessorContact).where(
                        ProfessorContact.name == name,
                        ProfessorContact.institution == inst,
                    )
                ).scalar_one_or_none()

            if prof is None:
                prof = ProfessorContact(
                    name=name[:255],
                    institution=inst[:255] if inst else None,
                    email=email,
                    email_verified=email_verified,
                    homepage_url=author.get("homepage_url"),
                    openalex_id=oa_id,
                    semantic_scholar_id=s2_id,
                    research_topics=list(record.get("topics") or []),
                    status="discovered",
                )
                session.add(prof)
                session.flush()
                new_profs += 1
            else:
                if oa_id and not prof.openalex_id:
                    prof.openalex_id = oa_id
                if s2_id and not prof.semantic_scholar_id:
                    prof.semantic_scholar_id = s2_id
                if email and not prof.email:
                    prof.email = email
                    prof.email_verified = email_verified
                existing_topics = list(prof.research_topics or [])
                for t in record.get("topics") or []:
                    if t and t not in existing_topics:
                        existing_topics.append(t)
                prof.research_topics = existing_topics

            existing_paper = session.execute(
                select(PaperSource).where(
                    PaperSource.professor_id == prof.id,
                    PaperSource.source_api == record["source_api"],
                    PaperSource.external_id == record["external_id"],
                )
            ).scalar_one_or_none()
            if existing_paper is None:
                session.add(
                    PaperSource(
                        professor_id=prof.id,
                        source_api=record["source_api"],
                        external_id=record["external_id"],
                        title=record["title"],
                        year=record.get("year"),
                        venue=record.get("venue"),
                        url=record.get("url"),
                        abstract_snippet=record.get("abstract_snippet"),
                        raw_response=record["raw_response"],
                        fetched_at=datetime.now(timezone.utc),
                    )
                )
                new_papers += 1

    return new_profs, new_papers


async def discover_professors(
    *,
    topics: list[str] | None = None,
    institutions: list[str] | None = None,
    per_source_limit: int = 5,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Run multi-source academic discovery and persist verified contacts + verbatim papers."""
    profile = load_user_profile()
    outreach_cfg = profile.get("prof_outreach") or {}
    eff_topics = [t.strip() for t in (topics or outreach_cfg.get("research_interests") or []) if t and t.strip()]
    eff_insts = [i.strip() for i in (institutions or outreach_cfg.get("target_institutes") or []) if i and i.strip()]

    if not eff_topics:
        return {
            "discovered_professors": 0,
            "new_papers": 0,
            "sources_queried": [],
            "warnings": ["No research_interests configured in data/user_profile.yaml."],
            "semantic_scholar_rate_limited": False,
        }

    targets: list[tuple[str, str | None]] = []
    if eff_insts:
        for t in eff_topics[:4]:
            for inst in eff_insts[:4]:
                targets.append((t, inst))
    else:
        for t in eff_topics[:5]:
            targets.append((t, None))

    total_new_profs = 0
    total_new_papers = 0
    warnings: list[str] = []
    s2_rate_limited = False
    sources_ok: set[str] = set()

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=15.0)
    try:
        for topic, inst in targets:
            # 1. OpenAlex
            try:
                oa_records = await fetch_openalex_works(topic, institution=inst, per_page=per_source_limit, client=http)
                sources_ok.add("openalex")
                for rec in oa_records:
                    np_, npap = _upsert_professor_and_paper(rec)
                    total_new_profs += np_
                    total_new_papers += npap
            except Exception as exc:
                warnings.append(f"OpenAlex error ({topic}/{inst or 'any'}): {exc}")

            # 2. Semantic Scholar (skip remaining calls after a 429)
            if not s2_rate_limited:
                try:
                    s2_records, rl = await fetch_semantic_scholar_papers(
                        topic, institution=inst, limit=per_source_limit, client=http
                    )
                    if rl:
                        s2_rate_limited = True
                        warnings.append(
                            "Semantic Scholar returned HTTP 429; gracefully fell back to OpenAlex + arXiv."
                        )
                    else:
                        sources_ok.add("semantic_scholar")
                        for rec in s2_records:
                            np_, npap = _upsert_professor_and_paper(rec)
                            total_new_profs += np_
                            total_new_papers += npap
                except Exception as exc:
                    warnings.append(f"Semantic Scholar error ({topic}/{inst or 'any'}): {exc}")

            # 3. arXiv XML API
            try:
                ax_records = await fetch_arxiv_papers(topic, institution=inst, max_results=per_source_limit, client=http)
                sources_ok.add("arxiv")
                for rec in ax_records:
                    np_, npap = _upsert_professor_and_paper(rec)
                    total_new_profs += np_
                    total_new_papers += npap
            except Exception as exc:
                warnings.append(f"arXiv error ({topic}/{inst or 'any'}): {exc}")
    finally:
        if owns_client:
            await http.aclose()

    return {
        "discovered_professors": total_new_profs,
        "new_papers": total_new_papers,
        "sources_queried": sorted(sources_ok),
        "semantic_scholar_rate_limited": s2_rate_limited,
        "warnings": warnings,
    }


def serialize_professor(prof: ProfessorContact, paper_count: int | None = None) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    cooldown_iso = prof.cooldown_until.isoformat() if prof.cooldown_until else None
    cooldown_active = False
    if prof.cooldown_until:
        cd = prof.cooldown_until if prof.cooldown_until.tzinfo else prof.cooldown_until.replace(tzinfo=timezone.utc)
        cooldown_active = cd > now
    followup_iso = prof.followup_due_at.isoformat() if prof.followup_due_at else None
    followup_due = False
    if prof.followup_due_at:
        fd = prof.followup_due_at if prof.followup_due_at.tzinfo else prof.followup_due_at.replace(tzinfo=timezone.utc)
        followup_due = fd <= now
    return {
        "id": prof.id,
        "name": prof.name,
        "institution": prof.institution,
        "department": prof.department,
        "email": prof.email,
        "email_verified": bool(prof.email_verified),
        "homepage_url": prof.homepage_url,
        "openalex_id": prof.openalex_id,
        "semantic_scholar_id": prof.semantic_scholar_id,
        "research_topics": prof.research_topics or [],
        "status": prof.status,
        "last_contacted_at": prof.last_contacted_at.isoformat() if prof.last_contacted_at else None,
        "cooldown_until": cooldown_iso,
        "cooldown_active": cooldown_active,
        "followup_due_at": followup_iso,
        "followup_due": followup_due,
        "last_thread_id": prof.last_thread_id,
        "notes": prof.notes,
        "paper_count": paper_count if paper_count is not None else 0,
        "created_at": prof.created_at.isoformat() if prof.created_at else None,
    }


def serialize_paper(paper: PaperSource) -> dict[str, Any]:
    return {
        "id": paper.id,
        "professor_id": paper.professor_id,
        "source_api": paper.source_api,
        "external_id": paper.external_id,
        "title": paper.title,
        "year": paper.year,
        "venue": paper.venue,
        "url": paper.url,
        "abstract_snippet": paper.abstract_snippet,
        "raw_response": paper.raw_response,
        "fetched_at": paper.fetched_at.isoformat() if paper.fetched_at else None,
    }


def list_professors(*, status: str | None = None, verified_only: bool = False) -> list[dict[str, Any]]:
    with session_scope() as session:
        stmt = select(ProfessorContact).order_by(ProfessorContact.id.desc())
        if status:
            stmt = stmt.where(ProfessorContact.status == status)
        if verified_only:
            stmt = stmt.where(ProfessorContact.email_verified.is_(True))
        profs = session.execute(stmt).scalars().all()
        counts: dict[int, int] = {}
        for p in session.execute(select(PaperSource.professor_id)).all():
            pid = p[0]
            counts[pid] = counts.get(pid, 0) + 1
        return [serialize_professor(pr, counts.get(pr.id, 0)) for pr in profs]


def list_professor_papers(professor_id: int) -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(
            select(PaperSource)
            .where(PaperSource.professor_id == professor_id)
            .order_by(PaperSource.year.desc().nullslast(), PaperSource.id.desc())
        ).scalars().all()
        return [serialize_paper(r) for r in rows]


def update_professor(
    professor_id: int,
    *,
    email: str | None = None,
    email_verified: bool | None = None,
    homepage_url: str | None = None,
    department: str | None = None,
    notes: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """Manually set/verify a professor's institutional email, notes, or status."""
    with session_scope() as session:
        prof = session.get(ProfessorContact, professor_id)
        if prof is None:
            raise LookupError(f"Professor {professor_id} not found.")
        if email is not None:
            cleaned = email.strip().lower()
            if cleaned and not is_valid_email(cleaned):
                raise ValueError(f"Invalid email syntax: '{email}'.")
            prof.email = cleaned or None
            if email_verified is None and cleaned:
                prof.email_verified = True
            elif not cleaned:
                prof.email_verified = False
        if email_verified is not None:
            if email_verified and not is_valid_email(prof.email):
                raise ValueError("Cannot mark email_verified=True without a valid email address.")
            prof.email_verified = bool(email_verified)
        if homepage_url is not None:
            prof.homepage_url = homepage_url.strip() or None
        if department is not None:
            prof.department = department.strip() or None
        if notes is not None:
            prof.notes = notes
        if status is not None:
            prof.status = status.strip()
        session.flush()
        count = len(
            session.execute(
                select(PaperSource.id).where(PaperSource.professor_id == prof.id)
            ).all()
        )
        return serialize_professor(prof, count)


def get_crm_summary() -> dict[str, Any]:
    profs = list_professors()
    by_status: dict[str, int] = {}
    cooldown_count = 0
    followup_due_count = 0
    missing_email_count = 0
    for p in profs:
        st = p["status"]
        by_status[st] = by_status.get(st, 0) + 1
        if p["cooldown_active"]:
            cooldown_count += 1
        if p["followup_due"]:
            followup_due_count += 1
        if not p["email"]:
            missing_email_count += 1
    return {
        "total": len(profs),
        "by_status": by_status,
        "cooldown_active": cooldown_count,
        "followup_due": followup_due_count,
        "missing_email": missing_email_count,
        "professors": profs,
    }
