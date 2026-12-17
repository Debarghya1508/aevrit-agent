"""AEVRIT Career MCP Server — opportunity discovery, ranking, applications.

Run from repo root: .venv/Scripts/python.exe -m mcp_servers.career_tools.server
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
    raise ImportError(f"Career MCP server requires the 'mcp' package: {exc}") from exc

from mcp.types import ToolAnnotations  # noqa: E402

from backend.core.privacy import execute_with_privacy  # noqa: E402
from backend.database.session import init_db  # noqa: E402
from backend.career import discovery as career_discovery  # noqa: E402
from backend.career import ranking as career_ranking  # noqa: E402
from backend.career import applications as career_applications  # noqa: E402
from backend.career import profile as career_profile  # noqa: E402


JSON_TO_PY = {"string": str, "integer": int, "number": float, "boolean": bool, "array": list, "object": dict}


def _signature_from_schema(schema: dict | None) -> inspect.Signature:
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


def _make_handler(tool_name: str, fn):
    async def _dispatch(**kwargs):
        init_db()
        cleaned = {k: v for k, v in kwargs.items() if v is not None}
        res = execute_with_privacy(tool_name, fn, cleaned)
        return json.dumps(res, ensure_ascii=False, default=str)
    return _dispatch


TOOL_HANDLERS: dict[str, Any] = {}


async def call_tool(name: str, arguments: dict | None = None) -> dict:
    """Invoke a career MCP tool through the exact privacy boundary."""
    init_db()
    if not TOOL_HANDLERS:
        _build_server()
    if name not in TOOL_HANDLERS:
        return {"ok": False, "error": "unknown_tool"}
    return execute_with_privacy(name, TOOL_HANDLERS[name], arguments or {})


def _build_server() -> MCPServer:
    mcp = MCPServer(
        "aevrit-career",
        instructions="AEVRIT Career intelligence — discover, rank, and manage internship/job opportunities.",
    )

    tools = [
        {
            "name": "career_discover_opportunities",
            "description": "Discover internship/job opportunities from Gmail and manual sources.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "max_results": {"type": "integer", "minimum": 1, "maximum": 50, "default": 25},
                    "force_refresh": {"type": "boolean", "default": False},
                },
            },
            "fn": lambda kwargs: career_discovery.discover_from_gmail(**kwargs),
        },
        {
            "name": "career_list_opportunities",
            "description": "List discovered opportunities with optional status filter.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "description": "Filter by status (discovered, shortlisted, applied, etc.)"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
                },
            },
            "fn": lambda kwargs: career_discovery.list_opportunities(
                limit=kwargs.get("limit", 50), source=kwargs.get("source"), status=kwargs.get("status")
            ),
        },
        {
            "name": "career_rank_opportunities",
            "description": "Rank opportunities using explainable 6-component scoring.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "opportunity_ids": {"type": "array", "items": {"type": "integer"}, "description": "Specific IDs to rank (default: all unranked)"},
                },
            },
            "fn": lambda kwargs: career_ranking.rank_opportunities(**kwargs),
        },
        {
            "name": "career_get_opportunity",
            "description": "Get full details of a single opportunity.",
            "input_schema": {
                "type": "object",
                "properties": {"id": {"type": "integer"}},
                "required": ["id"],
            },
            "fn": lambda kwargs: career_discovery.get_opportunity(**kwargs),
        },
        {
            "name": "career_shortlist_opportunity",
            "description": "Mark an opportunity as shortlisted (adds to application pipeline).",
            "input_schema": {
                "type": "object",
                "properties": {
                    "opportunity_id": {"type": "integer"},
                    "notes": {"type": "string"},
                },
                "required": ["opportunity_id"],
            },
            "fn": lambda kwargs: career_applications.create_or_update(
                opportunity_id=kwargs["opportunity_id"], status="shortlisted", notes=kwargs.get("notes")
            ),
        },
        {
            "name": "career_get_application_status",
            "description": "Get the current application status for an opportunity.",
            "input_schema": {
                "type": "object",
                "properties": {"opportunity_id": {"type": "integer"}},
                "required": ["opportunity_id"],
            },
            "fn": lambda kwargs: _get_application_status(**kwargs),
        },
        {
            "name": "career_get_due_followups",
            "description": "List applications with overdue follow-ups.",
            "input_schema": {"type": "object", "properties": {}},
            "fn": lambda kwargs: career_applications.due_follow_ups(),
        },
    ]

    for spec in tools:
        TOOL_HANDLERS[spec["name"]] = spec["fn"]
        sig = _signature_from_schema(spec["input_schema"])
        handler = _make_handler(spec["name"], spec["fn"])
        handler.__name__ = spec["name"]
        handler.__doc__ = spec["description"]
        handler.__signature__ = sig
        handler.__annotations__ = {p.name: p.annotation for p in sig.parameters.values()}
        handler.__annotations__["return"] = str

        mcp.add_tool(handler, name=spec["name"], description=spec["description"])

    return mcp


async def _get_application_status(opportunity_id: int):
    from backend.career import applications as career_applications
    apps = career_applications.list_applications()
    return [a for a in apps if a["opportunity_id"] == opportunity_id]


def main() -> int:
    init_db()
    server = _build_server()
    server.run()
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())