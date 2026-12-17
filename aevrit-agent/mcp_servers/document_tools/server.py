"""AEVRIT Documents MCP Server — verified-profile resume and cover letter generation.

Run from repo root: .venv/Scripts/python.exe -m mcp_servers.document_tools.server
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
    raise ImportError(f"Documents MCP server requires the 'mcp' package: {exc}") from exc

from mcp.types import ToolAnnotations  # noqa: E402

from backend.core.privacy import execute_with_privacy  # noqa: E402
from backend.database.session import init_db  # noqa: E402
from backend.documents import resume_generator  # noqa: E402
from backend.documents import cover_letter_generator  # noqa: E402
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
    """Invoke a document MCP tool through the exact privacy boundary."""
    init_db()
    if not TOOL_HANDLERS:
        _build_server()
    if name not in TOOL_HANDLERS:
        return {"ok": False, "error": "unknown_tool"}
    return execute_with_privacy(name, TOOL_HANDLERS[name], arguments or {})


def _build_server() -> MCPServer:
    mcp = MCPServer(
        "aevrit-documents",
        instructions="AEVRIT Document generation — tailored resume and cover letters from verified facts only.",
    )

    tools = [
        {
            "name": "documents_get_verified_profile",
            "description": "Get the current verified profile facts used for document generation.",
            "input_schema": {"type": "object", "properties": {}},
            "fn": lambda kwargs: career_profile.verified_profile(),
        },
        {
            "name": "documents_generate_resume",
            "description": "Generate a tailored resume (.docx) from verified facts for a specific opportunity.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "opportunity_id": {"type": "integer", "description": "Opportunity to tailor for (uses its keywords)"},
                },
                "required": ["opportunity_id"],
            },
            "fn": lambda kwargs: resume_generator.generate(**kwargs),
        },
        {
            "name": "documents_generate_cover_letter",
            "description": "Generate a tailored cover letter (.docx) from verified facts for a specific opportunity.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "opportunity_id": {"type": "integer"},
                },
                "required": ["opportunity_id"],
            },
            "fn": lambda kwargs: cover_letter_generator.generate_cover_letter(**kwargs),
        },
        {
            "name": "documents_list_versions",
            "description": "List generated document versions for an opportunity.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "opportunity_id": {"type": "integer"},
                },
                "required": ["opportunity_id"],
            },
            "fn": lambda kwargs: resume_generator.list_versions(**kwargs),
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


def main() -> int:
    init_db()
    server = _build_server()
    server.run()
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())