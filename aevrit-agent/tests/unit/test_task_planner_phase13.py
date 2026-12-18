"""Unit tests for Phase 13: DAG cycle detection, checkpointing, restart recovery, idempotency, and budgets."""
import pytest
from fastapi.testclient import TestClient

from backend.database.models import TaskPlan, TaskStep
from backend.database.session import init_db, session_scope
from backend.main import app
from backend.tasks import planner


def test_dag_cycle_detection():
    """Cycles in task dependencies are rejected before execution."""
    cyclic_steps = [
        {"step_key": "a", "title": "Step A", "depends_on": ["b"]},
        {"step_key": "b", "title": "Step B", "depends_on": ["a"]},
    ]
    with pytest.raises(ValueError, match="cycle"):
        planner.validate_dag(cyclic_steps)


def test_checkpointed_execution_and_interrupted_recovery():
    """A plan can recover from an intentionally interrupted execution without repeating succeeded steps."""
    init_db()
    created = planner.create_plan("Prepare AI/ML internship shortlist")
    plan_id = created["id"]

    # Simulate partial execution: step 1 succeeded, step 2 was running when backend restarted
    with session_scope() as session:
        plan = session.get(TaskPlan, plan_id)
        assert plan is not None
        plan.status = "running"
        plan.steps_executed = 1
        plan.checkpoint_seq = 1
        steps = session.query(TaskStep).filter(TaskStep.plan_id == plan_id).order_by(TaskStep.id.asc()).all()
        steps[0].status = "succeeded"
        steps[0].deliverable_json = {"verified_facts": 1}
        steps[1].status = "running"

    recovered = planner.recover_interrupted_plans()
    assert recovered >= 1

    mid = planner.get_plan(plan_id)
    assert mid is not None and mid["status"] == "interrupted"

    resumed = planner.resume_plan(plan_id, background=False)
    assert resumed is not None
    assert resumed["status"] == "succeeded"
    assert all(s["status"] == "succeeded" for s in resumed["steps"])
    # Step 0 was already succeeded so its attempt stayed 0 (not re-executed)
    assert resumed["steps"][0]["attempt"] == 0


def test_non_idempotent_interrupted_step_requires_approval():
    """Interrupted non-idempotent steps are never blindly retried."""
    init_db()
    steps = [
        {
            "step_key": "external_step",
            "title": "Send external notification",
            "assigned_agent": "comm",
            "tool_name": "local_draft_create",
            "depends_on": [],
            "idempotent": False,
        }
    ]
    created = planner.create_plan("External action test", steps=steps)
    plan_id = created["id"]

    with session_scope() as session:
        plan = session.get(TaskPlan, plan_id)
        assert plan is not None
        plan.status = "running"
        st = session.query(TaskStep).filter(TaskStep.plan_id == plan_id).one()
        st.status = "running"

    planner.recover_interrupted_plans()
    resumed = planner.resume_plan(plan_id, background=False)
    assert resumed is not None
    assert resumed["status"] == "approval_required"
    assert resumed["steps"][0]["status"] == "approval_required"


def test_budget_limit_enforced_and_api():
    """Execution budgets stop plans cleanly and /api/tasks/plans endpoints work."""
    init_db()
    with TestClient(app) as client:
        res = client.post(
            "/api/tasks/plans",
            json={"goal": "Research local knowledge", "max_steps": 1, "background": False},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "failed"
        assert "budget exceeded" in (data["error"] or "").lower()

        list_res = client.get("/api/tasks/plans")
        assert list_res.status_code == 200
        assert any(p["id"] == data["id"] for p in list_res.json()["plans"])
