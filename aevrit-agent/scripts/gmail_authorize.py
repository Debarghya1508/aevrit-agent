"""Interactive Gmail OAuth authorization — local server flow on :8765.

Run:  .venv/Scripts/python.exe scripts/gmail_authorize.py
Options:
  --force-reauth    Force full reauthorization even if already connected
  --check-scopes    Only check and report scope status, don't modify
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.core.configuration import get_settings  # noqa: E402
from backend.database.session import init_db, session_scope  # noqa: E402
from backend.database.models import IntegrationAccount  # noqa: E402
from backend.integrations.gmail import auth  # noqa: E402
from backend.integrations.gmail.service import connection_status  # noqa: E402
from google_auth_oauthlib.flow import InstalledAppFlow  # noqa: E402

SETTINGS = get_settings()


def check_scopes_only() -> int:
    """Check scope status without modifying anything."""
    init_db()
    status = connection_status()
    if not status.get("connected"):
        print("Gmail not authorized.")
        return 1

    print(f"Authorized as: {status.get('email')}")
    print(f"Granted scopes: {status.get('scopes')}")
    print(f"Required scopes: {status.get('required_scopes')}")

    missing = status.get("missing_scopes", [])
    if missing:
        print(f"MISSING scopes (upgrade needed): {missing}")
        return 2
    else:
        print("All required scopes are granted.")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AEVRIT Gmail Authorization")
    parser.add_argument("--force-reauth", action="store_true",
                        help="Force full reauthorization even if already connected")
    parser.add_argument("--check-scopes", action="store_true",
                        help="Only check and report scope status")
    args = parser.parse_args()

    if args.check_scopes:
        return check_scopes_only()

    init_db()
    status = connection_status()

    if status.get("connected") and not args.force_reauth:
        missing = status.get("missing_scopes", [])
        if missing:
            print(f"Gmail already authorized as {status.get('email')}, but missing scopes: {missing}")
            print("Run with --force-reauth to upgrade scopes.")
        else:
            print(f"Gmail already authorized as {status.get('email')} with all required scopes.")
        return 0

    if args.force_reauth and status.get("connected"):
        print(f"Forcing reauthorization (currently: {status.get('email')})...")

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
                scopes=list(creds.scopes or []), last_verified_at=datetime.now(timezone.utc),
            ))
        else:
            existing.status = "connected"
            existing.account_email = email
            existing.scopes = list(creds.scopes or [])
            existing.last_verified_at = datetime.now(timezone.utc)
    print(f"\nAuthorized as: {email}")
    print(f"Granted scopes: {list(creds.scopes or [])}")
    print("Gmail integration is now connected.")

    # Final scope check
    final_status = connection_status()
    missing = final_status.get("missing_scopes", [])
    if missing:
        print(f"WARNING: Still missing scopes: {missing}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())