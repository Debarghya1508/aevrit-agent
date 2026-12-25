"""Profile & resume loader for the Job Hunter agent.

- Loads `data/user_profile.yaml` (target roles, locations, ATS boards, RSS feeds, min_match_score).
- Extracts resume text from `.pdf` (via `pypdf`) or `.tex` strictly for scoring/matching.
- Hard-rejects `.tex` files in `validate_resume_pdf_upload(...)` so raw LaTeX source is
  never uploaded to a job application form.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from backend.core.configuration import BASE_DIR, get_settings


class ResumeUploadError(ValueError):
    """Raised when an invalid resume file (e.g. raw `.tex`) is provided for upload."""


def load_user_profile(path: Path | None = None) -> dict[str, Any]:
    """Load `data/user_profile.yaml` as a dict, returning `{}` if missing."""
    profile_path = path or get_settings().user_profile_file
    if not profile_path.exists():
        return {}
    data = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def get_job_hunter_config(profile: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return normalized `job_hunter` configuration with safe defaults."""
    data = profile if profile is not None else load_user_profile()
    jh = data.get("job_hunter") if isinstance(data.get("job_hunter"), dict) else {}
    ats = jh.get("ats_boards") if isinstance(jh.get("ats_boards"), dict) else {}

    # Support `min_match_score` (preferred) and legacy `min_fit_score`; default 70.
    raw_min = jh.get("min_match_score", jh.get("min_fit_score", 70))
    try:
        min_score = float(raw_min)
    except (TypeError, ValueError):
        min_score = 70.0

    return {
        "target_roles": [str(r).strip() for r in (jh.get("target_roles") or []) if str(r).strip()],
        "preferred_locations": [str(loc).strip() for loc in (jh.get("preferred_locations") or []) if str(loc).strip()],
        "remote_ok": bool(jh.get("remote_ok", True)),
        "min_match_score": min_score,
        "ats_boards": {
            "greenhouse": [str(x).strip() for x in (ats.get("greenhouse") or []) if str(x).strip()],
            "lever": [str(x).strip() for x in (ats.get("lever") or []) if str(x).strip()],
            "ashby": [str(x).strip() for x in (ats.get("ashby") or []) if str(x).strip()],
        },
        "rss_feeds": [str(u).strip() for u in (jh.get("rss_feeds") or []) if str(u).strip()],
        "career_pages": [str(u).strip() for u in (jh.get("career_pages") or []) if str(u).strip()],
    }


def _strip_latex(tex: str) -> str:
    """Convert LaTeX source to readable plain text strictly for matching/scoring."""
    # Remove comments
    cleaned = re.sub(r"(?<!\\)%.*$", "", tex, flags=re.MULTILINE)
    # Remove common preamble/document commands
    cleaned = re.sub(r"\\(documentclass|usepackage|geometry|pagestyle|hypersetup|setlength|definecolor|renewcommand|newcommand)(\[[^\]]*\])?\{[^}]*\}", " ", cleaned)
    cleaned = re.sub(r"\\begin\{[^}]*\}(\[[^\]]*\])?|\\end\{[^}]*\}", " ", cleaned)
    # Unwrap common formatting commands keeping inner text
    for _ in range(3):
        cleaned = re.sub(r"\\(?:textbf|textit|emph|underline|href\{[^}]*\}|section\*?|subsection\*?|item|small|large|Large|scshape)\{([^}]*)\}", r" \1 ", cleaned)
    # Remove remaining control sequences
    cleaned = re.sub(r"\\[a-zA-Z@]+\*?", " ", cleaned)
    cleaned = cleaned.replace("{", " ").replace("}", " ").replace("~", " ").replace("&", " ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def extract_resume_text(resume_path: str | Path | None = None) -> tuple[str, str | None]:
    """Extract resume text for scoring from `.pdf` (via `pypdf`) or `.tex`.

    Returns `(text, source_path_str)`. Never used for uploading raw `.tex`.
    """
    if resume_path is None:
        profile = load_user_profile()
        resume_cfg = profile.get("resume") if isinstance(profile.get("resume"), dict) else {}
        candidates = [
            resume_cfg.get("master_pdf_path"),
            resume_cfg.get("master_tex_path"),
        ]
    else:
        candidates = [str(resume_path)]

    for raw in candidates:
        if not raw:
            continue
        from backend.documents.latex_compiler import normalize_resume_path

        norm_raw = normalize_resume_path(str(raw))
        if not norm_raw:
            continue
        p = Path(norm_raw)
        if not p.is_absolute():
            p = BASE_DIR / p
        if not p.exists() or not p.is_file():
            continue
        suffix = p.suffix.lower()
        if suffix == ".pdf":
            try:
                from pypdf import PdfReader

                reader = PdfReader(str(p))
                pages = [page.extract_text() or "" for page in reader.pages]
                text = "\n".join(pages).strip()
                if text:
                    return text, str(p)
            except Exception:
                continue
        elif suffix == ".tex":
            text = _strip_latex(p.read_text(encoding="utf-8", errors="replace"))
            if text:
                return text, str(p)
    return "", None


def resolve_resume_pdf_path(profile: dict[str, Any] | None = None, override_path: str | None = None) -> str | None:
    """Return configured `resume_pdf_path` (from override or `data/user_profile.yaml`)."""
    if override_path:
        return override_path.strip()
    data = profile if profile is not None else load_user_profile()
    resume_cfg = data.get("resume") if isinstance(data.get("resume"), dict) else {}
    raw = resume_cfg.get("master_pdf_path")
    return str(raw).strip() if raw else None


def validate_resume_pdf_upload(raw_path: str | None) -> tuple[str | None, str | None]:
    """Validate that a resume upload path is a compiled `.pdf` (never `.tex`).

    Normalizes Windows/POSIX `file:///` URIs cleanly before checking extension & existence.
    Returns `(resolved_path_or_none, warning_or_none)`.
    Raises `ResumeUploadError` if a `.tex` or non-`.pdf` file is supplied.
    """
    if not raw_path or not str(raw_path).strip():
        return None, "No resume_pdf_path configured in data/user_profile.yaml."

    from backend.documents.latex_compiler import normalize_resume_path

    norm_raw = normalize_resume_path(str(raw_path).strip())
    if not norm_raw:
        return None, "No resume_pdf_path configured in data/user_profile.yaml."

    p = Path(norm_raw)
    if not p.is_absolute():
        p = BASE_DIR / p

    suffix = p.suffix.lower()
    if suffix == ".tex":
        raise ResumeUploadError(
            "Refusing to upload raw '.tex' source file to a job application. "
            "Compile your LaTeX resume to a '.pdf' first and set resume.master_pdf_path."
        )
    if suffix != ".pdf":
        raise ResumeUploadError(
            f"Unsupported resume upload extension '{suffix or '<none>'}'. Only '.pdf' files may be uploaded."
        )

    if not p.exists() or not p.is_file():
        return str(p), f"Compiled resume PDF not found at {p}. Compile it before live submission."

    return str(p), None
