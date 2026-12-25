"""Unit tests for the stage-only JARVIS MCP Server (Phase 5)."""
from __future__ import annotations

import pytest
from sqlalchemy import delete

from backend.database.models import (
    Approval,
    ApprovalEvent,
    ExternalAction,
    PaperSource,
    ProfessorContact,
    UsedApprovalNonce,
)
from backend.database.session import init_db, session_scope
from mcp_servers.jarvis_tools import server as mcp_server


@pytest.fixture(autouse=True)
def _clean_db():
    init_db()
    with session_scope() as session:
        session.execute(delete(UsedApprovalNonce))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval))
        session.execute(delete(PaperSource))
        session.execute(delete(ProfessorContact))
    yield


def test_exposes_exactly_twelve_stage_only_tools():
    expected = {
        "jarvis_list_pending_approvals",
        "jarvis_stage_professor_outreach",
        "jarvis_stage_job_discovery",
        "jarvis_track_gmail_applications",
        "jarvis_get_pipeline_summary",
        "jarvis_get_llm_usage",
        "jarvis_run_arxiv_radar",
        "jarvis_get_latest_briefing",
        "jarvis_list_prep_dossiers",
        "jarvis_generate_prep_dossier",
        "jarvis_get_skill_evolution_metrics",
        "jarvis_propose_skill_update",
    }
    assert set(mcp_server.EXPOSED_TOOL_NAMES) == expected
    assert len(mcp_server.EXPOSED_TOOL_NAMES) == 12
    # Zero approve/execute tools exposed
    for name in mcp_server.EXPOSED_TOOL_NAMES:
        assert "approve" not in name
        assert "execute" not in name
        assert "send" not in name
        assert "submit" not in name


@pytest.mark.parametrize(
    "forbidden_tool",
    [
        "jarvis_approve_action",
        "jarvis_execute_approval",
        "jarvis_send_email",
        "jarvis_submit_job",
    ],
)
def test_refuses_approval_or_execution_tools(forbidden_tool: str):
    with pytest.raises(PermissionError, match="stage-only"):
        mcp_server.call_tool(forbidden_tool, {"approval_id": "abc"})


def test_read_only_tools_return_structured_dicts():
    pending = mcp_server.call_tool("jarvis_list_pending_approvals")
    assert pending["ok"] is True
    assert isinstance(pending["approvals"], list)

    summary = mcp_server.call_tool("jarvis_get_pipeline_summary")
    assert summary["ok"] is True
    assert "professors" in summary and "career" in summary and "approvals" in summary

    usage = mcp_server.call_tool("jarvis_get_llm_usage")
    assert usage["ok"] is True
    assert "allow_cloud_processing" in usage
