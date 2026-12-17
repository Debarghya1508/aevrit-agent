"""Google Calendar OAuth 2.0 flow — separate minimum-scope token storage."""
import json
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from backend.core.configuration import get_settings
from backend.integrations.gmail.auth import OAUTH_REDIRECT, _harden, load_client_secret

CALENDAR_READONLY_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
CALENDAR_EVENTS_SCOPE = "https://www.googleapis.com/auth/calendar.events"


class CalendarAuthError(Exception):
    pass


def token_path() -> Path:
    return Path(get_settings().token_dir) / "calendar_token.json"


_PENDING_FLOWS: dict[str, Flow] = {}


def _flow(state: str | None = None, scopes: list[str] | None = None) -> Flow:
    try:
        secret = load_client_secret()
    except Exception as exc:
        raise CalendarAuthError(str(exc)) from exc
    client = {"web": {
        "client_id": secret["client_id"],
        "client_secret": secret.get("client_secret", ""),
        "auth_uri": secret["auth_uri"],
        "token_uri": secret["token_uri"],
        "redirect_uris": [OAUTH_REDIRECT],
    }}
    chosen_scopes = scopes or get_settings().calendar_scope_list
    flow = Flow.from_client_config(client, scopes=chosen_scopes, state=state)
    flow.redirect_uri = OAUTH_REDIRECT
    return flow


def build_authorization_url(state: str | None = None, include_write_scope: bool = False) -> tuple[str, str]:
    scopes = [CALENDAR_READONLY_SCOPE]
    if include_write_scope:
        scopes.append(CALENDAR_EVENTS_SCOPE)
    flow = _flow(state, scopes=scopes)
    url, state = flow.authorization_url(
        access_type="offline", include_granted_scopes="false", prompt="consent"
    )
    _PENDING_FLOWS[state] = flow
    return url, state


def exchange_code(code: str, state: str) -> dict[str, Any]:
    flow = _PENDING_FLOWS.pop(state, None) or _flow(state)
    flow.fetch_token(code=code)
    creds = flow.credentials
    _persist(creds)
    return {"scopes": list(creds.scopes or []), "has_refresh_token": bool(creds.refresh_token)}


def _persist(creds: Credentials) -> None:
    p = token_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": list(creds.scopes or []),
    }, indent=2), encoding="utf-8")
    _harden(p)


def get_credentials() -> Credentials | None:
    p = token_path()
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        creds = Credentials(
            token=data.get("token"),
            refresh_token=data.get("refresh_token"),
            token_uri=data.get("token_uri"),
            client_id=data.get("client_id"),
            client_secret=data.get("client_secret"),
            scopes=data.get("scopes") or get_settings().calendar_scope_list,
        )
        if creds.expired or not creds.token:
            if not creds.refresh_token:
                return None
            creds.refresh(Request())
            _persist(creds)
        return creds
    except Exception:
        return None


def revoke_and_forget() -> bool:
    creds = get_credentials()
    ok = True
    if creds and creds.refresh_token:
        try:
            import httplib2
            resp = httplib2.Http(timeout=10).request(
                "https://oauth2.googleapis.com/revoke",
                method="POST",
                body=f"token={creds.refresh_token}",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            ok = resp[0].status == 200
        except Exception:
            ok = False
    p = token_path()
    if p.exists():
        p.unlink()
    return ok
