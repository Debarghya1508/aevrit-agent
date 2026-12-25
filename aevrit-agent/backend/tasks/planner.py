"""DAG Task Planner & Checkpointed Execution Engine with cycle detection and restart recovery."""
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from backend.agents.registry import is_tool_permitted
from backend.career import profile as career_profile
from backend.career import ranking as career_ranking
from backend.database.models import CalendarEventDraft, LocalDraft, Opportunity, TaskPlan, TaskStep
from backend.database.session import session_scope
from backend.documents import cover_letter_generator, resume_generator
from backend.knowledge import rag as kb_rag
from backend.memory import store as memory_store

_ACTIVE_LOCKS: dict[str, threading.Event] = {}  # plan_id -> pause/cancel signal
_LOCKS_GUARD = threading.Lock()


def validate_dag(steps: list[dict[str, Any]]) -> list[str]:
    """Validate dependencies and return topological order; raises ValueError on cycles or missing deps."""
    by_key = {s["step_key"]: s for s in steps}
    if len(by_key) != len(steps):
        raise ValueError("Duplicate step_key in task DAG")

    for s in steps:
        for dep in s.get("depends_on") or []:
            if dep not in by_key:
                raise ValueError(f"Step '{s['step_key']}' depends on unknown step '{dep}'")

    # Kahn's algorithm for cycle detection
    in_degree = {k: len(s.get("depends_on") or []) for k, s in by_key.items()}
    adj: dict[str, list[str]] = {k: [] for k in by_key}
    for s in steps:
        for dep in s.get("depends_on") or []:
            adj[dep].append(s["step_key"])

    queue = [k for k, deg in in_degree.items() if deg == 0]
    order: list[str] = []
    while queue:
        curr = queue.pop(0)
        order.append(curr)
        for nxt in adj[curr]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if len(order) != len(steps):
        raise ValueError("Dependency cycle detected in task DAG")
    return order


def decompose_goal(goal: str) -> list[dict[str, Any]]:
    """Decompose a user goal into a bounded, dependency-linked DAG."""
    if goal.lower().startswith("nexus knowledge:"):
        query = goal[len("nexus knowledge:"):].strip()
        if not 2 <= len(query) <= 200:
            raise ValueError("NEXUS Knowledge query must contain 2–200 characters")
        return [
            {"step_key": "nexus_knowledge", "title": "Search local Knowledge via NEXUS", "assigned_agent": "knowledge", "tool_name": "knowledge.search", "depends_on": [], "idempotent": True},
            {"step_key": "compile_mission_report", "title": "Compile grounded final mission report", "assigned_agent": "prime", "tool_name": "mission_generate_report", "depends_on": ["nexus_knowledge"], "idempotent": True},
        ]
    q = (goal or "").lower()
    is_career = any(k in q for k in ("career", "intern", "job", "application", "resume", "shortlist"))

    steps: list[dict[str, Any]] = [
        {
            "step_key": "gather_memory",
            "title": "Retrieve verified profile & preferences",
            "assigned_agent": "research",
            "tool_name": "memory_retrieve_relevant",
            "depends_on": [],
            "idempotent": True,
        },
        {
            "step_key": "search_kb",
            "title": "Search local Knowledge Base",
            "assigned_agent": "research",
            "tool_name": "knowledge_query",
            "depends_on": [],
            "idempotent": True,
        },
    ]

    if is_career:
        steps.append({
            "step_key": "rank_opportunities",
            "title": "Rank matching opportunities against verified profile",
            "assigned_agent": "career",
            "tool_name": "career_rank_opportunities",
            "depends_on": ["gather_memory"],
            "idempotent": True,
        })
        steps.append({
            "step_key": "synthesize_plan",
            "title": "Synthesize career shortlist & evidence report",
            "assigned_agent": "research",
            "tool_name": "knowledge_query",
            "depends_on": ["gather_memory", "search_kb", "rank_opportunities"],
            "idempotent": True,
        })
        if any(k in q for k in ("document", "resume", "cover", "tailored", "application")):
            steps.append({
                "step_key": "prepare_resume",
                "title": "Generate tailored resume (.docx) from verified facts",
                "assigned_agent": "career",
                "tool_name": "documents_generate_resume",
                "depends_on": ["rank_opportunities"],
                "idempotent": True,
            })
            steps.append({
                "step_key": "prepare_cover_letter",
                "title": "Generate tailored cover letter (.docx) from verified facts",
                "assigned_agent": "career",
                "tool_name": "documents_generate_cover_letter",
                "depends_on": ["rank_opportunities"],
                "idempotent": True,
            })
        steps.append({
            "step_key": "prepare_followup_draft",
            "title": "Prepare approval-gated local application draft",
            "assigned_agent": "comm",
            "tool_name": "local_draft_create",
            "depends_on": ["synthesize_plan"],
            "idempotent": True,
        })
        if any(k in q for k in ("follow-up", "followup", "reminder", "calendar", "schedule", "organize")):
            steps.append({
                "step_key": "schedule_followup_reminder",
                "title": "Create local calendar follow-up draft",
                "assigned_agent": "flow",
                "tool_name": "calendar_suggest_event",
                "depends_on": ["prepare_followup_draft"],
                "idempotent": True,
            })
        steps.append({
            "step_key": "compile_mission_report",
            "title": "Compile grounded final mission report",
            "assigned_agent": "prime",
            "tool_name": "mission_generate_report",
            "depends_on": [steps[-1]["step_key"]],
            "idempotent": True,
        })
    else:
        steps.append({
            "step_key": "synthesize_plan",
            "title": "Synthesize grounded deliverable",
            "assigned_agent": "research",
            "tool_name": "knowledge_query",
            "depends_on": ["gather_memory", "search_kb"],
            "idempotent": True,
        })
        steps.append({
            "step_key": "compile_mission_report",
            "title": "Compile grounded final mission report",
            "assigned_agent": "prime",
            "tool_name": "mission_generate_report",
            "depends_on": ["synthesize_plan"],
            "idempotent": True,
        })

    validate_dag(steps)
    return steps


