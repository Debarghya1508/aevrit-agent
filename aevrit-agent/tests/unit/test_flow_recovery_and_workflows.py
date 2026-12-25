"""Phase 7 tests: durable scheduler, crash recovery, missed-job policies,
non-overlapping execution, bounded retries, and deterministic workflows.
"""
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.automation import scheduler as flow_scheduler
from backend.automation import workflows as flow_workflows
from backend.career import applications as career_apps, discovery as career_discovery
from backend.database.models import (
    ActivityLog,
    Application,
    Document,
    EmailCache,
    JobRun,
    LocalDraft,
    Opportunity,
    OpportunityScore,
    ScheduledJob,
)
from backend.database.session import init_db, session_scope
from backend.integrations.gmail import service as gmail
from backend.main import SENDS_ENABLED, app
from mcp_servers.productivity_tools import server as prod_mcp


@pytest.fixture(autouse=True)
def _clean_flow_db():
    init_db()
    flow_workflows.register_all()
    with session_scope() as s:
        s.query(JobRun).delete()
        s.query(ScheduledJob).delete()
        s.query(ActivityLog).delete()
        s.query(EmailCache).delete()
        s.query(LocalDraft).delete()
        s.query(Document).delete()
        s.query(OpportunityScore).delete()
        s.query(Application).delete()
        s.query(Opportunity).delete()
    flow_scheduler.ensure_default_jobs()
    yield


def test_crash_recovery_and_missed_job_policies():
    # 1. Simulate interrupted run left in "running" state before restart
    with session_scope() as s:
        job_skip = s.query(ScheduledJob).filter_by(name="daily_summary").one()
        job_run = s.query(ScheduledJob).filter_by(name="weekly_career_report").one()
        s.add(JobRun(job_id=job_skip.id, status="running", trigger_type="scheduled"))
        job_skip.next_run_at = datetime.now(timezone.utc) - timedelta(minutes=15)
        job_skip.missed_policy = "skip"

        job_run.next_run_at = datetime.now(timezone.utc) - timedelta(minutes=10)
        job_run.missed_policy = "run_once"

    rec = flow_scheduler.recover_on_startup(run_missed=True)
    assert rec["interrupted_recovered"] == 1
    assert any(m["job"] == "daily_summary" and m["executed"] is False for m in rec["missed_handled"])
    assert any(m["job"] == "weekly_career_report" and m["executed"] is True for m in rec["missed_handled"])

    runs = flow_scheduler.recent_runs(limit=10)
    statuses = {r["job_name"]: r["status"] for r in runs}
    assert statuses["daily_summary"] == "interrupted"
    assert statuses["weekly_career_report"] == "success"


def test_non_overlapping_concurrent_execution():
    entered = threading.Event()
    release = threading.Event()

    def _slow_wf():
        entered.set()
        release.wait(timeout=2.0)
        return {"ok": True, "done": True}

    flow_scheduler.register_workflow("slow_test_wf", _slow_wf)
    flow_scheduler.create_or_update_job(
        name="slow_test_job",
        workflow="slow_test_wf",
        schedule_spec={"type": "interval", "minutes": 60},
        timezone_name="Asia/Kolkata",
    )

    results = []
    t1 = threading.Thread(target=lambda: results.append(flow_scheduler.run_job("slow_test_job")))
    t1.start()
    assert entered.wait(timeout=1.5)
    # Concurrent second call must be prevented
    r2 = flow_scheduler.run_job("slow_test_job")
    assert r2["skipped"] is True
    assert r2["reason"] == "overlap_prevented"
    release.set()
    t1.join(timeout=2.0)
    assert results[0]["ok"] is True


def test_bounded_retries_on_transient_rate_limit():
    attempts = {"n": 0}

    def _flaky_wf():
        attempts["n"] += 1
        if attempts["n"] < 3:
            return {"ok": False, "transient": True, "error": "429 rateLimitExceeded"}
        return {"ok": True, "recovered_on_attempt": attempts["n"]}

    flow_scheduler.register_workflow("flaky_wf", _flaky_wf)
    flow_scheduler.create_or_update_job(
        name="flaky_job",
        workflow="flaky_wf",
        schedule_spec={"type": "interval", "minutes": 30},
        max_retries=2,
    )

    out = flow_scheduler.run_job("flaky_job", retry_delay_seconds=0.01)
    assert out["ok"] is True
    assert out["recovered_on_attempt"] == 3
    last_run = flow_scheduler.recent_runs(limit=1)[0]
    assert last_run["attempt"] == 3
    assert last_run["status"] == "success"


