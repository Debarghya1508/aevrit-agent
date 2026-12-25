"""Opportunity discovery from permitted sources (A10) — Gmail alerts, public feeds & manual JDs."""
import html
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from backend.career.dedup import compute_dedup_key, is_same_opportunity
from backend.database.models import Application, Opportunity
from backend.database.session import session_scope

TITLE_PATTERNS = [
    r"(?:internship|intern(?:ship)?\s+(?:opening|position|role)|research intern)[^\n:;]{0,120}",
    r"(?:job|position|opening|opportunity|vacancy)[^\n:;]{0,120}",
    r"[^\n:;]{0,80}(?:is hiring|are hiring|we're hiring|recruiting)[^\n:;]{0,80}",
]
NOISE_PATTERNS = [
    r"weekly digest", r"newsletter", r"job alert digest \(\d+\)", r"\d+\s+new jobs?",
]

KNOWN_SKILL_PATTERNS = [
    ("Python", r"\bpython\b"),
    ("PyTorch", r"\bpytorch\b"),
    ("TensorFlow", r"\btensorflow\b"),
    ("LLMs", r"\bllms?\b|large language models?"),
    ("NLP", r"\bnlp\b|natural language processing"),
    ("Computer Vision", r"\bcomputer vision\b|\bopencv\b"),
    ("RAG", r"\brag\b|retrieval[- ]augmented generation"),
    ("Agentic AI", r"\bagentic ai\b|\bai agents?\b|\blanggraph\b|\blangchain\b"),
    ("Machine Learning", r"\bmachine learning\b"),
    ("Deep Learning", r"\bdeep learning\b"),
    ("Data Science", r"\bdata science\b"),
    ("Transformers", r"\btransformers?\b|hugging\s?face"),
    ("SQL", r"\bsql\b|postgresql|sqlite"),
    ("FastAPI", r"\bfastapi\b"),
    ("Docker", r"\bdocker\b"),
]

# Permitted public non-restricted JSON career boards (Greenhouse public APIs; no scraping/auth bypass)
DEFAULT_PUBLIC_FEEDS = [
    {"label": "Anthropic (Public Greenhouse)", "url": "https://boards-api.greenhouse.io/v1/boards/anthropic/jobs", "kind": "greenhouse"},
    {"label": "Scale AI (Public Greenhouse)", "url": "https://boards-api.greenhouse.io/v1/boards/scaleai/jobs", "kind": "greenhouse"},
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
        cleaned = re.sub(
            r"\b(careers?|jobs?|hr|talent|recruit\w*|team|noreply|no-reply|at)\b",
            "", display, flags=re.IGNORECASE,
        ).strip(" -|,")
        if 1 < len(cleaned) <= 120:
            return cleaned
    m = re.search(r"@([\w\-]+)\.", from_addr)
    if m and m.group(1).lower() not in {"gmail", "googlemail", "outlook", "yahoo", "hotmail", "linkedin"}:
        return m.group(1).capitalize()
    return None


def extract_skills_from_text(text: str | None) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    for label, pat in KNOWN_SKILL_PATTERNS:
        if re.search(pat, text, flags=re.IGNORECASE):
            found.append(label)
    return found


def extract_url_from_text(text: str | None) -> str | None:
    if not text:
        return None
    m = re.search(r"https?://[^\s<>'\"()]+", text)
    return m.group(0).rstrip(".,;") if m else None


def serialize_opportunity(o: Opportunity, app: Application | None = None) -> dict[str, Any]:
    return {
        "id": o.id,
        "title": o.title,
        "company": o.company,
        "description": o.description,
        "required_skills": o.required_skills or [],
        "preferred_skills": o.preferred_skills or [],
        "eligibility": o.eligibility,
        "eligibility_confirmed": bool(o.eligibility_confirmed),
        "location": o.location,
        "remote": o.remote,
        "duration": o.duration,
        "stipend": o.stipend,
        "deadline": o.deadline.isoformat() if o.deadline else None,
        "application_url": o.application_url,
        "source": o.source,
        "source_ref": o.source_ref,
        "discovered_at": o.discovered_at.isoformat() if o.discovered_at else None,
        "application_status": app.status if app else "discovered",
        "application_notes": app.notes if app else None,
        "follow_up_at": app.follow_up_at.isoformat() if (app and app.follow_up_at) else None,
    }


def _find_existing_duplicate(session, key: str, title: str, company: str | None,
                             url: str | None) -> Opportunity | None:
    exact = session.execute(select(Opportunity).where(Opportunity.dedup_key == key)).scalar_one_or_none()
    if exact is not None:
        return exact
    recent = session.execute(select(Opportunity).order_by(Opportunity.discovered_at.desc()).limit(250)).scalars().all()
    for o in recent:
        if is_same_opportunity(o.title, o.company, o.application_url, title, company, url):
            return o
    return None


def _store_candidates(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    stored: list[int] = []
    duplicates = 0
    with session_scope() as session:
        for c in candidates:
            title = c["title"][:250]
            company = c.get("company")
            url = c.get("application_url")
            discovered_at = c.get("discovered_at") or datetime.now(timezone.utc)
            key = compute_dedup_key(title, company, discovered_at, url)
            if _find_existing_duplicate(session, key, title, company, url):
                duplicates += 1
                continue
            desc = c.get("description") or ""
            req_skills = c.get("required_skills") or extract_skills_from_text(f"{title} {desc}")
            opp = Opportunity(
                dedup_key=key,
                title=title,
                company=company,
                description=desc,
                required_skills=req_skills,
                eligibility=c.get("eligibility"),
                eligibility_confirmed=bool(c.get("eligibility_confirmed", False)),
                location=c.get("location"),
                remote=c.get("remote"),
                deadline=c.get("deadline"),
                application_url=url,
                source=c["source"],
                source_ref=c.get("source_ref"),
                discovered_at=discovered_at,
            )
            session.add(opp)
            session.flush()
            stored.append(opp.id)
    return {"discovered": len(candidates), "stored": len(stored), "duplicates_skipped": duplicates, "stored_ids": stored}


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
            text = f"{m.subject or ''} {m.snippet or ''}"
            candidates.append({
                "title": title,
                "company": _extract_company(m.from_addr),
                "description": m.snippet or "",
                "application_url": extract_url_from_text(m.snippet),
                "remote": True if "remote" in text.lower() else None,
                "source": "gmail",
                "source_ref": m.id,
                "discovered_at": m.internal_date or datetime.now(timezone.utc),
            })

    summary = _store_candidates(candidates)
    return {"ok": True, **summary}


def _strip_html(raw: str) -> str:
    unescaped = html.unescape(raw or "")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescaped)).strip()


