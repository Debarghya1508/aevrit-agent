# AEVRIT 2.0 — Autonomous Task Execution

## 1. DAG Task Planner (`backend/tasks/planner.py`)
- **Models (`TaskPlan`, `TaskStep`)**: Represents goals as directed acyclic graphs with explicit `depends_on` lists, `idempotent` flags, `failure_class`, `checkpoint_json`, and `deliverable_json`.
- **Cycle Detection**: `validate_dag()` uses Kahn's topological sort and rejects any dependency cycle or missing dependency before execution begins.

## 2. Execution Budgets & Checkpointing
- Configurable limits per plan: `max_steps`, `max_runtime_seconds`, `max_tool_calls`.
- Every completed step persists `checkpoint_json`, increments `plan.checkpoint_seq`, and records `deliverable_json`.
- Supports Pause (`waiting`), Resume, and Cancel (`cancelled`).

## 3. Restart Recovery & Idempotency Guard
- On backend startup, `recover_interrupted_plans()` transitions any stale `running` plans/steps to `interrupted`.
- On `resume_plan()`, already `succeeded` steps are skipped (`attempt` is not incremented).
- **Non-idempotent Safety**: If an `interrupted` step has `idempotent=False`, it is never blindly retried; it transitions to `approval_required` for human confirmation.
