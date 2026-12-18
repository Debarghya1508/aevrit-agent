"""Authorized read-only Browser Intelligence with domain policies, SSRF protection, and prompt-injection defense."""
import ipaddress
import re
import socket
import uuid
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select

from backend.database.models import BrowserActionLog, BrowserTask
from backend.database.session import session_scope
from backend.memory.store import sanitize_memory_text

DEFAULT_ALLOWED_DOMAINS = [
    "arxiv.org",
    "export.arxiv.org",
    "api.github.com",
    "github.com",
    "huggingface.co",
    "pypi.org",
    "en.wikipedia.org",
    "docs.python.org",
    "fastapi.tiangolo.com",
    "react.dev",
    "nousresearch.com",
    "example.com",
]

BLOCKED_DOMAINS = {
    "linkedin.com",
    "www.linkedin.com",
    "accounts.google.com",
    "mail.google.com",
    "instagram.com",
    "www.instagram.com",
    "web.whatsapp.com",
    "checkout.stripe.com",
    "www.paypal.com",
}

_CAPTCHA_MARKERS = (
    "verify you are human",
    "cf-turnstile",
    "g-recaptcha",
    "hcaptcha",
    "captcha-delivery",
)


class _SafeTextExtractor(HTMLParser):
    """Extract title, headings, and visible text while ignoring script/style/form inputs."""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_title = False
        self.title = ""
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "svg", "template"):
            self._skip_depth += 1
        elif t == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "svg", "template") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        cleaned = re.sub(r"\s+", " ", data).strip()
        if not cleaned:
            return
        if self._in_title and not self.title:
            self.title = cleaned[:200]
        else:
            self.chunks.append(cleaned)


def _is_private_or_loopback_host(host: str) -> bool:
    h = (host or "").lower().strip("[]")
    if h in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
    except ValueError:
        pass
    try:
        resolved = socket.gethostbyname(h)
        ip = ipaddress.ip_address(resolved)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
    except Exception:
        return False


def check_url_policy(url: str, allowed_domains: list[str] | None = None, allow_ssrf_check: bool = True) -> tuple[bool, str, str]:
    """Validate URL against scheme, SSRF, blocked-domain, and allowlist policies.

    Returns (allowed, domain, reason).
    """
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https"):
        return False, "", f"Unsupported URL scheme '{parsed.scheme}'; only http/https allowed"

    domain = (parsed.hostname or "").lower()
    if not domain:
        return False, "", "Missing hostname"

    if domain in BLOCKED_DOMAINS or any(domain.endswith("." + b) for b in BLOCKED_DOMAINS):
        return False, domain, f"Domain '{domain}' is blocked by privacy/ToS policy (auth/social/payment restricted)"

    if allow_ssrf_check and _is_private_or_loopback_host(domain):
        return False, domain, f"Blocked private/loopback host '{domain}' (SSRF protection)"

    allowlist = [d.lower() for d in (allowed_domains or DEFAULT_ALLOWED_DOMAINS)]
    if not any(domain == a or domain.endswith("." + a) for a in allowlist):
        return False, domain, f"Domain '{domain}' is not in the authorized allowlist"

    return True, domain, "Allowed by read-only domain policy"


def _extract_structured(url: str, content_type: str, body: str) -> dict[str, Any]:
    low = body.lower()
    if any(m in low for m in _CAPTCHA_MARKERS):
        raise PermissionError("Anti-bot / CAPTCHA gate detected; AEVRIT will never bypass bot checks.")

    ct = (content_type or "").lower()
    if "json" in ct:
        import json

        data = json.loads(body)
        if isinstance(data, dict):
            summary = sanitize_memory_text(
                str({k: data[k] for k in list(data.keys())[:8]})
            )[:900]
            title = str(data.get("name") or data.get("full_name") or data.get("title") or url)[:200]
        else:
            summary = sanitize_memory_text(str(data))[:900]
            title = url
        return {"title": title, "excerpt": summary, "format": "json"}

    parser = _SafeTextExtractor()
    parser.feed(body[:150_000])
    joined = sanitize_memory_text(" ".join(parser.chunks))
    return {
        "title": sanitize_memory_text(parser.title or url)[:200],
        "excerpt": joined[:1200],
        "format": "html_or_xml",
    }


def _serialize_log(l: BrowserActionLog) -> dict[str, Any]:
    return {
        "id": l.id,
        "task_id": l.task_id,
        "url": l.url,
        "domain": l.domain,
        "action_type": l.action_type,
        "status": l.status,
        "http_status": l.http_status,
        "reason": l.reason,
        "created_at": l.created_at.isoformat() if l.created_at else None,
    }


def _serialize_task(t: BrowserTask, logs: list[BrowserActionLog] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": t.id,
        "objective": t.objective,
        "authorized": bool(t.authorized),
        "mode": t.mode,
        "allowed_domains": t.allowed_domains or [],
        "status": t.status,
        "visited_sources": t.visited_sources or [],
        "extracted_evidence": t.extracted_evidence or [],
        "report_markdown": t.report_markdown,
        "required_decisions": t.required_decisions or [],
        "error": t.error,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "finished_at": t.finished_at.isoformat() if t.finished_at else None,
    }
    if logs is not None:
        out["action_logs"] = [_serialize_log(l) for l in logs]
    return out


