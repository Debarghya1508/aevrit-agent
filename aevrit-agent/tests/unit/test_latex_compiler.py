"""Unit tests for sandboxed LaTeX compiler, 1-page gate, and Windows file:/// normalization."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import patch

import pytest

from backend.agents.job_hunter.profile_loader import ResumeUploadError, validate_resume_pdf_upload
from backend.agents.prof_outreach.drafter import DraftValidationError, validate_resume_attachment
from backend.documents import latex_compiler as lc
from backend.documents.latex_tailor import DEFAULT_MASTER_RESUME_TEMPLATE
from backend.llm_router.router import LLMResult


def test_normalize_windows_file_uri_with_spaces():
    uri = "file:///C:/Users/test/AEVRIT%20Agent/data/MY_RESUME.pdf"
    norm = lc.normalize_resume_path(uri)
    assert norm is not None
    assert "AEVRIT Agent" in norm
    assert norm.endswith("MY_RESUME.pdf")
    assert "%20" not in norm
    # Must not keep leading slash before drive letter on Windows
    assert not norm.startswith("/C:")


def test_validate_pdf_upload_accepts_windows_file_uri_and_rejects_tex():
    uri_pdf = "file:///C:/Users/test/AEVRIT%20Agent/data/MY_RESUME.pdf"
    resolved, warning = validate_resume_pdf_upload(uri_pdf)
    assert resolved is not None and resolved.endswith("MY_RESUME.pdf")
    assert warning is not None  # file doesn't exist on disk, warns cleanly

    uri_tex = "file:///C:/Users/test/AEVRIT%20Agent/data/master_resume.tex"
    with pytest.raises(ResumeUploadError):
        validate_resume_pdf_upload(uri_tex)
    with pytest.raises(DraftValidationError):
        validate_resume_attachment(uri_tex)


def test_detect_compiler_order_and_override(monkeypatch):
    def fake_which(name):
        return f"/usr/bin/{name}" if name in ("pdflatex", "xelatex") else None

    monkeypatch.setattr(lc.shutil, "which", fake_which)
    cname, exe = lc.detect_latex_compiler(preferred="")
    assert cname == "pdflatex"
    assert exe == "/usr/bin/pdflatex"

    cname2, _ = lc.detect_latex_compiler(preferred="xelatex")
    assert cname2 == "xelatex"


def test_build_compiler_command_enforces_no_shell_escape():
    cmd_pdf = lc.build_compiler_command("pdflatex", "pdflatex", "resume.tex")
    assert "-no-shell-escape" in cmd_pdf
    assert "-interaction=nonstopmode" in cmd_pdf
    assert "resume.tex" in cmd_pdf

    cmd_xe = lc.build_compiler_command("xelatex", "xelatex", "resume.tex")
    assert "-no-shell-escape" in cmd_xe
    assert "-interaction=nonstopmode" in cmd_xe

    cmd_tec = lc.build_compiler_command("tectonic", "tectonic", "resume.tex")
    assert "tectonic" in cmd_tec[0]
    assert "resume.tex" in cmd_tec


def test_tailor_resume_compiler_unavailable_fallback(tmp_path):
    tex_path = tmp_path / "master_resume.tex"
    tex_path.write_text(DEFAULT_MASTER_RESUME_TEMPLATE, encoding="utf-8")

    with patch.object(lc, "detect_latex_compiler", return_value=(None, None)), patch.object(
        lc, "get_runtime_config", return_value={"auto_tailor_resume": True}
    ):
        result = asyncio.run(
            lc.tailor_resume_for_target(
                target_type="job_apply",
                slug="acme_ml",
                target_context="ML intern",
                profile={"profile": {"full_name": "Test"}},
                base_pdf_path="file:///C:/Users/test/AEVRIT%20Agent/data/MY_RESUME.pdf",
                master_tex_path=tex_path,
            )
        )
    assert result["status"] == "compiler_unavailable"
    assert result["using_tailored_pdf"] is False
    assert result["base_pdf_path"].endswith("MY_RESUME.pdf")


def test_tailor_resume_skipped_when_disabled_in_runtime_config(tmp_path):
    tex_path = tmp_path / "master_resume.tex"
    tex_path.write_text(DEFAULT_MASTER_RESUME_TEMPLATE, encoding="utf-8")

    with patch.object(lc, "get_runtime_config", return_value={"auto_tailor_resume": False}):
        result = asyncio.run(
            lc.tailor_resume_for_target(
                target_type="job_apply",
                slug="acme_ml",
                target_context="ML intern",
                profile={},
                base_pdf_path="data/MY_RESUME.pdf",
                master_tex_path=tex_path,
            )
        )
    assert result["status"] == "skipped"
    assert result["using_tailored_pdf"] is False


class _FakeRouter:
    def __init__(self, json_text: str) -> None:
        self.json_text = json_text
        self.calls = 0

    async def complete(self, *args, **kwargs):
        self.calls += 1
        return LLMResult(
            ok=True,
            text=self.json_text,
            provider="openai",
            model="gpt-4o-mini",
        )


def test_tailor_resume_1page_success_and_overflow_max_one_retry(tmp_path):
    tex_path = tmp_path / "master_resume.tex"
    tex_path.write_text(DEFAULT_MASTER_RESUME_TEMPLATE, encoding="utf-8")
    out_dir = tmp_path / "tailored"
    out_dir.mkdir()

    fake_json = (
        '{"summary": "Tailored ML summary.", '
        '"skills_lines": [{"label": "ML", "items": ["PyTorch", "RAG"]}], '
        '"projects": [{"title": "Proj", "subtitle": "Python", "bullets": ["Built X."]}], '
        '"keywords_highlighted": ["PyTorch", "RAG"]}'
    )

    class _FakeSettings:
        resumes_tailored_dir = out_dir
        latex_compiler = "tectonic"
        latex_compile_timeout_seconds = 30

    # Case 1: compiles cleanly to 1 page
    router_ok = _FakeRouter(fake_json)
    with patch.object(lc, "detect_latex_compiler", return_value=("tectonic", "/bin/tectonic")), patch.object(
        lc, "get_runtime_config", return_value={"auto_tailor_resume": True}
    ), patch.object(lc, "get_settings", return_value=_FakeSettings()), patch.object(
        lc,
        "compile_latex_to_pdf",
        return_value=lc.CompileResult(
            ok=True, compiler_used="tectonic", pdf_bytes=b"%PDF-1.4 mock", page_count=1
        ),
    ):
        res = asyncio.run(
            lc.tailor_resume_for_target(
                target_type="job_apply",
                slug="DeepMind ML Intern",
                target_context="PyTorch RAG",
                profile={},
                base_pdf_path="data/MY_RESUME.pdf",
                router=router_ok,  # type: ignore[arg-type]
                master_tex_path=tex_path,
            )
        )
    assert res["status"] == "compiled_1page"
    assert res["using_tailored_pdf"] is True
    assert res["page_count"] == 1
    assert res["pdf_sha256"] and len(res["pdf_sha256"]) == 64
    assert Path(res["pdf_path"]).exists()
    assert router_ok.calls == 1

    # Case 2: persistent 2-page overflow -> exactly 1 condensation retry (2 calls total) then fallback
    router_ov = _FakeRouter(fake_json)
    with patch.object(lc, "detect_latex_compiler", return_value=("tectonic", "/bin/tectonic")), patch.object(
        lc, "get_runtime_config", return_value={"auto_tailor_resume": True}
    ), patch.object(lc, "get_settings", return_value=_FakeSettings()), patch.object(
        lc,
        "compile_latex_to_pdf",
        return_value=lc.CompileResult(
            ok=True, compiler_used="tectonic", pdf_bytes=b"%PDF-1.4 two-pages", page_count=2
        ),
    ):
        res_ov = asyncio.run(
            lc.tailor_resume_for_target(
                target_type="job_apply",
                slug="Overflow Role",
                target_context="PyTorch RAG",
                profile={},
                base_pdf_path="data/MY_RESUME.pdf",
                router=router_ov,  # type: ignore[arg-type]
                master_tex_path=tex_path,
            )
        )
    assert res_ov["status"] == "overflow_fallback"
    assert res_ov["using_tailored_pdf"] is False
    assert res_ov["page_count"] == 2
    assert router_ov.calls == 2  # initial + max 1 condensation retry
