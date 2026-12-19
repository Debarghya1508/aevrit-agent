"""Privacy boundary tests for Google Calendar MCP tools."""
import pytest

from backend.integrations.calendar import service as calendar_service
from mcp_servers.productivity_tools import server as prod_mcp


@pytest.fixture(autouse=True)
def _init_db():
    from backend.database.session import init_db
    init_db()


@pytest.mark.asyncio
async def test_calendar_mcp_blocks_real_events_when_cloud_disabled(monkeypatch):
    monkeypatch.setattr(
        calendar_service,
        "list_upcoming_events",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("Real Calendar API should not run when cloud disabled")),
    )
    monkeypatch.setattr(
        calendar_service,
        "get_reminders",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("Real reminders should not run when cloud disabled")),
    )

    ev_res = await prod_mcp.call_tool("calendar_list_events", {"days": 7})
    assert ev_res["ok"] is False
    assert ev_res["error"] == "privacy_blocked"

    rem_res = await prod_mcp.call_tool("calendar_get_reminders", {"days": 7})
    assert rem_res["ok"] is False
    assert rem_res["error"] == "privacy_blocked"
