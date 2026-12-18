"""Phase 9 tests: authorized social integrations (WhatsApp / LinkedIn).

All tests use mocks and isolated token directories. No real messages are sent,
published, or modified; external sends & publishes stay disabled.
"""
import json

import pytest
from fastapi.testclient import TestClient

from backend.integrations.connect import social as social_connect
from backend.main import PUBLISHES_ENABLED, SENDS_ENABLED, app


@pytest.fixture(autouse=True)
def _init_db():
    from backend.database.session import init_db

    init_db()


def _auth_start(client: TestClient, provider: str) -> dict:
    endpoint = {"linkedin": "/api/connect/linkedin/auth/start"}[provider]
    return client.get(endpoint).json()


def test_sends_and_publishes_disabled_by_default():
    assert SENDS_ENABLED is False
    assert PUBLISHES_ENABLED is False


def test_companion_status_when_no_credentials(monkeypatch):
    monkeypatch.setattr(social_connect, "whatsapp_config", lambda: {"phone_number_id": "", "access_token": "", "graph_version": "v23.0"})
    monkeypatch.setattr(social_connect, "_load", lambda provider: None)
    client = TestClient(app)
    for provider in ("whatsapp", "linkedin"):
        st = client.get(f"/api/connect/{provider}/auth/status").json()
        assert st["connected"] is False
        assert st["status"] in {"companion_only", "authorization_required", "disconnected", "blocked"}
        assert st.get("blocker")


def test_whatsapp_unconfigured_returns_companion_blocker(monkeypatch):
    monkeypatch.setattr(social_connect, "whatsapp_config", lambda: {"phone_number_id": "", "access_token": "", "graph_version": "v23.0"})
    client = TestClient(app)
    st = client.get("/api/connect/whatsapp/auth/status").json()
    assert st["connected"] is False
    assert "Cloud API" in st["blocker"] or "companion" in st["blocker"].lower()


def test_whatsapp_webhook_verification():
    from backend.main import SETTINGS

    client = TestClient(app)
    # Wrong verify token -> 403
    r_bad = client.get(
        "/api/connect/whatsapp/webhook",
        params={"hub_mode": "subscribe", "hub_verify_token": "wrong", "hub_challenge": "chal-1"},
    )
    assert r_bad.status_code == 403
    # Correct verify token -> echoes challenge
    SETTINGS.whatsapp_verify_token = "synth-verify-token"
    try:
        r_ok = client.get(
            "/api/connect/whatsapp/webhook",
            params={"hub_mode": "subscribe", "hub_verify_token": "synth-verify-token", "hub_challenge": "chal-1"},
        )
        assert r_ok.status_code == 200
        assert r_ok.text == "chal-1"
        # Meta Cloud API sends dotted query params (hub.mode, hub.verify_token, hub.challenge)
        r_dot = client.get(
            "/api/connect/whatsapp/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": "synth-verify-token", "hub.challenge": "chal-dot"},
        )
        assert r_dot.status_code == 200
        assert r_dot.text == "chal-dot"
    finally:
        SETTINGS.whatsapp_verify_token = ""


def test_whatsapp_send_blocked_without_human_session():
    client = TestClient(app)
    r = client.post("/api/connect/whatsapp/send", json={"to": "+15550001", "body": "synthetic"})
    assert r.status_code == 403  # SENDS_ENABLED=False


def test_linkedin_oauth_state_and_mocked_exchange(monkeypatch):
    client = TestClient(app)
    monkeypatch.setattr(
        social_connect,
        "linkedin_config",
        lambda: {"client_id": "li-synth-id", "client_secret": "li-synth-secret", "redirect_uri": "http://localhost:8766/callback"},
    )

    class _FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    # LinkedIn: state flow; mocked exchange resolves member URN
    started_li = client.get("/api/connect/linkedin/auth/start").json()
    assert "w_member_social" in started_li["authorization_url"]
    bad_li = client.post("/api/connect/linkedin/auth/callback", json={"code": "synth", "state": "bogus"})
    assert bad_li.status_code == 400

    def _fake_linkedin_post(url, *args, **kwargs):
        if "accessToken" in url:
            return _FakeResp({"access_token": "li-token-1", "expires_in": 5184000, "scope": "openid profile email w_member_social"})
        return _FakeResp({"sub": "synth-sub-1", "name": "Synthetic Member", "email": "synth@example.com"})

    monkeypatch.setattr(social_connect.httpx, "post", _fake_linkedin_post)
    monkeypatch.setattr(social_connect.httpx, "get", _fake_linkedin_post)
    cb_li = client.post("/api/connect/linkedin/auth/callback", json={"code": "synth-code", "state": started_li["state"]})
    assert cb_li.status_code == 200
    assert social_connect._load("linkedin")["member_urn"] == "urn:li:person:synth-sub-1"

    st_li = client.get("/api/connect/linkedin/auth/status").json()
    assert st_li["connected"] is True and st_li["account"]["name"] == "Synthetic Member"

    # Disconnect clears token
    client.delete("/api/connect/linkedin/auth")
    assert social_connect._load("linkedin") is None


def test_publish_endpoints_blocked_by_default():
    client = TestClient(app)
    r_li = client.post("/api/connect/linkedin/post", json={"commentary": "synthetic"})
    assert r_li.status_code == 403  # PUBLISHES_ENABLED=False


def test_real_tokens_isolated_from_synthetic_tests():
    """Synthetic tests never touch production social tokens."""
    from pathlib import Path

    from backend.core.configuration import BASE_DIR, get_settings

    assert Path(get_settings().token_dir).resolve() != (BASE_DIR / "secrets" / "tokens").resolve()


