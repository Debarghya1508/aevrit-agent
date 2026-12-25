"""Natural-language workflow builder with strict permission validation, versioning & APScheduler integration."""
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from backend.database.models import ForgeWorkflow, ForgeWorkflowVersion, ScheduledJob
from backend.database.session import session_scope

FORBIDDEN_WORKFLOW_TOOLS = {
    "gmail_send",
    "send_approved",
    "instagram_publish",
    "linkedin_post",
    "calendar_create_event",
    "shell_exec",
}

ALLOWED_WORKFLOW_TOOLS = {
    "nexus_knowledge_search",
    "gmail_summarize_inbox",
    "career_discover_opportunities",
    "career_rank_opportunities",
    "career_shortlist_opportunity",
    "knowledge_query",
    "productivity_generate_briefing",
    "notifications_scan",
    "local_draft_create",
}


class WorkflowStepSpec(BaseModel):
    step_key: str
    title: str
    tool_name: str
    depends_on: list[str] = Field(default_factory=list)
    condition: str | None = None
    produces_artifact: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)


class WorkflowSpec(BaseModel):
    name: str
    trigger_type: Literal["cron", "manual"] = "cron"
    cron_spec: dict[str, Any] = Field(default_factory=lambda: {"day_of_week": "mon-fri", "hour": 8, "minute": 30})
    conditions: list[str] = Field(default_factory=list)
    steps: list[WorkflowStepSpec] = Field(min_length=1)
    notifications: list[str] = Field(default_factory=list)
    approval_requirements: list[str] = Field(
        default_factory=lambda: ["External actions remain disabled (SENDS_ENABLED=False)"]
    )


def validate_workflow_spec(spec: WorkflowSpec) -> WorkflowSpec:
    """Reject forbidden tools, permission escalation, or dependency cycles."""
    by_key = {s.step_key: s for s in spec.steps}
    if len(by_key) != len(spec.steps):
        raise ValueError("Duplicate step_key in workflow")

    for s in spec.steps:
        if s.tool_name in FORBIDDEN_WORKFLOW_TOOLS or s.tool_name not in ALLOWED_WORKFLOW_TOOLS:
            raise PermissionError(f"Tool '{s.tool_name}' is not permitted in Forge workflows")
        if s.tool_name == "nexus_knowledge_search":
            from backend.nexus.catalog import KnowledgeSearchInput
            request = KnowledgeSearchInput.model_validate(s.arguments)
            if not request.query.strip():
                raise ValueError("Knowledge query must not be blank")
        for dep in s.depends_on:
            if dep not in by_key:
                raise ValueError(f"Step '{s.step_key}' depends on unknown step '{dep}'")

    # Cycle check
    in_deg = {s.step_key: len(s.depends_on) for s in spec.steps}
    adj: dict[str, list[str]] = {s.step_key: [] for s in spec.steps}
    for s in spec.steps:
        for d in s.depends_on:
            adj[d].append(s.step_key)
    q = [k for k, v in in_deg.items() if v == 0]
    seen = 0
    while q:
        c = q.pop(0)
        seen += 1
        for nxt in adj[c]:
            in_deg[nxt] -= 1
            if in_deg[nxt] == 0:
                q.append(nxt)
    if seen != len(spec.steps):
        raise ValueError("Dependency cycle detected in workflow")
    return spec


