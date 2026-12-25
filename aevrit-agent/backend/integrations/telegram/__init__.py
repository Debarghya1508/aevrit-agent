"""Fail-closed Telegram quick-approve bridge (local long-polling)."""
from backend.integrations.telegram.bot import (
    TelegramApprovalBot,
    build_callback_data,
    format_approval_card,
    parse_callback_data,
)

__all__ = [
    "TelegramApprovalBot",
    "build_callback_data",
    "format_approval_card",
    "parse_callback_data",
]
