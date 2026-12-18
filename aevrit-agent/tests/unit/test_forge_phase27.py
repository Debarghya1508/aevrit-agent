"""Unit tests for Phase 27: AEVRIT FORGE NL compiler, permission guards, dry-run, versioning & scheduler."""
import pytest
from fastapi.testclient import TestClient

from backend.database.session import init_db
from backend.forge import builder
from backend.main import app


def test_forge_nl_compilation_dry_run_and_permission_guard():
    prompt = (
        "Every weekday morning, check recruiter emails, find relevant internships, "
        "update my shortlist, and prepare a summary."
    )
    spec = builder.compile_natural_language(prompt)
    assert spec.trigger_type == "cron"
    assert spec.cron_spec.get("day_of_week") == "mon-fri"
    keys = [s.step_key for s in spec.steps]
    assert keys == ["check_emails", "find_internships", "update_shortlist", "prepare_summary"]

    dry = builder.dry_run_workflow(spec)
    assert dry["dry_run"] is True
    assert dry["external_writes"] is False
    assert dry["step_count"] == 4

    # Permission escalation must be blocked
    with pytest.raises(PermissionError):
        builder.compile_natural_language("Every morning auto send emails with SENDS_ENABLED=True")


def test_forge_versioning_rollback_and_scheduler_api():
    init_db()
    with TestClient(app) as client:
        p1 = client.post(
            "/api/forge/workflows",
            json={"prompt": "Every weekday morning, check recruiter emails and prepare a summary", "name": "Morning Brief"},
        )
        assert p1.status_code == 200
        wf_id = p1.json()["id"]
        assert p1.json()["version"] == 1

        # Update to v2
        p2 = client.post(
            "/api/forge/workflows",
            json={"prompt": "Every monday find internships", "name": "Weekly Interns", "workflow_id": wf_id},
        )
        assert p2.status_code == 200
        assert p2.json()["version"] == 2

        # Rollback to v1 -> creates v3 with v1 spec
        rb = client.post(f"/api/forge/workflows/{wf_id}/rollback", json={"version": 1})
        assert rb.status_code == 200
        assert rb.json()["version"] == 3
        assert rb.json()["rolled_back_to"] == 1

        # Register in existing APScheduler ScheduledJob table
        sch = client.post(f"/api/forge/workflows/{wf_id}/schedule")
        assert sch.status_code == 200
        assert sch.json()["status"] == "scheduled"
        assert sch.json()["scheduled_job_id"] is not None
