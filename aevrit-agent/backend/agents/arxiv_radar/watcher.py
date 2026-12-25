"""Fresh arXiv Preprint Watcher querying the HTTPS arXiv Atom XML API.

Safety & hygiene:
- Always uses HTTPS `https://export.arxiv.org/api/query` with a polite `User-Agent`.
- Canonicalizes arXiv IDs by stripping `vN` suffixes for deduplication while storing exact `version`.
- Normalizes all `published_at` / `now` timestamps to timezone-aware UTC (safely handles naive SQLite datetimes).
- Never overwrites `data/user_profile.yaml`.
"""
from __future__ import annotations

import asyncio
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import select

from backend.agents.job_hunter.profile_loader import load_user_profile
from backend.database.models import ArxivPreprint
from backend.database.session import session_scope

logger = logging.getLogger(__name__)

ARXIV_API_URL = "https://export.arxiv.org/api/query"
USER_AGENT = "AEVRIT-JARVIS-ResearchRadar/1.0 (local-research-assistant; polite-access)"

_ARXIV_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
}

DEFAULT_RADAR_CONFIG: dict[str, Any] = {
    "categories": ["cs.AI", "cs.LG", "cs.CL", "cs.CV"],
    "keywords": [],
    "lookback_hours": 48,
    "min_radar_score": 70,
    "max_pdfs_to_index": 10,
    "max_results_per_query": 25,
}


def to_utc(dt: datetime | None) -> datetime | None:
    """Normalize any datetime (naive or aware) to timezone-aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_iso_utc(raw: str | None) -> datetime | None:
    if not raw or not str(raw).strip():
        return None
    text = str(raw).strip().replace("Z", "+00:00")
    try:
        return to_utc(datetime.fromisoformat(text))
    except ValueError:
        return None


def canonicalize_arxiv_id(raw_id_or_url: str) -> tuple[str, str]:
    """Extract `(canonical_id, version)` from an arXiv ID or abs/pdf URL.

    Examples:
        "http://arxiv.org/abs/2501.12345v2" -> ("2501.12345", "v2")
        "2501.12345" -> ("2501.12345", "v1")
        "hep-th/9901001v3" -> ("hep-th/9901001", "v3")
    """
    text = (raw_id_or_url or "").strip()
    text = re.sub(r"^https?://(?:export\.)?arxiv\.org/(?:abs|pdf)/", "", text)
    text = re.sub(r"\.pdf$", "", text, flags=re.IGNORECASE)
    text = text.strip("/")
    m = re.match(r"^(.*?)(v\d+)$", text)
    if m and m.group(1):
        return m.group(1), m.group(2)
    return text, "v1"


def load_radar_config(profile: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read `research_radar` config from `data/user_profile.yaml` with safe defaults."""
    prof = profile if profile is not None else load_user_profile()
    raw = prof.get("research_radar") if isinstance(prof.get("research_radar"), dict) else {}

    categories = [str(c).strip() for c in (raw.get("categories") or DEFAULT_RADAR_CONFIG["categories"]) if str(c).strip()]
    keywords = [str(k).strip() for k in (raw.get("keywords") or []) if str(k).strip()]
    if not keywords:
        # Derive lightweight fallback keywords from user profile skills/interests without modifying YAML.
        skills = prof.get("skills") if isinstance(prof.get("skills"), dict) else {}
        derived: list[str] = []
        for grp in ("ml_ai", "research", "interests"):
            vals = skills.get(grp) or (prof.get("profile") or {}).get(grp) or []
            if isinstance(vals, list):
                derived.extend(str(v).strip() for v in vals if str(v).strip())
        keywords = derived[:8]

    return {
        "categories": categories or list(DEFAULT_RADAR_CONFIG["categories"]),
        "keywords": keywords,
        "lookback_hours": max(1, min(int(raw.get("lookback_hours") or 48), 720)),
        "min_radar_score": max(0, min(int(raw.get("min_radar_score") if raw.get("min_radar_score") is not None else 70), 100)),
        "max_pdfs_to_index": max(1, min(int(raw.get("max_pdfs_to_index") or 10), 50)),
        "max_results_per_query": max(1, min(int(raw.get("max_results_per_query") or 25), 100)),
    }


