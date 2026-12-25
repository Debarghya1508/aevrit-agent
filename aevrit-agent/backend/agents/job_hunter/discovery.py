"""Structured job discovery via public ATS APIs, RSS/Atom feeds, and Playwright fallback.

Safety invariants:
- No hardcoded company lists in code: all boards/feeds come from `data/user_profile.yaml`
  or explicit request arguments.
- Strictly NO logged-in LinkedIn cookie scraping (LinkedIn URLs are rejected in Playwright fallback).
- Normalizes URLs and enforces `check_duplicate_job_url(...)` against `Opportunity`,
  `JobApplicationRun`, and active `Approval` rows before saving.
"""
from __future__ import annotations

import hashlib
import html
import re
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select

from backend.agents.job_hunter.profile_loader import get_job_hunter_config, load_user_profile
from backend.approvals.guards import GuardViolationError, check_duplicate_job_url, normalize_url
from backend.database.models import Opportunity
from backend.database.session import session_scope

DEFAULT_TIMEOUT = 20.0
USER_AGENT = "AEVRIT-JobHunter/1.0 (local-first; public ATS API client)"


def _strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", html.unescape(raw))
    return re.sub(r"\s+", " ", text).strip()


def _make_dedup_key(url: str, source: str, ext_id: str | None = None) -> str:
    norm = normalize_url(url)
    basis = norm or f"{source}:{ext_id or ''}"
    digest = hashlib.sha256(basis.encode("utf-8")).hexdigest()[:24]
    return f"job:{source}:{digest}"


def _matches_filters(
    title: str,
    location: str | None,
    *,
    target_roles: list[str],
    preferred_locations: list[str],
    remote_ok: bool,
) -> bool:
    """Apply optional role/location filters from `user_profile.yaml`."""
    title_l = (title or "").lower()
    if target_roles:
        # Match if any keyword chunk from any target role appears in title
        matched_role = False
        for role in target_roles:
            role_l = role.lower()
            if role_l in title_l:
                matched_role = True
                break
            tokens = [t for t in re.split(r"[\s/,&-]+", role_l) if len(t) >= 3 and t not in {"the", "and", "for"}]
            if tokens and sum(1 for t in tokens if t in title_l) >= min(2, len(tokens)):
                matched_role = True
                break
        if not matched_role:
            return False

    if preferred_locations:
        loc_l = (location or "").lower()
        if not loc_l:
            return True
        if remote_ok and "remote" in loc_l:
            return True
        if not any(pref.lower() in loc_l for pref in preferred_locations):
            return False
    return True


