"""Logical Agent Registry with strict tool, memory, context, and budget policies."""
from dataclasses import dataclass, asdict
from typing import Any


@dataclass(frozen=True)
class AgentSpec:
    id: str
    name: str
    role: str
    responsibility: str
    permitted_tools: tuple[str, ...]
    model_policy: str
    context_limit_chars: int
    memory_access_policy: str
    task_budget: int
    timeout_seconds: int
    output_schema: dict[str, str]
    can_delegate: bool = False


AGENT_REGISTRY: dict[str, AgentSpec] = {
    "prime": AgentSpec(
        id="prime",
        name="AEVRIT PRIME",
        role="Supervisor & Orchestrator",
        responsibility="Interprets user objectives, selects specialist agents, delegates bounded tasks, resolves conflicts, and synthesizes final evidence-based results.",
        permitted_tools=("agent_delegate", "memory_retrieve_relevant", "knowledge_query"),
        model_policy="configured_default",
        context_limit_chars=12000,
        memory_access_policy="read_approved_and_verified",
        task_budget=6,
        timeout_seconds=120,
        output_schema={"summary": "string", "delegations": "list", "conflicts_resolved": "list"},
        can_delegate=True,
    ),
    "career": AgentSpec(
        id="career",
        name="AEVRIT CAREER",
        role="Career & Opportunity Specialist",
        responsibility="Evaluates internship/job opportunities against verified profile facts, builds ranked shortlists, and prepares grounded tailored resume/cover-letter metadata.",
        permitted_tools=(
            "career_list_opportunities",
            "career_rank_opportunities",
            "career_shortlist_opportunity",
            "documents_get_verified_profile",
            "documents_generate_resume",
            "documents_generate_cover_letter",
        ),
        model_policy="deterministic_or_flash",
        context_limit_chars=6000,
        memory_access_policy="verified_profile_and_approved_prefs",
        task_budget=4,
        timeout_seconds=45,
        output_schema={"evaluated_count": "int", "shortlist": "list", "missing_skills": "list", "prepared_docs": "list"},
    ),
    "comm": AgentSpec(
        id="comm",
        name="AEVRIT COMM",
        role="Communications & Outreach Specialist",
        responsibility="Analyzes inbox context and drafts local follow-up/outreach communications without ever auto-sending external messages.",
        permitted_tools=(
            "gmail_connection_status",
            "gmail_summarize_inbox",
            "gmail_prepare_reply",
            "local_draft_create",
        ),
        model_policy="privacy_guarded_local_or_flash",
        context_limit_chars=5000,
        memory_access_policy="approved_prefs_only",
        task_budget=3,
        timeout_seconds=45,
        output_schema={"drafts": "list", "inbox_signals": "list", "approval_gated": "bool"},
    ),
    "research": AgentSpec(
        id="research",
        name="AEVRIT RESEARCH",
        role="Knowledge & Evidence Specialist",
        responsibility="Performs hybrid FTS5+vector retrieval across the local Knowledge Base and verified memory to produce cited, evidence-grounded findings.",
        permitted_tools=("knowledge_search", "knowledge_query", "memory_retrieve_relevant"),
        model_policy="local_retrieval_first",
        context_limit_chars=6000,
        memory_access_policy="read_approved_and_verified",
        task_budget=4,
        timeout_seconds=45,
        output_schema={"citations": "list", "findings": "list", "insufficient_evidence": "bool"},
    ),
    "flow": AgentSpec(
        id="flow",
        name="AEVRIT FLOW",
        role="Scheduling & Automation Specialist",
        responsibility="Inspects scheduled jobs, calendar reminders, and upcoming deadlines to coordinate follow-ups and workflow execution.",
        permitted_tools=("automation_list_jobs", "calendar_list_events", "calendar_get_reminders"),
        model_policy="deterministic",
        context_limit_chars=4000,
        memory_access_policy="read_task_outcomes",
        task_budget=3,
        timeout_seconds=30,
        output_schema={"scheduled_jobs": "list", "upcoming_deadlines": "list"},
    ),
    "watch": AgentSpec(
        id="watch",
        name="AEVRIT WATCH",
        role="Health & Execution Monitor",
        responsibility="Audits recent agent runs, scheduler failures, and integration health to surface operational risks.",
        permitted_tools=("agent_list_runs", "automation_list_runs", "system_health"),
        model_policy="deterministic",
        context_limit_chars=4000,
        memory_access_policy="read_none",
        task_budget=2,
        timeout_seconds=20,
        output_schema={"health_ok": "bool", "alerts": "list", "failed_runs": "int"},
    ),
}


def list_agents() -> list[dict[str, Any]]:
    return [asdict(spec) for spec in AGENT_REGISTRY.values()]


def get_agent(agent_id: str) -> AgentSpec | None:
    return AGENT_REGISTRY.get(agent_id)


def is_tool_permitted(agent_id: str, tool_name: str) -> bool:
    spec = AGENT_REGISTRY.get(agent_id)
    if spec is None:
        return False
    return tool_name in spec.permitted_tools