def _execute_step_work(step: TaskStep, goal: str, prior_outputs: dict[str, Any]) -> dict[str, Any]:
    """Execute one DAG step using real backend modules, respecting agent tool permissions."""
    if step.tool_name == "knowledge.search":
        # The server selects the component; the supplied step agent is not authentication.
        if step.assigned_agent != "knowledge" or not goal.lower().startswith("nexus knowledge:"):
            raise PermissionError("NEXUS Knowledge mission scope denied")
        from backend.nexus.catalog import mission_knowledge_search
        query = goal[len("nexus knowledge:"):].strip()
        return mission_knowledge_search({"query": query, "limit": 3})
    if not is_tool_permitted(step.assigned_agent, step.tool_name):
        raise PermissionError(
            f"Agent '{step.assigned_agent}' is not permitted to run tool '{step.tool_name}'"
        )

    if step.tool_name == "memory_retrieve_relevant":
        mem = memory_store.retrieve_relevant(goal, limit=5, include_inferred=False)
        prof = career_profile.verified_profile()
        return {
            "verified_facts": len(mem.get("verified_facts", [])),
            "memory_entries": len(mem.get("entries", [])),
            "skills_count": len(prof.get("skills", [])),
        }

    if step.tool_name == "knowledge_query":
        rag = kb_rag.grounded_query(goal, limit=4, synthesize_with_hermes=False)
        ranked_matches = prior_outputs.get("rank_opportunities", {}).get("top_matches", [])
        summary = rag.get("answer", "")
        if ranked_matches:
            top_lines = "\n".join(
                f"- [Ranked #{i+1}] {m.get('title')} @ {m.get('company')} (score={m.get('score')})"
                for i, m in enumerate(ranked_matches)
            )
            summary = f"{summary}\n\nTop Ranked Matches:\n{top_lines}"
        return {
            "insufficient_evidence": rag.get("insufficient_evidence", True) and not bool(ranked_matches),
            "citations_count": len(rag.get("citations", [])),
            "ranked_matches_count": len(ranked_matches),
            "summary": summary,
            "upstream_steps": list(prior_outputs.keys()),
        }

    if step.tool_name == "career_rank_opportunities":
        ranked = career_ranking.rank_opportunities()[:5]
        return {
            "evaluated_count": len(ranked),
            "top_matches": [
                {
                    "id": r.get("opportunity_id") or r.get("id"),
                    "title": r.get("title"),
                    "company": r.get("company"),
                    "score": r.get("score"),
                }
                for r in ranked[:3]
            ],
        }

    if step.tool_name == "documents_generate_resume":
        ranked_matches = prior_outputs.get("rank_opportunities", {}).get("top_matches", [])
        opp_id = next((m.get("id") for m in ranked_matches if m.get("id")), None)
        if opp_id is None:
            return {"skipped": True, "reason": "No ranked opportunity available for resume generation"}
        doc_res = resume_generator.generate(int(opp_id))
        return {
            "artifact": {
                "type": "resume_docx",
                "document_id": doc_res.get("document_id"),
                "file_path": doc_res.get("file_path"),
                "opportunity_id": int(opp_id),
            },
            "verified_facts_only": True,
        }

    if step.tool_name == "documents_generate_cover_letter":
        ranked_matches = prior_outputs.get("rank_opportunities", {}).get("top_matches", [])
        opp_id = next((m.get("id") for m in ranked_matches if m.get("id")), None)
        if opp_id is None:
            return {"skipped": True, "reason": "No ranked opportunity available for cover letter generation"}
        cl_res = cover_letter_generator.generate_cover_letter(int(opp_id))
        return {
            "artifact": {
                "type": "cover_letter_docx",
                "document_id": cl_res.get("document_id"),
                "file_path": cl_res.get("file_path"),
                "opportunity_id": int(opp_id),
            },
            "verified_facts_only": True,
        }

    if step.tool_name == "calendar_suggest_event":
        ranked_matches = prior_outputs.get("rank_opportunities", {}).get("top_matches", [])
        target = ranked_matches[0] if ranked_matches else {"title": "Application Follow-up", "company": "AEVRIT"}
        from datetime import timedelta
        due_date = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%d")
        with session_scope() as session:
            ev = CalendarEventDraft(
                title=f"Follow-up: {target.get('title', 'Application')} @ {target.get('company', '')}"[:250],
                event_date=due_date,
                start_time="10:00",
                end_time="10:30",
                notes="Created by AEVRIT Mission Board (local draft only; CALENDAR_WRITES_ENABLED=False).",
                source_type="opportunity",
                source_ref=str(target.get("id") or ""),
                status="draft",
            )
            session.add(ev)
            session.flush()
            return {
                "artifact": {
                    "type": "calendar_event_draft",
                    "draft_id": ev.id,
                    "title": ev.title,
                    "event_date": ev.event_date,
                },
                "calendar_writes_enabled": False,
            }

    if step.tool_name == "local_draft_create":
        ranked_matches = prior_outputs.get("rank_opportunities", {}).get("top_matches", [])
        if ranked_matches:
            saved_drafts = []
            with session_scope() as session:
                for m in ranked_matches[:2]:
                    ld = LocalDraft(
                        to="recruiter@pending-verification.local",
                        subject=f"Application Inquiry — {m.get('title', 'Role')} @ {m.get('company', '')}"[:490],
                        body=f"Prepared local follow-up draft for {m.get('title')} at {m.get('company')}. Approval required before sending.",
                        is_gmail_draft=False,
                    )
                    session.add(ld)
                    session.flush()
                    saved_drafts.append({
                        "draft_id": ld.id,
                        "opportunity_id": m.get("id"),
                        "title": m.get("title"),
                        "company": m.get("company"),
                        "status": "local_draft_saved",
                    })
            return {
                "approval_gated": True,
                "artifact": {"type": "local_follow_up_drafts", "drafts": saved_drafts},
                "draft_candidates": saved_drafts,
            }
        with session_scope() as session:
            opps = session.execute(select(Opportunity).order_by(Opportunity.id.desc()).limit(2)).scalars().all()
            return {
                "approval_gated": True,
                "draft_candidates": [
                    {"title": o.title, "company": o.company, "status": "local_draft_prepared"}
                    for o in opps
                ],
            }

    if step.tool_name == "mission_generate_report":
        from pathlib import Path
        from backend.core.configuration import get_settings

        out_dir = Path(get_settings().documents_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        report_path = out_dir / f"mission_report_{step.plan_id[:10]}.md"
        with session_scope() as session:
            plan = session.get(TaskPlan, step.plan_id)
            steps_list = session.execute(select(TaskStep).where(TaskStep.plan_id == step.plan_id).order_by(TaskStep.id.asc())).scalars().all()
            lines = [
                f"# AEVRIT Mission Report — {step.plan_id}",
                f"**Objective**: {goal}",
                "",
                "## Completed Steps",
                *[f"- `{s.step_key}` ({s.assigned_agent} / `{s.tool_name}`): **{s.status}**" for s in steps_list],
                "",
                "## Produced Artifacts",
                *[f"- `{a.get('type')}`: `{a.get('file_path') or a.get('draft_id') or a.get('drafts') or 'recorded'}`" for a in ((plan.artifacts_json if plan else None) or [])],
            ]
        report_path.write_text("\n".join(lines), encoding="utf-8")
        return {
            "report_generated": True,
            "artifact": {"type": "final_mission_report", "file_path": str(report_path)},
        }

    return {"completed": True}


def build_goal_contract(goal: str) -> dict[str, Any]:
    """Explicit GoalContract defining mandatory deliverables, constraints, and completion rules."""
    q = (goal or "").lower()
    is_career = not q.startswith("nexus knowledge:") and any(k in q for k in ("career", "intern", "job", "application", "resume", "shortlist", "cover letter"))
    if is_career:
        required = ["ranked_opportunities", "source_references", "local_follow_up_drafts", "final_mission_report"]
        if any(k in q for k in ("document", "resume", "cover", "tailored", "application")):
            required.extend(["resume_docx", "cover_letter_docx"])
        if any(k in q for k in ("follow-up", "followup", "reminder", "calendar", "schedule", "organize")):
            required.append("calendar_event_draft")
        optional = ["linkedin_companion_note"]
    else:
        required = ["source_references", "final_mission_report"]
        optional = ["calendar_event_draft"]

    return {
        "objective": (goal or "").strip(),
        "required_deliverables": required,
        "optional_deliverables": optional,
        "constraints": ["no_fabricated_facts", "local_first_persistence"],
        "required_evidence": ["verified_profile_or_kb_citations"],
        "completion_conditions": ["all_required_deliverables_verified_on_disk_or_db"],
        "authorization_restrictions": {
            "sends_enabled": False,
            "publishes_enabled": False,
            "calendar_writes_enabled": False,
        },
    }


_DELIVERABLE_REPAIR_MAP: dict[str, dict[str, Any]] = {
    "ranked_opportunities": {
        "title": "Repair: Rank opportunities against verified profile",
        "assigned_agent": "career",
        "tool_name": "career_rank_opportunities",
    },
    "source_references": {
        "title": "Repair: Query local knowledge & citations",
        "assigned_agent": "research",
        "tool_name": "knowledge_query",
    },
    "resume_docx": {
        "title": "Repair: Generate tailored resume DOCX",
        "assigned_agent": "career",
        "tool_name": "documents_generate_resume",
    },
    "cover_letter_docx": {
        "title": "Repair: Generate tailored cover letter DOCX",
        "assigned_agent": "career",
        "tool_name": "documents_generate_cover_letter",
    },
    "local_follow_up_drafts": {
        "title": "Repair: Prepare local follow-up draft",
        "assigned_agent": "comm",
        "tool_name": "local_draft_create",
    },
    "calendar_event_draft": {
        "title": "Repair: Stage local calendar deadline suggestion",
        "assigned_agent": "flow",
        "tool_name": "calendar_suggest_event",
    },
    "final_mission_report": {
        "title": "Repair: Compile final mission report",
        "assigned_agent": "prime",
        "tool_name": "mission_generate_report",
    },
}


def verify_goal_completion(plan_id: str) -> dict[str, Any]:
    """CompletionVerifier: validate produced deliverables & disk artifacts against GoalContract."""
    from pathlib import Path

    with session_scope() as session:
        plan = session.get(TaskPlan, plan_id)
        if plan is None:
            return {"verified": False, "missing_deliverables": ["plan_not_found"], "verified_deliverables": []}
        contract = plan.goal_contract_json or build_goal_contract(plan.goal)
        steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id)).scalars().all()
        artifacts = list(plan.artifacts_json or [])

        present: set[str] = set()
        invalid_artifacts: list[str] = []

        for art in artifacts:
            atype = art.get("type")
            if atype in ("resume_docx", "cover_letter_docx", "final_mission_report"):
                fp = art.get("file_path")
                if fp and Path(fp).exists() and Path(fp).stat().st_size > 0:
                    present.add(atype)
                else:
                    invalid_artifacts.append(f"{atype}:missing_or_empty_file")
            elif atype == "calendar_event_draft":
                present.add("calendar_event_draft")
            elif atype == "local_follow_up_drafts":
                present.add("local_follow_up_drafts")

        for s in steps:
            if s.status != "succeeded":
                continue
            d = s.deliverable_json or {}
            if s.tool_name == "career_rank_opportunities":
                present.add("ranked_opportunities")
            if s.tool_name in ("knowledge_query", "memory_retrieve_relevant") or (s.tool_name == "knowledge.search" and d.get("results")):
                present.add("source_references")
            if s.tool_name == "local_draft_create" and (d.get("draft_candidates") or d.get("artifact")):
                present.add("local_follow_up_drafts")
            if s.tool_name == "calendar_list_events" and (d.get("upcoming_events") is not None or d.get("artifact")):
                present.add("calendar_event_draft")

        required = list(contract.get("required_deliverables") or [])
        missing = [r for r in required if r not in present]
        return {
            "verified": len(missing) == 0 and len(invalid_artifacts) == 0,
            "required_deliverables": required,
            "verified_deliverables": sorted(present),
            "missing_deliverables": missing,
            "invalid_artifacts": invalid_artifacts,
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }


