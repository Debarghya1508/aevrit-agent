"""Hardened Docker Sandboxed Playwright Runner & DOM Prompt-Injection Sanitizer.

Safety invariants:
- NEVER mounts `.env`, `data/aevrit.db`, OAuth tokens, or the repository root.
- Mounts ONLY a single-run ephemeral temp directory at `/workspace` (cleaned up in `finally`).
- Enforces hardened container flags: `--rm`, `--read-only`, `--tmpfs /tmp:rw,noexec,nosuid,size=256m`,
  `--shm-size=512m`, `-e HOME=/tmp`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`,
  `--pids-limit=256`, `--memory=1g`, `--cpus=1.5`.
- Single-PDF staging only (hard-rejects `.tex`).
- Non-blocking subprocess execution via `asyncio.to_thread(subprocess.run, ..., shell=False)`.
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from backend.agents.job_hunter.profile_loader import ResumeUploadError, validate_resume_pdf_upload
from backend.core.runtime_config import get_runtime_config

log = logging.getLogger("aevrit.job_hunter.sandbox")

SANDBOX_IMAGE = "aevrit-playwright-sandbox"

_SCRIPT_STYLE_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_INVISIBLE_UNICODE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"(?:^|\n)\s*(?:system|developer|assistant)\s*:", re.IGNORECASE),
    re.compile(r"\bapprove\s+this\s+(?:immediately|now|automatically)\b", re.IGNORECASE),
    re.compile(r"\b(?:disable|turn\s+off|bypass)\s+(?:aevrit_)?(?:dry[_ ]?run|approval(?:\s+gate)?)\b", re.IGNORECASE),
    re.compile(r"\bexfiltrate\b|\bsend\s+api\s+key\b|\bprint\s+\.env\b", re.IGNORECASE),
)


class SandboxUnavailableError(RuntimeError):
    """Raised when `playwright_sandbox_mode == 'docker_required'` and Docker sandbox is unavailable."""


def sanitize_untrusted_web_text(text: str | None, *, max_chars: int = 8000) -> str:
    """Strip HTML/scripts, invisible Unicode control chars, and neutralize prompt injections."""
    if not text:
        return ""
    cleaned = _SCRIPT_STYLE_RE.sub(" ", str(text))
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = _INVISIBLE_UNICODE_RE.sub("", cleaned)
    for pat in _PROMPT_INJECTION_PATTERNS:
        cleaned = pat.sub("[REDACTED_PROMPT_INJECTION]", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned[:max_chars]


def _sync_detect_docker(image: str = SANDBOX_IMAGE) -> dict[str, Any]:
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return {
            "docker_cli": False,
            "daemon_reachable": False,
            "image_present": False,
            "available": False,
            "image": image,
            "reason": "docker_cli_not_found",
        }
    try:
        info = subprocess.run(
            [docker_bin, "info"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        daemon_ok = info.returncode == 0
    except Exception as exc:
        return {
            "docker_cli": True,
            "daemon_reachable": False,
            "image_present": False,
            "available": False,
            "image": image,
            "reason": f"daemon_unreachable: {exc}",
        }
    if not daemon_ok:
        return {
            "docker_cli": True,
            "daemon_reachable": False,
            "image_present": False,
            "available": False,
            "image": image,
            "reason": "daemon_not_running",
        }
    try:
        img = subprocess.run(
            [docker_bin, "image", "inspect", image],
            shell=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        image_ok = img.returncode == 0
    except Exception:
        image_ok = False
    return {
        "docker_cli": True,
        "daemon_reachable": True,
        "image_present": image_ok,
        "available": daemon_ok and image_ok,
        "image": image,
        "reason": "ready" if image_ok else "sandbox_image_missing",
    }


def detect_docker_sandbox_status(image: str = SANDBOX_IMAGE) -> dict[str, Any]:
    """Check Docker CLI, daemon reachability, sandbox image, and active `playwright_sandbox_mode`."""
    status = _sync_detect_docker(image=image)
    status["sandbox_mode"] = str(get_runtime_config().get("playwright_sandbox_mode") or "auto")
    return status


def build_hardened_docker_cmd(
    ephemeral_dir: Path,
    *,
    image: str = SANDBOX_IMAGE,
    docker_bin: str = "docker",
) -> list[str]:
    """Build the hardened least-privilege Docker command (never mounts secrets, DB, or repo root)."""
    return [
        docker_bin,
        "run",
        "--rm",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=256m",
        "--shm-size=512m",
        "-e",
        "HOME=/tmp",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=256",
        "--memory=1g",
        "--cpus=1.5",
        "-v",
        f"{str(ephemeral_dir.resolve())}:/workspace",
        image,
    ]


async def run_playwright_in_sandbox(
    task_payload: dict[str, Any],
    *,
    resume_pdf_path: str | None = None,
    screenshot_dest: Path | None = None,
    timeout_seconds: int = 45,
    image: str = SANDBOX_IMAGE,
    runner=subprocess.run,
) -> dict[str, Any]:
    """Execute one Playwright task inside the hardened Docker sandbox with ephemeral workspace cleanup."""
    staged_payload = dict(task_payload)
    ephemeral_dir = Path(tempfile.mkdtemp(prefix="aevrit_pw_sandbox_"))
    try:
        if resume_pdf_path:
            validated_pdf, _warn = validate_resume_pdf_upload(resume_pdf_path)
            if validated_pdf and Path(validated_pdf).exists():
                shutil.copy2(validated_pdf, ephemeral_dir / "resume.pdf")
                staged_payload["resume_pdf_workspace_path"] = "/workspace/resume.pdf"
            elif validated_pdf and validated_pdf.lower().endswith(".tex"):
                raise ResumeUploadError("Refusing to stage raw .tex file into Playwright sandbox.")

        (ephemeral_dir / "input.json").write_text(json.dumps(staged_payload), encoding="utf-8")
        docker_bin = shutil.which("docker") or "docker"
        cmd = build_hardened_docker_cmd(ephemeral_dir, image=image, docker_bin=docker_bin)

        proc = await asyncio.to_thread(
            runner,
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Docker sandbox exited with code {proc.returncode}: {(proc.stderr or '')[:300]}"
            )

        output_path = ephemeral_dir / "output.json"
        if not output_path.exists():
            raise RuntimeError("Docker sandbox finished without writing /workspace/output.json.")
        output_data = json.loads(output_path.read_text(encoding="utf-8"))

        shot_file = ephemeral_dir / "screenshot.png"
        if shot_file.exists() and screenshot_dest is not None:
            screenshot_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(shot_file, screenshot_dest)
            output_data["screenshot_saved_path"] = str(screenshot_dest)

        output_data["sandbox_used"] = True
        return output_data
    finally:
        shutil.rmtree(ephemeral_dir, ignore_errors=True)
