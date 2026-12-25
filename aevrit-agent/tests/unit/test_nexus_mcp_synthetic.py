"""Real stdio MCP connection to a fixed, synthetic local test server."""
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@pytest.mark.asyncio
async def test_synthetic_mcp_connect_discover_and_call():
    fixture = Path(__file__).resolve().parents[1] / 'fixtures' / 'nexus_synthetic_mcp.py'
    params = StdioServerParameters(command=sys.executable, args=[str(fixture)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write, read_timeout_seconds=10) as session:
            await session.initialize()
            listed = await session.list_tools()
            assert [tool.name for tool in listed.tools] == ['synthetic_echo']
            result = await session.call_tool('synthetic_echo', {'text': 'synthetic only'})
            assert not result.is_error
            assert 'synthetic only' in str(result.content)
