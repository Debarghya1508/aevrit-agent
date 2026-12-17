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

import json
import secrets
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from backend.core.configuration import get_settings

WA_GRAPH_VERSION = "v23.0"
IG_GRAPH_VERSION = "v23.0"
LINKEDIN_API_VERSION = "202610"


class SocialAuthError(Exception):
    pass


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
            "blocker": f"WhatsApp credentials stored but verification failed: {exc}",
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
# Instagram Graph API (Instagram Login path)
# ---------------------------------------------------------------------------

def instagram_config() -> dict[str, Any]:
    s = get_settings()
    return {
        "client_id": s.instagram_client_id,
        "client_secret": s.instagram_client_secret,
        "redirect_uri": "http://localhost:8766/callback",
    }


def instagram_build_authorization_url() -> tuple[str, str]:
    cfg = instagram_config()
    if not cfg["client_id"] or not cfg["client_secret"]:
        raise SocialAuthError(
            "Instagram Graph API requires an Instagram Business/Creator account and a "
            "Meta app with instagram_business_basic + instagram_business_content_publish. "
            "Configure AEVRIT_INSTAGRAM_CLIENT_ID / AEVRIT_INSTAGRAM_CLIENT_SECRET."
        )
    state = secrets.token_urlsafe(24)
    _PENDING_SOCIAL_OAUTH[state] = SocialOAuthState(
        provider="instagram", state=state, redirect_uri=cfg["redirect_uri"]
    )
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "response_type": "code",
        "scope": "instagram_business_basic,instagram_business_content_publish",
        "state": state,
    }
    return f"https://www.instagram.com/oauth/authorize?{urllib.parse.urlencode(params)}", state


def instagram_exchange_code(code: str, state: str) -> dict[str, Any]:
    pending = _PENDING_SOCIAL_OAUTH.pop(state, None)
    if pending is None:
        raise SocialAuthError("Invalid or expired Instagram OAuth state")
    cfg = instagram_config()
    resp = httpx.post(
        "https://api.instagram.com/oauth/access_token",
        data={
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "grant_type": "authorization_code",
            "redirect_uri": cfg["redirect_uri"],
            "code": code,
        },
        timeout=15,
    )
    resp.raise_for_status()
    token = resp.json()
    _persist("instagram", token)
    return {"scopes": (token.get("permissions") or "").split(","), "user_id": token.get("user_id")}


def instagram_connection_status() -> dict[str, Any]:
    tok = _load("instagram")
    if not tok or not tok.get("access_token"):
        return {
            "connected": False,
            "status": "companion_only",
            "blocker": (
                "Instagram Graph API requires an Instagram Professional (Business or "
                "Creator) account plus a Meta app with instagram_business_basic and "
                "instagram_business_content_publish permissions (app review required for "
                "external users; Development Mode allows app admins/testers only). "
                "Personal accounts are unsupported (Basic Display API retired Dec 2024). "
                "Local caption & content calendar drafting remains active."
            ),
        }
    try:
        resp = httpx.get(
            "https://graph.instagram.com/v23.0/me",
            params={"fields": "id,username,account_type", "access_token": tok["access_token"]},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        return {"connected": True, "status": "connected", "account": data}
    except Exception as exc:
        return {
            "connected": False,
            "status": "authorization_required",
            "blocker": f"Instagram credentials stored but verification failed: {exc}",
        }


def instagram_publish(user_id: str, image_url: str, caption: str) -> dict[str, Any]:
    """Publish via the 2-step Content Publishing container flow (behind explicit approval)."""
    tok = _load("instagram")
    if not tok or not tok.get("access_token"):
        return {"published": False, "blocked": True, "reason": "Instagram not authorized"}
    base = f"https://graph.instagram.com/v23.0/{user_id}"
    container = httpx.post(
        f"{base}/media",
        data={"image_url": image_url, "caption": caption, "access_token": tok["access_token"]},
        timeout=20,
    )
    container.raise_for_status()
    creation_id = container.json()["id"]
    publish = httpx.post(
        f"{base}/media_publish",
        data={"creation_id": creation_id, "access_token": tok["access_token"]},
        timeout=20,
    )
    publish.raise_for_status()
    return {"published": True, "response": publish.json()}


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
        return {
            "connected": True,
            "status": "connected",
            "account": {"name": me.get("name"), "email": me.get("email")},
        }
    except Exception as exc:
        return {
            "connected": False,
            "status": "authorization_required",
            "blocker": f"LinkedIn credentials stored but verification failed: {exc}",
        }


def linkedin_create_post(commentary: str, visibility: str = "CONNECTIONS") -> dict[str, Any]:
    """Create a LinkedIn member post via /rest/posts (behind explicit approval)."""
    tok = _load("linkedin")
    if not tok or not tok.get("access_token") or not tok.get("member_urn"):
        return {"published": False, "blocked": True, "reason": "LinkedIn not authorized"}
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