def compile_natural_language(prompt: str, name: str | None = None) -> WorkflowSpec:
    """Compile a natural-language schedule/workflow description into a validated WorkflowSpec."""
    clean = (prompt or "").strip()
    if not clean:
        raise ValueError("Workflow description cannot be empty")
    low = clean.lower()

    if low.startswith("search knowledge for "):
        query = clean[len("search knowledge for "):].strip()
        spec = WorkflowSpec(name=name or "Search local Knowledge", trigger_type="manual", steps=[
            WorkflowStepSpec(step_key="search_knowledge", title="Search local Knowledge",
                             tool_name="nexus_knowledge_search", arguments={"query": query, "limit": 3},
                             produces_artifact="knowledge_sources")])
        return validate_workflow_spec(spec)

    # Reject explicit attempts to bypass security
    if any(b in low for b in ("sends_enabled=true", "bypass approval", "auto send", "disable privacy")):
        raise PermissionError("Workflow cannot expand its own permissions or disable approval gates")

    # Trigger parsing
    trigger_type: Literal["cron", "manual"] = "cron" if any(k in low for k in ("every", "daily", "weekday", "morning", "weekly")) else "manual"
    cron_spec: dict[str, Any] = {"hour": 8, "minute": 30}
    if "weekday" in low or "mon-fri" in low:
        cron_spec["day_of_week"] = "mon-fri"
    elif "weekly" in low or "monday" in low:
        cron_spec["day_of_week"] = "mon"

    steps: list[WorkflowStepSpec] = []
    prev: str | None = None

    if any(k in low for k in ("email", "recruiter", "inbox", "mail")):
        steps.append(WorkflowStepSpec(
            step_key="check_emails",
            title="Check recruiter & important emails",
            tool_name="gmail_summarize_inbox",
            depends_on=[],
            produces_artifact="inbox_classifications",
        ))
        prev = "check_emails"

    if any(k in low for k in ("intern", "job", "career", "opportunit")):
        deps = [prev] if prev else []
        steps.append(WorkflowStepSpec(
            step_key="find_internships",
            title="Discover & rank relevant internships",
            tool_name="career_rank_opportunities",
            depends_on=deps,
            produces_artifact="ranked_opportunities",
        ))
        prev = "find_internships"

    if any(k in low for k in ("shortlist", "update")):
        deps = [prev] if prev else []
        steps.append(WorkflowStepSpec(
            step_key="update_shortlist",
            title="Update opportunity shortlist",
            tool_name="career_shortlist_opportunity",
            depends_on=deps,
            condition="score >= 0.5",
            produces_artifact="shortlist_updates",
        ))
        prev = "update_shortlist"

    if any(k in low for k in ("summary", "brief", "report", "notify")):
        deps = [prev] if prev else []
        steps.append(WorkflowStepSpec(
            step_key="prepare_summary",
            title="Prepare grounded intelligence summary",
            tool_name="productivity_generate_briefing",
            depends_on=deps,
            produces_artifact="daily_briefing_summary",
        ))

    if not steps:
        steps.append(WorkflowStepSpec(
            step_key="scan_signals",
            title="Scan proactive intelligence signals",
            tool_name="notifications_scan",
            depends_on=[],
            produces_artifact="proactive_notifications",
        ))

    wf_name = (name or re.sub(r"[^a-zA-Z0-9 ]+", "", clean)[:48].strip() or "Custom Workflow")
    spec = WorkflowSpec(
        name=wf_name,
        trigger_type=trigger_type,
        cron_spec=cron_spec,
        conditions=["Local device awake & AEVRIT backend running"],
        steps=steps,
        notifications=["Notify in Top-Bar Drawer on completion or failure"],
    )
    return validate_workflow_spec(spec)


def dry_run_workflow(spec: WorkflowSpec) -> dict[str, Any]:
    """Perform a synthetic non-mutating dry-run of the compiled workflow."""
    validate_workflow_spec(spec)
    trace = [
        {
            "step_key": s.step_key,
            "title": s.title,
            "tool_name": s.tool_name,
            "depends_on": s.depends_on,
            "simulated_status": "would_succeed",
            "expected_artifact": s.produces_artifact,
        }
        for s in spec.steps
    ]
    return {
        "dry_run": True,
        "external_writes": False,
        "step_count": len(trace),
        "trace": trace,
    }


def save_workflow(prompt: str, name: str | None = None, workflow_id: str | None = None) -> dict[str, Any]:
    spec = compile_natural_language(prompt, name=name)
    spec_dict = spec.model_dump()

    with session_scope() as session:
        if workflow_id:
            wf = session.get(ForgeWorkflow, workflow_id)
            if wf is None:
                raise ValueError("Workflow not found")
            wf.current_version += 1
            wf.name = spec.name
            wf.natural_language_prompt = prompt
            wf.spec_json = spec_dict
            wf.updated_at = datetime.now(timezone.utc)
            ver_num = wf.current_version
        else:
            wf_id = uuid.uuid4().hex
            wf = ForgeWorkflow(
                id=wf_id,
                name=spec.name,
                natural_language_prompt=prompt,
                current_version=1,
                spec_json=spec_dict,
                status="draft",
            )
            session.add(wf)
            ver_num = 1
        session.flush()
        session.add(
            ForgeWorkflowVersion(
                workflow_id=wf.id,
                version=ver_num,
                spec_json=spec_dict,
                changelog=f"Compiled v{ver_num} from natural language",
            )
        )
        session.flush()
        return {
            "id": wf.id,
            "name": wf.name,
            "version": wf.current_version,
            "status": wf.status,
            "spec": wf.spec_json,
        }