def parse_greenhouse_jobs(board_token: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse Greenhouse public boards API response."""
    jobs: list[dict[str, Any]] = []
    for item in data.get("jobs") or []:
        url = str(item.get("absolute_url") or "").strip()
        title = str(item.get("title") or "").strip()
        if not url or not title:
            continue
        loc_obj = item.get("location")
        location = loc_obj.get("name") if isinstance(loc_obj, dict) else (str(loc_obj) if loc_obj else None)
        desc = _strip_html(item.get("content"))
        jobs.append(
            {
                "source": "greenhouse",
                "ats_type": "greenhouse",
                "source_ref": str(item.get("id") or ""),
                "company": board_token,
                "title": title,
                "location": location,
                "remote": bool(location and "remote" in location.lower()),
                "description": desc,
                "application_url": normalize_url(url),
            }
        )
    return jobs


def parse_lever_jobs(company: str, data: Any) -> list[dict[str, Any]]:
    """Parse Lever public postings API response (JSON list)."""
    if not isinstance(data, list):
        return []
    jobs: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        url = str(item.get("hostedUrl") or item.get("applyUrl") or "").strip()
        title = str(item.get("text") or "").strip()
        if not url or not title:
            continue
        cats = item.get("categories") if isinstance(item.get("categories"), dict) else {}
        location = cats.get("location") or None
        desc = _strip_html(item.get("descriptionPlain") or item.get("description"))
        jobs.append(
            {
                "source": "lever",
                "ats_type": "lever",
                "source_ref": str(item.get("id") or ""),
                "company": company,
                "title": title,
                "location": str(location) if location else None,
                "remote": bool(location and "remote" in str(location).lower()),
                "description": desc,
                "application_url": normalize_url(url),
            }
        )
    return jobs


def parse_ashby_jobs(company: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse Ashby public posting API response."""
    jobs: list[dict[str, Any]] = []
    for item in data.get("jobs") or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("jobUrl") or item.get("applyUrl") or "").strip()
        title = str(item.get("title") or "").strip()
        if not url or not title:
            continue
        location = item.get("location") or None
        is_remote = item.get("isRemote")
        if is_remote is None and location:
            is_remote = "remote" in str(location).lower()
        desc = _strip_html(item.get("descriptionPlain") or item.get("descriptionHtml"))
        jobs.append(
            {
                "source": "ashby",
                "ats_type": "ashby",
                "source_ref": str(item.get("id") or ""),
                "company": company,
                "title": title,
                "location": str(location) if location else None,
                "remote": bool(is_remote) if is_remote is not None else None,
                "description": desc,
                "application_url": normalize_url(url),
            }
        )
    return jobs


def parse_rss_or_atom(xml_text: str, feed_url: str = "") -> list[dict[str, Any]]:
    """Parse RSS 2.0 or Atom XML feed using Python stdlib `xml.etree.ElementTree`."""
    jobs: list[dict[str, Any]] = []
    root = ET.fromstring(xml_text)

    # RSS 2.0 <channel><item>
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = _strip_html(item.findtext("description"))
        guid = (item.findtext("guid") or link).strip()
        if not title or not link:
            continue
        jobs.append(
            {
                "source": "rss",
                "ats_type": "rss",
                "source_ref": guid,
                "company": urlsplit(feed_url).netloc or None,
                "title": title,
                "location": None,
                "remote": "remote" in f"{title} {desc}".lower(),
                "description": desc,
                "application_url": normalize_url(link),
            }
        )

    # Atom <entry>
    atom_ns = "{http://www.w3.org/2005/Atom}"
    for entry in root.findall(f".//{atom_ns}entry"):
        title = (entry.findtext(f"{atom_ns}title") or "").strip()
        link_el = entry.find(f"{atom_ns}link")
        link = (link_el.attrib.get("href") if link_el is not None else "") or ""
        link = link.strip()
        desc = _strip_html(entry.findtext(f"{atom_ns}summary") or entry.findtext(f"{atom_ns}content"))
        entry_id = (entry.findtext(f"{atom_ns}id") or link).strip()
        if not title or not link:
            continue
        jobs.append(
            {
                "source": "rss",
                "ats_type": "rss",
                "source_ref": entry_id,
                "company": urlsplit(feed_url).netloc or None,
                "title": title,
                "location": None,
                "remote": "remote" in f"{title} {desc}".lower(),
                "description": desc,
                "application_url": normalize_url(link),
            }
        )
    return jobs


