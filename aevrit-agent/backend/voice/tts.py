"""Neural Text-to-Speech (TTS) engine for low-latency spoken JARVIS replies.

Provider chain (lazy, graceful):
1. `edge-tts` (async neural voices, default `en-GB-RyanNeural`; returns `audio/mpeg` bytes
   in memory with zero shell calls).
2. OpenAI TTS API (`tts-1`) ONLY when `allow_cloud_processing=True` and
   `AEVRIT_OPENAI_API_KEY` is configured.
3. Clean `tts_available: false` signal / `VoiceTTSUnavailableError` so the frontend can
   fall back seamlessly to `window.speechSynthesis`.

Guards:
- Strips Markdown fences, inline code, links, raw URLs, and formatting symbols.
- Caps synthesized text at 1,500 characters.
- Respects live `RuntimeConfig["voice_tts_enabled"]`.
"""
from __future__ import annotations

import importlib.util
import logging
import re
from typing import Any

import httpx

from backend.core.configuration import get_settings
from backend.core.runtime_config import get_runtime_config

log = logging.getLogger("aevrit.voice.tts")

MAX_TTS_CHARS = 1500


class VoiceTTSUnavailableError(RuntimeError):
    """Raised when TTS is disabled in settings or no TTS backend is available."""


def sanitize_text_for_speech(text: str, *, max_chars: int = MAX_TTS_CHARS) -> str:
    """Strip Markdown, code blocks, and URLs so neural speech sounds clean and bounded."""
    raw = (text or "").strip()
    if not raw:
        return ""
    # Remove fenced code blocks
    cleaned = re.sub(r"```[\s\S]*?```", " code omitted. ", raw)
    # Replace markdown links [label](url) with just label
    cleaned = re.sub(r"\[([^\]]+)\]\((?:https?://|file://)[^)]+\)", r"\1", cleaned)
    # Remove raw URLs
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    # Remove inline code backticks and markdown emphasis/headings/bullets
    cleaned = cleaned.replace("`", "")
    cleaned = re.sub(r"(?m)^\s{0,3}(?:#{1,6}|[-*+>])\s+", "", cleaned)
    cleaned = re.sub(r"[*_~]+", "", cleaned)
    # Collapse whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 3].rstrip() + "..."
    return cleaned


def _is_edge_tts_installed() -> bool:
    try:
        return importlib.util.find_spec("edge_tts") is not None
    except Exception:
        return False


def _is_openai_tts_available() -> bool:
    settings = get_settings()
    return bool(settings.allow_cloud_processing and settings.openai_api_key.strip())


def get_tts_status() -> dict[str, Any]:
    """Report TTS availability taking live RuntimeConfig['voice_tts_enabled'] into account."""
    settings = get_settings()
    rt_cfg = get_runtime_config()
    enabled = bool(rt_cfg.get("voice_tts_enabled", True))
    edge_installed = _is_edge_tts_installed()
    oa_available = _is_openai_tts_available()
    engines: list[str] = []
    if edge_installed:
        engines.append("edge-tts")
    if oa_available:
        engines.append("openai-tts")
    return {
        "tts_available": bool(enabled and engines),
        "voice_tts_enabled": enabled,
        "tts_engines": engines,
        "tts_voice": settings.tts_voice,
        "cloud_tts_permitted": bool(settings.allow_cloud_processing),
        "max_tts_chars": MAX_TTS_CHARS,
    }


async def _synthesize_edge_tts(text: str, voice: str) -> bytes:
    import edge_tts  # type: ignore[import-not-found]

    communicate = edge_tts.Communicate(text=text, voice=voice)
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            chunks.append(bytes(chunk["data"]))
    audio = b"".join(chunks)
    if not audio:
        raise VoiceTTSUnavailableError("edge-tts returned empty audio output.")
    return audio


async def _synthesize_openai_tts(text: str, voice: str) -> bytes:
    settings = get_settings()
    if not settings.allow_cloud_processing:
        raise VoiceTTSUnavailableError(
            "Cloud TTS fallback blocked because AEVRIT_ALLOW_CLOUD_PROCESSING=false."
        )
    api_key = settings.openai_api_key.strip()
    if not api_key:
        raise VoiceTTSUnavailableError(
            "OpenAI API key is not configured for cloud TTS fallback."
        )
    openai_voice = voice if voice in {"alloy", "echo", "fable", "onyx", "nova", "shimmer"} else "onyx"
    url = "https://api.openai.com/v1/audio/speech"
    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {
        "model": "tts-1",
        "input": text,
        "voice": openai_voice,
        "response_format": "mp3",
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.content


async def synthesize_neural_speech(text: str, *, voice: str | None = None) -> tuple[bytes, str]:
    """Synthesize cleaned speech into MP3 bytes. Returns `(audio_bytes, backend_name)`."""
    rt_cfg = get_runtime_config()
    if not bool(rt_cfg.get("voice_tts_enabled", True)):
        raise VoiceTTSUnavailableError("Backend neural TTS is disabled in Settings.")

    cleaned = sanitize_text_for_speech(text, max_chars=MAX_TTS_CHARS)
    if not cleaned:
        raise ValueError("Speech text is empty after sanitization.")

    settings = get_settings()
    selected_voice = (voice or settings.tts_voice or "en-GB-RyanNeural").strip()

    if _is_edge_tts_installed():
        audio = await _synthesize_edge_tts(cleaned, selected_voice)
        return audio, "edge-tts"

    if _is_openai_tts_available():
        audio = await _synthesize_openai_tts(cleaned, selected_voice)
        return audio, "openai-tts"

    raise VoiceTTSUnavailableError(
        "No neural TTS backend available. Install with `pip install edge-tts` "
        "or enable AEVRIT_ALLOW_CLOUD_PROCESSING=true with AEVRIT_OPENAI_API_KEY."
    )
