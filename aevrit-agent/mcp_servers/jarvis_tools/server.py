"""Stage-only MCP server exposing safe JARVIS tools for Hermes Agent.

SECURITY INVARIANT:
This MCP server exposes ONLY read and stage-pending tools. It intentionally does NOT
expose any tool that approves, rejects, or executes external actions (sending emails,
submitting job applications, or modifying external systems).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select

from backend.approvals import service as approval_service
from backend.core.configuration import get_settings
from backend.core.runtime_config import get_runtime_config
from backend.database.models import (
    Application,
    Approval,
    JobApplicationRun,
    LLMUsageLog,
    Opportunity,
    ProfessorContact,
)
from backend.database.session import session_scope

EXPOSED_TOOL_NAMES: tuple[str, ...] = (
    "jarvis_list_pending_approvals",
    "jarvis_stage_professor_outreach",
    "jarvis_stage_job_discovery",
    "jarvis_track_gmail_applications",
    "jarvis_get_pipeline_summary",
    "jarvis_get_llm_usage",
    "jarvis_run_arxiv_radar",
    "jarvis_get_latest_briefing",
    "jarvis_list_prep_dossiers",
    "jarvis_generate_prep_dossier",
    "jarvis_get_skill_evolution_metrics",
    "jarvis_propose_skill_update",
)


def jarvis_list_pending_approvals(
    agent_type: str | None = None,
    limit: int = 25,
) -> dict[str, Any]:
    """Read-only: list pending approvals waiting for human review."""
    items = approval_service.list_approvals(status="pending")
    if agent_type:
        items = [it for it in items if it.get("agent_type") == agent_type]
    safe_limit = max(1, min(int(limit), 100))
    subset = items[:safe_limit]
    rt = get_runtime_config()
    return {
        "ok": True,
        "dry_run": bool(rt["dry_run"]),
        "total_pending": len(items),
        "approvals": [
            {
                "id": it.get("id"),
                "agent_type": it.get("agent_type"),
                "action_type": it.get("action_type"),
                "priority": it.get("priority"),
                "match_score": it.get("match_score"),
                "recipient": it.get("recipient"),
                "summary": it.get("summary"),
                "status": it.get("status"),
                "created_at": it.get("created_at"),
            }
            for it in subset
        ],
    }


def jarvis_stage_professor_outreach(
    *,
    discover: bool = True,
    max_per_topic: int = 10,
    professor_ids: list[int] | None = None,
    stage_drafts: bool = False,
) -> dict[str, Any]:
    """Stage-only: discover faculty and optionally stage grounded pending email approvals.

    Never approves or sends emails.
    """
    from backend.agents.prof_outreach.discovery import discover_professors
    from backend.agents.prof_outreach.drafter import draft_and_stage_professor_email

    result: dict[str, Any] = {
        "ok": True,
        "stage_only": True,
        "discovery": None,
        "staged_approvals": [],
        "errors": [],
    }
    if discover:
        disc = asyncio.run(discover_professors(max_per_topic=max(1, min(int(max_per_topic), 25))))
        result["discovery"] = disc

    if stage_drafts and professor_ids:
        for pid in professor_ids[:10]:
            try:
                approval = asyncio.run(draft_and_stage_professor_email(int(pid)))
                result["staged_approvals"].append({
                    "professor_id": int(pid),
                    "approval_id": approval.get("approval_id") or approval.get("id"),
                    "status": approval.get("status", "pending"),
                })
            except Exception as exc:
                result["errors"].append({"professor_id": int(pid), "error": str(exc)})
    return result


def jarvis_stage_job_discovery(
    *,
    discover: bool = True,
    score_and_stage: bool = False,
    min_match_score: int | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Stage-only: discover public ATS/RSS jobs and optionally stage pending job_apply approvals.

    Never approves or submits applications.
    """
    from backend.agents.job_hunter.discovery import discover_jobs
    from backend.agents.job_hunter.scorer import score_and_stage_opportunities

    result: dict[str, Any] = {
        "ok": True,
        "stage_only": True,
        "discovery": None,
        "scoring": None,
    }
    if discover:
        result["discovery"] = asyncio.run(discover_jobs())
    if score_and_stage:
        result["scoring"] = asyncio.run(
            score_and_stage_opportunities(
                min_match_score=min_match_score,
                limit=max(1, min(int(limit), 25)),
            )
        )
    return result


def jarvis_track_gmail_applications(max_messages: int = 25) -> dict[str, Any]:
    """Read-only Gmail scan classifying confirmations, interviews, offers, and rejections."""
    from backend.agents.job_hunter.gmail_tracker import track_gmail_applications

    return asyncio.run(track_gmail_applications(max_results=max(1, min(int(max_messages), 50))))


