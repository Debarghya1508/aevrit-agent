"""AEVRIT 3.2.2 Production Hardening regression tests."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.career.ranking import score_opportunity
from backend.core import hermes_client
from backend.database.backup import (
    check_database_integrity,
    create_verified_backup,
    detect_orphaned_artifacts,
    restore_from_backup,
)
from backend.database.session import init_db
from backend.main import app
from backend.security.approval_token import consume_execution_token, issue_execution_token


def test_db_backup_verify_restore_and_integrity(tmp_path: Path):
    """Backup, integrity verification, and atomic restore work cleanly on isolated SQLite DB."""
    db_file = tmp_path / "isolated.db"
    import sqlite3

    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, val TEXT)")
    conn.execute("INSERT INTO items (val) VALUES ('preserved_row')")
    conn.commit()
    conn.close()

    assert check_database_integrity(db_file)["ok"] is True
    bk = create_verified_backup(backup_dir=tmp_path / "backups", db_path=db_file)
    assert bk["ok"] is True
    assert Path(bk["backup_path"]).exists()

    restored = tmp_path / "restored.db"
    res = restore_from_backup(Path(bk["backup_path"]), restored)
    assert res["ok"] is True

    c2 = sqlite3.connect(str(restored))
    row = c2.execute("SELECT val FROM items").fetchone()
    c2.close()
    assert row == ("preserved_row",)


def test_career_expired_freshness_and_tech_doc_guards():
    """Career scorer flags expired deadlines, stale/fresh dates, and tech documentation URLs."""
    profile = {"skills": ["python", "ml"], "interests": ["ai"], "preferred_locations": ["remote"], "experience_keywords": [], "education": {}}
    past = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    recent = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()

    expired = score_opportunity(
        {"title": "AI Intern", "description": "Python ML", "deadline": past, "created_at": recent, "application_url": "https://example.org/apply"},
        profile,
    )
    assert expired["is_expired"] is True
    assert expired["availability_status"] == "expired"
    assert expired["freshness"] == "fresh"

    tech_doc = score_opportunity(
        {"title": "FastAPI Docs", "description": "Web framework reference", "application_url": "https://fastapi.tiangolo.com/"},
        profile,
    )
    assert tech_doc["availability_status"] == "non_internship_doc"


def test_approval_token_binding_replay_and_self_approval():
    """Approval execution token blocks agent self-approval, payload tampering, and replay."""
    with pytest.raises(PermissionError):
        issue_execution_token(1, "gmail_send", "a@b.com", {"subject": "Hi"}, actor="agent:aevrit_comm")

    tok = issue_execution_token(1, "gmail_send", "a@b.com", {"subject": "Hi"}, actor="human:user@example.com")
    # Tampered payload rejected
    with pytest.raises(ValueError):
        consume_execution_token(tok["token"], 1, "gmail_send", "evil@b.com", {"subject": "Hi"}, actor="human:user@example.com")

    # Valid consumption succeeds once, replay blocked
    assert consume_execution_token(tok["token"], 1, "gmail_send", "a@b.com", {"subject": "Hi"}, actor="human:user@example.com") is True
    with pytest.raises(ValueError, match="replay"):
        consume_execution_token(tok["token"], 1, "gmail_send", "a@b.com", {"subject": "Hi"}, actor="human:user@example.com")


def test_hermes_fast_status_and_redacted_diagnostics():
    """Fast runtime_status avoids live prompt overhead and diagnostics redacts secrets (including failed JobRuns)."""
    from backend.database.models import JobRun, ScheduledJob
    from backend.database.session import session_scope

    init_db()
    with session_scope() as session:
        job = ScheduledJob(name="diag_test_job", schedule="hourly", workflow="noop", enabled=False)
        session.add(job)
        session.flush()
        session.add(JobRun(job_id=job.id, status="failed", error="synthetic failure for regression"))

    st = hermes_client.runtime_status(live_probe=False)
    assert "configured_model" in st
    assert st.get("latency_ms", 0) == 0

    with TestClient(app) as client:
        res = client.get("/api/diagnostics/summary")
        assert res.status_code == 200
        data = res.json()
        assert data["backend_health"]["ok"] is True
        assert data["database"]["ok"] is True
        assert data["integrations"]["sends_enabled"] is False
        assert any(r["job_name"] == "diag_test_job" for r in data["scheduler"]["recent_failed_runs"])
        assert "access_token" not in str(data)
        assert "refresh_token" not in str(data)

    orphans = detect_orphaned_artifacts()
    assert "missing_on_disk_count" in orphans
