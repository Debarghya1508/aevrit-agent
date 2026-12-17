"""Gmail OAuth 2.0 desktop flow — token storage with restricted permissions, auto-refresh."""
import json
import subprocess
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from backend.core.configuration import get_settings


def _settings():
    """Lazy settings access — honors test-time env overrides (cache cleared)."""
    return get_settings()

TOKEN_PATH = get_settings().token_dir / "gmail_token.json"
OAUTH_PORT = 8765
OAUTH_REDIRECT = f"http://localhost:{OAUTH_PORT}/"


class GmailAuthError(Exception):
    pass


def _harden(path: Path) -> None:
    """Restrict token file access to the current user (Windows ACLs)."""
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{Path.home().name}:F"],
            capture_output=True, check=False,
        )
    except Exception:
        pass


def load_client_secret() -> dict[str, Any]:
    raw = _settings().gmail_client_secret_file
    if not raw:
        raise GmailAuthError(
            "Gmail client secret not configured. Download the OAuth Desktop client JSON from "
            "Google Cloud Console and set AEVRIT_GMAIL_CLIENT_SECRET_FILE in aevrit-agent/.env"
        )
    path = Path(raw.strip('"'))
    if not path.exists():
        raise GmailAuthError(f"Client secret file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if "installed" not in data:
        raise GmailAuthError("Client secret JSON is not a Desktop-app client (missing 'installed').")
    return data["installed"]


def _flow(state: str | None = None) -> Flow:
    secret = load_client_secret()
    client = {"web": {
        "client_id": secret["client_id"],
        "auth_uri": secret["auth_uri"],
        "token_uri": secret["token_uri"],
        "redirect_uris": [OAUTH_REDIRECT],
    }}
    flow = Flow.from_client_config(client, scopes=_settings().gmail_scope_list, state=state)
    flow.redirect_uri = OAUTH_REDIRECT
    return flow


def build_authorization_url(state: str | None = None) -> tuple[str, str]:
    flow = _flow(state)
    url, state = flow.authorization_url(
        access_type="offline", include_granted_scopes="false", prompt="consent"
    )
    return url, state


def exchange_code(code: str, state: str) -> dict[str, Any]:
    flow = _flow(state)
    flow.fetch_token(code=code)
    creds = flow.credentials
    _persist(creds)
    return {"scopes": list(creds.scopes or []), "has_refresh_token": bool(creds.refresh_token)}


def _persist(creds: Credentials) -> None:
    _settings().token_dir.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(json.dumps({
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": list(creds.scopes or []),
    }, indent=2), encoding="utf-8")
    _harden(TOKEN_PATH)


def get_credentials() -> Credentials | None:
    if not TOKEN_PATH.exists():
        return None
    try:
        data = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
        creds = Credentials(
            token=data.get("token"),
            refresh_token=data.get("refresh_token"),
            token_uri=data.get("token_uri"),
            client_id=data.get("client_id"),
            client_secret=data.get("client_secret"),
            scopes=data.get("scopes") or _settings().gmail_scope_list,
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
    if TOKEN_PATH.exists():
        TOKEN_PATH.unlink()
    return ok
