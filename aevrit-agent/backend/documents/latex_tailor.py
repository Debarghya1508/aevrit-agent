"""Marker-based 1-page LaTeX resume tailor with strict security sanitization.

Design invariants:
- Never overwrite an existing user `data/master_resume.tex`.
- Never let the LLM regenerate the LaTeX preamble or unmarked sections.
- LLM returns structured plain-text JSON only (`summary`, `skills_lines`, `projects`,
  `keywords_highlighted`); Python validates, sanitizes, and renders safe LaTeX inside
  the marked comment slots.
- Hard-reject (raise `ValueError`) any dangerous LaTeX primitives before escaping:
  `\\write18`, `\\immediate`, `\\input`, `\\include`, `\\openout`, `\\catcode`,
  `\\verbatiminput`, `\\ShellEscape`.
- Escape ALL plain-text LaTeX metacharacters (`\\`, `{`, `}`, `%`, `&`, `$`, `#`, `_`,
  `~`, `^`) before wrapping in safe structural commands (`\\item`, `\\textbf{...}`).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from backend.core.configuration import get_settings
from backend.llm_router.router import LLMRouter

SLOT_NAMES: tuple[str, ...] = ("summary", "skills", "projects")

MARKERS: dict[str, tuple[str, str]] = {
    "summary": ("% <<JARVIS:SUMMARY_START>>", "% <<JARVIS:SUMMARY_END>>"),
    "skills": ("% <<JARVIS:SKILLS_START>>", "% <<JARVIS:SKILLS_END>>"),
    "projects": ("% <<JARVIS:PROJECTS_START>>", "% <<JARVIS:PROJECTS_END>>"),
}

# Dangerous LaTeX primitives that MUST be hard-rejected (never silently escaped away).
BLOCKED_LATEX_PRIMITIVES: tuple[str, ...] = (
    r"\\write18\b",
    r"\\immediate\b",
    r"\\input\b",
    r"\\include\b",
    r"\\openout\b",
    r"\\catcode\b",
    r"\\verbatiminput\b",
    r"\\ShellEscape\b",
)
_BLOCKED_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (pat, re.compile(pat, flags=re.IGNORECASE)) for pat in BLOCKED_LATEX_PRIMITIVES
]

# Complete plain-text LaTeX metacharacter escaping map.
# Backslash is replaced FIRST (or in a single-pass regex) so replacements are not double-escaped.
_ESCAPE_MAP: dict[str, str] = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "%": r"\%",
    "&": r"\&",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_ESCAPE_RE = re.compile(r"[\\{}%&$#_~^]")

DEFAULT_MASTER_RESUME_TEMPLATE = r"""\documentclass[10pt,letterpaper]{article}
\usepackage[margin=0.55in]{geometry}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage{enumitem}
\usepackage[hidelinks]{hyperref}
\usepackage{titlesec}

\pagestyle{empty}
\setlength{\parindent}{0pt}
\titleformat{\section}{\large\bfseries}{}{0em}{}[\titlerule]
\titlespacing{\section}{0pt}{8pt}{4pt}
\setlist[itemize]{leftmargin=1.2em, itemsep=1pt, topsep=2pt, parsep=0pt}

\begin{document}

