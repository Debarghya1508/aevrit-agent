"""Unit tests for fail-closed Telegram Quick-Approve Bot (Phase 5)."""
from __future__ import annotations

import pytest
from sqlalchemy import delete

from backend.approvals import service as approval_service
from backend.database.models import (
    Approval,
    ApprovalEvent,
    ExternalAction,
    PaperSource,
    ProfessorContact,
    UsedApprovalNonce,
)
from backend.database.session import init_db, session_scope
from backend.integrations.telegram.bot import (
    MAX_CALLBACK_DATA_BYTES,
    TelegramApprovalBot,
    build_callback_data,
    format_approval_card,
    parse_callback_data,
)


@pytest.fixture(autouse=True)
def _clean_tables():
    init_db()
    with session_scope() as session:
        session.execute(delete(UsedApprovalNonce))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval))
        session.execute(delete(PaperSource))
        session.execute(delete(ProfessorContact))
    yield
    with session_scope() as session:
        session.execute(delete(UsedApprovalNonce))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval))
        session.execute(delete(PaperSource))
        session.execute(delete(ProfessorContact))


def _stage_sample_approval(note: str = "test-card") -> dict:
    return approval_service.request_approval(
        action_type="system_action",
        payload={"note": note},
        summary=f"Test approval card ({note})",
        agent_type="system_action",
    )


def test_callback_data_strictly_under_64_bytes():
    uuid_hex_id = "a" * 32
    ap_data = build_callback_data("approve", uuid_hex_id)
    rj_data = build_callback_data("reject", uuid_hex_id)
    assert len(ap_data.encode("utf-8")) < MAX_CALLBACK_DATA_BYTES
    assert len(rj_data.encode("utf-8")) < MAX_CALLBACK_DATA_BYTES
    assert parse_callback_data(ap_data) == ("approve", uuid_hex_id)
    assert parse_callback_data(rj_data) == ("reject", uuid_hex_id)

    with pytest.raises(ValueError, match="64-byte"):
        build_callback_data("approve", "x" * 70)


def test_format_approval_card_uses_compact_buttons():
    ap = _stage_sample_approval()
    card = format_approval_card(ap, dry_run=True)
    buttons = card["reply_markup"]["inline_keyboard"][0]
    assert len(buttons) == 2
    for btn in buttons:
        assert len(btn["callback_data"].encode("utf-8")) < MAX_CALLBACK_DATA_BYTES
    assert "[DRY_RUN]" in card["text"]


def test_empty_allowlist_fails_closed():
    ap = _stage_sample_approval()
    bot = TelegramApprovalBot(bot_token="fake-token", allowed_chat_ids=[])
    assert bot.enabled is False
    res = bot.handle_update(
        {
            "callback_query": {
                "id": "cb1",
                "data": build_callback_data("approve", ap["id"]),
                "message": {"chat": {"id": 12345}},
            }
        }
    )
    assert res["ok"] is False
    assert res["reason"] == "bot_disabled_fail_closed"
    assert approval_service.get_approval(ap["id"])["status"] == "pending"


def test_unauthorized_chat_id_rejected():
    ap = _stage_sample_approval()
    bot = TelegramApprovalBot(bot_token="fake-token", allowed_chat_ids=["99999"])
    res = bot.handle_update(
        {
            "callback_query": {
                "id": "cb2",
                "data": build_callback_data("approve", ap["id"]),
                "message": {"chat": {"id": 11111}},
            }
        }
    )
    assert res["ok"] is False
    assert res["reason"] == "unauthorized_chat_id"
    assert approval_service.get_approval(ap["id"])["status"] == "pending"


def test_authorized_approve_and_reject_route_through_gate(monkeypatch):
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-phase5-hmac-key-0123456789abcdef")

    ap1 = _stage_sample_approval("approve-case")
    ap2 = _stage_sample_approval("reject-case")
    bot = TelegramApprovalBot(bot_token="fake-token", allowed_chat_ids=["77777"])

    approve_res = bot.handle_update(
        {
            "callback_query": {
                "id": "cb3",
                "data": build_callback_data("approve", ap1["id"]),
                "message": {"chat": {"id": 77777}},
            }
        }
    )
    assert approve_res["ok"] is True
    assert approve_res["actor"] == "telegram:77777"
    assert approve_res["status"] == "DRY_RUN completed"

    reject_res = bot.handle_update(
        {
            "callback_query": {
                "id": "cb4",
                "data": build_callback_data("reject", ap2["id"]),
                "message": {"chat": {"id": 77777}},
            }
        }
    )
    assert reject_res["ok"] is True
    assert reject_res["status"] == "rejected"
    assert approval_service.get_approval(ap2["id"])["status"] == "rejected"