def run_browser_task(
    objective: str,
    urls: list[str],
    authorized: bool = False,
    allowed_domains: list[str] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Execute an authorized read-only browser research task with isolated session & audit logging."""
    clean_obj = (objective or "").strip()
    if not clean_obj:
        raise ValueError("Browser task objective cannot be empty")
    if not urls:
        raise ValueError("At least one target URL is required")

    task_id = uuid.uuid4().hex
    effective_allow = allowed_domains or list(DEFAULT_ALLOWED_DOMAINS)

    with session_scope() as session:
        task = BrowserTask(
            id=task_id,
            objective=clean_obj,
            authorized=bool(authorized),
            mode="read_only",
            allowed_domains=effective_allow,
            status="running" if authorized else "blocked",
            required_decisions=(
                [] if authorized else ["Explicit user authorization is required before fetching external URLs."]
            ),
            error=None if authorized else "Authorization required",
            finished_at=None if authorized else datetime.now(timezone.utc),
        )
        session.add(task)
        session.flush()
        if not authorized:
            for u in urls[:6]:
                parsed = urlparse(u)
                session.add(
                    BrowserActionLog(
                        task_id=task_id,
                        url=u[:1024],
                        domain=(parsed.hostname or "").lower(),
                        action_type="policy_blocked",
                        status="blocked",
                        reason="User authorization not granted",
                    )
                )
            session.flush()
            logs = session.execute(select(BrowserActionLog).where(BrowserActionLog.task_id == task_id)).scalars().all()
            return _serialize_task(task, logs)

    visited: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    decisions: list[str] = []

    # Isolated stateless client: no shared cookies, no credential headers, no binary downloads
    with httpx.Client(
        timeout=15.0,
        follow_redirects=False,
        cookies=httpx.Cookies(),
        transport=transport,
        headers={"User-Agent": "AEVRIT-Research-Bot/2.0 (read-only; local-first)"},
    ) as client:
        for idx, raw_url in enumerate(urls[:6], start=1):
            allowed, domain, reason = check_url_policy(
                raw_url,
                allowed_domains=effective_allow,
                allow_ssrf_check=(transport is None),
            )
            if not allowed:
                decisions.append(f"Blocked {raw_url}: {reason}")
                with session_scope() as session:
                    session.add(
                        BrowserActionLog(
                            task_id=task_id,
                            url=raw_url[:1024],
                            domain=domain,
                            action_type="policy_blocked",
                            status="blocked",
                            reason=reason,
                        )
                    )
                continue

            try:
                resp = client.get(raw_url)
                ct = resp.headers.get("content-type", "")
                if any(b in ct.lower() for b in ("application/octet-stream", "application/zip", "application/x-msdownload")):
                    raise PermissionError(f"Blocked binary download content-type: {ct}")

                extracted = _extract_structured(raw_url, ct, resp.text)
                visited.append({"ref": idx, "url": raw_url, "domain": domain, "http_status": resp.status_code})
                evidence.append({
                    "ref": idx,
                    "url": raw_url,
                    "title": extracted["title"],
                    "format": extracted["format"],
                    "untrusted_excerpt": f"<UNTRUSTED_WEBPAGE_DATA>\n{extracted['excerpt']}\n</UNTRUSTED_WEBPAGE_DATA>",
                    "excerpt_preview": extracted["excerpt"][:400],
                })
                with session_scope() as session:
                    session.add(
                        BrowserActionLog(
                            task_id=task_id,
                            url=raw_url[:1024],
                            domain=domain,
                            action_type="extract_structured",
                            status="allowed",
                            http_status=resp.status_code,
                            reason="Extracted read-only structured text",
                        )
                    )
            except Exception as exc:
                decisions.append(f"Fetch/extract halted for {raw_url}: {exc}")
                with session_scope() as session:
                    session.add(
                        BrowserActionLog(
                            task_id=task_id,
                            url=raw_url[:1024],
                            domain=domain,
                            action_type="fetch_public",
                            status="blocked" if isinstance(exc, PermissionError) else "error",
                            reason=str(exc),
                        )
                    )

    report_lines = [f"# Browser Research Report: {clean_obj}", ""]
    if evidence:
        for ev in evidence:
            report_lines.append(f"## [Source {ev['ref']}] {ev['title']}")
            report_lines.append(f"- URL: {ev['url']}")
            report_lines.append(f"- Excerpt: {ev['excerpt_preview']}")
            report_lines.append("")
    else:
        report_lines.append("No permitted sources yielded extractable evidence.")

    final_status = "completed" if evidence else ("blocked" if decisions else "failed")

    with session_scope() as session:
        task = session.get(BrowserTask, task_id)
        assert task is not None
        task.status = final_status
        task.visited_sources = visited
        task.extracted_evidence = evidence
        task.report_markdown = "\n".join(report_lines)
        task.required_decisions = decisions
        task.finished_at = datetime.now(timezone.utc)
        session.flush()
        logs = session.execute(
            select(BrowserActionLog).where(BrowserActionLog.task_id == task_id).order_by(BrowserActionLog.id.asc())
        ).scalars().all()
        return _serialize_task(task, logs)


def list_tasks(limit: int = 20) -> list[dict[str, Any]]:
    with session_scope() as session:
        tasks = session.execute(
            select(BrowserTask).order_by(BrowserTask.created_at.desc()).limit(limit)
        ).scalars().all()
        out: list[dict[str, Any]] = []
        for t in tasks:
            logs = session.execute(
                select(BrowserActionLog).where(BrowserActionLog.task_id == t.id).order_by(BrowserActionLog.id.asc())
            ).scalars().all()
            out.append(_serialize_task(t, logs))
        return out
