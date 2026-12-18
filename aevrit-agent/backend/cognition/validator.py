"""Deterministic validation layer for LLM-proposed CognitivePlans.

An LLM may propose a plan, but only this deterministic layer decides whether
the plan is acyclic, within budget, and strictly uses permitted tools.
"""
from typing import Any

from backend.agents.registry import AGENT_REGISTRY, is_tool_permitted
from backend.cognition.schemas import CognitivePlan


class PlanValidationError(ValueError):
    """Raised when a proposed CognitivePlan violates structural, DAG, or security invariants."""


# Tools whose invocation in a plan always requires explicit human/policy authorization
AUTHORIZATION_GATED_TOOLS = {
    "local_draft_create",
    "documents_generate_resume",
    "documents_generate_cover_letter",
    "calendar_suggest_event",
}


def known_tool_catalog() -> dict[str, list[str]]:
    """Return {agent_id: [permitted_tools...]} for prompt grounding & validation."""
    return {aid: list(spec.permitted_tools) for aid, spec in AGENT_REGISTRY.items() if aid != "prime"}


def validate_cognitive_plan(plan: CognitivePlan) -> CognitivePlan:
    """Validate DAG acyclicity, tool permissions, resource budgets, and authorization flags."""
    if len(plan.tasks) > plan.execution_budget.max_steps:
        raise PlanValidationError(
            f"Plan proposes {len(plan.tasks)} tasks, exceeding max_steps={plan.execution_budget.max_steps}"
        )

    by_key = {t.step_key: t for t in plan.tasks}
    if len(by_key) != len(plan.tasks):
        raise PlanValidationError("Duplicate step_key in CognitivePlan tasks")

    # 1. Dependency existence & Kahn's cycle detection
    in_degree = {t.step_key: len(t.depends_on) for t in plan.tasks}
    adj: dict[str, list[str]] = {t.step_key: [] for t in plan.tasks}
    for t in plan.tasks:
        for dep in t.depends_on:
            if dep not in by_key:
                raise PlanValidationError(f"Task '{t.step_key}' depends on unknown task '{dep}'")
            adj[dep].append(t.step_key)

    queue = [k for k, deg in in_degree.items() if deg == 0]
    visited = 0
    while queue:
        curr = queue.pop(0)
        visited += 1
        for nxt in adj[curr]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if visited != len(plan.tasks):
        raise PlanValidationError("Dependency cycle detected in proposed CognitivePlan")

    # 2. Strict tool discovery & agent permission check
    total_tool_calls = 0
    for t in plan.tasks:
        if t.assigned_agent not in AGENT_REGISTRY:
            raise PlanValidationError(f"Unknown assigned_agent '{t.assigned_agent}'")
        for tool in t.required_tools:
            total_tool_calls += 1
            if not is_tool_permitted(t.assigned_agent, tool):
                raise PlanValidationError(
                    f"Tool '{tool}' is not permitted for agent '{t.assigned_agent}' (task '{t.step_key}')"
                )
            if tool in AUTHORIZATION_GATED_TOOLS:
                t.requires_authorization = True

    if total_tool_calls > plan.execution_budget.max_tool_calls:
        raise PlanValidationError(
            f"Total tool calls ({total_tool_calls}) exceed budget max_tool_calls={plan.execution_budget.max_tool_calls}"
        )

    return plan


def cognitive_plan_to_step_defs(plan: CognitivePlan) -> list[dict[str, Any]]:
    """Convert a validated CognitivePlan into TaskStep definitions for Mission Board execution."""
    return [
        {
            "step_key": t.step_key,
            "title": t.title,
            "assigned_agent": t.assigned_agent,
            "tool_name": t.required_tools[0],
            "depends_on": list(t.depends_on),
            "idempotent": bool(t.idempotent),
            "expected_artifacts": list(t.expected_artifacts),
            "completion_criteria": t.completion_criteria,
        }
        for t in plan.tasks
    ]
