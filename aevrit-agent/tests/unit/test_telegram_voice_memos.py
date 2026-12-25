"""Unit tests for Phase 6C Telegram Voice Memo integration (fail-closed, sendAudio MP3, approval cards)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.approvals import service as approval_service
from backend.database.session import init_db
from backend.integrations.telegram.bot import MAX_CALLBACK_DATA_BYTES, TelegramApprovalBot


@pytest.fixture(autouse=True)
def _ensure_db():
    init_db()


def _make_voice_update(chat_id: int, *, duration: int = 5, file_size: int = 1024) -> dict:
    return {
        "update_id": 100,
        "message": {
            "message_id": 1,
            "chat": {"id": chat_id},
            "voice": {
                "file_id": "tg_voice_123",
                "duration": duration,
                "file_size": file_size,
                "mime_type": "audio/ogg;codecs=opus",
            },
        },
    }


@pytest.mark.asyncio
async def test_telegram_voice_fail_closed_empty_allowlist_and_unauthorized_chat():
    disabled_bot = TelegramApprovalBot(bot_token="123:ABC", allowed_chat_ids=[])
    res_disabled = await disabled_bot.process_update(_make_voice_update(999))
    assert res_disabled["ok"] is False
    assert res_disabled["reason"] == "bot_disabled_fail_closed"

    bot = TelegramApprovalBot(bot_token="123:ABC", allowed_chat_ids=["42"])
    res_unauth = await bot.process_update(_make_voice_update(999))
    assert res_unauth["ok"] is False
    assert res_unauth["reason"] == "unauthorized_chat_id"


@pytest.mark.asyncio
async def test_telegram_voice_rejects_over_duration_and_size_before_getfile():
    bot = TelegramApprovalBot(bot_token="123:ABC", allowed_chat_ids=["42"])
    mock_client = MagicMock()
    mock_client.get = AsyncMock()
    mock_client.post = AsyncMock(return_value=MagicMock(raise_for_status=lambda: None))

    with patch("backend.integrations.telegram.bot.get_runtime_config", return_value={"voice_enabled": True}):
        r_dur = await bot.process_update(_make_voice_update(42, duration=125), http_client=mock_client)
        assert r_dur["reason"] == "duration_limit_exceeded"
        assert not mock_client.get.called, "getFile must NOT be called when duration > 120s"

        r_size = await bot.process_update(_make_voice_update(42, file_size=20 * 1024 * 1024), http_client=mock_client)
        assert r_size["reason"] == "size_limit_exceeded"
        assert not mock_client.get.called, "getFile must NOT be called when file_size > 15 MB"


@pytest.mark.asyncio
async def test_telegram_voice_sends_mp3_via_sendaudio_and_pushes_approval_cards():
    created = approval_service.request_approval(
        action_type="professor_email",
        agent_type="professor_email",
        recipient="faculty@stanford.edu",
        summary="Telegram voice card test",
        payload={"to": "faculty@stanford.edu", "subject": "Hi", "body": "Body"},
    )
    aid = created["id"]

    bot = TelegramApprovalBot(bot_token="123:ABC", allowed_chat_ids=["42"])
    posted_calls: list[tuple[str, dict]] = []

    async def fake_post(url: str, **kwargs):
        posted_calls.append((url, kwargs))
        return MagicMock(raise_for_status=lambda: None)

    mock_client = MagicMock()
    mock_client.post = fake_post

    with (
        patch("backend.integrations.telegram.bot.get_runtime_config", return_value={"voice_enabled": True, "voice_tts_enabled": True, "telegram_voice_reply": True, "dry_run": True}),
        patch.object(bot, "_download_telegram_file", AsyncMock(return_value=b"ogg-bytes")),
        patch("backend.voice.stt.transcribe_audio_bytes", AsyncMock(return_value={"transcript": "Approve and send all emails"})),
        patch(
            "backend.voice.intent_router.route_voice_command",
            AsyncMock(
                return_value={
                    "transcript": "Approve and send all emails",
                    "intent": "blocked_execution_attempt",
                    "reply_text": "Safety block: voice cannot approve or send.",
                    "pending_approval_ids": [aid],
                    "safety_blocked": True,
                }
            ),
        ),
        patch("backend.voice.tts.synthesize_neural_speech", AsyncMock(return_value=(b"ID3mp3", "edge-tts"))),
    ):
        res = await bot.process_update(_make_voice_update(42), http_client=mock_client)

    assert res["ok"] is True
    assert res["safety_blocked"] is True
    assert res["audio_sent"] is True
    assert res["cards_sent"] == 1

    urls = [u for u, _ in posted_calls]
    assert any(u.endswith("/sendAudio") for u in urls), "MP3 replies must use sendAudio"
    assert not any(u.endswith("/sendVoice") for u in urls)
    send_audio_kwargs = next(kw for u, kw in posted_calls if u.endswith("/sendAudio"))
    assert send_audio_kwargs["files"]["audio"][0] == "jarvis_reply.mp3"

    card_calls = [kw for u, kw in posted_calls if u.endswith("/sendMessage") and "reply_markup" in (kw.get("json") or {})]
    assert len(card_calls) == 1
    buttons = card_calls[0]["json"]["reply_markup"]["inline_keyboard"][0]
    for btn in buttons:
        assert len(btn["callback_data"].encode("utf-8")) < MAX_CALLBACK_DATA_BYTES


@pytest.mark.asyncio
async def test_telegram_voice_tts_error_does_not_fail_text_reply():
    bot = TelegramApprovalBot(bot_token="123:ABC", allowed_chat_ids=["42"])
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=MagicMock(raise_for_status=lambda: None))

    with (
        patch("backend.integrations.telegram.bot.get_runtime_config", return_value={"voice_enabled": True, "voice_tts_enabled": True, "telegram_voice_reply": True, "dry_run": True}),
        patch.object(bot, "_download_telegram_file", AsyncMock(return_value=b"ogg-bytes")),
        patch("backend.voice.stt.transcribe_audio_bytes", AsyncMock(return_value={"transcript": "pipeline summary"})),
        patch(
            "backend.voice.intent_router.route_voice_command",
            AsyncMock(
                return_value={
                    "transcript": "pipeline summary",
                    "intent": "pipeline_summary",
                    "reply_text": "All clear.",
                    "pending_approval_ids": [],
                    "safety_blocked": False,
                }
            ),
        ),
        patch("backend.voice.tts.synthesize_neural_speech", AsyncMock(side_effect=RuntimeError("TTS boom"))),
    ):
        res = await bot.process_update(_make_voice_update(42), http_client=mock_client)

    assert res["ok"] is True
    assert res["audio_sent"] is False
    assert mock_client.post.called
