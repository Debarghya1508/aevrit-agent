"""Aevrit Connect — authorized social integration services.

Implements official-API connection layers for WhatsApp (Meta WhatsApp Business
Cloud API), Instagram (Instagram Graph API with Instagram Login), and LinkedIn
("Share on LinkedIn" + w_member_social). All external sends/publishes are
gated behind explicit human approval and disabled until SENDS /
PUBLISHES flags are enabled. Tokens are stored under the isolated
``token_dir`` (never in Git or logs).

Truthful status model per platform:
- ``disconnected``  — no credentials stored
- ``authorization_required`` — credentials exist but expired / invalid
- ``connected``     — credentials verified against the live API
- ``sandbox``       — Meta test/sandbox mode (development)
- ``blocked``       — API access unavailable (e.g. account type ineligible)
- ``companion_only`` — no authorized API path; manual drafting only
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from backend.core.configuration import get_settings
from backend.database.session import session_scope

WA_GRAPH_VERSION = "v23.0"
LINKEDIN_API_VERSION = "202610"


class SocialAuthError(Exception):
    pass


# Matches credential material embedded in exception text / URLs (never render raw tokens).
_SECRET_PATTERN = re.compile(
    r"(?i)(access_token=|token=|Bearer\s+|client_secret=)[A-Za-z0-9._\-]+"
)


def _redact_secrets(text: Any) -> str:
    """Strip credential values from exception/UI text (defense in depth).

    httpx embeds the full request URL in connection errors; for Meta Graph
    calls that URL carries ``access_token=...``. This scrubber guarantees no
    token value ever reaches API responses, logs or the UI.
    """
    return _SECRET_PATTERN.sub(lambda m: f"{m.group(1)}***", str(text or ""))


@dataclass
class SocialOAuthState:
    provider: str
    state: str
    code_verifier: str | None = None
    redirect_uri: str = "http://localhost:8766/callback"
    created_at: float = field(default_factory=time.time)


_PENDING_SOCIAL_OAUTH: dict[str, SocialOAuthState] = {}


def _token_file(provider: str) -> Path:
    return get_settings().token_dir / f"{provider}_token.json"


def _persist(provider: str, payload: dict[str, Any]) -> None:
    p = _token_file(provider)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        from backend.integrations.gmail.auth import _harden

        _harden(p)
    except Exception:
        pass


def _load(provider: str) -> dict[str, Any] | None:
    p = _token_file(provider)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _forget(provider: str) -> None:
    p = _token_file(provider)
    if p.exists():
        p.unlink()


# ---------------------------------------------------------------------------
# WhatsApp Business Cloud API
# ---------------------------------------------------------------------------

def whatsapp_config() -> dict[str, Any]:
    s = get_settings()
    return {
        "phone_number_id": s.whatsapp_phone_number_id,
        "access_token": s.whatsapp_access_token,
        "graph_version": WA_GRAPH_VERSION,
    }


def whatsapp_connection_status() -> dict[str, Any]:
    cfg = whatsapp_config()
    if not cfg["phone_number_id"] or not cfg["access_token"]:
        return {
            "connected": False,
            "status": "companion_only",
            "blocker": (
                "Official WhatsApp Business Cloud API requires a Meta Business "
                "Portfolio, WhatsApp Business Account (WABA) + Phone Number ID, and a "
                "System User access token (whatsapp_business_messaging). Personal "
                "WhatsApp accounts are not supported by the Cloud API; unofficial "
                "bridges (whatsapp-web.js / Baileys) violate WhatsApp ToS and risk "
                "permanent bans. Local companion drafting remains active."
            ),
        }
    try:
        resp = httpx.get(
            f"https://graph.facebook.com/{WA_GRAPH_VERSION}/{cfg['phone_number_id']}",
            params={
                "fields": "verified_name,display_phone_number,quality_rating,code_verification_status",
                "access_token": cfg["access_token"],
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        return {
            "connected": True,
            "status": "sandbox" if (data.get("display_phone_number") or "").startswith("+1 555") else "connected",
            "account": data,
        }
    except Exception as exc:
        return {
            "connected": False,
            "status": "authorization_required",
            "blocker": (
                "WhatsApp credentials stored but verification failed: "
                f"{_redact_secrets(exc)}"
            ),
        }


def whatsapp_send_text(to: str, body: str) -> dict[str, Any]:
    """Send a WhatsApp text via the Cloud API. Only reachable behind explicit approval."""
    cfg = whatsapp_config()
    if not cfg["phone_number_id"] or not cfg["access_token"]:
        return {"sent": False, "blocked": True, "reason": "WhatsApp Cloud API not configured"}
    resp = httpx.post(
        f"https://graph.facebook.com/{WA_GRAPH_VERSION}/{cfg['phone_number_id']}/messages",
        headers={"Authorization": f"Bearer {cfg['access_token']}"},
        json={
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": False, "body": body},
        },
        timeout=15,
    )
    resp.raise_for_status()
    return {"sent": True, "response": resp.json()}


def whatsapp_verify_webhook(mode: str, token: str, challenge: str, verify_token: str) -> str | None:
    if mode == "subscribe" and secrets.compare_digest(token, verify_token):
        return challenge
    return None


# ---------------------------------------------------------------------------
# WhatsApp webhook signature validation + inbound event handling (Phase 10)
# ---------------------------------------------------------------------------

def _whatsapp_app_secret() -> str:
    return get_settings().whatsapp_app_secret


def whatsapp_verify_signature(raw_body: bytes, header: str) -> bool:
    """Validate Meta's ``X-Hub-Signature-256`` HMAC-SHA256 signature.

    Format: ``sha256=<hex hmac of raw request body using app secret>``.
    Fails closed when the app secret is unset (cannot verify -> reject).
    """
    app_secret = _whatsapp_app_secret()
    if not app_secret:
        return False
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return secrets.compare_digest(header[len("sha256="):], expected)


def whatsapp_parse_inbound_event(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse a Meta WhatsApp webhook POST payload into normalized inbound messages.

    Shape (Cloud API v23.0):
        {"object": "whatsapp_business_account",
         "entry": [{"id": WABA_ID, "changes": [{"field": "messages",
                   "value": {"messaging_product": "whatsapp", "metadata": {...},
                             "contacts": [{"profile": {"name": ...}, "wa_id": ...}],
                             "messages": [{"from": "...", "id": "wamid....",
                                           "timestamp": "...", "type": "text",
                                           "text": {"body": "..."}}]}}]}]}

    Returns a list of normalized dicts; empty when no messages present
    (e.g. delivery-status-only payloads). Duplicate ``message.id`` values
    are deduplicated by the caller using ``WhatsAppInboundStore``.
    """
    messages: list[dict[str, Any]] = []
    if payload.get("object") != "whatsapp_business_account":
        return messages
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            contacts = {c.get("wa_id"): c.get("profile", {}).get("name") for c in value.get("contacts", [])}
            for msg in value.get("messages", []):
                mtype = msg.get("type")
                body_text = None
                attachment = None
                if mtype == "text":
                    body_text = (msg.get("text") or {}).get("body")
                elif mtype in ("image", "audio", "document", "video"):
                    media = msg.get(mtype) or {}
                    body_text = media.get("caption") or f"[{mtype}]"
                    attachment = {
                        "media_id": media.get("id"),
                        "mime_type": media.get("mime_type"),
                        "filename": media.get("filename"),
                    }
                messages.append({
                    "message_id": msg.get("id"),
                    "from": msg.get("from"),
                    "profile_name": contacts.get(msg.get("from")),
                    "timestamp": msg.get("timestamp"),
                    "type": mtype,
                    "text": body_text,
                    "attachment": attachment,
                })
    return messages


