"""AEVRIT 3.0 Cognition Planner — Hermes LLM-driven goal decomposition with deterministic validation."""
import json
import re
from typing import Any

from backend.cognition.schemas import CognitivePlan, CognitiveTask, ExecutionBudget
from backend.cognition.validator import (
    PlanValidationError,
    known_tool_catalog,
    validate_cognitive_plan,
)
from backend.core import hermes_client

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)


def _extract_json_object(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    m = _CODE_FENCE_RE.search(text)
    if m:
        text = m.group(1).strip()
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


def build_deterministic_cognitive_plan(goal: str) -> CognitivePlan:
    """Fast, safe deterministic CognitivePlan fallback for routine goals or offline mode."""
    q = (goal or "").lower()
    is_career = any(k in q for k in ("career", "intern", "job", "application", "resume", "shortlist"))
    tasks: list[CognitiveTask] = [
        CognitiveTask(
            step_key="gather_memory",
            title="Retrieve verified profile & preferences",
            description="Fetch verified profile facts and approved user preferences.",
            depends_on=[],
            assigned_agent="research",
            required_tools=["memory_retrieve_relevant"],
            expected_artifacts=["verified_profile_context"],
            completion_criteria="Verified facts and approved preferences retrieved.",
            idempotent=True,
        ),
        CognitiveTask(
            step_key="search_kb",
            title="Search local Knowledge Base",
            description="Query local FTS5 + vector index for grounded evidence.",
            depends_on=[],
            assigned_agent="research",
            required_tools=["knowledge_query"],
            expected_artifacts=["kb_citations"],
            completion_criteria="Local KB queried with citation check.",
            idempotent=True,
        ),
    ]
    if is_career:
        tasks.append(
            CognitiveTask(
                step_key="rank_opportunities",
                title="Rank matching opportunities against verified profile",
                description="Score stored opportunities against verified skills and eligibility.",
                depends_on=["gather_memory"],
                assigned_agent="career",
                required_tools=["career_rank_opportunities"],
                expected_artifacts=["ranked_shortlist"],
                completion_criteria="Top matching opportunities ranked.",
                idempotent=True,
            )
        )
        tasks.append(
            CognitiveTask(
                step_key="synthesize_plan",
                title="Synthesize career shortlist & evidence report",
                description="Combine ranked opportunities, KB evidence, and profile context.",
                depends_on=["gather_memory", "search_kb", "rank_opportunities"],
                assigned_agent="research",
                required_tools=["knowledge_query"],
                expected_artifacts=["mission_summary_report"],
                completion_criteria="Grounded report generated.",
                idempotent=True,
            )
        )
        tasks.append(
            CognitiveTask(
                step_key="prepare_followup_draft",
                title="Prepare approval-gated local application draft",
                description="Create local follow-up draft candidates for top-ranked opportunities.",
                depends_on=["synthesize_plan"],
                assigned_agent="comm",
                required_tools=["local_draft_create"],
                expected_artifacts=["local_draft_candidates"],
                completion_criteria="Local drafts prepared without external send.",
                idempotent=True,
                requires_authorization=True,
            )
        )
    else:
        tasks.append(
            CognitiveTask(
                step_key="synthesize_plan",
                title="Synthesize grounded deliverable",
                description="Combine retrieved memory and KB citations into a grounded summary.",
                depends_on=["gather_memory", "search_kb"],
                assigned_agent="research",
                required_tools=["knowledge_query"],
                expected_artifacts=["mission_summary_report"],
                completion_criteria="Grounded summary produced.",
                idempotent=True,
            )
        )

    plan = CognitivePlan(
        objective=goal.strip(),
        intent_summary="Deterministic decomposition of objective.",
        constraints=["No external sends/publishes/calendar writes without approval", "Verified facts only"],
        planning_mode="deterministic_template",
        tasks=tasks,
        expected_artifacts=[a for t in tasks for a in t.expected_artifacts],
        completion_criteria=[t.completion_criteria for t in tasks],
        authorization_requirements=["External actions remain approval-gated (SENDS_ENABLED=False)"],
        execution_budget=ExecutionBudget(max_steps=max(6, len(tasks)), max_runtime_seconds=180, max_tool_calls=15),
    )
    return validate_cognitive_plan(plan)


def _build_planning_prompt(goal: str, repair_error: str | None = None) -> str:
    catalog = json.dumps(known_tool_catalog(), indent=2)
    repair_note = f"\nPREVIOUS PROPOSAL FAILED VALIDATION: {repair_error}\nFix that exact issue.\n" if repair_error else ""
    return (
        "You are AEVRIT Cognition, an AI planning architect. "
        "Output ONLY a single valid JSON object (no markdown prose outside JSON) matching this schema:\n"
        "{\n"
        '  "objective": "<string>",\n'
        '  "intent_summary": "<concise intent & goal>",\n'
        '  "constraints": ["<constraint 1>", ...],\n'
        '  "planning_mode": "dynamic_llm",\n'
        '  "tasks": [\n'
        "    {\n"
        '      "step_key": "<snake_case_id>",\n'
        '      "title": "<short title>",\n'
        '      "description": "<what this step does>",\n'
        '      "depends_on": ["<prior_step_key>"],\n'
        '      "assigned_agent": "career|comm|research|flow|watch",\n'
        '      "required_tools": ["<tool_from_catalog_for_that_agent>"],\n'
        '      "expected_artifacts": ["<artifact_name>"],\n'
        '      "completion_criteria": "<verifiable condition>",\n'
        '      "idempotent": true,\n'
        '      "requires_authorization": false,\n'
        '      "estimated_seconds": 15\n'
        "    }\n"
        "  ],\n"
        '  "expected_artifacts": ["<artifact_1>", ...],\n'
        '  "completion_criteria": ["<overall criterion>", ...],\n'
        '  "authorization_requirements": ["<auth note>"],\n'
        '  "execution_budget": {"max_steps": 10, "max_runtime_seconds": 180, "max_tool_calls": 20}\n'
        "}\n\n"
        "STRICT RULES:\n"
        "1. Every `required_tools` entry MUST appear in the catalog below under that exact `assigned_agent`.\n"
        "2. `depends_on` must form an acyclic DAG.\n"
        "3. Never invent shell commands or external send tools.\n"
        f"PERMITTED AGENT TOOL CATALOG:\n{catalog}\n"
        f"{repair_note}\n"
        f"USER OBJECTIVE: {goal.strip()}\n"
    )


def generate_cognitive_plan(
    goal: str,
    mode: str = "dynamic",
    model: str | None = None,
) -> dict[str, Any]:
    """Generate and deterministically validate a CognitivePlan.

    mode: 'dynamic' (uses Hermes LLM with 1 bounded repair + safe deterministic fallback)
          or 'deterministic' (fast template plan).
    """
    clean_goal = (goal or "").strip()
    if not clean_goal:
        raise ValueError("Objective cannot be empty")

    if mode == "deterministic":
        plan = build_deterministic_cognitive_plan(clean_goal)
        return {
            "plan": plan.model_dump(),
            "validated": True,
            "planner_source": "deterministic_template",
            "fallback_reason": None,
        }

    from backend.core.configuration import get_settings
    if not get_settings().allow_cloud_processing:
        plan = build_deterministic_cognitive_plan(clean_goal)
        return {
            "plan": plan.model_dump(),
            "validated": True,
            "planner_source": "deterministic_privacy_guarded",
            "fallback_reason": "allow_cloud_processing=False; dynamic cloud planning blocked to protect private objective.",
        }

    eff_model = model or str(hermes_client.runtime_status().get("configured_model") or "gemini-3.5-flash-lite")
    last_err: str | None = None

    for attempt in range(2):
        prompt = _build_planning_prompt(clean_goal, repair_error=last_err)
        res = hermes_client.run_prompt(prompt, model=eff_model, timeout_seconds=45)
        if not res.ok or not res.output:
            last_err = res.error or "Hermes returned empty output"
            break
        try:
            raw_obj = _extract_json_object(res.output)
            raw_obj["planning_mode"] = "dynamic_llm"
            candidate = CognitivePlan.model_validate(raw_obj)
            validated = validate_cognitive_plan(candidate)
            return {
                "plan": validated.model_dump(),
                "validated": True,
                "planner_source": "hermes_dynamic_llm",
                "attempts": attempt + 1,
                "duration_ms": res.duration_ms,
                "fallback_reason": None,
            }
        except (json.JSONDecodeError, PlanValidationError, Exception) as exc:
            last_err = str(exc)

    fallback = build_deterministic_cognitive_plan(clean_goal)
    return {
        "plan": fallback.model_dump(),
        "validated": True,
        "planner_source": "deterministic_fallback",
        "fallback_reason": last_err or "Dynamic planner unavailable",
    }
