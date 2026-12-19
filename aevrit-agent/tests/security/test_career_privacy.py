"""Security & privacy boundary tests for Career, Document, and Productivity MCP tools."""
import pytest

from backend.career import discovery as career_discovery
from backend.career import profile as career_profile
from backend.core.privacy import DataSensitivity, filter_tool_result, get_tool_sensitivity
from mcp_servers.career_tools import server as career_mcp
from mcp_servers.document_tools import server as doc_mcp
from mcp_servers.productivity_tools import server as prod_mcp


@pytest.fixture(autouse=True)
def _init_db():
    from backend.database.session import init_db
    init_db()


def test_unknown_tool_fails_closed_as_private():
    assert get_tool_sensitivity("brand_new_unlisted_tool") == DataSensitivity.PRIVATE
    res = filter_tool_result("brand_new_unlisted_tool", {
        "ok": True,
        "result": {"secret": "PRIVATE-CANARY-EMAIL-BODY"},
    })
    assert res["ok"] is False
    assert "PRIVATE-CANARY-EMAIL-BODY" not in str(res)
    assert res["error"] == "privacy_blocked"


@pytest.mark.asyncio
async def test_career_mcp_blocks_real_data_when_cloud_disabled(monkeypatch):
    # Seed a canary opportunity in isolated SQLite
    created = career_discovery.add_manual_opportunity(
        title="CANARY-ROLE-SECRET-TITLE",
        company="CANARY-CORP",
        description="Private email canary body SSN-999-88-7777",
        source="manual",
    )
    opp_id = created["opportunity_id"]

    # Ensure discover_from_gmail is NOT even invoked when allow_cloud_processing=False
    monkeypatch.setattr(
        career_discovery,
        "discover_from_gmail",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("discover_from_gmail should not be called!")),
    )

    for tool_name, args in [
        ("career_discover_opportunities", {"max_results": 5}),
        ("career_list_opportunities", {"limit": 10}),
        ("career_rank_opportunities", {}),
        ("career_get_opportunity", {"id": opp_id}),
        ("career_get_application_status", {"opportunity_id": opp_id}),
        ("career_get_due_followups", {}),
    ]:
        res = await career_mcp.call_tool(tool_name, args)
        text = str(res)
        assert "CANARY-ROLE-SECRET-TITLE" not in text
        assert "CANARY-CORP" not in text
        assert "SSN-999-88-7777" not in text
        assert res["ok"] is False
        assert res["error"] == "privacy_blocked"


@pytest.mark.asyncio
async def test_document_and_productivity_mcp_block_pii_when_cloud_disabled():
    career_profile.upsert_fact("basic", "name", "CANARY-PERSON-NAME", verified=True)
    career_profile.upsert_fact("basic", "email", "canary.private@test.local", verified=True)
    career_profile.upsert_fact("education", "degree", "B.Tech CSE CANARY-UNI 2027", verified=True)

    for tool_name, args in [
        ("documents_get_verified_profile", {}),
        ("documents_generate_resume", {"opportunity_id": 1}),
        ("documents_generate_cover_letter", {"opportunity_id": 1}),
    ]:
        res = await doc_mcp.call_tool(tool_name, args)
        assert res["ok"] is False
        assert res["error"] == "privacy_blocked"
        assert "CANARY-PERSON-NAME" not in str(res)
        assert "canary.private@test.local" not in str(res)

    vers = await doc_mcp.call_tool("documents_list_versions", {"opportunity_id": 1})
    assert vers["ok"] is False
    assert vers["error"] == "privacy_blocked"

    mem = await prod_mcp.call_tool("memory_get_approved_preferences", {})
    assert mem["ok"] is False
    assert mem["error"] == "privacy_blocked"
    assert "CANARY-PERSON-NAME" not in str(mem)

    brief = await prod_mcp.call_tool("productivity_generate_briefing", {"type": "morning"})
    assert brief["ok"] is False
    assert brief["error"] == "privacy_blocked"
    assert "CANARY-PERSON-NAME" not in str(brief)