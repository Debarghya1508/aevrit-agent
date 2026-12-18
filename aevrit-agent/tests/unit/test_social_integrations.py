"""Phase 9 tests: authorized social integrations (WhatsApp / Instagram / LinkedIn).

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


# ---------------------------------------------------------------------------
# Phase 10: WhatsApp webhook POST contract (signature + dedup) and OAuth listener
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
    client = TestClient(app)
    raw = json.dumps(_META_PAYLOAD).encode("utf-8")
    # Patch the app-secret accessor directly: robust against settings-cache
    # invalidation by other test modules (get_settings returns a fresh object).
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
    client = TestClient(app)
    raw = json.dumps(_META_PAYLOAD).encode("utf-8")
    monkeypatch.setattr(social_connect, "_whatsapp_app_secret", lambda: "")
    r = client.post("/api/connect/whatsapp/webhook", content=raw,
                    headers=_signed_headers(raw, "anything"))
    assert r.status_code == 403


def test_whatsapp_inbound_dedup_and_listing(monkeypatch):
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


def test_oauth_callback_listener_forwards_code_and_state(monkeypatch):
    """The loopback listener receives a provider-shaped redirect and forwards
    code/state to the backend exchange endpoint (stubbed here)."""
    import threading
    import http.server
    import urllib.parse

    from scripts.oauth_callback_listener import run_oauth_listener

    received: dict = {}
    exchange_calls: list = []

    class _StubBackend(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            exchange_calls.append((self.path, body))
            received.update(body)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"connected": True, "account": {"id": "synth"}}).encode())

        def log_message(self, *args):
            pass

    stub = http.server.HTTPServer(("127.0.0.1", 0), _StubBackend)
    stub_port = stub.server_address[1]
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    try:
        listener_result: dict = {}
        port = 8791

        def _run():
            listener_result.update(run_oauth_listener(
                "instagram", backend_base=f"http://127.0.0.1:{stub_port}", port=port, timeout_seconds=15,
            ))

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        # Simulate the provider redirect to http://localhost:8766/callback
        import time as _time
        deadline = _time.time() + 5
        import urllib.request as _ur
        redirect = f"http://127.0.0.1:{port}/callback?code=synth-code-xyz&state=synth-state-abc"
        ok = False
        while _time.time() < deadline:
            try:
                with _ur.urlopen(redirect, timeout=5) as resp:
                    ok = resp.status == 200
                break
            except Exception:
                _time.sleep(0.1)
        t.join(timeout=10)
        assert ok, "provider redirect never reached the listener"
        assert listener_result.get("completed") is True
        assert exchange_calls and exchange_calls[0][0] == "/api/connect/instagram/auth/callback"
        assert exchange_calls[0][1] == {"code": "synth-code-xyz", "state": "synth-state-abc"}
    finally:
        stub.shutdown()

    # Error redirect path: provider sends ?error=access_denied -> not completed, no exchange
    received.clear()
    exchange_calls.clear()
    stub2 = http.server.HTTPServer(("127.0.0.1", 0), _StubBackend)
    stub2_port = stub2.server_address[1]
    threading.Thread(target=stub2.serve_forever, daemon=True).start()
    try:
        listener_result2: dict = {}
        port2 = 8792

        def _run2():
            listener_result2.update(run_oauth_listener(
                "linkedin", backend_base=f"http://127.0.0.1:{stub2_port}", port=port2, timeout_seconds=10,
            ))

        t2 = threading.Thread(target=_run2, daemon=True)
        t2.start()
        import time as _time2
        import urllib.request as _ur2
        deadline2 = _time2.time() + 5
        ok2 = False
        while _time2.time() < deadline2:
            try:
                with _ur2.urlopen(f"http://127.0.0.1:{port2}/callback?error=access_denied&error_description=User+canceled", timeout=5) as resp:
                    ok2 = resp.status == 200
                break
            except Exception:
                _time2.sleep(0.1)
        t2.join(timeout=10)
        assert ok2
        assert listener_result2.get("completed") is False
        assert "access_denied" in (listener_result2.get("error") or "")
        assert exchange_calls == []  # no token exchange attempted on user cancel
    finally:
        stub2.shutdown()
