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

    async def send_text_message(
        self,
        chat_id: int | str,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        if not self.is_chat_allowed(chat_id):
            return
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        payload: dict[str, Any] = {
            "chat_id": str(chat_id),
            "text": (text or "").strip()[:4000],
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        owns_client = http_client is None
        client = http_client or httpx.AsyncClient(timeout=15.0)
        try:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
        finally:
            if owns_client:
                await client.aclose()

    async def send_audio_reply(
        self,
        chat_id: int | str,
        audio_bytes: bytes,
        *,
        filename: str = "jarvis_reply.mp3",
        caption: str = "",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        """Send MP3 neural TTS reply via Telegram `sendAudio` (no ffmpeg transcoding required)."""
        if not self.is_chat_allowed(chat_id) or not audio_bytes:
            return
        url = f"https://api.telegram.org/bot{self.bot_token}/sendAudio"
        files = {"audio": (filename, audio_bytes, "audio/mpeg")}
        data: dict[str, Any] = {"chat_id": str(chat_id), "title": "JARVIS Reply"}
        if caption:
            data["caption"] = caption[:1000]
        owns_client = http_client is None
        client = http_client or httpx.AsyncClient(timeout=30.0)
        try:
            resp = await client.post(url, data=data, files=files)
            resp.raise_for_status()
        finally:
            if owns_client:
                await client.aclose()

    async def _download_telegram_file(
        self,
        file_id: str,
        *,
        http_client: httpx.AsyncClient,
    ) -> bytes:
        meta_url = f"https://api.telegram.org/bot{self.bot_token}/getFile"
        meta_resp = await http_client.get(meta_url, params={"file_id": file_id})
        meta_resp.raise_for_status()
        file_path = str((meta_resp.json().get("result") or {}).get("file_path") or "").strip()
        if not file_path:
            raise ValueError("Telegram getFile did not return a file_path.")
        dl_url = f"https://api.telegram.org/file/bot{self.bot_token}/{file_path}"
        dl_resp = await http_client.get(dl_url)
        dl_resp.raise_for_status()
        return dl_resp.content

    async def process_update(
        self,
        update: dict[str, Any],
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        """Async update dispatcher handling callback queries AND fail-closed voice memos."""
        if not self.enabled:
            return {
                "ok": False,
                "handled": False,
                "reason": "bot_disabled_fail_closed",
                "message": "Telegram bridge disabled (empty token or allowed chat IDs).",
            }

        if isinstance(update.get("callback_query"), dict):
            return self.handle_update(update)

        msg = update.get("message")
        if not isinstance(msg, dict):
            return {"ok": True, "handled": False, "reason": "ignored_update"}

        voice_obj = msg.get("voice") or msg.get("audio")
        if not isinstance(voice_obj, dict):
            return {"ok": True, "handled": False, "reason": "ignored_non_voice_message"}

        chat = msg.get("chat") or {}
        chat_id = chat.get("id")
        if not self.is_chat_allowed(chat_id):
            log.warning("Rejected unauthorized Telegram voice memo from chat_id=%s", chat_id)
            return {
                "ok": False,
                "handled": False,
                "reason": "unauthorized_chat_id",
                "chat_id": str(chat_id),
            }

        rt_cfg = get_runtime_config()
        owns_client = http_client is None
        client = http_client or httpx.AsyncClient(timeout=30.0)
        try:
            if not bool(rt_cfg.get("voice_enabled", True)):
                disabled_msg = "Voice commands are currently disabled in Settings."
                await self.send_text_message(chat_id, disabled_msg, http_client=client)
                return {
                    "ok": False,
                    "handled": True,
                    "reason": "voice_disabled",
                    "message": disabled_msg,
                }

            from backend.voice.intent_router import route_voice_command
            from backend.voice.stt import (
                MAX_AUDIO_BYTES,
                MAX_AUDIO_DURATION_SECONDS,
                VoiceBackendUnavailableError,
                transcribe_audio_bytes,
            )

            duration = float(voice_obj.get("duration") or 0.0)
            file_size = int(voice_obj.get("file_size") or 0)
            if duration > MAX_AUDIO_DURATION_SECONDS:
                err_msg = f"Voice memo rejected: duration {int(duration)}s exceeds {int(MAX_AUDIO_DURATION_SECONDS)}s limit."
                await self.send_text_message(chat_id, err_msg, http_client=client)
                return {"ok": False, "handled": True, "reason": "duration_limit_exceeded", "message": err_msg}
            if file_size > MAX_AUDIO_BYTES:
                err_msg = f"Voice memo rejected: file size exceeds {MAX_AUDIO_BYTES // (1024 * 1024)} MB limit."
                await self.send_text_message(chat_id, err_msg, http_client=client)
                return {"ok": False, "handled": True, "reason": "size_limit_exceeded", "message": err_msg}

            file_id = str(voice_obj.get("file_id") or "").strip()
            if not file_id:
                return {"ok": False, "handled": True, "reason": "missing_file_id"}

            audio_bytes = await self._download_telegram_file(file_id, http_client=client)
            mime_type = str(voice_obj.get("mime_type") or "audio/ogg")
            file_name = str(voice_obj.get("file_name") or ("voice.ogg" if "voice" in msg else "audio.mp3"))

            try:
                stt_res = await transcribe_audio_bytes(
                    audio_bytes,
                    content_type=mime_type,
                    filename=file_name,
                    duration_seconds=duration or None,
                )
            except VoiceBackendUnavailableError as exc:
                err_msg = f"STT unavailable: {exc}"
                await self.send_text_message(chat_id, err_msg, http_client=client)
                return {"ok": False, "handled": True, "reason": "stt_unavailable", "error": str(exc)}

            transcript = str(stt_res.get("transcript") or "").strip()
            routed = await route_voice_command(transcript)
            reply_text = str(routed.get("reply_text") or "")
            intent = str(routed.get("intent") or "")
            pending_ids = list(routed.get("pending_approval_ids") or [])

            formatted_reply = f"Heard: \"{transcript}\"\n[{intent}]\n\n{reply_text}"
            await self.send_text_message(chat_id, formatted_reply, http_client=client)

            # Optional MP3 audio reply via sendAudio (resilient: never fails text reply)
            audio_sent = False
            if bool(rt_cfg.get("telegram_voice_reply", False)) and bool(rt_cfg.get("voice_tts_enabled", True)):
                try:
                    from backend.voice.tts import synthesize_neural_speech

                    mp3_bytes, _backend = await synthesize_neural_speech(reply_text)
                    await self.send_audio_reply(
                        chat_id,
                        mp3_bytes,
                        filename="jarvis_reply.mp3",
                        http_client=client,
                    )
                    audio_sent = True
                except Exception as exc:
                    log.warning("Telegram MP3 voice reply failed (text reply succeeded): %s", exc)

            # Push up to 3 tappable approval cards when listing or blocking execution attempts
            cards_sent = 0
            if intent in {"list_pending_approvals", "blocked_execution_attempt"} and pending_ids:
                dry_run = bool(rt_cfg.get("dry_run", True))
                for aid in pending_ids[:3]:
                    item = approval_service.get_approval(aid)
                    if item is None:
                        continue
                    card = format_approval_card(item, dry_run=dry_run)
                    await self.send_text_message(
                        chat_id,
                        card["text"],
                        reply_markup=card["reply_markup"],
                        http_client=client,
                    )
                    cards_sent += 1

            return {
                "ok": True,
                "handled": True,
                "transcript": transcript,
                "intent": intent,
                "safety_blocked": bool(routed.get("safety_blocked")),
                "audio_sent": audio_sent,
                "cards_sent": cards_sent,
                "reply_text": reply_text,
            }
        finally:
            if owns_client:
                await client.aclose()

    async def send_dossier_ready_alert(
        self,
        dossier: dict[str, Any],
        approval_ids: list[str] | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        """Push a resilient, fail-closed alert when a reply-triggered Prep Dossier is ready.

        Sends concise summary + tappable approval cards (`ap:<id>` / `rj:<id>`) for staged
        Calendar prep blocks. Never raises out to break dossier creation.
        """
        if not self.enabled:
            return {"ok": False, "sent": False, "reason": "bot_disabled_fail_closed"}
        dtype = str(dossier.get("dossier_type") or "prep")
        title = str(dossier.get("title") or "Prep Dossier")
        summary = str(dossier.get("summary") or "")[:240]
        text = f"Reply Detected — Prep Dossier Ready\n[{dtype}] {title}\n{summary}"
        ids = list(approval_ids or dossier.get("calendar_approval_ids") or [])
        dry_run = bool(get_runtime_config().get("dry_run", True))

        sent_chats = 0
        cards_sent = 0
        errors: list[str] = []
        owns_client = http_client is None
        client = http_client or httpx.AsyncClient(timeout=15.0)
        try:
            for cid in sorted(self.allowed_chat_ids):
                try:
                    await self.send_text_message(cid, text, http_client=client)
                    sent_chats += 1
                    for aid in ids[:2]:
                        item = approval_service.get_approval(aid)
                        if item is None:
                            continue
                        card = format_approval_card(item, dry_run=dry_run)
                        await self.send_text_message(
                            cid,
                            card["text"],
                            reply_markup=card["reply_markup"],
                            http_client=client,
                        )
                        cards_sent += 1
                except Exception as exc:
                    log.warning("Telegram dossier alert failed for chat_id=%s: %s", cid, exc)
                    errors.append(str(exc))
        finally:
            if owns_client:
                await client.aclose()
        return {
            "ok": sent_chats > 0 or not errors,
            "sent": sent_chats > 0,
            "sent_chats": sent_chats,
            "cards_sent": cards_sent,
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
                outcome = await self.process_update(update, http_client=client)
                outcomes.append(outcome)
                cb = update.get("callback_query")
                if isinstance(cb, dict) and cb.get("id"):
                    await self._answer_callback(
                        client,
                        str(cb["id"]),
                        outcome.get("message") or outcome.get("reason") or "Processed",
                    )
        return outcomes
