"""AEVRIT Productivity MCP Server — flow jobs, briefings, memory, skills.

Run from repo root: .venv/Scripts/python.exe -m mcp_servers.productivity_tools.server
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
    raise ImportError(f"Productivity MCP server requires the 'mcp' package: {exc}") from exc

from backend.core.privacy import execute_with_privacy  # noqa: E402
from backend.automation import scheduler as flow_scheduler  # noqa: E402
from backend.automation import workflows as flow_workflows  # noqa: E402
from backend.career import profile as career_profile  # noqa: E402
from backend.database.models import SkillRecord  # noqa: E402
from backend.database.session import session_scope  # noqa: E402
from backend.memory import store as memory_store  # noqa: E402
from backend.skills import manager as skills_manager  # noqa: E402
from backend.integrations.calendar import service as calendar_service  # noqa: E402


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
        from backend.database.session import init_db
        init_db()
        cleaned = {k: v for k, v in kwargs.items() if v is not None}
        res = execute_with_privacy(tool_name, fn, cleaned)
        return json.dumps(res, ensure_ascii=False, default=str)
    return _dispatch


TOOL_HANDLERS: dict[str, Any] = {}


async def call_tool(name: str, arguments: dict | None = None) -> dict:
    """Invoke a productivity MCP tool through the exact privacy boundary."""
    from backend.database.session import init_db
    init_db()
    if not TOOL_HANDLERS:
        _build_server()
    if name not in TOOL_HANDLERS:
        return {"ok": False, "error": "unknown_tool"}
    return execute_with_privacy(name, TOOL_HANDLERS[name], arguments or {})


def _list_skills(kwargs):
    with session_scope() as session:
        skills = session.query(SkillRecord).all()
        return [
            {"id": s.id, "name": s.name, "origin": s.origin, "status": s.status,
             "success_count": s.success_count, "failure_count": s.failure_count}
            for s in skills
        ]


def _generate_briefing(kwargs):
    kind = (kwargs or {}).get("type", "morning")
    fn = {
        "morning": flow_workflows.morning_briefing,
        "daily": flow_workflows.daily_productivity_summary,
        "weekly": flow_workflows.weekly_career_report,
    }.get(kind, flow_workflows.morning_briefing)
    return fn()


def _build_server() -> MCPServer:
    mcp = MCPServer(
        "aevrit-productivity",
        instructions="AEVRIT Productivity — flow automation, briefings, approved preferences, skills.",
    )

    tools = [
        {
            "name": "automation_list_jobs",
            "description": "List all scheduled automation jobs with status and next run.",
            "input_schema": {"type": "object", "properties": {}},
            "fn": lambda kwargs: flow_scheduler.list_jobs(),
        },
        {
            "name": "automation_request_job_execution",
            "description": "Request immediate execution of a scheduled Flow job.",
            "input_schema": {
                "type": "object",
                "properties": {"job_name": {"type": "string", "description": "Name of the scheduled job"}},
                "required": ["job_name"],
            },
            "fn": lambda kwargs: flow_scheduler.run_job(kwargs["job_name"]),
        },
        {
            "name": "productivity_generate_briefing",
            "description": "Generate a deterministic productivity briefing (morning, daily, or weekly).",
            "input_schema": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ["morning", "daily", "weekly"]},
                },
            },
            "fn": _generate_briefing,
        },
        {
            "name": "memory_get_approved_preferences",
            "description": "Get user-approved preferences from the profile fact store.",
            "input_schema": {"type": "object", "properties": {}},
            "fn": lambda kwargs: career_profile.verified_profile(),
        },
        {
            "name": "memory_retrieve_relevant",
            "description": "Retrieve relevant verified facts and approved preferences for a task.",
            "input_schema": {
                "type": "object",
                "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "default": 5}},
                "required": ["query"],
            },
            "fn": lambda kwargs: memory_store.retrieve_relevant(kwargs["query"], limit=kwargs.get("limit", 5)),
        },
        {
            "name": "skills_list_available",
            "description": "List installed AEVRIT skills with status and success/failure counts.",
            "input_schema": {"type": "object", "properties": {}},
            "fn": _list_skills,
        },
        {
            "name": "skills_execute",
            "description": "Execute an active AEVRIT skill by skill_id.",
            "input_schema": {
                "type": "object",
                "properties": {"skill_id": {"type": "integer"}, "context": {"type": "object"}},
                "required": ["skill_id"],
            },
            "fn": lambda kwargs: skills_manager.execute_skill(kwargs["skill_id"], kwargs.get("context")),
        },
        {
            "name": "calendar_connection_status",
            "description": "Check Google Calendar connection status and active timezone.",
            "input_schema": {"type": "object", "properties": {}},
            "fn": lambda kwargs: calendar_service.connection_status(),
        },
        {
            "name": "calendar_list_events",
            "description": "List upcoming Google Calendar events.",
            "input_schema": {
                "type": "object",
                "properties": {"days": {"type": "integer", "default": 14}, "timezone": {"type": "string", "default": "Asia/Kolkata"}},
            },
            "fn": lambda kwargs: calendar_service.list_upcoming_events(
                days=kwargs.get("days", 14), timezone_name=kwargs.get("timezone")
            ),
        },
        {
            "name": "calendar_get_reminders",
            "description": "Get upcoming interview and application deadline reminders.",
            "input_schema": {
                "type": "object",
                "properties": {"days": {"type": "integer", "default": 14}, "timezone": {"type": "string", "default": "Asia/Kolkata"}},
            },
            "fn": lambda kwargs: calendar_service.get_reminders(
                days=kwargs.get("days", 14), timezone_name=kwargs.get("timezone")
            ),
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
    from backend.database.session import init_db
    init_db()
    server = _build_server()
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())