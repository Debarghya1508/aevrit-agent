"""Unit & FastAPI route tests for Phase 6C STT, TTS, MIME normalization, and dual-mode endpoints."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.core.configuration import Settings
from backend.voice import stt, tts


def test_normalize_mime_type_strips_codecs():
    assert stt.normalize_mime_type("audio/webm;codecs=opus") == "audio/webm"
    assert stt.normalize_mime_type("audio/ogg; codecs=opus") == "audio/ogg"
    assert stt.normalize_mime_type("AUDIO/WAV") == "audio/wav"
    assert stt.normalize_mime_type(None) == ""


def test_validate_audio_input_guards():
    mime, ext = stt.validate_audio_input(
        b"RIFFdata",
        content_type="audio/webm;codecs=opus",
        filename="mic.webm",
        duration_seconds=5.0,
    )
    assert mime == "audio/webm"
    assert ext == ".webm"

    with pytest.raises(ValueError, match="empty"):
        stt.validate_audio_input(b"", content_type="audio/webm")

    with pytest.raises(ValueError, match="maximum size"):
        stt.validate_audio_input(b"x" * (stt.MAX_AUDIO_BYTES + 1), content_type="audio/webm")

    with pytest.raises(ValueError, match="duration"):
        stt.validate_audio_input(b"abc", content_type="audio/ogg", duration_seconds=121.0)

    with pytest.raises(ValueError, match="Unsupported audio MIME"):
        stt.validate_audio_input(b"abc", content_type="application/x-msdownload")


@pytest.mark.asyncio
async def test_stt_offloads_to_thread_and_cleans_temp_file():
    captured_paths: list[str] = []

    def fake_fw(temp_path: str, model_name: str):
        captured_paths.append(temp_path)
        assert Path(temp_path).exists()
        return {
            "transcript": "hello jarvis",
            "language": "en",
            "duration_seconds": 1.2,
            "backend": "faster-whisper",
        }

    with (
        patch("backend.voice.stt._is_faster_whisper_installed", return_value=True),
        patch("backend.voice.stt._run_faster_whisper_sync", side_effect=fake_fw),
        patch("backend.voice.stt.asyncio.to_thread", wraps=asyncio.to_thread) as mock_to_thread,
    ):
        res = await stt.transcribe_audio_bytes(
            b"fake-webm-bytes",
            content_type="audio/webm;codecs=opus",
            filename="cmd.webm",
        )

    assert res["transcript"] == "hello jarvis"
    assert res["backend"] == "faster-whisper"
    assert mock_to_thread.called
    assert len(captured_paths) == 1
    assert not Path(captured_paths[0]).exists(), "Temp STT file must be deleted in finally"


@pytest.mark.asyncio
async def test_stt_and_tts_block_cloud_fallback_when_disallowed():
    no_cloud = Settings(allow_cloud_processing=False, openai_api_key="sk-test")
    with (
        patch("backend.voice.stt.get_settings", return_value=no_cloud),
        patch("backend.voice.stt._is_faster_whisper_installed", return_value=False),
    ):
        with pytest.raises(stt.VoiceBackendUnavailableError):
            await stt.transcribe_audio_bytes(b"abc", content_type="audio/ogg", filename="a.ogg")

    with (
        patch("backend.voice.tts.get_settings", return_value=no_cloud),
        patch("backend.voice.tts._is_edge_tts_installed", return_value=False),
        patch("backend.voice.tts.get_runtime_config", return_value={"voice_tts_enabled": True}),
    ):
        with pytest.raises(tts.VoiceTTSUnavailableError):
            await tts.synthesize_neural_speech("Hello world")


def test_sanitize_text_for_speech_strips_markdown_urls_and_caps_1500():
    raw = (
        "# Heading\n"
        "- **Bold** item with [arXiv paper](https://arxiv.org/abs/2501.00001) "
        "and raw https://example.com/path\n"
        "```python\nprint('secret')\n```\n"
        + ("A" * 2000)
    )
    cleaned = tts.sanitize_text_for_speech(raw)
    assert "```" not in cleaned
    assert "https://" not in cleaned
    assert "arXiv paper" in cleaned
    assert "**" not in cleaned
    assert len(cleaned) <= tts.MAX_TTS_CHARS
    assert cleaned.endswith("...")


@pytest.mark.asyncio
async def test_tts_respects_voice_tts_enabled_false():
    with (
        patch("backend.voice.tts.get_runtime_config", return_value={"voice_tts_enabled": False}),
        patch("backend.voice.tts._is_edge_tts_installed", return_value=True),
    ):
        status = tts.get_tts_status()
        assert status["tts_available"] is False
        assert status["voice_tts_enabled"] is False
        with pytest.raises(tts.VoiceTTSUnavailableError, match="disabled"):
            await tts.synthesize_neural_speech("Test speech")


def test_dual_mode_voice_endpoints_and_voice_disabled_403():
    from backend.main import app

    client = TestClient(app)

    # 1. voice_enabled=False -> HTTP 403 on both /api/voice/transcribe and /api/voice/command
    with patch("backend.main.runtime_config_svc.get_runtime_config", return_value={"voice_enabled": False, "voice_tts_enabled": True}):
        r1 = client.post("/api/voice/command", json={"transcript": "morning briefing"})
        r2 = client.post("/api/voice/transcribe", json={"audio_base64": "AAAA"})
        assert r1.status_code == 403
        assert r2.status_code == 403

    # 2. Dual-mode /api/voice/transcribe: multipart/form-data AND legacy JSON
    fake_stt = AsyncMock(
        return_value={
            "transcript": "hello world",
            "language": "en",
            "duration_seconds": 1.0,
            "backend": "faster-whisper",
        }
    )
    with (
        patch("backend.main.runtime_config_svc.get_runtime_config", return_value={"voice_enabled": True, "voice_tts_enabled": True}),
        patch("backend.voice.stt.transcribe_audio_bytes", fake_stt),
    ):
        rm = client.post(
            "/api/voice/transcribe",
            files={"file": ("voice.webm", b"fake-webm", "audio/webm;codecs=opus")},
        )
        assert rm.status_code == 200
        assert rm.json()["transcript"] == "hello world"

    with (
        patch("backend.main.runtime_config_svc.get_runtime_config", return_value={"voice_enabled": True, "voice_tts_enabled": True}),
        patch("backend.voice.transcription.transcribe_audio", return_value={"text": "legacy ok", "engine": "mock"}),
    ):
        rj = client.post("/api/voice/transcribe", json={"audio_base64": "AAAA"})
        assert rj.status_code == 200
        assert rj.json()["text"] == "legacy ok"

    # 3. Dual-mode /api/voice/command: multipart/form-data AND JSON
    fake_route = AsyncMock(
        return_value={
            "transcript": "show me my pending approvals",
            "intent": "list_pending_approvals",
            "reply_text": "You have 0 pending approvals.",
            "citations": [],
            "pending_approval_ids": [],
            "safety_blocked": False,
            "tts_available": False,
        }
    )
    with (
        patch("backend.main.runtime_config_svc.get_runtime_config", return_value={"voice_enabled": True, "voice_tts_enabled": True}),
        patch("backend.voice.stt.transcribe_audio_bytes", fake_stt),
        patch("backend.voice.intent_router.route_voice_command", fake_route),
    ):
        cm = client.post(
            "/api/voice/command",
            files={"file": ("cmd.webm", b"fake-webm", "audio/webm;codecs=opus")},
        )
        cj = client.post("/api/voice/command", json={"transcript": "show me my pending approvals"})
        assert cm.status_code == 200
        assert cm.json()["intent"] == "list_pending_approvals"
        assert cj.status_code == 200
        assert cj.json()["intent"] == "list_pending_approvals"
