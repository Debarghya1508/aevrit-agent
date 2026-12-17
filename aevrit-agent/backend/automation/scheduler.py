"""Aevrit Flow — scheduler built on APScheduler with durable job/run history,
deterministic pre-checks (skip LLM when nothing new), and restart recovery.

Default automations (Asia/Kolkata):
  every 30 min  check_important_emails
  every 3 h     discover_opportunities
  daily 08:00   morning_briefing
  daily 12:00   check_deadlines
  daily 18:00   prepare_follow_up_drafts
  daily 21:00   daily_productivity_summary
  Sun 10:00     weekly_career_report
"""
import logging
from datetime import datetime
from typing import Any, Callable

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from backend.core.configuration import get_settings
from backend.database.models import ScheduledJob, JobRun, ActivityLog
from backend.database.session import session_scope

log = logging.getLogger("aevrit.flow")
SETTINGS = get_settings()

_scheduler: BackgroundScheduler | None = None
WORKFLOWS: dict[str, Callable[[], dict[str, Any]]] = {}

TZ = SETTINGS.timezone

DEFAULT_JOBS: list[dict[str, Any]] = [
    {"name": "check_important_emails", "type": "interval", "minutes": 30, "workflow": "check_important_emails"},
    {"name": "discover_opportunities", "type": "interval", "hours": 3, "workflow": "discover_opportunities"},
    {"name": "morning_briefing", "type": "cron", "hour": 8, "minute": 0, "workflow": "morning_briefing"},
    {"name": "check_deadlines", "type": "cron", "hour": 12, "minute": 0, "workflow": "check_deadlines"},
    {"name": "prepare_follow_ups", "type": "cron", "hour": 18, "minute": 0, "workflow": "prepare_follow_up_drafts"},
    {"name": "daily_summary", "type": "cron", "hour": 21, "minute": 0, "workflow": "daily_productivity_summary"},
    {"name": "weekly_career_report", "type": "cron", "day_of_week": "sun", "hour": 10, "minute": 0,
     "workflow": "weekly_career_report"},
]


def register_workflow(name: str, fn: Callable[[], dict[str, Any]]) -> None:
    WORKFLOWS[name] = fn


def ensure_default_jobs() -> None:
    with session_scope() as session:
        for spec in DEFAULT_JOBS:
            existing = session.query(ScheduledJob).filter(ScheduledJob.name == spec["name"]).one_or_none()
            if existing:
                continue
            session.add(ScheduledJob(
                name=spec["name"],
                schedule=_schedule_string(spec),
                workflow=spec["workflow"],
                enabled=True,
            ))