async def fetch_greenhouse_board(client: httpx.AsyncClient, board_token: str) -> list[dict[str, Any]]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true"
    resp = await client.get(url, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    return parse_greenhouse_jobs(board_token, resp.json())


async def fetch_lever_board(client: httpx.AsyncClient, company: str) -> list[dict[str, Any]]:
    url = f"https://api.lever.co/v0/postings/{company}?mode=json"
    resp = await client.get(url, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    return parse_lever_jobs(company, resp.json())


async def fetch_ashby_board(client: httpx.AsyncClient, company: str) -> list[dict[str, Any]]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{company}"
    resp = await client.get(url, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    return parse_ashby_jobs(company, resp.json())


async def fetch_rss_feed(client: httpx.AsyncClient, feed_url: str) -> list[dict[str, Any]]:
    resp = await client.get(feed_url, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    return parse_rss_or_atom(resp.text, feed_url=feed_url)


async def fetch_public_career_page_playwright(page_url: str, *, timeout_ms: int = 15000) -> list[dict[str, Any]]:
    """Playwright fallback for public career pages with Docker sandbox & prompt-injection sanitization.

    Strictly forbids LinkedIn scraping (logged-in or cookie-based).
    """
    from backend.agents.job_hunter.sandbox_runner import (
        SandboxUnavailableError,
        detect_docker_sandbox_status,
        run_playwright_in_sandbox,
        sanitize_untrusted_web_text,
    )
    from backend.core.runtime_config import get_runtime_config

    host = urlsplit(page_url).netloc.lower()
    if "linkedin.com" in host:
        raise ValueError("Refusing to scrape LinkedIn via Playwright fallback (policy invariant).")

    sandbox_mode = str(get_runtime_config().get("playwright_sandbox_mode") or "auto")
    links: list[dict[str, Any]] = []
    used_sandbox = False

    if sandbox_mode in {"auto", "docker_required"}:
        st = detect_docker_sandbox_status()
        if st.get("available"):
            res = await run_playwright_in_sandbox(
                {"action": "discover", "url": page_url, "timeout_ms": timeout_ms}
            )
            links = list(res.get("links") or [])
            used_sandbox = True
        elif sandbox_mode == "docker_required":
            raise SandboxUnavailableError(
                f"playwright_sandbox_mode=docker_required but Docker sandbox unavailable ({st.get('reason')})."
            )

    if not used_sandbox:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(user_agent=USER_AGENT)
            page = await context.new_page()
            page.set_default_timeout(timeout_ms)
            try:
                await page.goto(page_url, wait_until="domcontentloaded")
                links = await page.eval_on_selector_all(
                    "a[href]",
                    "els => els.map(e => ({text: (e.innerText || '').trim(), href: e.href}))",
                )
            finally:
                await context.close()
                await browser.close()

    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in links or []:
        href = normalize_url(str(item.get("href") or ""))
        text = sanitize_untrusted_web_text(str(item.get("text") or ""), max_chars=240)
        if not href or not text or len(text) < 4 or href in seen:
            continue
        if any(k in href.lower() for k in ("/job", "/jobs/", "/careers/", "/positions/", "/opening", "/role")):
            seen.add(href)
            jobs.append(
                {
                    "source": "generic",
                    "ats_type": "generic",
                    "source_ref": href,
                    "company": host,
                    "title": text[:240],
                    "location": None,
                    "remote": "remote" in text.lower(),
                    "description": "",
                    "application_url": href,
                    "sandbox_used": used_sandbox,
                    "sandbox_mode": sandbox_mode,
                }
            )
    return jobs


def save_discovered_opportunities(raw_jobs: list[dict[str, Any]]) -> dict[str, Any]:
    """Deduplicate against `Opportunity`, `JobApplicationRun`, and active `Approval` rows, then persist."""
    stored: list[dict[str, Any]] = []
    duplicates_skipped = 0

    with session_scope() as session:
        existing_urls = {
            normalize_url(u)
            for (u,) in session.execute(select(Opportunity.application_url)).all()
            if u
        }
        existing_keys = {
            k for (k,) in session.execute(select(Opportunity.dedup_key)).all() if k
        }

    for job in raw_jobs:
        app_url = normalize_url(str(job.get("application_url") or ""))
        if not app_url:
            continue

        dedup_key = _make_dedup_key(app_url, str(job.get("source") or "generic"), job.get("source_ref"))
        if app_url in existing_urls or dedup_key in existing_keys:
            duplicates_skipped += 1
            continue

        try:
            check_duplicate_job_url(app_url)
        except GuardViolationError:
            duplicates_skipped += 1
            continue

        with session_scope() as session:
            opp = Opportunity(
                dedup_key=dedup_key,
                company=job.get("company"),
                title=str(job.get("title") or "Untitled Role")[:255],
                description=job.get("description") or "",
                location=job.get("location"),
                remote=job.get("remote"),
                application_url=app_url,
                source=str(job.get("ats_type") or job.get("source") or "generic")[:64],
                source_ref=str(job.get("source_ref") or "")[:255] or None,
            )
            session.add(opp)
            session.flush()
            opp_id = opp.id

        existing_urls.add(app_url)
        existing_keys.add(dedup_key)
        stored.append(
            {
                "id": opp_id,
                "company": job.get("company"),
                "title": job.get("title"),
                "location": job.get("location"),
                "source": job.get("ats_type") or job.get("source"),
                "application_url": app_url,
            }
        )

    return {
        "discovered": len(raw_jobs),
        "stored": len(stored),
        "duplicates_skipped": duplicates_skipped,
        "opportunities": stored,
    }


async def discover_jobs(
    *,
    greenhouse_boards: list[str] | None = None,
    lever_boards: list[str] | None = None,
    ashby_boards: list[str] | None = None,
    rss_feeds: list[str] | None = None,
    career_pages: list[str] | None = None,
    apply_profile_filters: bool = True,
    timeout_s: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Run structured discovery from `data/user_profile.yaml` (or explicit overrides)."""
    cfg = get_job_hunter_config(load_user_profile())
    gh_list = greenhouse_boards if greenhouse_boards is not None else cfg["ats_boards"]["greenhouse"]
    lv_list = lever_boards if lever_boards is not None else cfg["ats_boards"]["lever"]
    ab_list = ashby_boards if ashby_boards is not None else cfg["ats_boards"]["ashby"]
    rss_list = rss_feeds if rss_feeds is not None else cfg["rss_feeds"]
    page_list = career_pages if career_pages is not None else cfg["career_pages"]

    collected: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    async with httpx.AsyncClient(timeout=timeout_s, follow_redirects=True) as client:
        for token in gh_list:
            try:
                collected.extend(await fetch_greenhouse_board(client, token))
            except Exception as exc:
                errors.append({"source": f"greenhouse:{token}", "error": str(exc)})
        for company in lv_list:
            try:
                collected.extend(await fetch_lever_board(client, company))
            except Exception as exc:
                errors.append({"source": f"lever:{company}", "error": str(exc)})
        for company in ab_list:
            try:
                collected.extend(await fetch_ashby_board(client, company))
            except Exception as exc:
                errors.append({"source": f"ashby:{company}", "error": str(exc)})
        for feed_url in rss_list:
            try:
                collected.extend(await fetch_rss_feed(client, feed_url))
            except Exception as exc:
                errors.append({"source": f"rss:{feed_url}", "error": str(exc)})

    for page_url in page_list:
        try:
            collected.extend(await fetch_public_career_page_playwright(page_url))
        except Exception as exc:
            errors.append({"source": f"playwright:{page_url}", "error": str(exc)})

    if apply_profile_filters and (cfg["target_roles"] or cfg["preferred_locations"]):
        filtered = [
            j
            for j in collected
            if _matches_filters(
                str(j.get("title") or ""),
                j.get("location"),
                target_roles=cfg["target_roles"],
                preferred_locations=cfg["preferred_locations"],
                remote_ok=cfg["remote_ok"],
            )
        ]
    else:
        filtered = collected

    result = save_discovered_opportunities(filtered)
    result["total_fetched"] = len(collected)
    result["filtered_out"] = len(collected) - len(filtered)
    result["errors"] = errors
    result["configured_sources"] = {
        "greenhouse": len(gh_list),
        "lever": len(lv_list),
        "ashby": len(ab_list),
        "rss": len(rss_list),
        "career_pages": len(page_list),
    }
    return result
