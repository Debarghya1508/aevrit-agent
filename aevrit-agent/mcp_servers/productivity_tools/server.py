"""AEVRIT Productivity MCP Server — flow jobs, briefings, memory, skills."""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from mcp.server import MCPServer

from backend.automation import scheduler as flow_scheduler
from backend.automation import workflows as flow_workflows
from backend.career import profile as career_profile
from backend.database.models import SkillRecord
from backend.database.session import session_scope


def _build_server() -> MCPServer:
    mcp = MCPServer(
        "aevrit-productivity",
        instructions="AEVRIT Productivity — flow automation, briefings, preferences, skills.",
    )

    mcp.add_tool(
        name="automation_list_jobs",
        description="List all scheduled automation jobs with status and next run.",
        input_schema={"type": "object", "properties": {}},
        fn=lambda: flow_scheduler.list_jobs(),
    )
    mcp.add_tool(
        name="automation_request_job_execution",
        description="Request immediate execution of a scheduled job.",
        input_schema={
            "type": "object",
            "properties": {"job_name": {"type": "string"}},
            "required": ["job_name"],
        },
        fn=lambda job_name: flow_scheduler.run_job(job_name),
    )
    mcp.add_tool(
        name="productivity_generate_briefing",
        description="Generate a deterministic daily/weekly productivity briefing.",
        input_schema={
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["morning", "daily", "weekly"]},
            },
        },
        fn=lambda type="morning": {
            "morning": flow_workflows.morning_briefing,
            "daily": flow_workflows.daily_productivity_summary,
            "weekly": flow_workflows.weekly_career_report,
        }[type](),
    )
    mcp.add_tool(
        name="memory_get_approved_preferences",
        description="Get user-approved preferences from the profile fact store.",
        input_schema={"type": "object", "properties": {}},
        fn=lambda: career_profile.verified_profile(),
    )
    mcp.add_tool(
        name="skills_list_available",
        description="List installed Hermes skills with status.",
        input_schema={"type": "object", "properties": {}},
        fn=lambda: [
            {"id": s.id, "name": s.name, "origin": s.origin, "status": s.status,
             "success_count": s.success_count, "failure_count": s.failure_count}
            for s in session_scope().__enter__().query(SkillRecord).all()
        ],
    )

    return mcp


def main() -> int:
    from backend.database.session import init_db
    init_db()
    server = _build_server()
    server.run()
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())