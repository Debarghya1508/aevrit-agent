"""Hermes client — controlled subprocess adapter for the official Hermes CLI.

Bounded execution, safe argument passing. No arbitrary model-generated
shell commands reach the host; only the prompt is forwarded.
"""
import json
import logging
import re
import subprocess
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.core.configuration import get_settings

log = logging.getLogger("aevrit.hermes")
_settings = get_settings()


class HermesError(Exception):
    pass


@dataclass
class HermesResult:
    ok: bool
    output: str = ""
    error: str = ""
    duration_ms: int = 0
    session_id: str | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


def _hermes_exe() -> Path:
    exe = _settings.hermes_home / "bin" / "hermes.exe"
    if not exe.exists():
        raise HermesError(f"Hermes executable not found at {exe}. Install Hermes Agent first.")
    return exe


_BANNER_LINE_RE = re.compile(r'^[\u2500\-_=]{3,}$')  # divider lines like ──── or ----
_METADATA_MARKERS = ("Resume this session with:", "\nSession:", "\nDuration:", "\nMessages:")


def _extract_answer(text: str) -> str:
    """Extract the assistant's answer from Hermes CLI output.

    Hermes `chat -q` output shape (after ANSI stripping):

        Query: <prompt>

        ────────────────────────────────────────
        ☤ Hermes
        <answer — may span multiple lines>
        ────────────────────────────────────────

        Resume this session with:
          hermes --resume <session_id>

        Session:        <session_id>
        Duration:       13s
        Messages:       2 (1 user, 0 tool calls)

    Everything before the "☤ Hermes" marker (query echo, "↻ Resumed
    session" notice, model reasoning traces) and everything after the
    closing banner (resume hint, session metadata) is discarded, as are
    the banner divider lines themselves. Multi-paragraph answers are
    preserved.
    """
    # Remove ANSI escape codes first
    text = re.sub(r'\x1b\[[0-9;]*m', '', text)

    # Keep only the final answer block (after the ☤ Hermes marker).
    # NOTE: ☤ is U+2624 (STAFF OF HERMES) — not U+2604 (☄ COMET).
    if '\u2624 Hermes' in text:
        text = text.split('\u2624 Hermes', 1)[1]
        # Strip leading colon/space after the marker (": " or " ")
        text = text.lstrip(': ')
    else:
        # Fallback: drop the echoed query line if present
        text = re.sub(r'^Query:.*\n?', '', text)

    # Cut trailing session metadata
    for marker in _METADATA_MARKERS:
        idx = text.find(marker)
        if idx != -1:
            text = text[:idx]

    # Drop banner divider lines (──── or ----) and trim
    lines = [ln for ln in text.split('\n') if not _BANNER_LINE_RE.match(ln.strip())]
    return '\n'.join(lines).strip()


def run_prompt(
    prompt: str,
    model: str = "gemini-3.5-flash-lite",
    timeout_seconds: int = 120,
    cwd: Path | None = None,
    hermes_session_id: str | None = None,
) -> HermesResult:
    """Run one bounded Hermes CLI prompt. Returns a HermesResult.

    Security: only `prompt`, `model`, `cwd` and `hermes_session_id` are passed as
    arguments. The prompt is passed via `-q` to hermes chat (not interpolated into a shell).
    Timeout bounds execution. Output is captured, never executed.
    
    Session continuity: pass `hermes_session_id` to resume an existing Hermes session.
    The returned HermesResult.session_id contains the session ID for persistence.

    Args:
        prompt: The user message to send
        model: Hermes model to use (default: gemini-3.5-flash-lite)
        timeout_seconds: Maximum execution time
        cwd: Working directory for Hermes subprocess
        hermes_session_id: Optional Hermes session ID to resume
    
    Returns:
        HermesResult with ok flag, output, error, duration_ms, session_id, and tool_calls
    """
    started = datetime.now(timezone.utc)
    exe = _hermes_exe()
    
    # Build args: hermes chat -q "prompt" [-m model] [--resume session_id]
    args = [str(exe), "chat", "-q", prompt]
    
    # Pass Hermes session ID for context continuity (must come after -q)
    if hermes_session_id:
        args.extend(["--resume", hermes_session_id])
    
    if model:
        args.extend(["-m", model])
    
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            cwd=str(cwd) if cwd else None,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return HermesResult(ok=False, error=f"Hermes timed out after {timeout_seconds}s",
                            duration_ms=int((datetime.now(timezone.utc) - started).total_seconds() * 1000))
    except FileNotFoundError:
        return HermesResult(ok=False, error="Hermes executable not found")
    duration_ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
    if proc.returncode != 0:
        err_detail = proc.stderr.strip()
        if not err_detail and proc.stdout.strip():
            tail = [ln.strip() for ln in proc.stdout.strip().splitlines() if ln.strip()][-4:]
            err_detail = " | ".join(tail)
        return HermesResult(
            ok=False,
            error=err_detail or f"exit {proc.returncode}",
            output=proc.stdout.strip(),
            duration_ms=duration_ms,
        )
    
    # Extract session_id from output (format: "Session: <id>" or "Resume this session with:\n  hermes --resume <id>")
    session_id = hermes_session_id
    combined_output = proc.stdout + '\n' + proc.stderr
    for line in combined_output.split('\n'):
        line = line.strip()
        if line.startswith('Session:'):
            session_id = line.split(':', 1)[1].strip()
            break
        if line.startswith('hermes --resume '):
            session_id = line.replace('hermes --resume ', '').strip()
            break
    
    # Extract just the answer from output
    output = _extract_answer(proc.stdout)
    
    return HermesResult(ok=True, output=output, duration_ms=duration_ms, session_id=session_id)


def runtime_status() -> dict[str, Any]:
    """Report Hermes runtime availability and default model."""
    try:
        exe = _hermes_exe()
    except HermesError as e:
        return {"available": False, "error": str(e)}
    result = run_prompt("Reply with exactly: OK", timeout_seconds=45)
    return {
        "available": result.ok,
        "exe": str(exe),
        "default_model": _settings.hermes_default_model,
        "last_check": datetime.now(timezone.utc).isoformat(),
        "error": result.error or None,
        "latency_ms": result.duration_ms,
    }