def _serialize_step(s: TaskStep) -> dict[str, Any]:
    return {
        "id": s.id,
        "plan_id": s.plan_id,
        "step_key": s.step_key,
        "title": s.title,
        "assigned_agent": s.assigned_agent,
        "tool_name": s.tool_name,
        "depends_on": s.depends_on or [],
        "idempotent": bool(s.idempotent),
        "status": s.status,
        "attempt": s.attempt,
        "max_retries": s.max_retries,
        "failure_class": s.failure_class,
        "checkpoint": s.checkpoint_json,
        "deliverable": s.deliverable_json,
        "error": s.error,
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "finished_at": s.finished_at.isoformat() if s.finished_at else None,
    }


def _serialize_plan(p: TaskPlan, steps: list[TaskStep] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": p.id,
        "goal": p.goal,
        "status": p.status,
        "max_steps": p.max_steps,
        "max_runtime_seconds": p.max_runtime_seconds,
        "max_tool_calls": p.max_tool_calls,
        "steps_executed": p.steps_executed,
        "tool_calls_used": p.tool_calls_used,
        "checkpoint_seq": p.checkpoint_seq,
        "replan_count": getattr(p, "replan_count", 0) or 0,
        "max_replans": getattr(p, "max_replans", 2) or 2,
        "replan_history": getattr(p, "replan_history", None) or [],
        "artifacts": getattr(p, "artifacts_json", None) or [],
        "goal_contract": getattr(p, "goal_contract_json", None) or build_goal_contract(p.goal),
        "verification": getattr(p, "verification_json", None),
        "error": p.error,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "started_at": p.started_at.isoformat() if p.started_at else None,
        "finished_at": p.finished_at.isoformat() if p.finished_at else None,
    }
    if steps is not None:
        out["steps"] = [_serialize_step(s) for s in steps]
    return out


