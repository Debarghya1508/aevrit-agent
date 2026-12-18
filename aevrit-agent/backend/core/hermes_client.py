"""Hermes client — controlled subprocess adapter for the official Hermes CLI.

Bounded execution, safe argument passing. No arbitrary model-generated
shell commands reach the host; only the prompt is forwarded.
"""
import json
import logging
import re
import subprocess
import threading
import uuid
from collections.abc import Callable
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
    tokens: dict[str, Any] | None = None
    cancelled: bool = False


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


def run_prompt_stream(
    prompt: str,
    model: str = "gemini-3.5-flash-lite",
    timeout_seconds: int = 180,
    cwd: Path | None = None,
    hermes_session_id: str | None = None,
    on_event: Callable[[str, dict[str, Any]], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> HermesResult:
    """Run a Hermes prompt using `--format stream-json` and forward real JSONL events.

    Supports immediate cooperative cancellation via `cancel_event` (terminates subprocess).
    """
    import queue

    started = datetime.now(timezone.utc)
    exe = _hermes_exe()
    args = [
        str(exe),
        "chat",
        "-q",
        prompt,
        "--format",
        "stream-json",
    ]
    if hermes_session_id:
        args.extend(["--resume", hermes_session_id])
    if model:
        args.extend(["-m", model])

    try:
        proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(cwd) if cwd else None,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except FileNotFoundError:
        return HermesResult(ok=False, error="Hermes executable not found")

    line_q: queue.Queue[str | None] = queue.Queue()

    def _reader() -> None:
        assert proc.stdout is not None
        try:
            for raw_line in proc.stdout:
                line_q.put(raw_line)
        finally:
            line_q.put(None)

    reader_thread = threading.Thread(target=_reader, daemon=True)
    reader_thread.start()

    collected_text: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    result_session_id = hermes_session_id
    result_tokens: dict[str, Any] | None = None
    result_duration_ms: int | None = None
    result_text: str | None = None
    result_exit_code: int | None = None

    def _emit(ev_type: str, payload: dict[str, Any]) -> None:
        if on_event:
            on_event(ev_type, payload)

    eof_reached = False
    while not eof_reached:
        if cancel_event and cancel_event.is_set():
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            dur = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
            return HermesResult(
                ok=False,
                output="".join(collected_text),
                error="Run cancelled by user",
                duration_ms=dur,
                session_id=result_session_id,
                tool_calls=tool_calls,
                tokens=result_tokens,
                cancelled=True,
            )

        elapsed = (datetime.now(timezone.utc) - started).total_seconds()
        if elapsed > timeout_seconds:
            try:
                proc.kill()
            except Exception:
                pass
            return HermesResult(
                ok=False,
                output="".join(collected_text),
                error=f"Hermes timed out after {timeout_seconds}s",
                duration_ms=int(elapsed * 1000),
                session_id=result_session_id,
                tool_calls=tool_calls,
                tokens=result_tokens,
            )

        try:
            raw = line_q.get(timeout=0.15)
        except queue.Empty:
            continue

        if raw is None:
            eof_reached = True
            break

        line = raw.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue

        ev_type = str(ev.get("type", ""))
        if ev_type == "system" and ev.get("subtype") == "init":
            if ev.get("session_id"):
                result_session_id = str(ev["session_id"])
            _emit("init", {"model": ev.get("model", model), "session_id": result_session_id})
        elif ev_type == "text":
            chunk = str(ev.get("text", ""))
            if chunk:
                collected_text.append(chunk)
                _emit("response_delta", {"delta": chunk})
        elif ev_type in ("tool_use", "tool_call", "tool_start"):
            t_info = {
                "name": ev.get("name") or ev.get("tool") or "tool",
                "id": ev.get("id"),
                "status": "started",
            }
            tool_calls.append(t_info)
            _emit("tool_started", t_info)
        elif ev_type in ("tool_result", "tool_complete", "tool_end"):
            t_done = {
                "name": ev.get("name") or ev.get("tool") or "tool",
                "id": ev.get("id"),
                "ok": not bool(ev.get("is_error")),
            }
            _emit("tool_completed", t_done)
        elif ev_type == "result":
            if ev.get("session_id"):
                result_session_id = str(ev["session_id"])
            if ev.get("tokens") is not None:
                result_tokens = ev.get("tokens")
            if ev.get("duration_ms") is not None:
                result_duration_ms = int(ev["duration_ms"])
            if ev.get("text") is not None:
                result_text = str(ev["text"])
            if ev.get("exit_code") is not None:
                result_exit_code = int(ev["exit_code"])

    rc = proc.wait(timeout=5)
    stderr_text = proc.stderr.read().strip() if proc.stderr else ""
    if result_session_id is None and stderr_text:
        for ln in stderr_text.splitlines():
            ln = ln.strip()
            if ln.startswith("Session:") or ln.startswith("session_id:"):
                result_session_id = ln.split(":", 1)[1].strip()
                break

    duration_ms = result_duration_ms if result_duration_ms is not None else int(
        (datetime.now(timezone.utc) - started).total_seconds() * 1000
    )
    final_output = result_text if result_text is not None else "".join(collected_text)
    if (result_exit_code is not None and result_exit_code != 0) or rc != 0:
        return HermesResult(
            ok=False,
            output=final_output,
            error=stderr_text or f"exit {result_exit_code if result_exit_code is not None else rc}",
            duration_ms=duration_ms,
            session_id=result_session_id,
            tool_calls=tool_calls,
            tokens=result_tokens,
        )

    return HermesResult(
        ok=True,
        output=final_output,
        duration_ms=duration_ms,
        session_id=result_session_id,
        tool_calls=tool_calls,
        tokens=result_tokens,
    )


_RUNTIME_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_RUNTIME_TTL_SECONDS = 300.0


def runtime_status(live_probe: bool = False) -> dict[str, Any]:
    """Report Hermes runtime availability and default model without burning redundant LLM calls."""
    import time as _time

    try:
        exe = _hermes_exe()
    except HermesError as e:
        return {"available": False, "configured_model": _settings.hermes_default_model, "error": str(e)}

    now = _time.monotonic()
    cached = _RUNTIME_CACHE.get("data")
    if not live_probe:
        if cached and (now - float(_RUNTIME_CACHE["ts"])) < _RUNTIME_TTL_SECONDS:
            return dict(cached)
        fast_out = {
            "available": True,
            "exe": str(exe),
            "default_model": _settings.hermes_default_model,
            "configured_model": _settings.hermes_default_model,
            "last_check": datetime.now(timezone.utc).isoformat(),
            "error": None,
            "latency_ms": 0,
            "probe_mode": "exe_verified_fast",
        }
        _RUNTIME_CACHE["ts"] = now
        _RUNTIME_CACHE["data"] = fast_out
        return dict(fast_out)

    result = run_prompt("Reply with exactly: OK", timeout_seconds=45)
    out = {
        "available": result.ok,
        "exe": str(exe),
        "default_model": _settings.hermes_default_model,
        "configured_model": _settings.hermes_default_model,
        "last_check": datetime.now(timezone.utc).isoformat(),
        "error": result.error or None,
        "latency_ms": result.duration_ms,
        "probe_mode": "live_prompt",
    }
    _RUNTIME_CACHE["ts"] = now
    _RUNTIME_CACHE["data"] = out
    return dict(out)