\begin{center}
  {\LARGE \textbf{Your Name}}\\
  City, Country \;|\; \href{mailto:you@example.com}{you@example.com} \;|\;
  \href{https://github.com/yourhandle}{github.com/yourhandle} \;|\;
  \href{https://linkedin.com/in/yourhandle}{linkedin.com/in/yourhandle}
\end{center}

\section*{Summary}
% <<JARVIS:SUMMARY_START>>
Computer Science undergraduate focused on machine learning systems, retrieval-augmented generation, and reliable backend engineering.
% <<JARVIS:SUMMARY_END>>

\section*{Education}
\textbf{Your University} \hfill 2024 -- 2028\\
B.Tech in Computer Science and Engineering

\section*{Technical Skills}
% <<JARVIS:SKILLS_START>>
\begin{itemize}
  \item \textbf{Languages:} Python, TypeScript, C++, SQL
  \item \textbf{ML \& AI:} PyTorch, Hugging Face Transformers, RAG, LangGraph, Scikit-learn
  \item \textbf{Systems:} FastAPI, React, SQLite, Docker, Git, Linux
\end{itemize}
% <<JARVIS:SKILLS_END>>

\section*{Selected Projects}
% <<JARVIS:PROJECTS_START>>
\textbf{Local-First AI Agent Platform} \hfill \textit{Python, FastAPI, React}
\begin{itemize}
  \item Built an approval-gated multi-agent orchestration system with SQLite persistence and multi-model routing.
  \item Implemented citation verification, dry-run simulation, and automated testing with pytest.
\end{itemize}
% <<JARVIS:PROJECTS_END>>

\end{document}
"""


def ensure_master_resume_template(path: Path | None = None) -> Path:
    """Create the default marker-based `data/master_resume.tex` ONLY if it does not exist."""
    target = path or get_settings().master_resume_tex_file
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(DEFAULT_MASTER_RESUME_TEMPLATE, encoding="utf-8")
    return target


def assert_no_blocked_primitives(text: str) -> None:
    """Raise `ValueError` if any forbidden LaTeX primitive appears in `text`."""
    if not text:
        return
    for raw_pat, compiled in _BLOCKED_PATTERNS:
        m = compiled.search(text)
        if m:
            raise ValueError(
                f"Blocked unsafe LaTeX primitive detected: '{m.group(0)}' (rule: {raw_pat})"
            )


def sanitize_latex_fragment(text: str) -> str:
    """Hard-reject dangerous LaTeX primitives, then escape all plain-text metacharacters.

    Order matters: primitive detection runs on raw input BEFORE escaping backslashes so
    malicious commands like `\\write18` or `\\input{...}` always raise `ValueError`.
    """
    raw = str(text or "")
    assert_no_blocked_primitives(raw)
    return _ESCAPE_RE.sub(lambda m: _ESCAPE_MAP[m.group(0)], raw)


def extract_marked_slots(tex: str) -> dict[str, str]:
    """Extract editable slot contents between JARVIS comment markers."""
    slots: dict[str, str] = {}
    for name in SLOT_NAMES:
        start_marker, end_marker = MARKERS[name]
        s_idx = tex.find(start_marker)
        e_idx = tex.find(end_marker)
        if s_idx == -1 or e_idx == -1 or e_idx <= s_idx:
            raise ValueError(
                f"Missing or malformed marker pair for slot '{name}' "
                f"({start_marker} ... {end_marker})."
            )
        content_start = s_idx + len(start_marker)
        slots[name] = tex[content_start:e_idx].strip()
    return slots


def replace_marked_slots(tex: str, replacements: dict[str, str]) -> str:
    """Replace ONLY the content inside marked comment slots, keeping preamble & layout intact."""
    updated = tex
    for name, new_content in replacements.items():
        if name not in MARKERS:
            raise ValueError(f"Unknown LaTeX slot: '{name}'")
        start_marker, end_marker = MARKERS[name]
        s_idx = updated.find(start_marker)
        e_idx = updated.find(end_marker)
        if s_idx == -1 or e_idx == -1 or e_idx <= s_idx:
            raise ValueError(f"Missing or malformed marker pair for slot '{name}'.")
        prefix = updated[: s_idx + len(start_marker)]
        suffix = updated[e_idx:]
        clean_body = new_content.strip()
        updated = f"{prefix}\n{clean_body}\n{suffix}"
    return updated


def format_summary_latex(summary: str) -> str:
    """Render sanitized plain-text summary line for the SUMMARY slot."""
    clean = " ".join(sanitize_latex_fragment(summary).split())
    return clean


def format_skills_latex(skills_lines: list[dict[str, Any]]) -> str:
    """Render sanitized plain-text skill categories into safe `itemize` LaTeX."""
    items: list[str] = []
    for entry in skills_lines:
        if not isinstance(entry, dict):
            continue
        label = sanitize_latex_fragment(str(entry.get("label") or "").strip())
        raw_vals = entry.get("items")
        if isinstance(raw_vals, list):
            joined = ", ".join(str(v).strip() for v in raw_vals if str(v).strip())
        else:
            joined = str(raw_vals or "").strip()
        vals = sanitize_latex_fragment(joined)
        if not vals:
            continue
        if label:
            items.append(f"  \\item \\textbf{{{label}:}} {vals}")
        else:
            items.append(f"  \\item {vals}")
    if not items:
        return ""
    return "\\begin{itemize}\n" + "\n".join(items) + "\n\\end{itemize}"


def format_projects_latex(projects: list[dict[str, Any]]) -> str:
    """Render sanitized plain-text projects into safe structured LaTeX."""
    blocks: list[str] = []
    for proj in projects:
        if not isinstance(proj, dict):
            continue
        title = sanitize_latex_fragment(str(proj.get("title") or "").strip())
        subtitle = sanitize_latex_fragment(str(proj.get("subtitle") or "").strip())
        raw_bullets = proj.get("bullets") or []
        bullets = [
            sanitize_latex_fragment(str(b).strip())
            for b in raw_bullets
            if str(b).strip()
        ]
        if not title:
            continue
        header = f"\\textbf{{{title}}}"
        if subtitle:
            header += f" \\hfill \\textit{{{subtitle}}}"
        if bullets:
            bullet_lines = "\n".join(f"  \\item {b}" for b in bullets)
            blocks.append(f"{header}\n\\begin{{itemize}}\n{bullet_lines}\n\\end{{itemize}}")
        else:
            blocks.append(header)
    return "\n\\vspace{3pt}\n".join(blocks)


def _strip_slot_for_diff(text: str) -> str:
    """Convert raw slot content into concise readable text for Before/After diff display."""
    t = re.sub(r"\\begin\{itemize\}|\\end\{itemize\}", "", text or "")
    t = re.sub(r"\\item\s*", "• ", t)
    t = re.sub(r"\\(?:textbf|textit|emph)\{([^}]*)\}", r"\1", t)
    t = re.sub(r"\\hfill", " | ", t)
    t = re.sub(r"\\vspace\{[^}]*\}", "", t)
    lines = [re.sub(r"\s+", " ", line).strip() for line in t.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _parse_tailor_json(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    if text.startswith("{") and text.endswith("}"):
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if m:
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        obj = json.loads(text[start : end + 1])
        if isinstance(obj, dict):
            return obj
    raise ValueError("LLM did not return valid JSON for resume tailoring.")


def _build_tailor_messages(
    *,
    target_type: str,
    target_context: str,
    original_slots: dict[str, str],
    profile: dict[str, Any],
    condense_mode: bool = False,
) -> list[dict[str, str]]:
    condense_note = (
        "\nIMPORTANT: The previous draft exceeded 1 page. Tighten EVERY bullet and the summary "
        "by ~15% (fewer words, keep core technical facts and metrics intact) so it fits cleanly on 1 page."
        if condense_mode
        else ""
    )
    user_info = profile.get("profile") or {}
    skills = profile.get("skills") or {}

    system_msg = (
        "You are JARVIS's truthfulness-guarded resume slot tailor. "
        "Your ONLY job is to reorder, emphasize, and condense facts ALREADY PRESENT in the provided "
        "master resume slots and user profile.\n"
        "STRICT RULES:\n"
        "1. NEVER fabricate employers, degrees, GPAs, publications, metrics, or skills not in the source.\n"
        "2. Return PLAIN TEXT ONLY inside JSON values — NO LaTeX commands (no backslashes, no \\textbf, no \\item).\n"
        "3. Respond with a single JSON object with exact keys:\n"
        '   - "summary": concise 1-2 sentence plain-text summary\n'
        '   - "skills_lines": list of {"label": "Category", "items": ["Skill1", "Skill2"]}\n'
        '   - "projects": list of {"title": "Name", "subtitle": "Tech stack", "bullets": ["plain bullet", ...]}\n'
        '   - "keywords_highlighted": list of matched target keywords emphasized'
        + condense_note
    )
    user_msg = (
        f"Target type: {target_type}\n"
        f"Target context:\n{target_context[:4500]}\n\n"
        f"Candidate profile summary:\n{json.dumps(user_info, indent=2)}\n"
        f"Verified skills:\n{json.dumps(skills, indent=2)}\n\n"
        f"Original SUMMARY slot:\n{original_slots['summary']}\n\n"
        f"Original SKILLS slot:\n{original_slots['skills']}\n\n"
        f"Original PROJECTS slot:\n{original_slots['projects']}"
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def build_tailored_tex(
    master_tex: str,
    structured_slots: dict[str, Any],
) -> tuple[str, list[dict[str, str]], list[str]]:
    """Sanitize structured plain-text slots, inject into marked slots, and compute section diffs.

    Raises `ValueError` if any blocked LaTeX primitive appears in any string.
    """
    original_slots = extract_marked_slots(master_tex)

    summary_raw = str(structured_slots.get("summary") or "").strip()
    skills_raw = structured_slots.get("skills_lines") if isinstance(structured_slots.get("skills_lines"), list) else []
    projects_raw = structured_slots.get("projects") if isinstance(structured_slots.get("projects"), list) else []
    keywords_raw = structured_slots.get("keywords_highlighted") if isinstance(structured_slots.get("keywords_highlighted"), list) else []

    # Validate keywords against blocked primitives too (even though not injected into .tex).
    keywords: list[str] = []
    for kw in keywords_raw:
        k_str = str(kw).strip()
        if not k_str:
            continue
        assert_no_blocked_primitives(k_str)
        keywords.append(k_str)

    replacements: dict[str, str] = {}
    if summary_raw:
        replacements["summary"] = format_summary_latex(summary_raw)
    if skills_raw:
        formatted_skills = format_skills_latex(skills_raw)
        if formatted_skills:
            replacements["skills"] = formatted_skills
    if projects_raw:
        formatted_projects = format_projects_latex(projects_raw)
        if formatted_projects:
            replacements["projects"] = formatted_projects

    tailored_tex = replace_marked_slots(master_tex, replacements)

    section_diffs: list[dict[str, str]] = []
    for name in SLOT_NAMES:
        before_txt = _strip_slot_for_diff(original_slots[name])
        after_txt = _strip_slot_for_diff(replacements.get(name, original_slots[name]))
        if after_txt != before_txt:
            section_diffs.append(
                {
                    "section": name,
                    "before": before_txt,
                    "after": after_txt,
                }
            )

    return tailored_tex, section_diffs, keywords


async def generate_tailored_tex_via_llm(
    *,
    master_tex: str,
    target_type: str,
    target_context: str,
    profile: dict[str, Any],
    router: LLMRouter | None = None,
    condense_mode: bool = False,
) -> tuple[str, list[dict[str, str]], list[str], str]:
    """Call `LLMRouter` (`resume_tailor`) and produce sanitized tailored LaTeX + diffs.

    Returns `(tailored_tex, section_diffs, keywords_highlighted, model_used)`.
    """
    original_slots = extract_marked_slots(master_tex)
    messages = _build_tailor_messages(
        target_type=target_type,
        target_context=target_context,
        original_slots=original_slots,
        profile=profile,
        condense_mode=condense_mode,
    )
    llm = router or LLMRouter()
    resp = await llm.complete(
        "resume_tailor",
        messages,
        temperature=0.2,
        max_tokens=1400,
        response_json=True,
    )
    if not resp.ok:
        raise RuntimeError(resp.error or "LLM resume_tailor call failed.")
    parsed = _parse_tailor_json(resp.text)
    tailored_tex, diffs, keywords = build_tailored_tex(master_tex, parsed)
    model_used = f"{resp.provider}:{resp.model}"
    return tailored_tex, diffs, keywords, model_used