def _parse_public_feed_payload(raw_bytes: bytes, feed_url: str, label: str) -> list[dict[str, Any]]:
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    items: list[dict[str, Any]] = []
    ai_filter = re.compile(r"\b(ai|ml|machine learning|llm|nlp|vision|research|intern|data science|agent)\b", re.I)

    if text.startswith("{") or text.startswith("["):
        data = json.loads(text)
        jobs = data.get("jobs", []) if isinstance(data, dict) else data
        company = label.split("(")[0].strip() if label else None
        for j in jobs[:60]:
            title = str(j.get("title") or "").strip()
            if not title or not ai_filter.search(title):
                continue
            loc = (j.get("location") or {}).get("name") if isinstance(j.get("location"), dict) else j.get("location")
            desc = _strip_html(j.get("content") or j.get("description") or "")[:1500]
            items.append({
                "title": title,
                "company": company or j.get("company"),
                "description": desc,
                "location": loc,
                "remote": True if loc and "remote" in str(loc).lower() else None,
                "application_url": j.get("absolute_url") or j.get("url"),
                "source": "public_feed",
                "source_ref": feed_url,
            })
        return items

    # RSS / Atom XML feed
    root = ET.fromstring(text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entries = root.findall(".//item") or root.findall(".//atom:entry", ns)
    for entry in entries[:40]:
        title_el = entry.find("title") if entry.find("title") is not None else entry.find("atom:title", ns)
        link_el = entry.find("link") if entry.find("link") is not None else entry.find("atom:link", ns)
        desc_el = (
            entry.find("description")
            or entry.find("summary")
            or entry.find("atom:summary", ns)
            or entry.find("atom:content", ns)
        )
        title = _strip_html(title_el.text if title_el is not None and title_el.text else "")
        if not title or not ai_filter.search(title):
            continue
        url = None
        if link_el is not None:
            url = link_el.attrib.get("href") or (link_el.text.strip() if link_el.text else None)
        desc = _strip_html(desc_el.text if desc_el is not None and desc_el.text else "")[:1500]
        items.append({
            "title": title,
            "company": label,
            "description": desc,
            "remote": True if "remote" in f"{title} {desc}".lower() else None,
            "application_url": url,
            "source": "public_feed",
            "source_ref": feed_url,
        })
    return items


def discover_from_public_feeds(feeds: list[dict[str, str]] | None = None,
                               timeout_seconds: int = 8) -> dict[str, Any]:
    """Fetch permitted public JSON/RSS/Atom career feeds (never scrapes restricted pages)."""
    targets = feeds or DEFAULT_PUBLIC_FEEDS
    candidates: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    checked: list[str] = []
    for f in targets:
        url = f["url"]
        label = f.get("label") or url
        if "linkedin.com" in url.lower():
            errors.append({"url": url, "error": "Restricted LinkedIn scraping is prohibited"})
            continue
        checked.append(label)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AEVRIT-Career/1.0 (+local)"})
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                raw = resp.read(2 * 1024 * 1024)
            candidates.extend(_parse_public_feed_payload(raw, url, label))
        except Exception as exc:
            errors.append({"url": url, "error": str(exc)})

    summary = _store_candidates(candidates)
    return {"ok": True, "sources_checked": checked, "errors": errors, **summary}


def add_manual_opportunity(
    title: str,
    company: str | None = None,
    url: str | None = None,
    description: str | None = None,
    deadline: datetime | None = None,
    location: str | None = None,
    remote: bool | None = None,
    eligibility: str | None = None,
    eligibility_confirmed: bool = False,
    required_skills: list[str] | None = None,
    source: str = "manual",
) -> dict[str, Any]:
    """User-provided listing or explicit synthetic fixture (always permitted)."""
    clean_url = url or extract_url_from_text(description)
    key = compute_dedup_key(title, company, None, clean_url)
    with session_scope() as session:
        existing = _find_existing_duplicate(session, key, title, company, clean_url)
        if existing:
            return {"ok": True, "duplicate": True, "opportunity_id": existing.id}
        extracted_skills = required_skills if required_skills is not None else extract_skills_from_text(
            f"{title} {description or ''}"
        )
        inferred_remote = remote if remote is not None else (
            True if "remote" in f"{location or ''} {description or ''}".lower() else None
        )
        opp = Opportunity(
            dedup_key=key,
            title=title[:250],
            company=company,
            description=description,
            required_skills=extracted_skills,
            eligibility=eligibility,
            eligibility_confirmed=eligibility_confirmed,
            location=location,
            remote=inferred_remote,
            deadline=deadline,
            application_url=clean_url,
            source=source,
        )
        session.add(opp)
        session.flush()
        return {"ok": True, "duplicate": False, "opportunity_id": opp.id}


def get_opportunity(id: int) -> dict[str, Any] | None:
    with session_scope() as session:
        opp = session.get(Opportunity, id)
        if opp is None:
            return None
        app = session.execute(
            select(Application).where(Application.opportunity_id == opp.id)
        ).scalar_one_or_none()
        return serialize_opportunity(opp, app)


def list_opportunities(limit: int = 100, source: str | None = None,
                       status: str | None = None) -> list[dict[str, Any]]:
    with session_scope() as session:
        stmt = (
            select(Opportunity, Application)
            .outerjoin(Application, Application.opportunity_id == Opportunity.id)
            .order_by(Opportunity.discovered_at.desc())
            .limit(limit)
        )
        if source:
            stmt = stmt.where(Opportunity.source == source)
        else:
            # Explicitly requested demos remain inspectable; ordinary discovery is real-only.
            stmt = stmt.where(Opportunity.source != "synthetic_fixture")
        if status:
            if status == "discovered":
                stmt = stmt.where((Application.status == "discovered") | (Application.id.is_(None)))
            else:
                stmt = stmt.where(Application.status == status)
        return [serialize_opportunity(o, a) for o, a in session.execute(stmt)]


DEFAULT_XRAY_SITES = [
    "linkedin.com/jobs",
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
    "indeed.com",
    "glassdoor.com",
    "workday.com",
]


def build_google_xray_query(
    role: str,
    location: str | None = None,
    remote_only: bool = False,
    site: str = "linkedin.com/jobs",
    skills: list[str] | None = None,
) -> str:
    """Build a safe Google X-Ray search query using the site: operator."""
    clean_role = role.strip().replace('"', "")
    clean_site = re.sub(r"^https?://", "", site.strip()).strip("/")
    parts = [f"site:{clean_site}", f'intitle:"{clean_role}"']
    if location and location.strip():
        clean_loc = location.strip().replace('"', "")
        parts.append(f'"{clean_loc}"')
    if remote_only:
        parts.append('("remote" OR "work from home" OR "wfh")')
    if skills:
        clean_skills = [f'"{s.strip().replace(chr(34), "")}"' for s in skills if s and s.strip()]
        if clean_skills:
            parts.append(f'({" OR ".join(clean_skills)})')
    parts.append('("job" OR "position" OR "opening" OR "career" OR "hiring" OR "intern")')
    parts.append('-("login" OR "signup" OR "register" OR "privacy" OR "terms")')
    return " ".join(parts)


def discover_from_google_xray(
    role: str,
    location: str | None = None,
    remote_only: bool = False,
    sites: list[str] | None = None,
    skills: list[str] | None = None,
    max_results_per_site: int = 10,
) -> dict[str, Any]:
    """Generate Google X-Ray queries and optionally execute them via the official Google Custom Search JSON API.

    Never scrapes Google HTML or attempts to bypass CAPTCHAs/anti-bot gates.
    """
    clean_role = role.strip()
    if not clean_role:
        return {
            "ok": False,
            "mode": "query_builder",
            "cse_configured": False,
            "error": "Role is required.",
            "queries": [],
            "discovered": 0,
            "stored": 0,
            "duplicates_skipped": 0,
            "stored_ids": [],
            "errors": [],
        }

    target_sites = [s.strip() for s in (sites or DEFAULT_XRAY_SITES) if s and s.strip()]
    if not target_sites:
        target_sites = list(DEFAULT_XRAY_SITES)

    queries: list[dict[str, str]] = []
    for site in target_sites:
        q = build_google_xray_query(
            role=clean_role,
            location=location,
            remote_only=remote_only,
            site=site,
            skills=skills,
        )
        queries.append({
            "site": site,
            "query": q,
            "google_url": f"https://www.google.com/search?q={urllib.parse.quote_plus(q)}",
        })

    api_key = os.environ.get("GOOGLE_CSE_API_KEY", "").strip()
    cse_cx = os.environ.get("GOOGLE_CSE_CX", "").strip()
    cse_configured = bool(api_key and cse_cx)

    if not cse_configured:
        return {
            "ok": True,
            "mode": "query_builder",
            "cse_configured": False,
            "note": (
                "Generated ready-to-use Google X-Ray queries. Set GOOGLE_CSE_API_KEY and "
                "GOOGLE_CSE_CX to fetch results automatically via the official Google Custom Search JSON API "
                "(HTML scraping is intentionally disabled)."
            ),
            "queries": queries,
            "discovered": 0,
            "stored": 0,
            "duplicates_skipped": 0,
            "stored_ids": [],
            "errors": [],
        }

    num = max(1, min(int(max_results_per_site or 10), 10))
    discovered = 0
    stored = 0
    duplicates_skipped = 0
    stored_ids: list[int] = []
    errors: list[dict[str, str]] = []

    for item in queries:
        params = urllib.parse.urlencode({
            "key": api_key,
            "cx": cse_cx,
            "q": item["query"],
            "num": num,
        })
        url = f"https://www.googleapis.com/customsearch/v1?{params}"
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception as e:
            errors.append({"site": item["site"], "error": str(e)[:200]})
            continue

        for result in payload.get("items") or []:
            title = html.unescape(str(result.get("title") or "")).strip()
            link = str(result.get("link") or "").strip()
            snippet = html.unescape(str(result.get("snippet") or "")).strip()
            if not title or not link:
                continue
            discovered += 1
            saved = store_manual_opportunity(
                title=title,
                company=item["site"].split(".")[0].capitalize(),
                url=link,
                description=snippet,
                location=location,
                remote=True if remote_only else None,
                source="google_xray",
            )
            if saved.get("duplicate"):
                duplicates_skipped += 1
            elif saved.get("opportunity_id"):
                stored += 1
                stored_ids.append(int(saved["opportunity_id"]))

    return {
        "ok": True,
        "mode": "google_cse_api",
        "cse_configured": True,
        "queries": queries,
        "discovered": discovered,
        "stored": stored,
        "duplicates_skipped": duplicates_skipped,
        "stored_ids": stored_ids,
        "errors": errors,
    }
