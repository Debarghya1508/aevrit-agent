"""Unit tests for marker-based LaTeX resume tailoring and strict security sanitization."""
from __future__ import annotations

import pytest

from backend.documents.latex_tailor import (
    DEFAULT_MASTER_RESUME_TEMPLATE,
    build_tailored_tex,
    ensure_master_resume_template,
    extract_marked_slots,
    replace_marked_slots,
    sanitize_latex_fragment,
)


def test_ensure_template_creates_only_if_missing(tmp_path):
    tex_path = tmp_path / "master_resume.tex"
    created = ensure_master_resume_template(tex_path)
    assert created == tex_path
    assert tex_path.exists()
    content = tex_path.read_text(encoding="utf-8")
    assert "% <<JARVIS:SUMMARY_START>>" in content
    assert "% <<JARVIS:SKILLS_START>>" in content
    assert "% <<JARVIS:PROJECTS_START>>" in content

    # Never overwrite an existing user master_resume.tex
    custom = "% CUSTOM USER RESUME\n" + DEFAULT_MASTER_RESUME_TEMPLATE
    tex_path.write_text(custom, encoding="utf-8")
    ensure_master_resume_template(tex_path)
    assert tex_path.read_text(encoding="utf-8").startswith("% CUSTOM USER RESUME")


def test_replace_marked_slots_preserves_preamble_verbatim():
    preamble = DEFAULT_MASTER_RESUME_TEMPLATE.split("% <<JARVIS:SUMMARY_START>>")[0]
    slots = extract_marked_slots(DEFAULT_MASTER_RESUME_TEMPLATE)
    assert set(slots.keys()) == {"summary", "skills", "projects"}

    updated = replace_marked_slots(
        DEFAULT_MASTER_RESUME_TEMPLATE,
        {"summary": "Tailored ML summary line."},
    )
    assert updated.split("% <<JARVIS:SUMMARY_START>>")[0] == preamble
    assert "Tailored ML summary line." in updated


@pytest.mark.parametrize(
    "payload",
    [
        r"Run \write18{calc.exe}",
        r"\immediate\write18{whoami}",
        r"See \input{/etc/passwd}",
        r"Include \include{secrets}",
        r"Open \openout\myfile=pwned.txt",
        r"Change \catcode`\@=0",
        r"Dump \verbatiminput{/etc/shadow}",
        r"Exec \ShellEscape{id}",
    ],
)
def test_sanitize_hard_rejects_blocked_primitives(payload):
    with pytest.raises(ValueError, match="Blocked unsafe LaTeX primitive"):
        sanitize_latex_fragment(payload)


def test_sanitize_escapes_all_plain_text_metacharacters():
    raw = r"C:\path {a} 50% R&D $10 #1 foo_bar ~1 x^2"
    escaped = sanitize_latex_fragment(raw)
    assert r"\textbackslash{}" in escaped
    assert r"\{" in escaped and r"\}" in escaped
    assert r"\%" in escaped
    assert r"\&" in escaped
    assert r"\$" in escaped
    assert r"\#" in escaped
    assert r"\_" in escaped
    assert r"\textasciitilde{}" in escaped
    assert r"\textasciicircum{}" in escaped
    # Ensure raw unescaped backslash sequence wasn't double-escaped
    assert r"\textbackslash\{\}" not in escaped


def test_build_tailored_tex_produces_diffs_and_keywords():
    structured = {
        "summary": "ML engineer building RAG & agent systems (95% accuracy).",
        "skills_lines": [
            {"label": "AI & ML", "items": ["PyTorch", "LangGraph", "RAG"]},
        ],
        "projects": [
            {
                "title": "JARVIS_Agent",
                "subtitle": "Python, FastAPI",
                "bullets": ["Built approval_gate with $0 cloud cost."],
            }
        ],
        "keywords_highlighted": ["RAG", "LangGraph", "PyTorch"],
    }
    tailored_tex, diffs, keywords = build_tailored_tex(DEFAULT_MASTER_RESUME_TEMPLATE, structured)
    assert r"RAG \& agent systems (95\% accuracy)." in tailored_tex
    assert r"JARVIS\_Agent" in tailored_tex
    assert r"\$0 cloud cost." in tailored_tex
    assert keywords == ["RAG", "LangGraph", "PyTorch"]
    assert {d["section"] for d in diffs} == {"summary", "skills", "projects"}


def test_build_tailored_tex_rejects_blocked_primitive_in_keywords():
    with pytest.raises(ValueError, match="Blocked unsafe LaTeX primitive"):
        build_tailored_tex(
            DEFAULT_MASTER_RESUME_TEMPLATE,
            {
                "summary": "Safe summary",
                "keywords_highlighted": [r"\input{/etc/passwd}"],
            },
        )