def jarvis_get_pipeline_summary() -> dict[str, Any]:
    """Read-only: return counts across professors, opportunities, applications, and approvals."""
    rt = get_runtime_config()
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        profs_total = session.execute(select(func.count()).select_from(ProfessorContact)).scalar_one()
        profs_contacted = session.execute(
            select(func.count()).select_from(ProfessorContact).where(ProfessorContact.status == "contacted")
        ).scalar_one()
        profs_replied = session.execute(
            select(func.count()).select_from(ProfessorContact).where(ProfessorContact.status == "replied")
        ).scalar_one()
        followups_due = session.execute(
            select(func.count()).select_from(ProfessorContact).where(
                ProfessorContact.status == "contacted",
                ProfessorContact.followup_due_at.is_not(None),
                ProfessorContact.followup_due_at <= now,
            )
        ).scalar_one()
        opps_total = session.execute(select(func.count()).select_from(Opportunity)).scalar_one()
        apps_total = session.execute(select(func.count()).select_from(Application)).scalar_one()
        runs_total = session.execute(select(func.count()).select_from(JobApplicationRun)).scalar_one()
        pending_approvals = session.execute(
            select(func.count()).select_from(Approval).where(Approval.status == "pending")
        ).scalar_one()
        handoff_count = session.execute(
            select(func.count()).select_from(Approval).where(Approval.status == "needs_human_handoff")
        ).scalar_one()

    return {
        "ok": True,
        "dry_run": bool(rt["dry_run"]),
        "runtime_limits": {
            "daily_email_cap": int(rt["daily_email_cap"]),
            "daily_job_app_cap": int(rt["daily_job_app_cap"]),
            "professor_cooldown_days": int(rt["professor_cooldown_days"]),
            "followup_delay_days": int(rt["followup_delay_days"]),
        },
        "professors": {
            "total": profs_total,
            "contacted": profs_contacted,
            "replied": profs_replied,
            "followups_due": followups_due,
        },
        "career": {
            "opportunities": opps_total,
            "applications": apps_total,
            "job_application_runs": runs_total,
        },
        "approvals": {
            "pending": pending_approvals,
            "needs_human_handoff": handoff_count,
        },
    }


def jarvis_get_llm_usage(limit: int = 50) -> dict[str, Any]:
    """Read-only: return multi-model LLM usage totals and cloud processing policy."""
    settings = get_settings()
    safe_limit = max(1, min(int(limit), 200))
    with session_scope() as session:
        rows = session.execute(
            select(LLMUsageLog).order_by(LLMUsageLog.created_at.desc()).limit(safe_limit)
        ).scalars().all()
        total_cost = sum(float(r.estimated_cost_usd or 0.0) for r in rows)
        total_tokens = sum(
            int(r.prompt_tokens or 0) + int(r.completion_tokens or 0)
            for r in rows
        )
        by_provider: dict[str, int] = {}
        for r in rows:
            prov = str(r.provider or "unknown")
            by_provider[prov] = by_provider.get(prov, 0) + 1

    return {
        "ok": True,
        "allow_cloud_processing": bool(settings.allow_cloud_processing),
        "calls_inspected": len(rows),
        "total_tokens": total_tokens,
        "estimated_cost_usd": round(total_cost, 6),
        "by_provider": by_provider,
    }


def jarvis_run_arxiv_radar(
    *,
    lookback_hours: int | None = None,
    min_radar_score: int | None = None,
    max_pdfs: int | None = None,
    push_telegram: bool = False,
) -> dict[str, Any]:
    """Stage-only: scan arXiv, score relevance, index top PDFs, and generate morning briefing.

    Never approves or sends outreach emails.
    """
    from backend.automation.workflows import run_daily_arxiv_preprint_radar_async

    return asyncio.run(
        run_daily_arxiv_preprint_radar_async(
            lookback_hours=lookback_hours,
            min_radar_score=min_radar_score,
            max_pdfs=max_pdfs,
            push_telegram=push_telegram,
        )
    )


def jarvis_get_latest_briefing() -> dict[str, Any]:
    """Read-only: return the newest 5-bullet morning arXiv research briefing."""
    from backend.agents.arxiv_radar.briefing import get_latest_briefing

    return {"ok": True, "briefing": get_latest_briefing()}