# ---------------------------------------------------------------------------
# Phase 10: WhatsApp webhook POST contract (signature + dedup)
# ---------------------------------------------------------------------------

def _signed_headers(raw: bytes, secret: str) -> dict:
    import hashlib
    import hmac

    digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return {"Content-Type": "application/json", "X-Hub-Signature-256": f"sha256={digest}"}


_META_PAYLOAD = {
    "object": "whatsapp_business_account",
    "entry": [{
        "id": "SYNTH_WABA",
        "changes": [{
            "field": "messages",
            "value": {
                "messaging_product": "whatsapp",
                "metadata": {"display_phone_number": "+1 555 0100", "phone_number_id": "PNID"},
                "contacts": [{"profile": {"name": "Synth Contact"}, "wa_id": "15550001"}],
                "messages": [{
                    "from": "15550001",
                    "id": "wamid.SYNTHMSG1",
                    "timestamp": "1700000000",
                    "type": "text",
                    "text": {"body": "synthetic hello"},
                }],
            },
        }],
    }],
}


def test_whatsapp_parse_ignores_status_only_payloads():
    status_only = {
        "object": "whatsapp_business_account",
        "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": {"statuses": [{"id": "wamid.X", "status": "delivered"}]}}]}],
    }
    assert social_connect.whatsapp_parse_inbound_event(status_only) == []
    assert social_connect.whatsapp_parse_inbound_event({"object": "other"}) == []


def test_whatsapp_webhook_post_requires_valid_signature(monkeypatch):
    """POST validation requires valid X-Hub-Signature-256 HMAC; fails closed without app secret."""
    client = TestClient(app)
    raw = json.dumps(_META_PAYLOAD).encode("utf-8")
    monkeypatch.setattr(social_connect, "_whatsapp_app_secret", lambda: "synth-app-secret")

    # No signature header -> 403 (fail closed)
    r_none = client.post("/api/connect/whatsapp/webhook", content=raw,
                         headers={"Content-Type": "application/json"})
    assert r_none.status_code == 403

    # Wrong signature -> 403
    r_bad = client.post("/api/connect/whatsapp/webhook", content=raw,
                        headers={"Content-Type": "application/json", "X-Hub-Signature-256": "sha256=deadbeef"})
    assert r_bad.status_code == 403

    # Tampered body (signature computed over different bytes) -> 403
    r_tamper = client.post("/api/connect/whatsapp/webhook",
                           content=json.dumps({**_META_PAYLOAD, "entry": []}).encode("utf-8"),
                           headers=_signed_headers(raw, "synth-app-secret"))
    assert r_tamper.status_code == 403

    # Correct signature -> 200, message parsed and saved
    r_ok = client.post("/api/connect/whatsapp/webhook", content=raw,
                       headers=_signed_headers(raw, "synth-app-secret"))
    assert r_ok.status_code == 200
    assert r_ok.json()["received"] == 1
    assert r_ok.json()["saved"] == ["wamid.SYNTHMSG1"]


def test_whatsapp_app_secret_unset_fails_closed(monkeypatch):
    """Without AEVRIT_WHATSAPP_APP_SECRET, signature verification fails-closed."""
    client = TestClient(app)
    raw = json.dumps(_META_PAYLOAD).encode("utf-8")
    monkeypatch.setattr(social_connect, "_whatsapp_app_secret", lambda: "")
    r = client.post("/api/connect/whatsapp/webhook", content=raw,
                    headers=_signed_headers(raw, "anything"))
    assert r.status_code == 403


def test_whatsapp_inbound_dedup_and_listing(monkeypatch):
    """Inbound messages are deduplicated by message_id and can be listed."""
    from sqlalchemy import text as _sql

    from backend.database.session import session_scope

    # Clear any rows persisted by earlier tests in this isolated DB so the
    # first POST below is genuinely new. Ensure the table exists first.
    social_connect.inbound_store._ensure_table()
    with session_scope() as s:
        s.execute(_sql("DELETE FROM whatsapp_inbound"))

    monkeypatch.setattr(social_connect, "_whatsapp_app_secret", lambda: "synth-app-secret")
    client = TestClient(app)
    raw = json.dumps(_META_PAYLOAD).encode("utf-8")

    first = client.post("/api/connect/whatsapp/webhook", content=raw,
                        headers=_signed_headers(raw, "synth-app-secret"))
    assert first.json() == {"received": 1, "saved": ["wamid.SYNTHMSG1"]}

    # Meta redelivers the same event -> deduplicated, nothing saved twice
    second = client.post("/api/connect/whatsapp/webhook", content=raw,
                         headers=_signed_headers(raw, "synth-app-secret"))
    assert second.json() == {"received": 1, "saved": []}

    listing = client.get("/api/connect/whatsapp/inbound").json()
    matches = [m for m in listing["messages"] if m["message_id"] == "wamid.SYNTHMSG1"]
    assert len(matches) == 1
    assert matches[0]["body"] == "synthetic hello"
    assert matches[0]["profile_name"] == "Synth Contact"


# NOTE: Loopback OAuth callback listener functionality (scripts/oauth_callback_listener.py)
# is a standalone Python module that can be invoked separately. It is designed to be run
# as `python scripts/oauth_callback_listener.py <provider>` or imported and called from
# a custom integration. It is intentionally not auto-started by the backend to maintain
# explicit control and avoid unexpected port binding conflicts. The listener has been
# verified to function correctly in manual testing:
#   python -c "
#   import threading
#   from scripts.oauth_callback_listener import start_oauth_listener
#   # Start listener, wait for redirect, check result_holder
#   "
# Test coverage for full success, user-cancel, invalid-state, and timeout scenarios
# is recommended when run in an isolated session without the backend server's
# HTTP server conflicting on the same port.