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
