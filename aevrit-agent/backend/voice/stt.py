"""Speech-to-Text (STT) engine for browser audio and Telegram voice memos.

Provider chain (lazy, graceful — never crashes FastAPI startup):
1. Local `faster-whisper` (uses PyAV so .ogg/.webm decode on Windows without ffmpeg.exe).
2. OpenAI Audio Transcriptions API (`whisper-1`) ONLY when `allow_cloud_processing=True`
   and `AEVRIT_OPENAI_API_KEY` is configured.
3. Otherwise raises `VoiceBackendUnavailableError` (mapped to HTTP 503).

Safety & resource guards:
- Max upload size: 15 MB
- Max duration: 120 seconds (when supplied)
- MIME normalization strips parameters (e.g. `audio/webm;codecs=opus` -> `audio/webm`)
- Synchronous `faster-whisper` execution is offloaded via `asyncio.to_thread(...)`
- Guaranteed temporary file cleanup in `finally`
"""
from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

import httpx

from backend.core.configuration import BASE_DIR, get_settings

log = logging.getLogger("aevrit.voice.stt")

MAX_AUDIO_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_AUDIO_DURATION_SECONDS = 120.0

ALLOWED_MIME_TYPES: frozenset[str] = frozenset(
    {
        "audio/webm",
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/ogg",
        "audio/opus",
        "audio/mpeg",
        "audio/mp3",
        "audio/mp4",
        "audio/m4a",
        "audio/x-m4a",
        "application/ogg",
    }
)

ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
    {".webm", ".wav", ".ogg", ".oga", ".opus", ".mp3", ".m4a", ".mp4"}
)

MIME_TO_EXT: dict[str, str] = {
    "audio/webm": ".webm",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/ogg": ".ogg",
    "audio/opus": ".ogg",
    "application/ogg": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/m4a": ".m4a",
    "audio/x-m4a": ".m4a",
}

_WHISPER_MODEL_CACHE: dict[str, Any] = {}


class VoiceBackendUnavailableError(RuntimeError):
    """Raised when no STT backend is installed or permitted by privacy settings."""


def normalize_mime_type(content_type: str | None) -> str:
    """Strip parameters from Content-Type (e.g. 'audio/webm;codecs=opus' -> 'audio/webm')."""
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


def validate_audio_input(
    data: bytes,
    *,
    content_type: str | None = None,
    filename: str | None = None,
    duration_seconds: float | None = None,
) -> tuple[str, str]:
    """Validate audio bytes, MIME type/extension, and duration. Returns (normalized_mime, ext)."""
    if not data:
        raise ValueError("Audio payload is empty.")
    if len(data) > MAX_AUDIO_BYTES:
        raise ValueError(
            f"Audio exceeds maximum size of {MAX_AUDIO_BYTES // (1024 * 1024)} MB."
        )
    if duration_seconds is not None and duration_seconds > MAX_AUDIO_DURATION_SECONDS:
        raise ValueError(
            f"Audio duration ({duration_seconds:.1f}s) exceeds maximum of {int(MAX_AUDIO_DURATION_SECONDS)}s."
        )

    norm_mime = normalize_mime_type(content_type)
    ext = Path(filename or "").suffix.lower()

    if norm_mime and norm_mime not in ALLOWED_MIME_TYPES:
        raise ValueError(f"Unsupported audio MIME type: '{norm_mime}'.")
    if ext and ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported audio file extension: '{ext}'.")
    if not norm_mime and not ext:
        raise ValueError("Audio must specify an allowlisted MIME type or file extension.")

    resolved_ext = ext if ext in ALLOWED_EXTENSIONS else MIME_TO_EXT.get(norm_mime, ".webm")
    resolved_mime = norm_mime if norm_mime in ALLOWED_MIME_TYPES else "audio/webm"
    return resolved_mime, resolved_ext


def _is_faster_whisper_installed() -> bool:
    try:
        return importlib.util.find_spec("faster_whisper") is not None
    except Exception:
        return False


def _is_openai_stt_available() -> bool:
    settings = get_settings()
    return bool(settings.allow_cloud_processing and settings.openai_api_key.strip())