def create_plan(
    goal: str,
    steps: list[dict[str, Any]] | None = None,
    max_steps: int = 12,
    max_runtime_seconds: int = 180,
    max_tool_calls: int = 20,
) -> dict[str, Any]:
    """Create a validated DAG TaskPlan without executing it yet."""
    clean_goal = (goal or "").strip()
    if not clean_goal:
        raise ValueError("Goal cannot be empty")

    step_defs = steps if steps is not None else decompose_goal(clean_goal)
    validate_dag(step_defs)

    plan_id = uuid.uuid4().hex
    contract = build_goal_contract(clean_goal)
    with session_scope() as session:
        plan = TaskPlan(
            id=plan_id,
            goal=clean_goal,
            status="queued",
            max_steps=max(1, int(max_steps)),
            max_runtime_seconds=max(5, int(max_runtime_seconds)),
            max_tool_calls=max(1, int(max_tool_calls)),
            goal_contract_json=contract,
        )
        session.add(plan)
        session.flush()
        created_steps: list[TaskStep] = []
        for sdef in step_defs:
            st = TaskStep(
                plan_id=plan_id,
                step_key=sdef["step_key"],
                title=sdef["title"],
                assigned_agent=sdef.get("assigned_agent", "research"),
                tool_name=sdef.get("tool_name", "knowledge_query"),
                depends_on=sdef.get("depends_on") or [],
                idempotent=bool(sdef.get("idempotent", True)),
                max_retries=int(sdef.get("max_retries", 2)),
            )
            session.add(st)
            created_steps.append(st)
        session.flush()
        return _serialize_plan(plan, created_steps)


