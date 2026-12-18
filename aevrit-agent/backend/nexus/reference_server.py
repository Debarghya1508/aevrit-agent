"""Bundled read-only MCP reference server. It never accesses application state."""
from mcp.server import MCPServer

server = MCPServer("aevrit-nexus-reference", version="1.0.0")


@server.tool()
def echo_public(text: str) -> str:
    """Return a short user-supplied public test string."""
    if len(text) > 500:
        raise ValueError("Text exceeds 500 characters")
    return text


if __name__ == "__main__":
    server.run(transport="stdio")