def rollback_workflow(workflow_id: str, version: int) -> dict[str, Any]:
    with session_scope() as session:
        wf = session.get(ForgeWorkflow, workflow_id)
        if wf is None:
            raise ValueError("Workflow not found")
        target_ver = session.execute(
            select(ForgeWorkflowVersion).where(
                ForgeWorkflowVersion.workflow_id == workflow_id,
                ForgeWorkflowVersion.version == version,
            )
        ).scalar_one_or_none()
        if target_ver is None:
            raise ValueError(f"Version {version} not found")
        wf.current_version += 1
        wf.spec_json = target_ver.spec_json
        wf.updated_at = datetime.now(timezone.utc)
        session.add(
            ForgeWorkflowVersion(
                workflow_id=wf.id,
                version=wf.current_version,
                spec_json=target_ver.spec_json,
                changelog=f"Rolled back to v{version}",
            )
        )
        session.flush()
        return {"id": wf.id, "version": wf.current_version, "rolled_back_to": version, "spec": wf.spec_json}


def register_in_scheduler(workflow_id: str) -> dict[str, Any]:
    """Integrate a Forge workflow into existing APScheduler ScheduledJob table (no second scheduler)."""
    with session_scope() as session:
        wf = session.get(ForgeWorkflow, workflow_id)
        if wf is None:
            raise ValueError("Workflow not found")
        spec = wf.spec_json
        if any(step.get("tool_name") == "nexus_knowledge_search" for step in spec.get("steps", [])):
            raise ValueError("Nexus Knowledge workflows support manual execution only")
        job_name = f"forge:{wf.id[:8]}:{wf.name[:40]}"
        existing = session.execute(select(ScheduledJob).where(ScheduledJob.name == job_name)).scalar_one_or_none()
        if existing is None:
            job = ScheduledJob(
                name=job_name,
                workflow="daily_briefing",  # Maps to existing safe deterministic workflow runner
                schedule=f"cron:{spec.get('cron_spec')}",
                schedule_spec=spec.get("cron_spec"),
                enabled=True,
                is_one_time=False,
            )
            session.add(job)
            session.flush()
            wf.scheduled_job_id = job.id
        else:
            existing.schedule_spec = spec.get("cron_spec")
            existing.enabled = True
            wf.scheduled_job_id = existing.id
        wf.status = "scheduled"
        session.flush()
        return {"workflow_id": wf.id, "scheduled_job_id": wf.scheduled_job_id, "status": wf.status}


def run_nexus_workflow(workflow_id: str) -> dict[str, Any]:
    """Run one supported saved read-only step, without changing scheduler behavior."""
    from backend.nexus.catalog import forge_knowledge_search

    with session_scope() as session:
        wf = session.get(ForgeWorkflow, workflow_id)
        if wf is None:
            raise ValueError("Workflow not found")
        spec = validate_workflow_spec(WorkflowSpec.model_validate(wf.spec_json))
    if len(spec.steps) != 1 or spec.steps[0].tool_name != "nexus_knowledge_search" or spec.steps[0].depends_on:
        raise ValueError("Manual execution is available only for a single Nexus Knowledge step")
    result = forge_knowledge_search(spec.steps[0].arguments)
    return {"workflow_id": workflow_id, "status": "succeeded", "step_key": spec.steps[0].step_key,
            "result": result}


def list_workflows() -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(select(ForgeWorkflow).order_by(ForgeWorkflow.updated_at.desc())).scalars().all()
        return [
            {
                "id": w.id,
                "name": w.name,
                "natural_language_prompt": w.natural_language_prompt,
                "version": w.current_version,
                "status": w.status,
                "scheduled_job_id": w.scheduled_job_id,
                "spec": w.spec_json,
            }
            for w in rows
        ]
