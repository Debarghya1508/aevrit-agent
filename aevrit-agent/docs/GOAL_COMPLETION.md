# AEVRIT 3.2 — Goal Completion Verification (`docs/GOAL_COMPLETION.md`)

## GoalContract & CompletionVerifier (`backend/tasks/planner.py`)
Every `TaskPlan` now persists:
- `goal_contract_json`: Explicit `objective`, `required_deliverables`, `optional_deliverables`, `constraints`, `required_evidence`, `completion_conditions`, and `authorization_restrictions` (`sends_enabled=False`, `publishes_enabled=False`, `calendar_writes_enabled=False`).
- `verification_json`: Output of `verify_goal_completion(plan_id)` checking disk existence/non-empty size of `.docx`/`.md` artifacts and DB/deliverable records.

## Mission Status Semantics
- `succeeded`: All steps completed AND `verify_goal_completion` confirms zero `missing_deliverables` and zero `invalid_artifacts`.
- `partially_completed`: Execution finished without fatal error, but mandatory deliverables remain missing after bounded repair (`max_replans=2`). A mission is **never** labeled `succeeded` when mandatory deliverables are missing.
- `failed` / `interrupted` / `cancelled` / `waiting`: Preserved from Phase 13/24 state machine.

## Verification Evidence
1. **Full 7-Deliverable Career Mission**: Verified `status="succeeded"`, `replan_count=0`, `missing=[]`, producing `ranked_opportunities`, `source_references`, `resume_docx`, `cover_letter_docx`, `local_follow_up_drafts`, `calendar_event_draft`, and `final_mission_report`.
2. **Incomplete Mission Guard**: A 1-step career plan (`max_steps=1`) resolved to `status="partially_completed"` with `missing=["ranked_opportunities", "local_follow_up_drafts", "final_mission_report", "resume_docx", "cover_letter_docx"]`.
3. **Regression Tests**: `pytest tests/unit/test_mission_phase24.py tests/unit/test_task_planner_phase13.py -v` -> **`6 passed`**.