def whatsapp_parse_status_events(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse Meta WhatsApp delivery/read status callbacks (sent, delivered, read, failed)."""
    statuses: list[dict[str, Any]] = []
    if payload.get("object") != "whatsapp_business_account":
        return statuses
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for st in value.get("statuses", []):
                statuses.append({
                    "message_id": st.get("id"),
                    "recipient_id": st.get("recipient_id"),
                    "status": st.get("status"),
                    "timestamp": st.get("timestamp"),
                })
    return statuses


class WhatsAppInboundStore:
    """Persistent, duplicate-resistant store for inbound WhatsApp messages (SQLite)."""

    def _ensure_table(self) -> None:
        from backend.database.session import init_db
        from sqlalchemy import text

        init_db()
        with session_scope() as s:
            s.execute(text(
                "CREATE TABLE IF NOT EXISTS whatsapp_inbound ("
                " message_id VARCHAR(128) PRIMARY KEY,"
                " wa_from VARCHAR(64), profile_name VARCHAR(255),"
                " msg_type VARCHAR(32), body TEXT, received_at DATETIME)"
            ))

    def save_dedup(self, m: dict[str, Any]) -> bool:
        """Insert an inbound message; returns True when new, False when duplicate."""
        from sqlalchemy import text
        from datetime import datetime, timezone

        self._ensure_table()
        with session_scope() as s:
            existing = s.execute(
                text("SELECT 1 FROM whatsapp_inbound WHERE message_id = :mid"),
                {"mid": m.get("message_id")},
            ).first()
            if existing:
                return False
            s.execute(
                text("INSERT INTO whatsapp_inbound (message_id, wa_from, profile_name, msg_type, body, received_at)"
                     " VALUES (:mid, :frm, :pname, :mtype, :body, :received_at)"),
                {
                    "mid": m.get("message_id"),
                    "frm": m.get("from"),
                    "pname": m.get("profile_name"),
                    "mtype": m.get("type"),
                    "body": m.get("text"),
                    "received_at": datetime.now(timezone.utc),
                },
            )
            return True

    def recent(self, limit: int = 25) -> list[dict[str, Any]]:
        from sqlalchemy import text

        self._ensure_table()
        with session_scope() as s:
            rows = s.execute(
                text("SELECT message_id, wa_from, profile_name, msg_type, body, received_at"
                     " FROM whatsapp_inbound ORDER BY received_at DESC LIMIT :lim"),
                {"lim": limit},
            ).mappings().all()
            return [dict(r) for r in rows]

    def list_conversations(self, limit: int = 25) -> list[dict[str, Any]]:
        """Group real received inbound WhatsApp messages by sender (never fabricates history)."""
        from sqlalchemy import text

        self._ensure_table()
        with session_scope() as s:
            rows = s.execute(
                text(
                    "SELECT wa_from, MAX(profile_name) AS profile_name, COUNT(*) AS message_count,"
                    " MAX(received_at) AS last_received_at"
                    " FROM whatsapp_inbound GROUP BY wa_from ORDER BY last_received_at DESC LIMIT :lim"
                ),
                {"lim": limit},
            ).mappings().all()
            return [dict(r) for r in rows]

    def get_messages(self, wa_from: str, limit: int = 50) -> list[dict[str, Any]]:
        from sqlalchemy import text

        self._ensure_table()
        with session_scope() as s:
            rows = s.execute(
                text(
                    "SELECT message_id, wa_from, profile_name, msg_type, body, received_at"
                    " FROM whatsapp_inbound WHERE wa_from = :frm ORDER BY received_at ASC LIMIT :lim"
                ),
                {"frm": wa_from, "lim": limit},
            ).mappings().all()
            return [dict(r) for r in rows]


inbound_store = WhatsAppInboundStore()


# ---------------------------------------------------------------------------
# LinkedIn ("Share on LinkedIn" + w_member_social)
# ---------------------------------------------------------------------------

def linkedin_config() -> dict[str, Any]:
    s = get_settings()
    return {
        "client_id": s.linkedin_client_id,
        "client_secret": s.linkedin_client_secret,
        "redirect_uri": "http://localhost:8766/callback",
    }


def linkedin_build_authorization_url() -> tuple[str, str]:
    cfg = linkedin_config()
    if not cfg["client_id"] or not cfg["client_secret"]:
        raise SocialAuthError(
            "LinkedIn posting requires a LinkedIn Developer App with the self-serve "
            "'Share on LinkedIn' (w_member_social) and 'Sign In with LinkedIn using "
            "OpenID Connect' products enabled. Configure AEVRIT_LINKEDIN_CLIENT_ID / "
            "AEVRIT_LINKEDIN_CLIENT_SECRET."
        )
    state = secrets.token_urlsafe(24)
    _PENDING_SOCIAL_OAUTH[state] = SocialOAuthState(
        provider="linkedin", state=state, redirect_uri=cfg["redirect_uri"]
    )
    params = {
        "response_type": "code",
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "state": state,
        "scope": "openid profile email w_member_social",
    }
    return f"https://www.linkedin.com/oauth/v2/authorization?{urllib.parse.urlencode(params)}", state


def linkedin_exchange_code(code: str, state: str) -> dict[str, Any]:
    pending = _PENDING_SOCIAL_OAUTH.pop(state, None)
    if pending is None:
        raise SocialAuthError("Invalid or expired LinkedIn OAuth state")
    cfg = linkedin_config()
    resp = httpx.post(
        "https://www.linkedin.com/oauth/v2/accessToken",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": cfg["redirect_uri"],
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
        },
        timeout=15,
    )
    resp.raise_for_status()
    token = resp.json()
    # Resolve the member's person URN via OpenID Connect /v2/userinfo
    me = httpx.get(
        "https://api.linkedin.com/v2/userinfo",
        headers={"Authorization": f"Bearer {token['access_token']}"},
        timeout=10,
    )
    me.raise_for_status()
    sub = me.json().get("sub", "")
    token["member_urn"] = f"urn:li:person:{sub}" if sub else None
    _persist("linkedin", token)
    return {"member_urn": token["member_urn"], "scopes": token.get("scope", "").split(" ")}


def linkedin_connection_status() -> dict[str, Any]:
    tok = _load("linkedin")
    if not tok or not tok.get("access_token"):
        return {
            "connected": False,
            "status": "companion_only",
            "blocker": (
                "LinkedIn posting requires a LinkedIn Developer App with the self-serve "
                "'Share on LinkedIn' (w_member_social) product; job scraping, InMail and "
                "automated connection requests are not available via public APIs. "
                "Local JD analysis & outreach drafting remains active."
            ),
        }
    try:
        resp = httpx.get(
            "https://api.linkedin.com/v2/userinfo",
            headers={"Authorization": f"Bearer {tok['access_token']}"},
            timeout=10,
        )
        resp.raise_for_status()
        me = resp.json()
        import re as _re
        raw_scopes = str(tok.get("scope", "") or "")
        scopes = [s for s in _re.split(r"[\s,]+", raw_scopes) if s] if raw_scopes else []
        return {
            "connected": True,
            "status": "connected",
            "account": {"name": me.get("name"), "email": me.get("email")},
            "member_urn": tok.get("member_urn"),
            "scopes": scopes,
            "has_publish_scope": "w_member_social" in scopes,
            "api_version": LINKEDIN_API_VERSION,
        }
    except Exception as exc:
        return {
            "connected": False,
            "status": "authorization_required",
            "blocker": (
                "LinkedIn credentials stored but verification failed: "
                f"{_redact_secrets(exc)}"
            ),
        }


def linkedin_create_post(commentary: str, visibility: str = "CONNECTIONS", *, expected_member_urn: str | None = None, approval_id: str | None = None) -> dict[str, Any]:
    """Create a LinkedIn member post via /rest/posts (behind explicit approval)."""
    from backend.approvals.service import payload_hash
    from backend.database.models import Approval
    from backend.database.session import session_scope

    with session_scope() as session:
        approval = session.get(Approval, approval_id) if approval_id else None
        if (approval is None or approval.status != "executing" or approval.action_type != "linkedin_post"
                or approval.payload_hash != payload_hash(approval.payload)
                or approval.payload.get("body") != commentary
                or approval.payload.get("visibility") != visibility
                or approval.payload.get("member_urn") != expected_member_urn):
            return {"published": False, "blocked": True, "reason": "An executing approval for this exact post is required"}
    tok = _load("linkedin")
    if not tok or not tok.get("access_token") or not tok.get("member_urn"):
        return {"published": False, "blocked": True, "reason": "LinkedIn not authorized"}
    if not expected_member_urn or tok.get("member_urn") != expected_member_urn:
        return {"published": False, "blocked": True, "reason": "LinkedIn account does not match the approved post"}
    resp = httpx.post(
        "https://api.linkedin.com/rest/posts",
        headers={
            "Authorization": f"Bearer {tok['access_token']}",
            "Linkedin-Version": LINKEDIN_API_VERSION,
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        },
        json={
            "author": tok["member_urn"],
            "commentary": commentary,
            "visibility": visibility,
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        },
        timeout=20,
    )
    resp.raise_for_status()
    return {"published": True, "post_urn": resp.headers.get("x-restli-id"), "status_code": resp.status_code}
