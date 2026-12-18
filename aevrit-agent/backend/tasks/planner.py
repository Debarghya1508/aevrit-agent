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
from backend.database.models import Opportunity, TaskPlan, TaskStep
from backend.database.session import session_scope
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
        steps.append({
            "step_key": "prepare_followup_draft",
            "title": "Prepare approval-gated local application draft",
            "assigned_agent": "comm",
            "tool_name": "local_draft_create",
            "depends_on": ["synthesize_plan"],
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

    validate_dag(steps)
    return steps


def _execute_step_work(step: TaskStep, goal: str, prior_outputs: dict[str, Any]) -> dict[str, Any]:
    """Execute one DAG step using real backend modules, respecting agent tool permissions."""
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

    if step.tool_name == "local_draft_create":
        ranked_matches = prior_outputs.get("rank_opportunities", {}).get("top_matches", [])
        if ranked_matches:
            return {
                "approval_gated": True,
                "draft_candidates": [
                    {
                        "opportunity_id": m.get("id"),
                        "title": m.get("title"),
                        "company": m.get("company"),
                        "status": "local_draft_prepared",
                    }
                    for m in ranked_matches[:2]
                ],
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

    return {"completed": True}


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
    with session_scope() as session:
        plan = TaskPlan(
            id=plan_id,
            goal=clean_goal,
            status="queued",
            max_steps=max(1, int(max_steps)),
            max_runtime_seconds=max(5, int(max_runtime_seconds)),
            max_tool_calls=max(1, int(max_tool_calls)),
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
                step_snapshot = step
                session.flush()

                try:
                    deliverable = _execute_step_work(step_snapshot, goal, prior_outputs)
                    prior_outputs[key] = deliverable
                    step.status = "succeeded"
                    step.deliverable_json = deliverable
                    step.error = None
                    step.failure_class = None
                    step.finished_at = datetime.now(timezone.utc)
                    plan.steps_executed += 1
                    plan.tool_calls_used += 1
                    plan.checkpoint_seq += 1
                    step.checkpoint_json = {
                        "checkpoint_seq": plan.checkpoint_seq,
                        "saved_at": datetime.now(timezone.utc).isoformat(),
                    }
                except PermissionError as exc:
                    step.status = "failed"
                    step.failure_class = "permission_denied"
                    step.error = str(exc)
                    step.finished_at = datetime.now(timezone.utc)
                    plan.status = "failed"
                    plan.error = str(exc)
                    plan.finished_at = datetime.now(timezone.utc)
                    break
                except Exception as exc:
                    step.status = "failed"
                    step.failure_class = "execution_error"
                    step.error = str(exc)
                    step.finished_at = datetime.now(timezone.utc)
                    plan.status = "failed"
                    plan.error = str(exc)
                    plan.finished_at = datetime.now(timezone.utc)
                    break

        with session_scope() as session:
            plan = session.get(TaskPlan, plan_id)
            assert plan is not None
            steps = session.execute(select(TaskStep).where(TaskStep.plan_id == plan_id).order_by(TaskStep.id.asc())).scalars().all()
            if plan.status == "running" and all(s.status == "succeeded" for s in steps):
                plan.status = "succeeded"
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
