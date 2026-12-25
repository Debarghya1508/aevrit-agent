"""Unit tests for Hermes Core Bridge & unified feedback-to-memory loop (Phase 5)."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from sqlalchemy import delete

from backend.agents.job_hunter.scorer import load_job_apply_feedback_rules
from backend.agents.prof_outreach.drafter import _load_professor_feedback_rules
from backend.core.hermes_client import HermesResult
from backend.database.models import MemoryEntry
from backend.database.session import init_db, session_scope
from backend.hermes_core.bridge import (
    get_agent_feedback_rules,
    record_feedback_memory,
    run_hermes_prompt_with_memory,
)


@pytest.fixture(autouse=True)
def _clean_memory():
    init_db()
    with session_scope() as session:
        session.execute(delete(MemoryEntry))
    yield
    with session_scope() as session:
        session.execute(delete(MemoryEntry))


def test_feedback_flows_to_prof_drafter_and_job_scorer():
    record_feedback_memory(
        "professor_email",
        "Mention concrete benchmark numbers from the professor's paper.",
        approval_id="prof-ap-001",
    )
    record_feedback_memory(
        "job_apply",
        "Avoid mentioning coursework older than 2 years in cover letters.",
        approval_id="job-ap-001",
    )

    prof_rules = _load_professor_feedback_rules()
    job_rules = load_job_apply_feedback_rules()
    followup_rules = get_agent_feedback_rules("followup_email")

    assert any("benchmark numbers" in r for r in prof_rules)
    assert not any("coursework older" in r for r in prof_rules)
    assert any("coursework older" in r for r in job_rules)
    assert not any("benchmark numbers" in r for r in job_rules)
    # followup_email shares professor_email rules via AGENT_TAG_ALIASES
    assert any("benchmark numbers" in r for r in followup_rules)


def test_run_hermes_prompt_with_memory_injects_rules():
    record_feedback_memory("professor_email", "Keep greeting under one line.")
    with patch("backend.hermes_core.bridge.hermes_client.run_prompt") as mock_run:
        mock_run.return_value = HermesResult(ok=True, output="OK")
        res = run_hermes_prompt_with_memory(
            "Draft a note to Prof. Lee.",
            agent_type="professor_email",
        )

    assert res.ok is True
    called_prompt = mock_run.call_args.args[0]
    assert "Keep greeting under one line." in called_prompt
    assert "Active user feedback rules for professor_email" in called_prompt