def jarvis_list_prep_dossiers(
    dossier_type: str | None = None,
    status: str | None = None,
    limit: int = 25,
) -> dict[str, Any]:
    """Read-only: list generated Prep Dossiers ordered by newest first."""
    from sqlalchemy import desc

    from backend.agents.prep_dossier.generator import serialize_dossier
    from backend.database.models import PrepDossier

    safe_limit = max(1, min(int(limit), 100))
    with session_scope() as session:
        stmt = select(PrepDossier)
        if dossier_type:
            stmt = stmt.where(PrepDossier.dossier_type == dossier_type.strip())
        if status:
            stmt = stmt.where(PrepDossier.status == status.strip())
        stmt = stmt.order_by(desc(PrepDossier.created_at), desc(PrepDossier.id)).limit(safe_limit)
        rows = session.execute(stmt).scalars().all()
        items = [serialize_dossier(r) for r in rows]
    return {"ok": True, "count": len(items), "dossiers": items}


def jarvis_generate_prep_dossier(
    *,
    dossier_type: str,
    professor_id: int | None = None,
    application_id: int | None = None,
    stage_calendar: bool = True,
) -> dict[str, Any]:
    """Stage-only: generate a grounded local Prep Dossier and optionally stage pending Calendar approvals.

    Never approves or writes directly to Google Calendar.
    """
    from backend.agents.prep_dossier.calendar_stager import stage_calendar_prep_blocks
    from backend.agents.prep_dossier.generator import (
        generate_job_interview_dossier,
        generate_lab_meeting_dossier,
    )

    dtype = (dossier_type or "").strip().lower()
    if dtype == "lab_meeting":
        if professor_id is None:
            raise ValueError("professor_id is required for lab_meeting dossier")
        dossier = asyncio.run(generate_lab_meeting_dossier(int(professor_id)))
    elif dtype == "job_interview":
        if application_id is None:
            raise ValueError("application_id is required for job_interview dossier")
        dossier = asyncio.run(generate_job_interview_dossier(int(application_id)))
    else:
        raise ValueError("dossier_type must be 'lab_meeting' or 'job_interview'")

    cal_res = None
    if stage_calendar and dossier.get("id") is not None:
        cal_res = stage_calendar_prep_blocks(int(dossier["id"]))
        dossier["calendar_approval_ids"] = cal_res.get("approval_ids", [])

    return {"ok": True, "stage_only": True, "dossier": dossier, "calendar_staging": cal_res}


def jarvis_get_skill_evolution_metrics(limit: int = 25) -> dict[str, Any]:
    """Read-only: return grounded edit-distance/reply/conversion telemetry & evolution runs."""
    from backend.hermes_core.skill_evolver import compute_skill_telemetry, list_evolution_runs

    return {
        "ok": True,
        "telemetry": compute_skill_telemetry(),
        "runs": list_evolution_runs(limit=limit),
    }


def jarvis_propose_skill_update(skill_name: str) -> dict[str, Any]:
    """Stage-only: propose a safety-validated SKILL.md diff as a pending Approval.

    Never approves or writes to `.hermes/skills/` directly.
    """
    from backend.hermes_core.skill_evolver import propose_skill_update

    return asyncio.run(propose_skill_update(skill_name))


_TOOL_DISPATCH = {
    "jarvis_list_pending_approvals": jarvis_list_pending_approvals,
    "jarvis_stage_professor_outreach": jarvis_stage_professor_outreach,
    "jarvis_stage_job_discovery": jarvis_stage_job_discovery,
    "jarvis_track_gmail_applications": jarvis_track_gmail_applications,
    "jarvis_get_pipeline_summary": jarvis_get_pipeline_summary,
    "jarvis_get_llm_usage": jarvis_get_llm_usage,
    "jarvis_run_arxiv_radar": jarvis_run_arxiv_radar,
    "jarvis_get_latest_briefing": jarvis_get_latest_briefing,
    "jarvis_list_prep_dossiers": jarvis_list_prep_dossiers,
    "jarvis_generate_prep_dossier": jarvis_generate_prep_dossier,
    "jarvis_get_skill_evolution_metrics": jarvis_get_skill_evolution_metrics,
    "jarvis_propose_skill_update": jarvis_propose_skill_update,
}


def call_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    """Dispatch only registered stage-only tools; refuse any approve/execute tool name."""
    fn = _TOOL_DISPATCH.get(name)
    if fn is None:
        raise PermissionError(
            f"MCP tool '{name}' is not exposed. JARVIS MCP server is stage-only "
            "and refuses approval or execution tools."
        )
    return fn(**(arguments or {}))


def build_fastmcp_server():
    """Create an optional FastMCP server instance when the `mcp` SDK is installed."""
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("jarvis-tools")
    for name in EXPOSED_TOOL_NAMES:
        mcp.tool(name=name)(_TOOL_DISPATCH[name])
    return mcp


if __name__ == "__main__":
    server = build_fastmcp_server()
    server.run()
