"""Phase 9 tests: authorized social integrations (WhatsApp / Instagram / LinkedIn).

All tests use mocks and isolated token directories. No real messages are sent,
published, or modified; external sends & publishes stay disabled.
"""
import pytest
from fastapi.testclient import TestClient

from backend.integrations.connect import social as social_connect
from backend.main import PUBLISHES_ENABLED, SENDS_ENABLED, app


@pytest.fixture(autouse=True)
def _init_db():
    from backend.database.session import init_db

    init_db()


def _auth_start(client: TestClient, provider: str) -> dict:
    endpoint = {"instagram": "/api/connect/instagram/auth/start", "linkedin": "/api/connect/linkedin/auth/start"}[provider]
    return client.get(endpoint).json()


def test_sends_and_publishes_disabled_by_default():
    assert SENDS_ENABLED is False
    assert PUBLISHES_ENABLED is False


def test_companion_status_when_no_credentials():
    client = TestClient(app)
    for provider in ("whatsapp", "instagram", "linkedin"):
        st = client.get(f"/api/connect/{provider}/auth/status").json()
        assert st["connected"] is False
        assert st["status"] in {"companion_only", "authorization_required", "disconnected", "blocked"}
        assert st.get("blocker")


def test_whatsapp_unconfigured_returns_companion_blocker():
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
    finally:
        SETTINGS.whatsapp_verify_token = ""


def test_whatsapp_send_blocked_without_human_session():
    client = TestClient(app)
    r = client.post("/api/connect/whatsapp/send", json={"to": "+15550001", "body": "synthetic"})
    assert r.status_code == 403  # SENDS_ENABLED=False


def test_instagram_linkedin_oauth_state_and_mocked_exchange(monkeypatch):
    client = TestClient(app)
    # 1. Without credentials, auth/start returns 400 with clear blocker
    r_no_creds = client.get("/api/connect/instagram/auth/start")
    assert r_no_creds.status_code == 400

    monkeypatch.setattr(
        social_connect,
        "instagram_config",
        lambda: {"client_id": "ig-synth-id", "client_secret": "ig-synth-secret", "redirect_uri": "http://localhost:8766/callback"},
    )
    monkeypatch.setattr(
        social_connect,
        "linkedin_config",
        lambda: {"client_id": "li-synth-id", "client_secret": "li-synth-secret", "redirect_uri": "http://localhost:8766/callback"},
    )

    # 2. Instagram auth start returns URL with state; invalid state rejected on callback
    started = client.get("/api/connect/instagram/auth/start").json()
    assert "state=" in started["authorization_url"]
    bad = client.post("/api/connect/instagram/auth/callback", json={"code": "synth", "state": "bogus"})
    assert bad.status_code == 400

    # 3. Mock token exchange -> stores token, status becomes connected
    class _FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    monkeypatch.setattr(
        social_connect.httpx,
        "post",
        lambda *a, **kw: _FakeResp({"access_token": "ig-token-1", "user_id": "ig-user-1", "permissions": "instagram_business_basic,instagram_business_content_publish"}),
    )
    cb = client.post("/api/connect/instagram/auth/callback", json={"code": "synth-code", "state": started["state"]})
    assert cb.status_code == 200
    assert social_connect._load("instagram")["access_token"] == "ig-token-1"

    monkeypatch.setattr(
        social_connect.httpx,
        "get",
        lambda *a, **kw: _FakeResp({"id": "ig-user-1", "username": "synth_creator", "account_type": "CREATOR"}),
    )
    st = client.get("/api/connect/instagram/auth/status").json()
    assert st["connected"] is True and st["account"]["username"] == "synth_creator"

    # Disconnect clears token
    client.delete("/api/connect/instagram/auth")
    assert social_connect._load("instagram") is None

    # 4. LinkedIn: same state flow; mocked exchange resolves member URN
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
    r_ig = client.post(
        "/api/connect/instagram/publish",
        json={"user_id": "u", "image_url": "https://example.com/x.jpg", "caption": "synthetic"},
    )
    assert r_ig.status_code == 403  # PUBLISHES_ENABLED=False
    r_li = client.post("/api/connect/linkedin/post", json={"commentary": "synthetic"})
    assert r_li.status_code == 403  # PUBLISHES_ENABLED=False


def test_real_tokens_isolated_from_synthetic_tests():
    """Synthetic tests never touch production social tokens."""
    from pathlib import Path

    from backend.core.configuration import BASE_DIR, get_settings

    assert Path(get_settings().token_dir).resolve() != (BASE_DIR / "secrets" / "tokens").resolve()