def execute_plan(plan_id: str) -> dict[str, Any]:
    """Execute (or resume) a DAG plan with checkpointing, budgets, and idempotency guards."""
    stop_signal = threading.Event()
    with _LOCKS_GUARD:
        _ACTIVE_LOCKS[plan_id] = stop_signal

    started_wall = time.perf_counter()
    try:
        with session_scope() as session:
            plan = session.get(TaskPlan, plan_id)
            if plan is None:
                raise ValueError("TaskPlan not found")
            if plan.status == "cancelled":
                steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id).order_by(TaskStep.id.asc())).scalars().all()
                return _serialize_plan(plan, steps)
            plan.status = "running"
            if plan.started_at is None:
                plan.started_at = datetime.now(timezone.utc)
            goal = plan.goal
            steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id).order_by(TaskStep.id.asc())).scalars().all()
            order = validate_dag([
                {"step_key": s.step_key, "depends_on": s.depends_on or []}
                for s in steps
            ])

        prior_outputs: dict[str, Any] = {}
        # Preload deliverables from already-succeeded steps (checkpoint recovery)
        with session_scope() as session:
            steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id)).scalars().all()
            for s in steps:
                if s.status == "succeeded" and s.deliverable_json is not None:
                    prior_outputs[s.step_key] = s.deliverable_json

        for key in order:
            if stop_signal.is_set():
                break

            with session_scope() as session:
                plan = session.get(TaskPlan, plan_id)
                assert plan is not None
                if plan.status in ("waiting", "cancelled", "interrupted"):
                    break

                if (time.perf_counter() - started_wall) > plan.max_runtime_seconds:
                    plan.status = "failed"
                    plan.error = f"Execution budget exceeded: max_runtime_seconds={plan.max_runtime_seconds}"
                    plan.finished_at = datetime.now(timezone.utc)
                    break

                if plan.steps_executed >= plan.max_steps or plan.tool_calls_used >= plan.max_tool_calls:
                    plan.status = "failed"
                    plan.error = "Execution budget exceeded (max_steps or max_tool_calls)"
                    plan.finished_at = datetime.now(timezone.utc)
                    break

                step = session.execute(
                    select(TaskStep).where(TaskStep.plan_id == plan_id, TaskStep.step_key == key)
                ).scalar_one()

                if step.status == "succeeded":
                    continue

                # Idempotency guard after interruption: never blindly retry non-idempotent external steps
                if step.status == "interrupted" and not step.idempotent:
                    step.status = "approval_required"
                    step.error = "Interrupted non-idempotent action requires human confirmation before retry."
                    plan.status = "approval_required"
                    plan.error = step.error
                    break

                # Verify all upstream dependencies succeeded
                deps = step.depends_on or []
                if deps:
                    dep_rows = session.execute(
                        select(TaskStep).where(TaskStep.plan_id == plan_id, TaskStep.step_key.in_(deps))
                    ).scalars().all()
                    if any(d.status != "succeeded" for d in dep_rows):
                        step.status = "failed"
                        step.failure_class = "dependency_failed"
                        step.error = "Upstream dependency did not succeed"
                        plan.status = "failed"
                        plan.error = step.error
                        plan.finished_at = datetime.now(timezone.utc)
                        break

                step.status = "running"
                step.attempt += 1
                step.started_at = datetime.now(timezone.utc)
                step_agent = step.assigned_agent
                step_tool = step.tool_name
                session.flush()

            # Execute step work OUTSIDE any open write transaction so inner session_scope() calls never deadlock SQLite
            step_plan_id = plan_id

            class _StepProxy:
                plan_id = step_plan_id
                assigned_agent = step_agent
                tool_name = step_tool

            step_err: str | None = None
            step_fail_class: str | None = None
            deliverable: dict[str, Any] | None = None
            try:
                deliverable = _execute_step_work(_StepProxy(), goal, prior_outputs)  # type: ignore[arg-type]
            except PermissionError as exc:
                step_err = str(exc)
                step_fail_class = "permission_denied"
            except Exception as exc:
                step_err = str(exc)
                step_fail_class = "execution_error"

            with session_scope() as session:
                plan = session.get(TaskPlan, plan_id)
                assert plan is not None
                step = session.execute(
                    select(TaskStep).where(TaskStep.plan_id == plan_id, TaskStep.step_key == key)
                ).scalar_one()
                if step_err is None and deliverable is not None:
                    prior_outputs[key] = deliverable
                    step.status = "succeeded"
                    step.deliverable_json = deliverable
                    step.error = None
                    step.failure_class = None
                    step.finished_at = datetime.now(timezone.utc)
                    plan.steps_executed += 1
                    plan.tool_calls_used += 1
                    plan.checkpoint_seq += 1
                    if isinstance(deliverable, dict) and deliverable.get("artifact"):
                        arts = list(plan.artifacts_json or [])
                        arts.append(deliverable["artifact"])
                        plan.artifacts_json = arts
                    step.checkpoint_json = {
                        "checkpoint_seq": plan.checkpoint_seq,
                        "saved_at": datetime.now(timezone.utc).isoformat(),
                    }
                else:
                    step.status = "failed"
                    step.failure_class = step_fail_class
                    step.error = step_err
                    step.finished_at = datetime.now(timezone.utc)
                    plan.status = "failed"
                    plan.error = step_err
                    plan.finished_at = datetime.now(timezone.utc)
                    break

        # Goal Completion Verifier + bounded automatic repair if deliverables are missing
        ver = verify_goal_completion(plan_id)
        if not ver["verified"]:
            with session_scope() as session:
                plan = session.get(TaskPlan, plan_id)
                assert plan is not None
                curr_rp = int(getattr(plan, "replan_count", 0) or 0)
                max_rp = int(getattr(plan, "max_replans", 2) or 2)
                if plan.status == "running" and curr_rp < max_rp and ver["missing_deliverables"]:
                    existing_keys = {
                        s.step_key
                        for s in session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id)).scalars().all()
                    }
                    added = 0
                    for m_deliv in ver["missing_deliverables"]:
                        spec = _DELIVERABLE_REPAIR_MAP.get(m_deliv)
                        if not spec:
                            continue
                        r_key = f"repair_{m_deliv}"
                        if r_key in existing_keys:
                            continue
                        session.add(
                            TaskStep(
                                plan_id=plan_id,
                                step_key=r_key,
                                title=spec["title"],
                                assigned_agent=spec["assigned_agent"],
                                tool_name=spec["tool_name"],
                                depends_on=[],
                                idempotent=True,
                            )
                        )
                        added += 1
                    if added > 0:
                        rev_num = curr_rp + 1
                        hist = list(plan.replan_history or [])
                        hist.append({
                            "revision": rev_num,
                            "reason": f"Goal verifier detected missing deliverables: {', '.join(ver['missing_deliverables'])}",
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        })
                        plan.replan_count = rev_num
                        plan.replan_history = hist
                        session.flush()
                        # Execute newly added repair steps inline
                        repair_run = True
                    else:
                        repair_run = False
                else:
                    repair_run = False

            if repair_run:
                # Run queued repair steps respecting budget
                while True:
                    with session_scope() as session:
                        plan = session.get(TaskPlan, plan_id)
                        assert plan is not None
                        if plan.status != "running" or plan.steps_executed >= plan.max_steps:
                            break
                        next_rep = session.execute(
                            select(TaskStep)
                            .where(TaskStep.plan_id == plan_id, TaskStep.status == "queued")
                            .order_by(TaskStep.id.asc())
                        ).scalars().first()
                        if next_rep is None:
                            break
                        rep_id = next_rep.id
                        plan_goal_str = plan.goal
                        next_rep.status = "running"
                        next_rep.attempt += 1
                        next_rep.started_at = datetime.now(timezone.utc)
                        session.flush()
                        session.expunge(next_rep)
                    try:
                        rep_deliv = _execute_step_work(next_rep, plan_goal_str, {})
                        rep_ok = True
                        rep_err = None
                    except Exception as exc:
                        rep_deliv = None
                        rep_ok = False
                        rep_err = str(exc)
                    with session_scope() as session:
                        plan = session.get(TaskPlan, plan_id)
                        st = session.get(TaskStep, rep_id)
                        assert plan is not None and st is not None
                        if rep_ok:
                            st.status = "succeeded"
                            st.deliverable_json = rep_deliv
                            st.finished_at = datetime.now(timezone.utc)
                            plan.steps_executed += 1
                            plan.tool_calls_used += 1
                            plan.checkpoint_seq += 1
                            if isinstance(rep_deliv, dict) and rep_deliv.get("artifact"):
                                arts = list(plan.artifacts_json or [])
                                arts.append(rep_deliv["artifact"])
                                plan.artifacts_json = arts
                        else:
                            st.status = "failed"
                            st.error = rep_err
                            st.finished_at = datetime.now(timezone.utc)
                ver = verify_goal_completion(plan_id)

        with session_scope() as session:
            plan = session.get(TaskPlan, plan_id)
            assert plan is not None
            plan.verification_json = ver
            steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id).order_by(TaskStep.id.asc())).scalars().all()
            if plan.status == "running" and all(s.status == "succeeded" for s in steps):
                if ver["verified"]:
                    plan.status = "succeeded"
                else:
                    plan.status = "partially_completed"
                    plan.error = f"Missing required deliverables: {', '.join(ver['missing_deliverables'])}"
                plan.finished_at = datetime.now(timezone.utc)
            elif plan.status == "running":
                plan.status = "partially_completed"
                plan.finished_at = datetime.now(timezone.utc)
            return _serialize_plan(plan, steps)
    finally:
        with _LOCKS_GUARD:
            _ACTIVE_LOCKS.pop(plan_id, None)


