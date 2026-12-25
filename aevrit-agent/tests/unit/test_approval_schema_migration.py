"""Phase 1 tests: additive Approval columns, new JARVIS tables, RuntimeConfig & dry_run defaults."""
from __future__ import annotations

from sqlalchemy import inspect

from backend.core.configuration import Settings
from backend.database.models import (
    Approval,
    ApprovalEvent,
    JobApplicationRun,
    LLMUsageLog,
    PaperSource,
    ProfessorContact,
    RuntimeConfig,
    UsedApprovalNonce,
)
from backend.database.session import _engine, init_db, session_scope


def test_init_db_creates_jarvis_tables_and_approval_columns():
    init_db()
    inspector = inspect(_engine)
    tables = set(inspector.get_table_names())

    expected_tables = {
        "approvals",
        "used_approval_nonces",
        "approval_events",
        "runtime_config",
        "llm_usage_logs",
        "professor_contacts",
        "paper_sources",
        "job_application_runs",
    }
    assert expected_tables.issubset(tables)

    approval_cols = {col["name"] for col in inspector.get_columns("approvals")}
    expected_cols = {
        "agent_type",
        "priority",
        "match_score",
        "model_used",
        "summary",
        "approval_token",
        "execution_result",
        "user_feedback",
    }
    assert expected_cols.issubset(approval_cols)

    prof_cols = {col["name"] for col in inspector.get_columns("professor_contacts")}
    assert {"email_verified", "cooldown_until", "followup_due_at", "last_thread_id"}.issubset(prof_cols)


def test_runtime_config_persists_in_sqlite():
    with session_scope() as session:
        existing = session.get(RuntimeConfig, "test_dry_run")
        if existing:
            session.delete(existing)
            session.flush()
        session.add(RuntimeConfig(key="test_dry_run", value_json={"enabled": True, "daily_email_cap": 10}))
        session.flush()

    with session_scope() as session:
        row = session.get(RuntimeConfig, "test_dry_run")
        assert row is not None
        assert row.value_json == {"enabled": True, "daily_email_cap": 10}
        session.delete(row)


def test_dry_run_default_overrides_legacy_live_write_flags():
    cfg = Settings(
        _env_file=None,
        calendar_writes_enabled=True,
        linkedin_publishes_enabled=True,
    )
    assert cfg.dry_run is True
    assert cfg.daily_email_cap == 10
    assert cfg.daily_job_app_cap == 15
    assert cfg.professor_cooldown_days == 30
    assert cfg.followup_delay_days == 10
    assert cfg.effective_calendar_writes_enabled is False
    assert cfg.effective_linkedin_publishes_enabled is False

    live_cfg = Settings(
        _env_file=None,
        dry_run=False,
        calendar_writes_enabled=True,
        linkedin_publishes_enabled=False,
    )
    assert live_cfg.effective_calendar_writes_enabled is True
    assert live_cfg.effective_linkedin_publishes_enabled is False
