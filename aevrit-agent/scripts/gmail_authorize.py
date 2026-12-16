"""Interactive Gmail OAuth authorization — local server flow on :8765.

Run:  .venv/Scripts/python.exe scripts/gmail_authorize.py
"""
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from google_auth_oauthlib.flow import InstalledAppFlow  # noqa: E402

from backend.core.configuration import get_settings  # noqa: E402
from backend.database.session import init_db, session_scope  # noqa: E402
from backend.database.models import IntegrationAccount  # noqa: E402
from backend.integrations.gmail import auth  # noqa: E402
from backend.integrations.gmail.service import connection_status  # noqa: E402

SETTINGS = get_settings()


def main() -> None:
    init_db()
    status = connection_status()
    if status.get("connected"):
        print(f"Gmail already authorized as {status.get('email')}.")
        return

    secret = auth.load_client_secret()
    flow = InstalledAppFlow.from_client_config(
        {"installed": secret},
        scopes=SETTINGS.gmail_scope_list,
    )
    print("\nAEVRIT Gmail Authorization")
    print("-" * 60)
    print("A browser window will open for Google consent.")
    print(f"Scopes requested: {SETTINGS.gmail_scope_list}")
    print("-" * 60)
    creds = flow.run_local_server(
        port=auth.OAUTH_PORT, prompt="consent",
        access_type="offline", include_granted_scopes="false",
    )
    auth._persist(creds)

    from googleapiclient.discovery import build
    from sqlalchemy import select
    svc = build("gmail", "v1", credentials=creds, cache_discovery=False)
    profile = svc.users().getProfile(userId="me").execute()
    email = profile.get("emailAddress")
    with session_scope() as session:
        existing = session.execute(
            select(IntegrationAccount).where(IntegrationAccount.provider == "gmail")
        ).scalar_one_or_none()
        if existing is None:
            session.add(IntegrationAccount(
                provider="gmail", account_email=email, status="connected",
                scopes=list(creds.scopes or []), last_verified_at=datetime.utcnow(),
            ))
        else:
            existing.status = "connected"
            existing.account_email = email
            existing.scopes = list(creds.scopes or [])
            existing.last_verified_at = datetime.utcnow()
    print(f"\nAuthorized as: {email}")
    print("Gmail integration is now connected.")


if __name__ == "__main__":
    main()
