"""Fail-closed Telegram Quick-Approve Bot using local long-polling.

Safety invariants:
1. STRICT FAIL-CLOSED ALLOWLIST: If `AEVRIT_TELEGRAM_BOT_TOKEN` or
   `AEVRIT_TELEGRAM_ALLOWED_CHAT_IDS` is empty, the bot stays disabled and ignores/rejects
   every incoming update.
2. Any `chat_id` not explicitly present in `AEVRIT_TELEGRAM_ALLOWED_CHAT_IDS` is rejected.
3. Inline button `callback_data` is guaranteed strictly under Telegram's 64-byte limit
   (format: `ap:<approval_id>` / `rj:<approval_id>`).
4. Zero side-door execution: callbacks invoke the exact same `approvals.decide(...)` and
   executor functions using human actor `telegram:<chat_id>`.
"""
from __future__ import annotations

import logging
from typing import Any, Callable

import httpx

from backend.approvals import service as approval_service
from backend.approvals.executor import assert_executable_approval
from backend.approvals.guards import GuardViolationError
from backend.core.configuration import get_settings
from backend.core.runtime_config import get_runtime_config

log = logging.getLogger("aevrit.telegram")

MAX_CALLBACK_DATA_BYTES = 64


def build_callback_data(action: str, approval_id: str) -> str:
    """Build compact inline button callback_data strictly under Telegram's 64-byte limit."""
    prefix_map = {"approve": "ap", "reject": "rj"}
    prefix = prefix_map.get(action, action)
    if prefix not in {"ap", "rj"}:
        raise ValueError(f"Unsupported Telegram callback action: {action}")
    data = f"{prefix}:{approval_id}"
    encoded = data.encode("utf-8")
    if len(encoded) >= MAX_CALLBACK_DATA_BYTES:
        raise ValueError(
            f"callback_data exceeds Telegram 64-byte limit ({len(encoded)} bytes): {data}"
        )
    return data


def parse_callback_data(raw: str) -> tuple[str, str]:
    """Parse `ap:<id>` / `rj:<id>` into `(decision, approval_id)`."""
    text = (raw or "").strip()
    if ":" not in text:
        raise ValueError("Invalid callback_data format.")
    prefix, approval_id = text.split(":", 1)
    if prefix == "ap":
        return "approve", approval_id.strip()
    if prefix == "rj":
        return "reject", approval_id.strip()
    raise ValueError(f"Unknown callback prefix: '{prefix}'.")


def format_approval_card(approval: dict[str, Any], *, dry_run: bool = True) -> dict[str, Any]:
    """Format a concise Telegram approval card with compact inline buttons (< 64 bytes)."""
    aid = str(approval.get("id") or "")
    agent_type = str(approval.get("agent_type") or approval.get("action_type") or "action")
    recipient = str(approval.get("recipient") or (approval.get("payload") or {}).get("to") or "")
    summary = str(approval.get("summary") or "")[:240]
    score = approval.get("match_score")
    mode = "DRY_RUN" if dry_run else "LIVE"

    lines = [
        f"[{mode}] Approval Needed · {agent_type}",
        f"ID: {aid[:12]}",
    ]
    if recipient:
        lines.append(f"To: {recipient}")
    if score is not None:
        lines.append(f"Fit Score: {score}/100")
    if summary:
        lines.append(f"Summary: {summary}")

    return {
        "text": "\n".join(lines),
        "reply_markup": {
            "inline_keyboard": [
                [
                    {
                        "text": "Approve & Execute",
                        "callback_data": build_callback_data("approve", aid),
                    },
                    {
                        "text": "Reject",
                        "callback_data": build_callback_data("reject", aid),
                    },
                ]
            ]
        },
    }