def start_plan_background(
    goal: str,
    steps: list[dict[str, Any]] | None = None,
    max_steps: int = 12,
    max_runtime_seconds: int = 180,
    max_tool_calls: int = 20,
) -> dict[str, Any]:
    plan = create_plan(
        goal,
        steps=steps,
        max_steps=max_steps,
        max_runtime_seconds=max_runtime_seconds,
        max_tool_calls=max_tool_calls,
    )
    t = threading.Thread(target=execute_plan, args=(plan["id"],), daemon=True)
    t.start()
    return plan


def pause_plan(plan_id: str) -> dict[str, Any] | None:
    with _LOCKS_GUARD:
        sig = _ACTIVE_LOCKS.get(plan_id)
        if sig:
            sig.set()
    with session_scope() as session:
        plan = session.get(TaskPlan, plan_id)
        if plan is None:
            return None
        if plan.status in ("queued", "running"):
            plan.status = "waiting"
        steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id).order_by(TaskStep.id.asc())).scalars().all()
        return _serialize_plan(plan, steps)


def resume_plan(plan_id: str, background: bool = False) -> dict[str, Any] | None:
    with session_scope() as session:
        plan = session.get(TaskPlan, plan_id)
        if plan is None:
            return None
        if plan.status in ("succeeded", "cancelled"):
            steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id).order_by(TaskStep.id.asc())).scalars().all()
            return _serialize_plan(plan, steps)
    if background:
        t = threading.Thread(target=execute_plan, args=(plan_id,), daemon=True)
        t.start()
        return get_plan(plan_id)
    return execute_plan(plan_id)


