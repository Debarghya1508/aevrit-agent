"""Duplicate detection — canonical URL + company/role normalization (A12)."""
import hashlib
import re
from datetime import datetime
from urllib.parse import urlparse, parse_qs, unquote

TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
                   "gclid", "fbclid", "ref", "source", "gh_src", "trk", "mkt_tok"}

FILLER_WORDS = {"the", "a", "an", "for", "at", "in", "with", "and", "of", "new", "our", "your"}


def unwrap_redirect(url: str) -> str:
    """Unwrap Google-safe redirects to the real target for canonical keys."""
    if "google.com/url" in url:
        try:
            qs = parse_qs(urlparse(url).query)
            if "q" in qs:
                return unquote(qs["q"][0])
        except Exception:
            pass
    return url


def canonical_url(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlparse(unwrap_redirect(url))
    host = parsed.netloc.lower().removeprefix("www.")
    path = parsed.path.rstrip("/")
    kept = sorted((k, v[0]) for k, v in parse_qs(parsed.query, keep_blank_values=True).items()
                  if k.lower() not in TRACKING_PARAMS)
    qs = "&".join(f"{k}={v}" for k, v in kept)
    return f"{host}{path}?{qs}" if qs else f"{host}{path}"


def normalize_company(company: str | None) -> str:
    if not company:
        return ""
    c = company.lower().strip()
    c = re.sub(r"\b(inc|llc|ltd|limited|corp|corporation|company|co|pvt|private|labs?)\b\.?", "", c)
    return re.sub(r"[^a-z0-9]+", "", c)


def normalize_title(title: str) -> str:
    t = (title or "").lower()
    t = re.sub(r"[^\w\s]", " ", t)
    t = " ".join(w for w in t.split() if w not in FILLER_WORDS)
    return re.sub(r"\s+", " ", t).strip()


def compute_dedup_key(title: str, company: str | None,
                      discovered_at: datetime | None = None,
                      url: str | None = None) -> str:
    """Canonical URL dominates; otherwise normalized company+title within ISO week."""
    cu = canonical_url(url)
    if cu:
        return "u:" + hashlib.sha1(cu.encode("utf-8")).hexdigest()
    week = discovered_at.strftime("%G-W%V") if discovered_at else ""
    norm = f"{normalize_company(company)}|{normalize_title(title)}|{week}"
    return "t:" + hashlib.sha1(norm.encode("utf-8")).hexdigest()


def similarity_title(a: str, b: str) -> float:
    """Token Jaccard similarity on normalized titles (cheap semantic-ish check)."""
    ta, tb = set(normalize_title(a).split()), set(normalize_title(b).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def is_same_opportunity(a_title: str, a_company: str | None, a_url: str | None,
                        b_title: str, b_company: str | None, b_url: str | None) -> bool:
    au, bu = canonical_url(a_url), canonical_url(b_url)
    if au and bu:
        return au == bu
    return similarity_title(a_title, b_title) >= 0.85 and normalize_company(a_company) == normalize_company(b_company)