def test_one_time_job_pause_resume_and_cancel():
    client = TestClient(app)
    run_at = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    created = client.post("/api/flow/jobs", json={
        "name": "once_summary",
        "workflow": "daily_productivity_summary",
        "schedule_spec": {"type": "once", "run_at": run_at},
        "timezone": "Asia/Kolkata",
        "missed_policy": "run_once",
    })
    assert created.status_code == 200
    assert created.json()["is_one_time"] is True

    # Run now disables one-time job cleanly
    r = client.post("/api/flow/run/once_summary")
    assert r.status_code == 200 and r.json()["ok"] is True
    jobs = {j["name"]: j for j in client.get("/api/flow/jobs").json()["jobs"]}
    assert jobs["once_summary"]["enabled"] is False

    # Re-enable and cancel
    assert client.post("/api/flow/jobs/once_summary/toggle", json={"enabled": True}).status_code == 200
    assert client.post("/api/flow/jobs/once_summary/cancel").json()["cancelled"] is True
    jobs = {j["name"]: j for j in client.get("/api/flow/jobs").json()["jobs"]}
    assert jobs["once_summary"]["enabled"] is False


def test_all_seven_workflows_synthetic_dedup_and_no_sends(monkeypatch):
    assert SENDS_ENABLED is False
    fake_msgs = [
        gmail.GmailMessage(
            id="m_synth_1",
            thread_id="t_synth_1",
            from_addr="Talent Team <hr@synthai.example>",
            to="user@example.com",
            subject="AI Research Internship Opportunity — Apply by 2027-01-15",
            snippet="Deadline apply by 2027-01-15 for our LLM intern role.",
            internal_date=datetime.now(timezone.utc),
            labels=["INBOX", "UNREAD"],
        )
    ]
    monkeypatch.setattr(gmail, "list_messages", lambda **kwargs: (fake_msgs, None))

    # 1. Important email check + repeat dedup (0 new on second run)
    e1 = flow_scheduler.run_job("check_important_emails")
    assert e1["ok"] is True and e1["new_emails"] == 1 and e1["llm_invoked"] is False
    e2 = flow_scheduler.run_job("check_important_emails")
    assert e2["new_emails"] == 0

    # 2. Opportunity discovery (deduped)
    d1 = flow_scheduler.run_job("discover_opportunities")
    assert d1["ok"] is True and d1["stored"] == 1
    d2 = flow_scheduler.run_job("discover_opportunities")
    assert d2["stored"] == 0

    # Seed due follow-up application
    opp_id = career_discovery.list_opportunities()[0]["id"]
    career_apps.create_or_update(
        opp_id,
        "shortlisted",
        notes="Due follow-up",
        follow_up_at=datetime.now(timezone.utc) - timedelta(days=1),
    )

    # 3. Deadlines + Calendar reminders
    dl = flow_scheduler.run_job("check_deadlines")
    assert dl["ok"] is True and dl["due_follow_ups"] == 1

    # 4. Follow-up LocalDraft preparation (duplicate-safe, never Gmail draft or send)
    fu1 = flow_scheduler.run_job("prepare_follow_ups")
    assert fu1["ok"] is True and len(fu1["draft_follow_ups"]) == 1
    assert fu1["draft_follow_ups"][0]["is_gmail_draft"] is False
    assert fu1["draft_follow_ups"][0]["draft_type"] == "local_sqlite_draft"
    fu2 = flow_scheduler.run_job("prepare_follow_ups")
    assert len(fu2["draft_follow_ups"]) == 0 and fu2["duplicates_skipped"] == 1

    # 5-7. Morning briefing, daily summary, weekly report
    assert flow_scheduler.run_job("morning_briefing")["ok"] is True
    assert flow_scheduler.run_job("daily_summary")["ok"] is True
    assert flow_scheduler.run_job("weekly_career_report")["ok"] is True


@pytest.mark.asyncio
async def test_scheduled_mcp_path_blocks_private_output_when_cloud_disabled():
    res = await prod_mcp.call_tool("automation_request_job_execution", {"job_name": "morning_briefing"})
    assert res["ok"] is False
    assert res["error"] == "privacy_blocked"
    assert "morning_briefing" not in str(res.get("result"))