def _build_arxiv_search_query(categories: list[str], keywords: list[str] | None = None) -> str:
    cat_clause = " OR ".join(f"cat:{c}" for c in categories if c)
    clean_kw = [re.sub(r'["\']+', "", k).strip() for k in (keywords or []) if k and k.strip()]
    if clean_kw:
        kw_clause = " OR ".join(f'all:"{k}"' if " " in k else f"all:{k}" for k in clean_kw[:6])
        if cat_clause:
            return f"({cat_clause}) AND ({kw_clause})"
        return f"({kw_clause})"
    return f"({cat_clause})" if cat_clause else "cat:cs.AI"


def parse_arxiv_atom_feed(xml_text: str) -> list[dict[str, Any]]:
    """Parse arXiv Atom XML into normalized preprint dictionaries retaining `raw_xml`."""
    if not xml_text or not xml_text.strip():
        return []
    root = ET.fromstring(xml_text)
    entries: list[dict[str, Any]] = []

    for entry in root.findall("atom:entry", _ARXIV_NS):
        raw_id = (entry.findtext("atom:id", default="", namespaces=_ARXIV_NS) or "").strip()
        if not raw_id:
            continue
        canonical_id, version = canonicalize_arxiv_id(raw_id)
        if not canonical_id:
            continue

        title_raw = entry.findtext("atom:title", default="", namespaces=_ARXIV_NS) or ""
        title = re.sub(r"\s+", " ", title_raw).strip()
        abstract_raw = entry.findtext("atom:summary", default="", namespaces=_ARXIV_NS) or ""
        abstract = re.sub(r"\s+", " ", abstract_raw).strip()

        authors: list[str] = []
        for author_el in entry.findall("atom:author", _ARXIV_NS):
            name = (author_el.findtext("atom:name", default="", namespaces=_ARXIV_NS) or "").strip()
            if name:
                authors.append(name)

        categories: list[str] = []
        for cat_el in entry.findall("atom:category", _ARXIV_NS):
            term = (cat_el.attrib.get("term") or "").strip()
            if term and term not in categories:
                categories.append(term)

        published_raw = (entry.findtext("atom:published", default="", namespaces=_ARXIV_NS) or "").strip()
        updated_raw = (entry.findtext("atom:updated", default="", namespaces=_ARXIV_NS) or "").strip()
        published_at = _parse_iso_utc(published_raw) or _parse_iso_utc(updated_raw)

        abs_url = f"https://arxiv.org/abs/{canonical_id}{version}"
        pdf_url = f"https://arxiv.org/pdf/{canonical_id}{version}.pdf"
        for link_el in entry.findall("atom:link", _ARXIV_NS):
            href = (link_el.attrib.get("href") or "").strip()
            rel = (link_el.attrib.get("rel") or "").strip()
            ltype = (link_el.attrib.get("type") or "").strip()
            if not href:
                continue
            if ltype == "application/pdf" or link_el.attrib.get("title") == "pdf":
                pdf_url = href.replace("http://", "https://", 1)
            elif rel == "alternate":
                abs_url = href.replace("http://", "https://", 1)

        entry_xml = ET.tostring(entry, encoding="unicode")
        entries.append({
            "arxiv_id": canonical_id,
            "version": version,
            "title": title,
            "authors": authors,
            "categories": categories,
            "abstract": abstract,
            "pdf_url": pdf_url,
            "abs_url": abs_url,
            "published_at": published_at,
            "raw_xml": entry_xml,
        })

    return entries


def _version_num(version: str | None) -> int:
    m = re.match(r"^v(\d+)$", (version or "").strip())
    return int(m.group(1)) if m else 1