def cancel_plan(plan_id: str) -> dict[str, Any] | None:
    with _LOCKS_GUARD:
        sig = _ACTIVE_LOCKS.get(plan_id)
        if sig:
            sig.set()
    with session_scope() as session:
        plan = session.get(TaskPlan, plan_id)
        if plan is None:
            return None
        plan.status = "cancelled"
        plan.finished_at = datetime.now(timezone.utc)
        steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id).order_by(TaskStep.id.asc())).scalars().all()
        for s in steps:
            if s.status in ("queued", "running", "waiting"):
                s.status = "cancelled"
        return _serialize_plan(plan, steps)


def recover_interrupted_plans() -> int:
    """Startup recovery: mark stale running plans & steps as interrupted."""
    count = 0
    with session_scope() as session:
        stale = session.execute(select(TaskPlan).where(TaskPlan.status == "running")).scalars().all()
        for p in stale:
            p.status = "interrupted"
            p.error = "Interrupted by backend restart; ready to resume from last checkpoint."
            steps = session.execute(select(TaskStep).where(TaskStep.plan_id == p.id)).scalars().all()
            for s in steps:
                if s.status == "running":
                    s.status = "interrupted"
            count += 1
    return count


def list_plans(limit: int = 20) -> list[dict[str, Any]]:
    with session_scope() as session:
        plans = session.execute(select(TaskPlan).order_by(TaskPlan.created_at.desc()).limit(limit)).scalars().all()
        out: list[dict[str, Any]] = []
        for p in plans:
            steps = session.execute(select(TaskStep).where(TaskStep.plan_id == p.id).order_by(TaskStep.id.asc())).scalars().all()
            out.append(_serialize_plan(p, steps))
        return out