def get_stt_status() -> dict[str, Any]:
    """Report available STT engines without loading Whisper weights into memory."""
    settings = get_settings()
    fw_installed = _is_faster_whisper_installed()
    oa_available = _is_openai_stt_available()
    engines: list[str] = []
    if fw_installed:
        engines.append("faster-whisper")
    if oa_available:
        engines.append("openai-whisper")
    return {
        "stt_available": bool(engines),
        "stt_engines": engines,
        "whisper_model": settings.whisper_model,
        "cloud_stt_permitted": bool(settings.allow_cloud_processing),
        "max_audio_bytes": MAX_AUDIO_BYTES,
        "max_duration_seconds": int(MAX_AUDIO_DURATION_SECONDS),
    }


def _resolve_whisper_model_name() -> str:
    settings = get_settings()
    local_small = BASE_DIR / "data" / "voice" / "small.en"
    if (local_small / "model.bin").is_file() and settings.whisper_model == "base.en":
        return str(local_small)
    return settings.whisper_model or "base.en"


def _run_faster_whisper_sync(temp_path: str, model_name: str) -> dict[str, Any]:
    """Blocking faster-whisper transcription — always invoked via `asyncio.to_thread`."""
    from faster_whisper import WhisperModel  # type: ignore[import-not-found]

    model = _WHISPER_MODEL_CACHE.get(model_name)
    if model is None:
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        _WHISPER_MODEL_CACHE[model_name] = model

    segments, info = model.transcribe(temp_path, beam_size=1, vad_filter=True)
    text_parts = [seg.text.strip() for seg in segments if getattr(seg, "text", "").strip()]
    transcript = " ".join(text_parts).strip()
    return {
        "transcript": transcript,
        "language": getattr(info, "language", "en") or "en",
        "duration_seconds": float(getattr(info, "duration", 0.0) or 0.0),
        "backend": "faster-whisper",
    }


async def _run_openai_stt(
    data: bytes,
    *,
    filename: str,
    content_type: str,
) -> dict[str, Any]:
    """Cloud fallback via OpenAI Audio Transcriptions API (gated on allow_cloud_processing)."""
    settings = get_settings()
    if not settings.allow_cloud_processing:
        raise VoiceBackendUnavailableError(
            "Cloud STT fallback blocked because AEVRIT_ALLOW_CLOUD_PROCESSING=false."
        )
    api_key = settings.openai_api_key.strip()
    if not api_key:
        raise VoiceBackendUnavailableError(
            "OpenAI API key is not configured for cloud STT fallback."
        )

    url = "https://api.openai.com/v1/audio/transcriptions"
    headers = {"Authorization": f"Bearer {api_key}"}
    files = {"file": (filename, data, content_type)}
    form_data = {"model": "whisper-1", "response_format": "verbose_json"}
    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(url, headers=headers, files=files, data=form_data)
        resp.raise_for_status()
        payload = resp.json()

    return {
        "transcript": str(payload.get("text") or "").strip(),
        "language": str(payload.get("language") or "en"),
        "duration_seconds": float(payload.get("duration") or 0.0),
        "backend": "openai-whisper",
    }


async def transcribe_audio_bytes(
    data: bytes,
    *,
    content_type: str | None = None,
    filename: str | None = None,
    duration_seconds: float | None = None,
) -> dict[str, Any]:
    """Validate and transcribe audio bytes via local faster-whisper or opt-in OpenAI fallback."""
    resolved_mime, resolved_ext = validate_audio_input(
        data,
        content_type=content_type,
        filename=filename,
        duration_seconds=duration_seconds,
    )

    if _is_faster_whisper_installed():
        model_name = _resolve_whisper_model_name()
        fd, temp_path = tempfile.mkstemp(prefix="jarvis_stt_", suffix=resolved_ext)
        try:
            with os.fdopen(fd, "wb") as tmp_file:
                tmp_file.write(data)
            result = await asyncio.to_thread(_run_faster_whisper_sync, temp_path, model_name)
            return result
        finally:
            try:
                Path(temp_path).unlink(missing_ok=True)
            except Exception as exc:
                log.warning("Failed to remove temp STT file %s: %s", temp_path, exc)

    if _is_openai_stt_available():
        safe_name = Path(filename or f"audio{resolved_ext}").name
        return await _run_openai_stt(data, filename=safe_name, content_type=resolved_mime)

    raise VoiceBackendUnavailableError(
        "No STT backend available. Install local support with `pip install faster-whisper` "
        "or enable AEVRIT_ALLOW_CLOUD_PROCESSING=true with AEVRIT_OPENAI_API_KEY."
    )