def upsert_preprints(entries: list[dict[str, Any]]) -> list[int]:
    """Upsert parsed entries deduplicated by canonical `arxiv_id`; return list of DB IDs."""
    ids: list[int] = []
    with session_scope() as session:
        for item in entries:
            cid = str(item["arxiv_id"]).strip()
            if not cid:
                continue
            existing = session.execute(
                select(ArxivPreprint).where(ArxivPreprint.arxiv_id == cid)
            ).scalar_one_or_none()
            pub_utc = to_utc(item.get("published_at"))

            if existing is None:
                row = ArxivPreprint(
                    arxiv_id=cid,
                    version=str(item.get("version") or "v1"),
                    title=str(item.get("title") or "")[:1024],
                    authors=list(item.get("authors") or []),
                    categories=list(item.get("categories") or []),
                    abstract=str(item.get("abstract") or ""),
                    pdf_url=item.get("pdf_url"),
                    abs_url=item.get("abs_url"),
                    published_at=pub_utc,
                    raw_xml=str(item.get("raw_xml") or ""),
                )
                session.add(row)
                session.flush()
                ids.append(row.id)
            else:
                # Update metadata if a newer version arrived; preserve score/PDF/outreach if unchanged.
                incoming_ver = str(item.get("version") or "v1")
                if _version_num(incoming_ver) > _version_num(existing.version):
                    existing.version = incoming_ver
                    existing.title = str(item.get("title") or existing.title)[:1024]
                    existing.authors = list(item.get("authors") or existing.authors or [])
                    existing.categories = list(item.get("categories") or existing.categories or [])
                    existing.abstract = str(item.get("abstract") or existing.abstract)
                    existing.pdf_url = item.get("pdf_url") or existing.pdf_url
                    existing.abs_url = item.get("abs_url") or existing.abs_url
                    existing.raw_xml = str(item.get("raw_xml") or existing.raw_xml)
                    if pub_utc is not None:
                        existing.published_at = pub_utc
                    # Clear indexed_at so the newer version can be re-indexed cleanly on next pass.
                    existing.indexed_at = None
                ids.append(existing.id)
    return ids


async def fetch_recent_preprints(
    *,
    lookback_hours: int | None = None,
    categories: list[str] | None = None,
    keywords: list[str] | None = None,
    max_results: int | None = None,
    now: datetime | None = None,
    http_client: httpx.AsyncClient | None = None,
    polite_delay_seconds: float = 0.0,
) -> dict[str, Any]:
    """Query HTTPS arXiv Atom API, apply UTC lookback filter, and persist deduplicated preprints."""
    cfg = load_radar_config()
    eff_hours = int(lookback_hours if lookback_hours is not None else cfg["lookback_hours"])
    eff_cats = list(categories if categories is not None else cfg["categories"])
    eff_kw = list(keywords if keywords is not None else cfg["keywords"])
    eff_max = int(max_results if max_results is not None else cfg["max_results_per_query"])

    now_utc = to_utc(now) or datetime.now(timezone.utc)
    cutoff_utc = now_utc - timedelta(hours=eff_hours)

    search_query = _build_arxiv_search_query(eff_cats, eff_kw)
    params = {
        "search_query": search_query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "start": 0,
        "max_results": eff_max,
    }
    headers = {"User-Agent": USER_AGENT}

    if polite_delay_seconds > 0:
        await asyncio.sleep(polite_delay_seconds)

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=30.0, follow_redirects=True)
    try:
        resp = await client.get(ARXIV_API_URL, params=params, headers=headers)
        resp.raise_for_status()
        xml_text = resp.text
    finally:
        if owns_client:
            await client.aclose()

    parsed = parse_arxiv_atom_feed(xml_text)
    recent: list[dict[str, Any]] = []
    filtered_old = 0
    for entry in parsed:
        pub_utc = to_utc(entry.get("published_at"))
        if pub_utc is not None and pub_utc < cutoff_utc:
            filtered_old += 1
            continue
        recent.append(entry)

    preprint_ids = upsert_preprints(recent)
    return {
        "ok": True,
        "query": search_query,
        "fetched_total": len(parsed),
        "within_lookback": len(recent),
        "filtered_older": filtered_old,
        "preprint_ids": preprint_ids,
        "lookback_hours": eff_hours,
        "cutoff_utc": cutoff_utc.isoformat(),
    }
