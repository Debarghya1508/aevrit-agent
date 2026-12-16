"""Gmail MCP stdio server — exposes scoped gmail tools to Hermes (Windows-compatible).

Run from repo root:  .venv/Scripts/python.exe -m mcp_servers.gmail_tools.server
"""
import sys
import json
import inspect
from pathlib import Path
from typing import Any, Optional, Annotated

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

try:
    from mcp.server import MCPServer  # noqa: E402
except ImportError as exc:
    raise ImportError(f"Gmail MCP server requires the 'mcp' package: {exc}") from exc

from mcp.types import ToolAnnotations  # noqa: E402

from backend.database.session import init_db  # noqa: E402
from backend.integrations.gmail import tools as gmail_tools  # noqa: E402


JSON_TO_PY = {"string": str, "integer": int, "number": float, "boolean": bool, "array": list, "object": dict}


def _signature_from_schema(schema: dict | None) -> inspect.Signature:
    """KEYWORD_ONLY signature from a JSON schema (optional params default to None)."""
    from pydantic import Field

    props = (schema or {}).get("properties") or {}
    required = set((schema or {}).get("required") or [])
    params = []
    for pname, pspec in props.items():
        if pname.startswith("_"):
            continue
        py = JSON_TO_PY.get((pspec or {}).get("type"), Any)
        ann, default = (py, inspect.Parameter.empty) if pname in required else (Optional[py], None)
        advertised = {key: value for key, value in (pspec or {}).items() if key != "type"}
        if advertised:
            ann = Annotated[ann, Field(json_schema_extra=advertised)]
        params.append(inspect.Parameter(pname, inspect.Parameter.KEYWORD_ONLY, annotation=ann, default=default))
    return inspect.Signature(params, return_annotation=str)


def _make_handler(tool_name: str):
    async def _dispatch(**kwargs):
        init_db()
        result = await gmail_tools.call_tool(tool_name, {k: v for k, v in kwargs.items() if v is not None})
        return json.dumps(result, ensure_ascii=False, default=str)
    return _dispatch


def _build_server() -> MCPServer:
    mcp = MCPServer(
        "aevrit-gmail",
        instructions="AEVRIT Gmail integration — read, search, classify, draft, and request approval to send emails.",
    )

    manifest = gmail_tools.tool_manifest()
    for spec in manifest:
        name = spec["name"]
        description = spec.get("description", f"Gmail {name} tool")
        params_schema = spec.get("inputSchema") or {"type": "object", "properties": {}}

        sig = _signature_from_schema(params_schema)
        handler = _make_handler(name)
        handler.__name__ = name
        handler.__doc__ = description
        handler.__signature__ = sig
        handler.__annotations__ = {p.name: p.annotation for p in sig.parameters.values()}
        handler.__annotations__["return"] = str

        mcp.add_tool(handler, name=name, description=description)

    return mcp


def main() -> int:
    init_db()
    server = _build_server()
    server.run()
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())