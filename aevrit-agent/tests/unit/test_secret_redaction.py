"""Regression tests: no secrets may ever leak into API/UI status text (audit A1)."""
from __future__ import annotations

from typing import Any

import pytest

from backend.integrations.connect import social as social_connect


def test_redact_secrets_strips_query_token() -> None:
    leak = (
        "Client error '400 Bad Request' for url "
        "'https://graph.facebook.com/v23.0/123?fields=name"
        "&access_token=EABC.supersecretTOKEN123'"
    )
    out = social_connect._redact_secrets(leak)
    assert "EABC.supersecretTOKEN123" not in out
    assert "access_token=***" in out


def test_redact_secrets_strips_bearer_and_client_secret() -> None:
    leak = "Bearer EAAG.realsecret and client_secret=abcSECRETdef failed"
    out = social_connect._redact_secrets(leak)
    assert "EAAG.realsecret" not in out
    assert "abcSECRETdef" not in out
    assert "Bearer ***" in out
    assert "client_secret=***" in out


def _fake_cfg() -> dict[str, Any]:
    return {
        "phone_number_id": "1234567890",
        "access_token": "STORED_TOKEN_SHOULD_NOT_LEAK",
        "graph_version": social_connect.WA_GRAPH_VERSION,
    }


def test_whatsapp_blocker_never_contains_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """When Graph verification fails, the blocker must not embed the URL/token."""
    monkeypatch.setattr(social_connect, "whatsapp_config", _fake_cfg)

    def _raise(*_args: Any, **_kwargs: Any) -> None:
        raise Exception(
            "Client error '400 Bad Request' for url "
            "'https://graph.facebook.com/v23.0/1234567890?fields=verified_name"
            "&access_token=SECRETVALUE123'"
        )

    monkeypatch.setattr("backend.integrations.connect.social.httpx.get", _raise)
    status = social_connect.whatsapp_connection_status()
    assert status["connected"] is False
    assert "SECRETVALUE123" not in status["blocker"]
    assert "STORED_TOKEN_SHOULD_NOT_LEAK" not in status["blocker"]


def test_linkedin_blocker_never_contains_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        social_connect,
        "_load",
        lambda _provider: {"access_token": "LI_SECRET_TOKEN", "scope": "openid"},
    )

    def _raise(*_args: Any, **_kwargs: Any) -> None:
        raise Exception(
            "Connection error for url "
            "'https://api.linkedin.com/v2/userinfo?oauth2_access_token=LI_SECRET_TOKEN'"
        )

    monkeypatch.setattr("backend.integrations.connect.social.httpx.get", _raise)
    status = social_connect.linkedin_connection_status()
    assert status["connected"] is False
    assert "LI_SECRET_TOKEN" not in status["blocker"]