def _default_execute_approved(approval_id: str, *, actor: str) -> dict[str, Any]:
    """Execute an approved action through the same hard-gated executor layer as FastAPI."""
    item = approval_service.get_approval(approval_id)
    if item is None:
        raise PermissionError(f"Approval '{approval_id}' not found.")

    action_type = item.get("action_type") or item.get("agent_type") or ""
    payload = dict(item.get("payload") or {})
    ph = item.get("payload_hash") or ""
    rt_cfg = get_runtime_config()
    dry_run = bool(rt_cfg["dry_run"])

    # Hard gate check + single-use HMAC nonce consumption
    assert_executable_approval(
        approval_id,
        actor=actor,
        payload=payload,
        consume_token=True,
        enforce_guards=True,
    )

    if action_type in {"professor_email", "followup_email"}:
        from backend.agents.prof_outreach import executor as prof_executor

        return prof_executor.execute_professor_email_approval(
            approval_id,
            actor=actor,
            gate_already_consumed=True,
        )
    if action_type == "job_apply":
        from backend.agents.job_hunter import executor as job_executor

        return job_executor.execute_job_apply_approval(
            approval_id,
            actor=actor,
            gate_already_consumed=True,
        )

    exec_id, _ = approval_service.begin_execution(action_type, payload, approval_id=approval_id)
    if dry_run:
        res = {
            "dry_run": True,
            "simulated": True,
            "action_type": action_type,
            "payload_hash": ph,
            "message": "DRY_RUN=true: simulated via Telegram approval bridge.",
        }
        approval_service.complete_execution(exec_id, action_type, ph, True, res)
        return {"executed": True, "dry_run": True, "result": res}
    approval_service.complete_execution(
        exec_id,
        action_type,
        ph,
        False,
        error="Unsupported live action via Telegram bridge",
    )
    return {"executed": False, "dry_run": False, "error": f"Unsupported action_type: {action_type}"}


