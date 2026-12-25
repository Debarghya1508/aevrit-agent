"""API-level TestClient regressions for Phase 3/4/5 routes & DRY_RUN session init."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend.core import runtime_config as runtime_config_svc
from backend.database.models import (
    Approval,
    ApprovalEvent,
    ExternalAction,
    PaperSource,
    ProfessorContact,
    RuntimeConfig,
    UsedApprovalNonce,
)
from backend.database.session import init_db, session_scope
from backend.integrations.gmail import service as gmail_service
from backend.main import app


@pytest.fixture(autouse=True)
def _reset_db():
    init_db()
    with session_scope() as session:
        session.execute(delete(UsedApprovalNonce))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval))
        session.execute(delete(PaperSource))
        session.execute(delete(ProfessorContact))
        session.execute(delete(RuntimeConfig))
    yield
    with session_scope() as session:
        session.execute(delete(RuntimeConfig))


@pytest.fixture
def client():
    return TestClient(app)


def test_score_and_stage_route_does_not_raise_name_error(client):
    with patch(
        "backend.agents.job_hunter.scorer.score_and_stage_opportunities",
        new_callable=AsyncMock,
        return_value={"ok": True, "scored": 0, "staged": []},
    ) as mock_score:
        resp = client.post("/api/job-hunter/score-and-stage", json={"limit": 5})

    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    assert mock_score.await_count == 1


def test_prof_outreach_draft_route_does_not_raise_name_error(client):
    with patch(
        "backend.agents.prof_outreach.drafter.draft_and_stage_professor_email",
        new_callable=AsyncMock,
        return_value={"ok": True, "approval_id": "ap-test-123", "status": "pending"},
    ) as mock_draft:
        resp = client.post("/api/prof-outreach/draft", json={"professor_id": 1})

    assert resp.status_code == 200
    assert resp.json()["approval_id"] == "ap-test-123"
    assert mock_draft.await_count == 1


def test_human_session_init_allows_local_dry_run_without_gmail(client):
    runtime_config_svc.update_runtime_config({"dry_run": True})
    with patch.object(
        gmail_service,
        "connection_status",
        return_value={"connected": False, "email": None},
    ):
        init_resp = client.post("/api/human/session/init", json={"gmail_status": {"connected": False}})

    assert init_resp.status_code == 200
    assert "human_session" in init_resp.cookies
    cookie = init_resp.cookies["human_session"]

    status_resp = client.get("/api/human/session/status", cookies={"human_session": cookie})
    assert status_resp.status_code == 200
    assert status_resp.json()["valid"] is True
    assert status_resp.json()["account_email"] == "local-dry-run@localhost"

    list_resp = client.get("/api/approvals", cookies={"human_session": cookie})
    assert list_resp.status_code == 200
    assert "approvals" in list_resp.json()


def test_human_session_init_blocks_live_mode_without_gmail(client, monkeypatch):
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-live-hmac-key-0123456789abcdef")
    runtime_config_svc.update_runtime_config({"dry_run": False})
    with patch.object(
        gmail_service,
        "connection_status",
        return_value={"connected": False, "email": None},
    ):
        init_resp = client.post("/api/human/session/init")

    assert init_resp.status_code == 400
    assert "Gmail must be connected" in init_resp.json()["detail"]
