"""Unit tests for RuntimeConfig persistence, rate limits, deduplication, and citation grounding."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.approvals import service as approvals
from backend.approvals.guards import (
    GuardViolationError,
    check_daily_cap,
    check_duplicate_job_url,
    check_email_cooldown,
    verify_grounded_citations,
)
from backend.core import runtime_config
from backend.database.models import PaperSource, ProfessorContact
from backend.database.session import init_db, session_scope


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from backend.core.configuration import get_settings
    import backend.database.session as db_session

    db_file = tmp_path / "guards_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("AEVRIT_DATABASE_URL", db_url)
    monkeypatch.setenv("AEVRIT_DRY_RUN", "true")
    monkeypatch.delenv("AEVRIT_APPROVAL_HMAC_KEY", raising=False)
    get_settings.cache_clear()
    # Also clear the field loaded from local .env by pydantic-settings so tests stay isolated.
    monkeypatch.setattr(get_settings(), "approval_hmac_key", "")

    eng = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
    sl = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    monkeypatch.setattr(db_session, "_engine", eng)
    monkeypatch.setattr(db_session, "_SessionLocal", sl)
    init_db()
    yield
    eng.dispose()
    get_settings.cache_clear()


def test_runtime_config_persists_and_rejects_live_without_hmac_key(monkeypatch):
    cfg = runtime_config.get_runtime_config()
    assert cfg["dry_run"] is True
    assert cfg["daily_email_cap"] == 10
    assert cfg["daily_job_app_cap"] == 15

    updated = runtime_config.update_runtime_config(
        {"daily_email_cap": 3, "daily_job_app_cap": 4, "professor_cooldown_days": 45}
    )
    assert updated["daily_email_cap"] == 3
    assert updated["daily_job_app_cap"] == 4
    assert updated["professor_cooldown_days"] == 45

    # Without AEVRIT_APPROVAL_HMAC_KEY, disabling dry_run MUST fail closed (HTTP 400 via API)
    with pytest.raises(ValueError, match="AEVRIT_APPROVAL_HMAC_KEY"):
        runtime_config.update_runtime_config({"dry_run": False})

    import backend.main as main_mod

    client = TestClient(main_mod.app)
    token = "test-human-session-token"
    main_mod.HUMAN_AUTH_SESSIONS[token] = {
        "account_email": "user@example.com",
        "created_at": datetime.now(timezone.utc).timestamp(),
    }
    client.cookies.set("human_session", token)
    try:
        resp = client.patch("/api/config/runtime", json={"dry_run": False})
        assert resp.status_code == 400
        assert "AEVRIT_APPROVAL_HMAC_KEY" in resp.json()["detail"]

        # With explicit env key, PATCH succeeds and persists
        monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "explicit-test-key-1234567890")
        from backend.core.configuration import get_settings
        get_settings.cache_clear()
        resp_ok = client.patch("/api/config/runtime", json={"dry_run": False})
        assert resp_ok.status_code == 200
        assert resp_ok.json()["dry_run"] is False
    finally:
        main_mod.HUMAN_AUTH_SESSIONS.pop(token, None)


def test_professor_cooldown_blocks_within_live_window():
    runtime_config.update_runtime_config({"professor_cooldown_days": 30})
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        session.add(
            ProfessorContact(
                name="Dr. Ada Lovelace",
                email="ada@oxford.ac.uk",
                status="sent",
                last_contacted_at=now - timedelta(days=5),
                cooldown_until=now + timedelta(days=25),
            )
        )
    with pytest.raises(GuardViolationError) as exc_info:
        check_email_cooldown("ADA@oxford.ac.uk", now=now)
    assert exc_info.value.code == "professor_cooldown"

    # Outside cooldown window passes
    check_email_cooldown("ada@oxford.ac.uk", now=now + timedelta(days=35))


def test_daily_caps_read_live_runtime_config():
    runtime_config.update_runtime_config({"daily_email_cap": 1, "daily_job_app_cap": 1})

    email_req = approvals.request_approval(
        action_type="gmail_send",
        agent_type="professor_email",
        payload={"to": "p1@stanford.edu", "subject": "Hi", "body": "B"},
        account_email="user@example.com",
        recipient="p1@stanford.edu",
    )
    approvals.decide(email_req["id"], "approve")

    with pytest.raises(GuardViolationError) as exc_info:
        check_daily_cap("professor_email")
    assert exc_info.value.code == "daily_email_cap"

    job_req = approvals.request_approval(
        action_type="job_apply",
        agent_type="job_apply",
        payload={"application_url": "https://boards.greenhouse.io/acme/jobs/1"},
        account_email="user@example.com",
    )
    approvals.decide(job_req["id"], "approve")

    with pytest.raises(GuardViolationError) as exc_info2:
        check_daily_cap("job_apply")
    assert exc_info2.value.code == "daily_job_app_cap"


def test_duplicate_job_url_normalized_blocking():
    approvals.request_approval(
        action_type="job_apply",
        agent_type="job_apply",
        payload={"application_url": "https://boards.greenhouse.io/acme/jobs/42/"},
        account_email="user@example.com",
    )
    with pytest.raises(GuardViolationError) as exc_info:
        check_duplicate_job_url("HTTPS://BOARDS.GREENHOUSE.IO/acme/jobs/42#apply")
    assert exc_info.value.code == "duplicate_job_url"


def test_verify_grounded_citations_enforces_stored_paper_sources():
    with pytest.raises(GuardViolationError):
        verify_grounded_citations({})

    with pytest.raises(GuardViolationError):
        verify_grounded_citations(
            {"grounded_sources": [{"source_api": "openalex", "external_id": "W999999"}]}
        )

    with session_scope() as session:
        prof = ProfessorContact(name="Dr. Geoffrey Hinton", email="hinton@utoronto.ca")
        session.add(prof)
        session.flush()
        session.add(
            PaperSource(
                professor_id=prof.id,
                source_api="arxiv",
                external_id="2501.00001",
                title="Verified Research Paper",
                year=2025,
                raw_response={"id": "2501.00001"},
            )
        )

    verified = verify_grounded_citations(
        {"grounded_sources": [{"source_api": "arxiv", "external_id": "2501.00001"}]}
    )
    assert len(verified) == 1
    assert verified[0]["title"] == "Verified Research Paper"
