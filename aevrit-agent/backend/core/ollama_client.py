"""Direct loopback Ollama client with genuine token-by-token streaming for fast local chat."""
import json
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx

from backend.core.hermes_client import HermesResult

OLLAMA_BASE_URL = "http://127.0.0.1:11434"
_PREFERRED_MODELS = (
    "qwen2.5:3b",
    "qwen2.5:1.5b",
    "llama3.2:3b",
    "llama3.2:1b",
    "gemma2:2b",
    "phi3:mini",
)
_TOOL_KEYWORDS = (
    "gmail", "email", "mail", "inbox", "calendar", "event", "schedule",
    "internship", "internships", "opportunity", "opportunities", "job", "jobs",
    "resume", "cover letter", "linkedin", "whatsapp", "instagram", "approval",
    "approve", "draft", "flow", "workflow", "automate", "automation",
    "browse", "knowledge base", "local kb", "rag", "discover", "deadline",
    "reminder", "send ", "post ", "publish", "unread", "recruiter", "my skills",
)
_MODELS_CACHE: dict[str, Any] = {"ts": 0.0, "models": []}
_MODELS_TTL = 10.0


def list_models(timeout_seconds: float = 0.6, use_cache: bool = True) -> list[dict[str, Any]]:
    """List installed local Ollama models on loopback."""
    now = time.monotonic()
    if use_cache and _MODELS_CACHE["ts"] > 0 and (now - float(_MODELS_CACHE["ts"])) < _MODELS_TTL:
        return list(_MODELS_CACHE["models"])
    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            resp = client.get(f"{OLLAMA_BASE_URL}/api/tags")
            if resp.status_code != 200:
                return []
            models = resp.json().get("models") or []
            _MODELS_CACHE["ts"] = now
            _MODELS_CACHE["models"] = models
            return list(models)
    except Exception:
        _MODELS_CACHE["ts"] = now
        _MODELS_CACHE["models"] = []
        return []


def select_fast_model(preferred: str | None = None) -> str | None:
    """Choose the best available compact Ollama model for RTX 3050 6GB."""
    installed = [str(m.get("name") or "") for m in list_models() if m.get("name")]
    if not installed:
        return None
    if preferred and preferred in installed:
        return preferred
    for cand in _PREFERRED_MODELS:
        if cand in installed:
            return cand
    return installed[0]


def needs_hermes_tools(message: str) -> bool:
    """Heuristic: return True if prompt likely needs Gmail/Calendar/Career/MCP tools."""
    low = (message or "").lower()
    return any(kw in low for kw in _TOOL_KEYWORDS)


def choose_chat_engine(message: str, mode: str = "auto") -> tuple[str, str | None]:
    """Return ('ollama', model_name) or ('hermes', None)."""
    clean_mode = (mode or "auto").lower().strip()
    if clean_mode == "hermes":
        return ("hermes", None)
    model = select_fast_model()
    if not model:
        return ("hermes", None)
    if clean_mode == "local":
        return ("ollama", model)
    # auto: use fast local Ollama for everyday chat; Hermes for MCP/tool workflows
    if needs_hermes_tools(message):
        return ("hermes", None)
    return ("ollama", model)


def run_chat_stream(
    messages: list[dict[str, str]],
    model: str,
    timeout_seconds: int = 120,
    on_event: Callable[[str, dict[str, Any]], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> HermesResult:
    """Stream real token-by-token responses from local Ollama /api/chat."""
    t0 = time.perf_counter()
    collected: list[str] = []
    prompt_eval = 0
    eval_count = 0
    eval_duration_ns = 0

    def _emit(ev_type: str, payload: dict[str, Any]) -> None:
        if on_event:
            on_event(ev_type, payload)

    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "keep_alive": "10m",
        "options": {"num_ctx": 4096},
    }

    try:
        with httpx.Client(timeout=httpx.Timeout(timeout_seconds, connect=5.0)) as client:
            with client.stream("POST", f"{OLLAMA_BASE_URL}/api/chat", json=payload) as resp:
                if resp.status_code != 200:
                    err_txt = resp.read().decode("utf-8", errors="replace")[:300]
                    return HermesResult(
                        ok=False,
                        error=f"Ollama HTTP {resp.status_code}: {err_txt}",
                        duration_ms=int((time.perf_counter() - t0) * 1000),
                    )
                for raw_line in resp.iter_lines():
                    if cancel_event and cancel_event.is_set():
                        return HermesResult(
                            ok=False,
                            output="".join(collected),
                            error="Run cancelled by user",
                            duration_ms=int((time.perf_counter() - t0) * 1000),
                            session_id=f"ollama:{model}",
                            cancelled=True,
                        )
                    line = (raw_line or "").strip()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    delta = str((chunk.get("message") or {}).get("content") or "")
                    if delta:
                        collected.append(delta)
                        _emit("response_delta", {"delta": delta})
                    if chunk.get("done"):
                        prompt_eval = int(chunk.get("prompt_eval_count") or 0)
                        eval_count = int(chunk.get("eval_count") or 0)
                        eval_duration_ns = int(chunk.get("eval_duration") or 0)
                        break
    except Exception as exc:
        return HermesResult(
            ok=False,
            output="".join(collected),
            error=f"Ollama stream error: {exc}",
            duration_ms=int((time.perf_counter() - t0) * 1000),
        )

    dur_ms = int((time.perf_counter() - t0) * 1000)
    tok_s = round(eval_count / (eval_duration_ns / 1e9), 2) if eval_duration_ns > 0 else 0.0
    tokens = {
        "input": prompt_eval,
        "output": eval_count,
        "total": prompt_eval + eval_count,
        "tok_per_sec": tok_s,
        "provider": "ollama_local",
    }
    return HermesResult(
        ok=True,
        output="".join(collected),
        duration_ms=dur_ms,
        session_id=f"ollama:{model}",
        tokens=tokens,
    )
