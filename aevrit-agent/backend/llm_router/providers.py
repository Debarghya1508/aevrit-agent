"""Async provider adapters for Hermes/Ollama, Google Gemini (google-genai), and OpenAI."""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from typing import Any

import httpx

from backend.core.configuration import get_settings
from backend.llm_router.config import ProviderConfig


class ProviderError(Exception):
    """Non-specific provider execution error."""

    def __init__(self, message: str, *, retryable: bool = False, status_code: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code


class RateLimitError(ProviderError):
    """Raised when an upstream LLM API returns HTTP 429 or quota exhaustion."""

    def __init__(self, message: str):
        super().__init__(message, retryable=True, status_code=429)


class CloudProcessingDisabledError(ProviderError):
    """Raised explicitly when cloud egress is blocked by AEVRIT_ALLOW_CLOUD_PROCESSING=false."""

    def __init__(self, provider_id: str):
        super().__init__(
            f"Cloud provider '{provider_id}' blocked because AEVRIT_ALLOW_CLOUD_PROCESSING=false. "
            "Set AEVRIT_ALLOW_CLOUD_PROCESSING=true in .env to enable Gemini/OpenAI calls.",
            retryable=False,
        )


@dataclass
class ProviderResponse:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    raw: dict[str, Any] | None = None


def _get_api_key(cfg: ProviderConfig) -> str:
    if not cfg.api_key_env:
        return ""
    val = os.environ.get(cfg.api_key_env, "").strip()
    if val:
        return val
    settings = get_settings()
    if cfg.api_key_env == "AEVRIT_GEMINI_API_KEY":
        return settings.gemini_api_key.strip()
    if cfg.api_key_env == "AEVRIT_OPENAI_API_KEY":
        return settings.openai_api_key.strip()
    return ""


async def call_ollama(
    cfg: ProviderConfig,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    response_json: bool = False,
) -> ProviderResponse:
    base_url = (cfg.base_url or "http://127.0.0.1:11434").rstrip("/")
    body: dict[str, Any] = {
        "model": cfg.model,
        "messages": messages,
        "stream": False,
        "options": {"temperature": temperature, "num_predict": max_tokens},
    }
    if response_json:
        body["format"] = "json"
    try:
        async with httpx.AsyncClient(timeout=cfg.timeout_seconds) as client:
            resp = await client.post(f"{base_url}/api/chat", json=body)
    except httpx.TimeoutException as exc:
        raise ProviderError(f"Ollama request timed out: {exc}", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise ProviderError(f"Ollama unreachable at {base_url}: {exc}", retryable=True) from exc

    if resp.status_code == 429:
        raise RateLimitError(f"Ollama rate-limited: {resp.text[:200]}")
    if resp.status_code >= 500:
        raise ProviderError(f"Ollama server error {resp.status_code}: {resp.text[:200]}", retryable=True, status_code=resp.status_code)
    if resp.status_code != 200:
        raise ProviderError(f"Ollama HTTP {resp.status_code}: {resp.text[:200]}", status_code=resp.status_code)

    data = resp.json()
    content = str((data.get("message") or {}).get("content") or "")
    return ProviderResponse(
        text=content,
        model=str(data.get("model") or cfg.model),
        prompt_tokens=int(data.get("prompt_eval_count") or 0),
        completion_tokens=int(data.get("eval_count") or 0),
        raw={"done_reason": data.get("done_reason")},
    )


async def call_gemini(
    cfg: ProviderConfig,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    response_json: bool = False,
) -> ProviderResponse:
    api_key = _get_api_key(cfg)
    if not api_key:
        raise ProviderError(f"Missing API key env '{cfg.api_key_env}' for Gemini", retryable=False)
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise ProviderError("google-genai package is not installed", retryable=False) from exc

    system_parts = [m["content"] for m in messages if m.get("role") == "system"]
    user_parts = [f"{m.get('role', 'user').upper()}: {m.get('content', '')}" for m in messages if m.get("role") != "system"]
    prompt = "\n\n".join(user_parts) or ""

    def _invoke() -> Any:
        client = genai.Client(api_key=api_key)
        gen_cfg = types.GenerateContentConfig(
            temperature=temperature,
            max_output_tokens=max_tokens,
            system_instruction="\n\n".join(system_parts) if system_parts else None,
            response_mime_type="application/json" if response_json else None,
        )
        return client.models.generate_content(model=cfg.model, contents=prompt, config=gen_cfg)

    try:
        resp = await asyncio.wait_for(asyncio.to_thread(_invoke), timeout=cfg.timeout_seconds)
    except asyncio.TimeoutError as exc:
        raise ProviderError("Gemini request timed out", retryable=True) from exc
    except Exception as exc:
        msg = str(exc)
        low = msg.lower()
        if "429" in msg or "rate" in low or "quota" in low or "resource_exhausted" in low:
            raise RateLimitError(f"Gemini rate-limited: {msg[:240]}") from exc
        if any(code in msg for code in ("500", "502", "503", "504")):
            raise ProviderError(f"Gemini server error: {msg[:240]}", retryable=True) from exc
        raise ProviderError(f"Gemini error: {msg[:240]}", retryable=False) from exc

    usage = getattr(resp, "usage_metadata", None)
    return ProviderResponse(
        text=str(getattr(resp, "text", "") or ""),
        model=cfg.model,
        prompt_tokens=int(getattr(usage, "prompt_token_count", 0) or 0),
        completion_tokens=int(getattr(usage, "candidates_token_count", 0) or 0),
    )


async def call_openai(
    cfg: ProviderConfig,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    response_json: bool = False,
) -> ProviderResponse:
    api_key = _get_api_key(cfg)
    if not api_key:
        raise ProviderError(f"Missing API key env '{cfg.api_key_env}' for OpenAI", retryable=False)
    try:
        from openai import AsyncOpenAI
    except ImportError as exc:
        raise ProviderError("openai package is not installed", retryable=False) from exc

    client = AsyncOpenAI(api_key=api_key, timeout=cfg.timeout_seconds, max_retries=0)
    kwargs: dict[str, Any] = {
        "model": cfg.model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if response_json:
        kwargs["response_format"] = {"type": "json_object"}

    try:
        resp = await client.chat.completions.create(**kwargs)
    except Exception as exc:
        msg = str(exc)
        low = msg.lower()
        status_code = getattr(exc, "status_code", None)
        if status_code == 429 or "429" in msg or "rate limit" in low:
            raise RateLimitError(f"OpenAI rate-limited: {msg[:240]}") from exc
        if status_code and int(status_code) >= 500:
            raise ProviderError(f"OpenAI server error {status_code}: {msg[:240]}", retryable=True, status_code=int(status_code)) from exc
        raise ProviderError(f"OpenAI error: {msg[:240]}", retryable=False) from exc

    choice = resp.choices[0] if resp.choices else None
    text = str(choice.message.content or "") if choice and choice.message else ""
    usage = getattr(resp, "usage", None)
    return ProviderResponse(
        text=text,
        model=str(getattr(resp, "model", cfg.model) or cfg.model),
        prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
        completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
    )


async def invoke_provider(
    cfg: ProviderConfig,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    response_json: bool = False,
) -> ProviderResponse:
    if cfg.kind == "local_ollama":
        return await call_ollama(cfg, messages, temperature=temperature, max_tokens=max_tokens, response_json=response_json)
    if cfg.kind == "google_genai":
        return await call_gemini(cfg, messages, temperature=temperature, max_tokens=max_tokens, response_json=response_json)
    if cfg.kind == "openai":
        return await call_openai(cfg, messages, temperature=temperature, max_tokens=max_tokens, response_json=response_json)
    raise ProviderError(f"Unsupported provider kind: {cfg.kind}")
