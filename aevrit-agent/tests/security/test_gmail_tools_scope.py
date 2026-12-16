"""Gmail MCP tool layer tests — no network required."""
import pytest

from backend.integrations.gmail import tools as gmail_tools


@pytest.mark.asyncio
async def test_unknown_tool():
    res = await gmail_tools.call_tool("nope", {})
    assert res["ok"] is False
    assert res["error"] == "unknown_tool"


@pytest.mark.asyncio
async def test_unauthorized_read_returns_clean_error(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.integrations.gmail.auth.TOKEN_PATH", tmp_path / "absent.json")
    res = await gmail_tools.call_tool("gmail_list_messages", {})
    assert res["ok"] is False
    assert res["error"] == "gmail_not_authorized"


def test_no_unrestricted_send_tool_exposed():
    """A09 invariant: the manifest must NOT contain a direct send tool."""
    names = {t["name"] for t in gmail_tools.tool_manifest()}
    assert "gmail_send" not in names
    assert "gmail_send_message" not in names
    assert "gmail_request_send_approval" in names  # only the approval request path
