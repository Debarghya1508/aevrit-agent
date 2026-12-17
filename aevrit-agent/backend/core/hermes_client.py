"""Hermes client — controlled subprocess adapter for the official Hermes CLI.

Bounded execution, safe argument passing. No arbitrary model-generated
shell commands reach the host; only the prompt is forwarded.
"""
import json
import logging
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


def run_prompt(
    prompt: str,
    model: str = "gemini-3.5-flash-lite",
    timeout_seconds: int = 120,
    cwd: Path | None = None,
    messages: list[dict[str, str]] | None = None,
) -> HermesResult:
    """Run one bounded Hermes CLI prompt. Returns a HermesResult.

    Security: only `prompt`, `model`, `cwd` and `messages` are passed as
    arguments. The prompt is passed via `-z` (not interpolated into a shell).
    Timeout bounds execution. Output is captured, never executed.
    
    Args:
        prompt: The user message to send
        model: Hermes model to use (default: gemini-3.5-flash-lite)
        timeout_seconds: Maximum execution time
        cwd: Working directory for Hermes subprocess
        messages: Optional list of {role: 'user'|'assistant', content: str} for context
    
    Returns:
        HermesResult with ok flag, output, error, duration_ms, and tool_calls
    """
    started = datetime.now(timezone.utc)
    exe = _hermes_exe()
    args = [str(exe), "--cli", "-m", model, "-z", prompt]
    
    # Pass conversation history for multi-turn context
    if messages:
        # Hermes expects messages as JSON via --messages flag
        import json
        messages_json = json.dumps(messages)
        args.extend(["--messages", messages_json])
    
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
        return HermesResult(ok=False, error=proc.stderr.strip() or f"exit {proc.returncode}",
                            output=proc.stdout.strip(), duration_ms=duration_ms)
    return HermesResult(ok=True, output=proc.stdout.strip(), duration_ms=duration_ms)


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
