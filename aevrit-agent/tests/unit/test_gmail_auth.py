"""Gmail OAuth 2.0 desktop flow tests (offline — no real token exchange)."""
from unittest.mock import patch

import pytest

from backend.integrations.gmail import auth
from backend.core.configuration import get_settings


def test_build_authorization_url_requires_secret(monkeypatch, tmp_path):
    monkeypatch.setattr(type(get_settings()), "gmail_client_secret_file", str(tmp_path / "nope.json"))
    with pytest.raises(auth.GmailAuthError):
        auth.build_authorization_url()


def test_build_authorization_url_with_secret(monkeypatch, tmp_path):
    secret_file = tmp_path / "client_secret.json"
    secret_file.write_text(
        '{"installed": {"client_id": "x.apps.googleusercontent.com", "client_secret": "s",'
        ' "auth_uri": "https://accounts.google.com/o/oauth2/auth",'
        ' "token_uri": "https://oauth2.googleapis.com/token",'
        ' "redirect_uris": ["http://localhost"]}}'
    )
    monkeypatch.setattr(type(get_settings()), "gmail_client_secret_file", str(secret_file))
    url, state = auth.build_authorization_url()
    assert url.startswith("https://accounts.google.com/o/oauth2/auth")
    assert state


def test_get_credentials_missing_token(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "TOKEN_PATH", tmp_path / "absent.json")
    assert auth.get_credentials() is None