class TelegramApprovalBot:
    """Fail-closed local long-polling Telegram bot for quick-approve callbacks."""

    def __init__(
        self,
        *,
        bot_token: str | None = None,
        allowed_chat_ids: list[str] | set[str] | None = None,
        executor_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        settings = get_settings()
        self.bot_token = (bot_token if bot_token is not None else settings.telegram_bot_token).strip()
        raw_ids = allowed_chat_ids if allowed_chat_ids is not None else settings.telegram_allowed_chat_id_list
        self.allowed_chat_ids: frozenset[str] = frozenset(
            str(cid).strip() for cid in raw_ids if str(cid).strip()
        )
        self._executor_fn = executor_fn or _default_execute_approved
        self._offset: int | None = None

    @property
    def enabled(self) -> bool:
        """Fail-closed: disabled unless BOTH token and non-empty allowlist are configured."""
        return bool(self.bot_token) and len(self.allowed_chat_ids) > 0

    def is_chat_allowed(self, chat_id: int | str | None) -> bool:
        if not self.enabled or chat_id is None:
            return False
        return str(chat_id).strip() in self.allowed_chat_ids

    def handle_update(self, update: dict[str, Any]) -> dict[str, Any]:
        """Process one Telegram update dictionary deterministically (fail-closed)."""
        if not self.enabled:
            return {
                "ok": False,
                "handled": False,
                "reason": "bot_disabled_fail_closed",
                "message": "Telegram bridge disabled (empty token or allowed chat IDs).",
            }

        cb = update.get("callback_query")
        if not isinstance(cb, dict):
            return {"ok": True, "handled": False, "reason": "ignored_non_callback"}

        msg = cb.get("message") or {}
        chat = msg.get("chat") or {}
        chat_id = chat.get("id")
        if not self.is_chat_allowed(chat_id):
            log.warning("Rejected unauthorized Telegram callback from chat_id=%s", chat_id)
            return {
                "ok": False,
                "handled": False,
                "reason": "unauthorized_chat_id",
                "chat_id": str(chat_id),
            }

        raw_data = str(cb.get("data") or "")
        try:
            decision, approval_id = parse_callback_data(raw_data)
        except ValueError as exc:
            return {"ok": False, "handled": True, "reason": "invalid_callback_data", "error": str(exc)}

        actor = f"telegram:{str(chat_id).strip()}"
        try:
            decided = approval_service.decide(approval_id, decision, actor=actor)
        except Exception as exc:
            return {
                "ok": False,
                "handled": True,
                "decision": decision,
                "approval_id": approval_id,
                "actor": actor,
                "error": str(exc),
                "message": f"Failed to {decision} {approval_id}: {exc}",
            }

        if decision == "reject":
            return {
                "ok": True,
                "handled": True,
                "decision": "reject",
                "approval_id": approval_id,
                "actor": actor,
                "status": decided.get("status", "rejected"),
                "message": f"Rejected approval {approval_id[:12]} via {actor}.",
            }

        # Approved -> execute through the exact same hard-gated path
        try:
            exec_res = self._executor_fn(approval_id, actor=actor)
        except (PermissionError, GuardViolationError) as exc:
            return {
                "ok": False,
                "handled": True,
                "decision": "approve",
                "approval_id": approval_id,
                "actor": actor,
                "error": str(exc),
                "message": f"Execution blocked: {exc}",
            }
        except Exception as exc:
            return {
                "ok": False,
                "handled": True,
                "decision": "approve",
                "approval_id": approval_id,
                "actor": actor,
                "error": str(exc),
                "message": f"Execution error: {exc}",
            }

        status_label = (
            "DRY_RUN completed"
            if exec_res.get("dry_run")
            else str(exec_res.get("status") or exec_res.get("result", {}).get("status") or "completed")
        )
        if exec_res.get("needs_human_handoff"):
            status_label = "needs_human_handoff"
        return {
            "ok": True,
            "handled": True,
            "decision": "approve",
            "approval_id": approval_id,
            "actor": actor,
            "status": status_label,
            "execution": exec_res,
            "message": f"Approved {approval_id[:12]} via {actor} -> {status_label}",
        }

    async def _answer_callback(self, client: httpx.AsyncClient, callback_id: str, text: str) -> None:
        if not callback_id:
            return
        url = f"https://api.telegram.org/bot{self.bot_token}/answerCallbackQuery"
        await client.post(url, json={"callback_query_id": callback_id, "text": text[:190]})

    async def send_briefing_message(
        self,
        text: str,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        """Push a read-only research briefing summary strictly to allowlisted chat IDs.

        Fail-closed: returns disabled error if bot token or allowed chat IDs are empty.
        """
        if not self.enabled:
            return {
                "ok": False,
                "sent_count": 0,
                "reason": "bot_disabled_fail_closed",
                "message": "Telegram bridge disabled (empty token or allowed chat IDs).",
            }
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        safe_text = (text or "").strip()[:4000]
        if not safe_text:
            return {"ok": False, "sent_count": 0, "reason": "empty_message"}

        sent_to: list[str] = []
        errors: list[dict[str, str]] = []
        owns_client = http_client is None
        client = http_client or httpx.AsyncClient(timeout=15.0)
        try:
            for chat_id in sorted(self.allowed_chat_ids):
                try:
                    resp = await client.post(
                        url,
                        json={"chat_id": chat_id, "text": safe_text, "disable_web_page_preview": True},
                    )
                    resp.raise_for_status()
                    sent_to.append(chat_id)
                except Exception as exc:
                    log.warning("Failed to push Telegram briefing to chat_id=%s: %s", chat_id, exc)
                    errors.append({"chat_id": chat_id, "error": str(exc)})
        finally:
            if owns_client:
                await client.aclose()

        return {
            "ok": len(sent_to) > 0,
            "sent_count": len(sent_to),
            "sent_to": sent_to,
            "errors": errors,
        }

    async def poll_once(self, *, timeout: int = 20) -> list[dict[str, Any]]:
        """Run one long-polling cycle against Telegram Bot API (no public webhook required)."""
        if not self.enabled:
            return []
        params: dict[str, Any] = {"timeout": int(timeout)}
        if self._offset is not None:
            params["offset"] = self._offset
        url = f"https://api.telegram.org/bot{self.bot_token}/getUpdates"
        outcomes: list[dict[str, Any]] = []
        async with httpx.AsyncClient(timeout=timeout + 10) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            for update in data.get("result") or []:
                uid = update.get("update_id")
                if isinstance(uid, int):
                    self._offset = uid + 1
                outcome = self.handle_update(update)
                outcomes.append(outcome)
                cb = update.get("callback_query")
                if isinstance(cb, dict) and cb.get("id"):
                    await self._answer_callback(
                        client,
                        str(cb["id"]),
                        outcome.get("message") or outcome.get("reason") or "Processed",
                    )
        return outcomes
