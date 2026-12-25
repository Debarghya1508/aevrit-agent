"""Sandboxed LaTeX compiler with strict 1-page gate and Windows `file:///` normalization.

Safety & reliability invariants:
- Never enable shell escape. `pdflatex` / `xelatex` ALWAYS receive `-no-shell-escape` and
  `-interaction=nonstopmode`.
- Always compile inside an isolated temporary directory with `cwd=tmpdir` (safe for Windows paths
  containing spaces) and a hard subprocess timeout (default 30s).
- Enforce strict 1-page output via `pypdf.PdfReader`:
  - If `page_count > 1`, perform at most 1 condensation retry (~15% tighter bullets).
  - If still `> 1` page (or if no compiler binary is installed), fail gracefully and fall back
    to the verified base `resume_pdf_path` from `data/user_profile.yaml`.
- Never attach or return a raw `.tex` file as the resume upload/attachment path.
- Normalize Windows `file:///` URIs (e.g. `file:///C:/Users/.../AEVRIT%20Agent/.../MY_RESUME.pdf`)
  cleanly using `urllib.request.url2pathname(urllib.parse.unquote(parsed.path))`.
"""
from __future__ import annotations

import hashlib
import logging
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from backend.core.configuration import BASE_DIR, get_settings
from backend.core.runtime_config import get_runtime_config
from backend.documents.latex_tailor import (
    ensure_master_resume_template,
    generate_tailored_tex_via_llm,
)
from backend.llm_router.router import LLMRouter

logger = logging.getLogger(__name__)

COMPILER_ORDER: tuple[str, ...] = ("tectonic", "pdflatex", "xelatex")


@dataclass
class CompileResult:
    ok: bool
    compiler_used: str = "none"
    pdf_bytes: bytes | None = None
    page_count: int | None = None
    error: str | None = None


def normalize_resume_path(raw_path: str | None) -> str | None:
    """Normalize local paths and Windows/POSIX `file:///` URIs to a filesystem path string.

    Preserves `.tex` rejection checks in callers while cleanly decoding `%20` spaces and
    leading `/C:/` drive prefixes on Windows.
    """
    if raw_path is None:
        return None
    text = str(raw_path).strip()
    if not text:
        return None
    if text.lower().startswith("file://"):
        parsed = urlparse(text)
        decoded = unquote(parsed.path or "")
        # On Windows `url2pathname("/C:/foo bar/MY_RESUME.pdf")` -> "C:\\foo bar\\MY_RESUME.pdf"
        # On POSIX it yields "/foo bar/MY_RESUME.pdf".
        local = url2pathname(decoded)
        # If running on POSIX tests against a synthetic Windows `/C:/...` URI, strip nothing extra
        # beyond what url2pathname does; on Windows url2pathname handles `/C:/` natively.
        if parsed.netloc and parsed.netloc.lower() not in ("", "localhost"):
            local = f"//{parsed.netloc}{local}"
        return local
    return text


