"""Pytest configuration — isolate tests from the production database.

conftest.py is imported before any test module, so setting the environment
variable here re-points the module-level engine in backend.database.session
at a throwaway SQLite file. The production DB (data/aevrit.db) is never
touched by the test suite.
"""
import os
import tempfile

from pathlib import Path

_TMP_DIR = tempfile.mkdtemp(prefix="aevrit-tests-")
os.environ["AEVRIT_DATABASE_URL"] = f"sqlite:///{_TMP_DIR}/test.db"
os.environ["AEVRIT_DOCUMENTS_DIR"] = str(Path(_TMP_DIR) / "documents")
os.environ["AEVRIT_HERMES_SKILLS_DIR"] = str(Path(_TMP_DIR) / "hermes_skills")
os.environ["AEVRIT_TOKEN_DIR"] = str(Path(_TMP_DIR) / "tokens")
os.environ["AEVRIT_HERMES_HOME"] = str(Path(_TMP_DIR) / "hermes_home")
# Settings also reads the application's .env. Explicitly override account and
# policy settings so ordinary tests cannot inherit live credentials or gates.
os.environ["AEVRIT_ALLOW_CLOUD_PROCESSING"] = "false"
os.environ["AEVRIT_CALENDAR_WRITES_ENABLED"] = "false"
os.environ["AEVRIT_LINKEDIN_PUBLISHES_ENABLED"] = "false"
os.environ["AEVRIT_CALENDAR_WRITE_POLICY_FILE"] = str(Path(_TMP_DIR) / "calendar_policy.json")
for _name in ("GMAIL_CLIENT_SECRET_FILE", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ACCESS_TOKEN",
              "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET", "LINKEDIN_CLIENT_ID",
              "LINKEDIN_CLIENT_SECRET"):
    os.environ[f"AEVRIT_{_name}"] = ""
os.environ["AEVRIT_CALENDAR_SCOPES"] = "https://www.googleapis.com/auth/calendar.readonly"
