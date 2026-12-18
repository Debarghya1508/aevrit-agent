"""Read-only synthetic MCP server used only by integration tests."""
from mcp.server import MCPServer

server = MCPServer("aevrit-synthetic-test")


@server.tool()
def synthetic_echo(text: str) -> str:
    """Echo synthetic test text."""
    return text


if __name__ == "__main__":
    server.run(transport="stdio")