def _schedule_string(spec: dict[str, Any]) -> str:
    if spec["type"] == "interval":
        parts = []
        if spec.get("hours"):
            parts.append(f"{spec['hours']}h")
        if spec.get("minutes"):
            parts.append(f"{spec['minutes']}m")
        return "every " + "+".join(parts)
    return f"cron {spec.get('day_of_week', '*')} {spec.get('hour', '*')}:{spec.get('minute', 0):02d}"


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    ensure_default_jobs()
    _scheduler = BackgroundScheduler(timezone=TZ)
    with session_scope() as session:
        jobs = session.execute(
            __import__("sqlalchemy", fromlist=["select"]).select(ScheduledJob).where(ScheduledJob.enabled == True)  # noqa: E712
        ).scalars().all()
        specs = {j.name: j for j in jobs}
    for spec in DEFAULT_JOBS:
        job = specs.get(spec["name"])
        if job is None or not job.enabled:
            continue
        trigger = (
            IntervalTrigger(hours=spec.get("hours", 0), minutes=spec.get("minutes", 0), timezone=TZ)
            if spec["type"] == "interval"
            else CronTrigger(
                day_of_week=spec.get("day_of_week", "*"),
                hour=spec.get("hour", "*"),
                minute=spec.get("minute", 0),
                timezone=TZ,
            )
        )
        _scheduler.add_job(
            run_job, trigger=trigger, args=[job.name],
            id=job.name, replace_existing=True, misfire_grace_time=3600,
        )
    _scheduler.start()
    log.info("Aevrit Flow scheduler started (%s)", TZ)
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def run_job(name: str) -> dict[str, Any] | None:
    """Execute one scheduled workflow with durable history + failure capture."""
    with session_scope() as session:
        job = session.query(ScheduledJob).filter(ScheduledJob.name == name).one_or_none()
        if job is None or not job.enabled:
            return None
        job_record_id = None
        run = JobRun(job_id=job.id, status="running")
        session.add(run)
        session.flush()
        job_record_id = run.id

    workflow = WORKFLOWS.get(job.workflow)
    try:
        if workflow is None:
            raise RuntimeError(f"No workflow registered for job '{name}'")
        output = workflow()
        with session_scope() as session:
            run = session.get(JobRun, job_record_id)
            run.status = "success" if output.get("ok", True) else "failed"
            run.finished_at = datetime.utcnow()
            run.output = output
            if not output.get("ok", True):
                run.error = str(output.get("error", "workflow reported failure"))
            job = session.query(ScheduledJob).filter(ScheduledJob.name == name).one()
            job.last_run_at = run.finished_at
            job.last_status = run.status
            job.last_error = run.error
            session.add(ActivityLog(module="flow", event=f"job:{name}", detail=output))
        return output
    except Exception as e:
        with session_scope() as session:
            run = session.get(JobRun, job_record_id)
            run.status = "failed"
            run.finished_at = datetime.utcnow()
            run.error = f"{type(e).__name__}: {e}"
            job = session.query(ScheduledJob).filter(ScheduledJob.name == name).one()
            job.last_run_at = run.finished_at
            job.last_status = "failed"
            job.last_error = run.error
        log.exception("Scheduled job %s failed", name)
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def list_jobs() -> list[dict[str, Any]]:
    from sqlalchemy import select
    with session_scope() as session:
        jobs = session.execute(select(ScheduledJob).order_by(ScheduledJob.name)).scalars().all()
        return [{
            "id": j.id, "name": j.name, "schedule": j.schedule, "workflow": j.workflow,
            "enabled": j.enabled, "last_run_at": j.last_run_at.isoformat() if j.last_run_at else None,
            "last_status": j.last_status, "last_error": j.last_error,
        } for j in jobs]


def set_job_enabled(name: str, enabled: bool) -> bool:
    with session_scope() as session:
        job = session.query(ScheduledJob).filter(ScheduledJob.name == name).one_or_none()
        if job is None:
            return False
        job.enabled = enabled
        if _scheduler is not None:
            if enabled:
                # Re-add using defaults spec lookup
                spec = next((s for s in DEFAULT_JOBS if s["name"] == name), None)
                if spec:
                    trigger = (
                        IntervalTrigger(hours=spec.get("hours", 0), minutes=spec.get("minutes", 0), timezone=TZ)
                        if spec["type"] == "interval"
                        else CronTrigger(day_of_week=spec.get("day_of_week", "*"),
                                         hour=spec.get("hour", "*"), minute=spec.get("minute", 0), timezone=TZ)
                    )
                    _scheduler.add_job(run_job, trigger=trigger, args=[name],
                                       id=name, replace_existing=True, misfire_grace_time=3600)
            else:
                try:
                    _scheduler.remove_job(name)
                except Exception:
                    pass
        return True


def recent_runs(limit: int = 50) -> list[dict[str, Any]]:
    from sqlalchemy import select
    with session_scope() as session:
        runs = session.execute(
            select(JobRun).order_by(JobRun.started_at.desc()).limit(limit)
        ).scalars().all()
        return [{
            "id": r.id, "job_id": r.job_id, "status": r.status,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "error": r.error, "output": r.output,
        } for r in runs]