def get_plan(plan_id: str) -> dict[str, Any] | None:
    with session_scope() as session:
        p = session.get(TaskPlan, plan_id)
        if p is None:
            return None
        steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id).order_by(TaskStep.id.asc())).scalars().all()
        return _serialize_plan(p, steps)


def replan_plan(plan_id: str, reason: str = "step_failure_or_insufficient_evidence") -> dict[str, Any] | None:
    """Bounded replanning: records revision and stages a safe recovery step up to max_replans."""
    with session_scope() as session:
        p = session.get(TaskPlan, plan_id)
        if p is None:
            return None
        curr_count = int(getattr(p, "replan_count", 0) or 0)
        max_rp = int(getattr(p, "max_replans", 2) or 2)
        if curr_count >= max_rp:
            raise ValueError(f"Bounded replan limit reached ({curr_count}/{max_rp})")

        steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id).order_by(TaskStep.id.asc())).scalars().all()
        for s in steps:
            if s.status in ("failed", "interrupted") and s.idempotent:
                s.status = "queued"
                s.error = None

        rev_num = curr_count + 1
        fb_key = f"replan_fallback_{rev_num}"
        if not any(s.step_key == fb_key for s in steps):
            session.add(
                TaskStep(
                    plan_id=plan_id,
                    step_key=fb_key,
                    title=f"Replan #{rev_num}: fallback grounded check",
                    assigned_agent="research",
                    tool_name="memory_retrieve_relevant",
                    depends_on=[],
                    idempotent=True,
                )
            )
        hist = list(p.replan_history or [])
        hist.append({
            "revision": rev_num,
            "reason": reason[:300],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        p.replan_count = rev_num
        p.replan_history = hist
        p.status = "waiting"
        p.error = None
        session.flush()
    return execute_plan(plan_id)


def get_plan_artifacts(plan_id: str) -> list[dict[str, Any]] | None:
    with session_scope() as session:
        p = session.get(TaskPlan, plan_id)
        if p is None:
            return None
        return list(p.artifacts_json or [])