def _safe_slug(raw: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", (raw or "resume").lower()).strip("_")
    return slug[:48] or "resume"


def detect_latex_compiler(preferred: str | None = None) -> tuple[str | None, str | None]:
    """Detect available LaTeX compiler.

    Returns `(compiler_name, executable_path)` or `(None, None)` if none installed.
    Respects `AEVRIT_LATEX_COMPILER` (or explicit `preferred`) first.
    """
    pref = (preferred if preferred is not None else get_settings().latex_compiler).strip().lower()
    candidates = [pref] if pref in COMPILER_ORDER else []
    for c in COMPILER_ORDER:
        if c not in candidates:
            candidates.append(c)

    for name in candidates:
        exe = shutil.which(name)
        if exe:
            return name, exe
    return None, None


def count_pdf_pages(pdf_path: Path) -> int:
    """Count pages in a PDF using `pypdf.PdfReader`."""
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    return len(reader.pages)


def build_compiler_command(compiler_name: str, executable_path: str, tex_filename: str = "resume.tex") -> list[str]:
    """Build sandboxed CLI args for the detected LaTeX compiler.

    Always passes `-no-shell-escape` and `-interaction=nonstopmode` for `pdflatex`/`xelatex`.
    Uses relative `tex_filename` with `cwd=tmpdir` so spaces in Windows paths never break builds.
    """
    cname = compiler_name.lower()
    if cname == "tectonic":
        return [executable_path, "--outdir", ".", tex_filename]
    if cname in ("pdflatex", "xelatex"):
        return [
            executable_path,
            "-no-shell-escape",
            "-interaction=nonstopmode",
            tex_filename,
        ]
    raise ValueError(f"Unsupported LaTeX compiler: {compiler_name}")


def compile_latex_to_pdf(
    tex_source: str,
    *,
    compiler: str | None = None,
    timeout_seconds: int | None = None,
) -> CompileResult:
    """Compile LaTeX source inside an isolated temp dir with `cwd=tmpdir` and hard timeout."""
    cname, exe = detect_latex_compiler(preferred=compiler)
    if not cname or not exe:
        return CompileResult(
            ok=False,
            compiler_used="none",
            error="No LaTeX compiler installed (checked tectonic, pdflatex, xelatex).",
        )

    timeout = int(
        timeout_seconds
        if timeout_seconds is not None
        else get_settings().latex_compile_timeout_seconds
    )
    cmd = build_compiler_command(cname, exe, "resume.tex")

    with tempfile.TemporaryDirectory(prefix="jarvis_tex_") as tmpdir:
        tmp_path = Path(tmpdir)
        tex_file = tmp_path / "resume.tex"
        tex_file.write_text(tex_source, encoding="utf-8")

        try:
            proc = subprocess.run(
                cmd,
                cwd=tmpdir,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return CompileResult(
                ok=False,
                compiler_used=cname,
                error=f"LaTeX compilation timed out after {timeout}s.",
            )
        except OSError as exc:
            return CompileResult(
                ok=False,
                compiler_used=cname,
                error=f"Failed to invoke {cname}: {exc}",
            )

        pdf_file = tmp_path / "resume.pdf"
        if not pdf_file.exists() or not pdf_file.is_file():
            tail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-600:]
            return CompileResult(
                ok=False,
                compiler_used=cname,
                error=f"{cname} exited {proc.returncode} without producing resume.pdf. {tail}",
            )

        pdf_bytes = pdf_file.read_bytes()
        if not pdf_bytes.startswith(b"%PDF-"):
            return CompileResult(
                ok=False,
                compiler_used=cname,
                error=f"{cname} produced an invalid PDF header.",
            )

        try:
            pages = count_pdf_pages(pdf_file)
        except Exception as exc:
            return CompileResult(
                ok=False,
                compiler_used=cname,
                error=f"Failed to inspect PDF page count: {exc}",
            )

        return CompileResult(
            ok=True,
            compiler_used=cname,
            pdf_bytes=pdf_bytes,
            page_count=pages,
            error=None if proc.returncode == 0 else f"{cname} returned exit code {proc.returncode}",
        )


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _base_fallback_result(
    *,
    status: str,
    base_pdf_path: str | None,
    compiler_used: str = "none",
    page_count: int | None = None,
    section_diffs: list[dict[str, str]] | None = None,
    keywords: list[str] | None = None,
    warning: str | None = None,
    model_used: str | None = None,
) -> dict[str, Any]:
    norm_base = normalize_resume_path(base_pdf_path)
    out: dict[str, Any] = {
        "status": status,
        "compiler_used": compiler_used,
        "page_count": page_count,
        "pdf_filename": None,
        "pdf_path": None,
        "pdf_sha256": None,
        "base_pdf_path": norm_base,
        "using_tailored_pdf": False,
        "section_diffs": section_diffs or [],
        "keywords_highlighted": keywords or [],
    }
    if warning:
        out["warning"] = warning
    if model_used:
        out["model_used"] = model_used
    return out


async def tailor_resume_for_target(
    *,
    target_type: str,
    slug: str,
    target_context: str,
    profile: dict[str, Any],
    base_pdf_path: str | None,
    router: LLMRouter | None = None,
    master_tex_path: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Tailor, sanitize, compile, and 1-page-gate a resume PDF for a target JD or professor.

    Gracefully falls back to `base_pdf_path` (normalized) on missing compiler or persistent overflow.
    Never raises for missing compiler or compile overflow; DOES propagate `ValueError` for
    blocked unsafe LaTeX primitives.
    """
    norm_base = normalize_resume_path(base_pdf_path)

    # Check RuntimeConfig unless explicitly forced (e.g. manual tailor-preview button).
    if not force:
        try:
            rt = get_runtime_config()
            if not bool(rt.get("auto_tailor_resume", True)):
                return _base_fallback_result(
                    status="skipped",
                    base_pdf_path=norm_base,
                    warning="auto_tailor_resume is disabled in RuntimeConfig.",
                )
        except Exception:
            pass

    cname, _exe = detect_latex_compiler()
    if not cname:
        return _base_fallback_result(
            status="compiler_unavailable",
            base_pdf_path=norm_base,
            compiler_used="none",
            warning="No local LaTeX compiler found (tectonic, pdflatex, xelatex). Using base master PDF.",
        )

    tex_path = ensure_master_resume_template(master_tex_path)
    master_tex = tex_path.read_text(encoding="utf-8")

    last_diffs: list[dict[str, str]] = []
    last_keywords: list[str] = []
    last_model: str | None = None
    last_page_count: int | None = None

    # Max 1 condensation retry when page_count > 1.
    for attempt in range(2):
        condense_mode = attempt == 1
        tailored_tex, diffs, keywords, model_used = await generate_tailored_tex_via_llm(
            master_tex=master_tex,
            target_type=target_type,
            target_context=target_context,
            profile=profile,
            router=router,
            condense_mode=condense_mode,
        )
        last_diffs = diffs
        last_keywords = keywords
        last_model = model_used

        comp = compile_latex_to_pdf(tailored_tex, compiler=cname)
        if not comp.ok or not comp.pdf_bytes:
            logger.warning("Resume LaTeX compilation failed: %s", comp.error)
            return _base_fallback_result(
                status="compiler_unavailable",
                base_pdf_path=norm_base,
                compiler_used=comp.compiler_used,
                section_diffs=diffs,
                keywords=keywords,
                warning=comp.error or "LaTeX compilation failed; using base master PDF.",
                model_used=model_used,
            )

        last_page_count = comp.page_count
        if comp.page_count == 1:
            sha256 = _sha256_bytes(comp.pdf_bytes)
            short_hash = sha256[:8]
            out_dir = get_settings().resumes_tailored_dir
            out_dir.mkdir(parents=True, exist_ok=True)
            filename = f"{_safe_slug(slug)}_{short_hash}.pdf"
            out_path = out_dir / filename
            out_path.write_bytes(comp.pdf_bytes)
            return {
                "status": "compiled_1page",
                "compiler_used": comp.compiler_used,
                "page_count": 1,
                "pdf_filename": filename,
                "pdf_path": str(out_path.resolve()),
                "pdf_sha256": sha256,
                "base_pdf_path": norm_base,
                "using_tailored_pdf": True,
                "section_diffs": diffs,
                "keywords_highlighted": keywords,
                "model_used": model_used,
            }

        logger.info(
            "Tailored resume attempt %d produced %s pages (target 1 page); %s",
            attempt + 1,
            comp.page_count,
            "retrying with ~15% condensation." if attempt == 0 else "falling back to base PDF.",
        )

    return _base_fallback_result(
        status="overflow_fallback",
        base_pdf_path=norm_base,
        compiler_used=cname,
        page_count=last_page_count,
        section_diffs=last_diffs,
        keywords=last_keywords,
        warning=f"Tailored resume exceeded 1 page ({last_page_count} pages) after condensation retry; using base master PDF.",
        model_used=last_model,
    )
