"""Aevrit Flow — durable APScheduler (single scheduling authority) with recovery,
non-overlapping execution, bounded retries, missed-job policy & cancellation.

Scheduling Authority Decision:
  APScheduler (BackgroundScheduler) backed by AEVRIT SQLite (`scheduled_jobs`,
  `job_runs`) is the SINGLE scheduling authority for all AEVRIT background
  workflows. `hermes cron` is intentionally unused for AEVRIT jobs to prevent
  duplicate scheduling. Local background jobs only execute while the laptop and
  AEVRIT backend are awake and running.
"""
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select

from backend.core.configuration import get_settings
from backend.database.models import ActivityLog, JobRun, ScheduledJob
from backend.database.session import session_scope

log = logging.getLogger("aevrit.flow")
SETTINGS = get_settings()

_scheduler: BackgroundScheduler | None = None
_JOB_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()
_CANCELLED_JOBS: set[str] = set()
WORKFLOWS: dict[str, Callable[[], dict[str, Any]]] = {}

DEFAULT_JOBS: list[dict[str, Any]] = [
    {"name": "check_important_emails", "type": "interval", "minutes": 30, "workflow": "check_important_emails", "missed_policy": "run_once"},
    {"name": "discover_opportunities", "type": "interval", "hours": 3, "workflow": "discover_opportunities", "missed_policy": "run_once"},
    {"name": "morning_briefing", "type": "cron", "hour": 8, "minute": 0, "workflow": "morning_briefing", "missed_policy": "run_once"},
    {"name": "check_deadlines", "type": "cron", "hour": 12, "minute": 0, "workflow": "check_deadlines", "missed_policy": "run_once"},
    {"name": "prepare_follow_ups", "type": "cron", "hour": 18, "minute": 0, "workflow": "prepare_follow_up_drafts", "missed_policy": "run_once"},
    {"name": "daily_summary", "type": "cron", "hour": 21, "minute": 0, "workflow": "daily_productivity_summary", "missed_policy": "skip"},
    {"name": "weekly_career_report", "type": "cron", "day_of_week": "sun", "hour": 10, "minute": 0, "workflow": "weekly_career_report", "missed_policy": "run_once"},
    # Phase 5 JARVIS-Hermes cron workflows (stage-only)
    {"name": "daily_job_discovery_and_score", "type": "cron", "hour": 7, "minute": 30, "workflow": "daily_job_discovery_and_score", "missed_policy": "skip"},
    {"name": "weekly_professor_discovery_and_draft", "type": "cron", "day_of_week": "mon", "hour": 9, "minute": 0, "workflow": "weekly_professor_discovery_and_draft", "missed_policy": "skip"},
    {"name": "twice_daily_gmail_app_tracker", "type": "interval", "hours": 12, "workflow": "twice_daily_gmail_app_tracker", "missed_policy": "skip"},
    {"name": "daily_professor_followup_sweep", "type": "cron", "hour": 10, "minute": 30, "workflow": "daily_professor_followup_sweep", "missed_policy": "skip"},
    # Phase 6B Daily arXiv Preprint Radar (06:45, ahead of 07:30 job discovery & 08:00 briefing)
    {"name": "daily_arxiv_preprint_radar", "type": "cron", "hour": 6, "minute": 45, "workflow": "daily_arxiv_preprint_radar", "missed_policy": "skip"},
    # Phase 6E Weekly Skill Evolution Review (Sundays 09:00, stage-only)
    {"name": "weekly_skill_evolution_review", "type": "cron", "day_of_week": "sun", "hour": 9, "minute": 0, "workflow": "weekly_skill_evolution_review", "missed_policy": "skip"},
]


def _job_lock(name: str) -> threading.Lock:
    with _LOCKS_GUARD:
        if name not in _JOB_LOCKS:
            _JOB_LOCKS[name] = threading.Lock()
        return _JOB_LOCKS[name]


def register_workflow(name: str, fn: Callable[[], dict[str, Any]]) -> None:
    WORKFLOWS[name] = fn


def _schedule_string(spec: dict[str, Any]) -> str:
    stype = spec.get("type")
    if stype == "interval":
        parts = []
        if spec.get("hours"):
            parts.append(f"{spec['hours']}h")
        if spec.get("minutes"):
            parts.append(f"{spec['minutes']}m")
        return "every " + ("+".join(parts) or "30m")
    if stype == "once":
        return f"once {spec.get('run_at', '')}"
    return f"cron {spec.get('day_of_week', '*')} {int(spec.get('hour', 0))}:{int(spec.get('minute', 0)):02d}"


def _build_trigger(spec: dict[str, Any], tz_name: str):
    ZoneInfo(tz_name)
    stype = spec.get("type")
    if stype == "interval":
        return IntervalTrigger(hours=int(spec.get("hours", 0)), minutes=int(spec.get("minutes", 0)), timezone=tz_name)
    if stype == "once":
        run_dt = datetime.fromisoformat(str(spec["run_at"]))
        if run_dt.tzinfo is None:
            run_dt = run_dt.replace(tzinfo=ZoneInfo(tz_name))
        return DateTrigger(run_date=run_dt, timezone=tz_name)
    return CronTrigger(
        day_of_week=spec.get("day_of_week", "*"),
        hour=spec.get("hour", "*"),
        minute=int(spec.get("minute", 0)),
        timezone=tz_name,
    )


def ensure_default_jobs() -> None:
    tz_default = get_settings().timezone or "Asia/Kolkata"
    with session_scope() as session:
        for spec in DEFAULT_JOBS:
            existing = session.query(ScheduledJob).filter(ScheduledJob.name == spec["name"]).one_or_none()
            if existing:
                if not existing.schedule_spec:
                    existing.schedule_spec = spec
                if not existing.timezone:
                    existing.timezone = tz_default
                continue
            session.add(ScheduledJob(
                name=spec["name"],
                schedule=_schedule_string(spec),
                schedule_spec=spec,
                timezone=tz_default,
                workflow=spec["workflow"],
                enabled=True,
                is_one_time=(spec.get("type") == "once"),
                missed_policy=spec.get("missed_policy", "run_once"),
                max_retries=2,
            ))


def _sync_next_run(job_name: str) -> None:
    if _scheduler is None:
        return
    ap_job = _scheduler.get_job(job_name)
    with session_scope() as session:
        row = session.query(ScheduledJob).filter(ScheduledJob.name == job_name).one_or_none()
        if row:
            row.next_run_at = ap_job.next_run_time if ap_job else None


def recover_on_startup(run_missed: bool = True) -> dict[str, Any]:
    """Recover interrupted runs and apply missed-job policies after restart/crash."""
    now = datetime.now(timezone.utc)
    interrupted_count = 0
    missed_actions: list[dict[str, Any]] = []

    with session_scope() as session:
        stale_runs = session.execute(
            select(JobRun).where(JobRun.status == "running")
        ).scalars().all()
        for r in stale_runs:
            r.status = "interrupted"
            r.finished_at = now
            r.error = "Interrupted by backend restart or unexpected shutdown"
            job = session.get(ScheduledJob, r.job_id)
            if job:
                job.last_status = "interrupted"
                job.last_error = r.error
                job.last_run_at = now
            interrupted_count += 1
        if interrupted_count:
            session.add(ActivityLog(module="flow", event="recovery_interrupted_runs", detail={"count": interrupted_count}))

        due_missed: list[tuple[str, str]] = []
        if run_missed:
            enabled_jobs = session.execute(
                select(ScheduledJob).where(ScheduledJob.enabled == True)  # noqa: E712
            ).scalars().all()
            for j in enabled_jobs:
                if j.next_run_at:
                    nrt = j.next_run_at if j.next_run_at.tzinfo else j.next_run_at.replace(tzinfo=timezone.utc)
                    if nrt < now:
                        due_missed.append((j.name, j.missed_policy or "run_once"))

    for name, policy in due_missed:
        if policy == "skip":
            missed_actions.append({"job": name, "policy": "skip", "executed": False})
            with session_scope() as session:
                session.add(ActivityLog(module="flow", event=f"missed_skipped:{name}", detail={"policy": "skip"}))
        elif policy in {"run_once", "catch_up"}:
            res = run_job(name, trigger_type="missed")
            missed_actions.append({"job": name, "policy": policy, "executed": True, "result": res})

    return {"interrupted_recovered": interrupted_count, "missed_handled": missed_actions}


def start_scheduler(recover: bool = True) -> BackgroundScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    ensure_default_jobs()
    tz_default = get_settings().timezone or "Asia/Kolkata"
    _scheduler = BackgroundScheduler(timezone=tz_default)

    if recover:
        recover_on_startup(run_missed=True)

    with session_scope() as session:
        jobs = session.execute(
            select(ScheduledJob).where(ScheduledJob.enabled == True)  # noqa: E712
        ).scalars().all()
        job_list = [(j.name, j.schedule_spec, j.timezone or tz_default) for j in jobs]

    for name, spec, tz_name in job_list:
        if not spec:
            continue
        try:
            trigger = _build_trigger(spec, tz_name)
            _scheduler.add_job(
                run_job, trigger=trigger, args=[name],
                id=name, replace_existing=True, misfire_grace_time=3600, max_instances=1,
            )
        except Exception as exc:
            log.warning("Failed to schedule job %s: %s", name, exc)

    _scheduler.start()
    for name, _, _ in job_list:
        _sync_next_run(name)
    log.info("Aevrit Flow scheduler started (%s)", tz_default)
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def run_job(name: str, trigger_type: str = "manual", retry_delay_seconds: float = 0.25) -> dict[str, Any] | None:
    """Execute one scheduled workflow with non-overlapping lock, bounded retries & durable history."""
    lock = _job_lock(name)
    if not lock.acquire(blocking=False):
        return {"ok": False, "skipped": True, "reason": "overlap_prevented", "job": name}

    try:
        _CANCELLED_JOBS.discard(name)
        with session_scope() as session:
            job = session.query(ScheduledJob).filter(ScheduledJob.name == name).one_or_none()
            if job is None or not job.enabled:
                return None
            # DB-level overlap check across workers
            active_run = session.execute(
                select(JobRun).where(JobRun.job_id == job.id, JobRun.status == "running")
            ).scalar_one_or_none()
            if active_run is not None:
                return {"ok": False, "skipped": True, "reason": "overlap_prevented_db", "job": name}

            max_retries = max(0, min(int(job.max_retries or 0), 5))
            workflow_name = job.workflow
            is_once = bool(job.is_one_time)
            run = JobRun(job_id=job.id, status="running", attempt=1, trigger_type=trigger_type)
            session.add(run)
            session.flush()
            run_id = run.id

        workflow = WORKFLOWS.get(workflow_name)
        if workflow is None:
            err = f"No workflow registered for '{workflow_name}'"
            with session_scope() as session:
                r = session.get(JobRun, run_id)
                r.status = "failed"
                r.finished_at = datetime.now(timezone.utc)
                r.error = err
                j = session.query(ScheduledJob).filter(ScheduledJob.name == name).one()
                j.last_run_at = r.finished_at
                j.last_status = "failed"
                j.last_error = err
            return {"ok": False, "error": err}

        last_err: str | None = None
        output: dict[str, Any] = {}
        attempt = 0
        for attempt in range(1, max_retries + 2):
            if name in _CANCELLED_JOBS:
                with session_scope() as session:
                    r = session.get(JobRun, run_id)
                    r.status = "cancelled"
                    r.finished_at = datetime.now(timezone.utc)
                    r.error = "Cancelled by user"
                    r.attempt = attempt
                    j = session.query(ScheduledJob).filter(ScheduledJob.name == name).one()
                    j.last_status = "cancelled"
                    j.last_error = r.error
                return {"ok": False, "cancelled": True, "job": name}
            try:
                output = workflow()
                if output.get("ok", True):
                    last_err = None
                    break
                last_err = str(output.get("error") or output.get("detail") or "workflow reported failure")
                # Do not retry deterministic auth blocks
                if not output.get("transient", False):
                    break
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
            if attempt <= max_retries and retry_delay_seconds > 0:
                time.sleep(retry_delay_seconds)

        finished = datetime.now(timezone.utc)
        final_status = "success" if last_err is None else "failed"
        with session_scope() as session:
            r = session.get(JobRun, run_id)
            r.status = final_status
            r.attempt = attempt
            r.finished_at = finished
            r.output = output
            r.error = last_err
            j = session.query(ScheduledJob).filter(ScheduledJob.name == name).one()
            j.last_run_at = finished
            j.last_status = final_status
            j.last_error = last_err
            j.last_output = output
            if is_once:
                j.enabled = False
                j.next_run_at = None
            session.add(ActivityLog(module="flow", event=f"job:{name}", detail={"status": final_status, "attempt": attempt}))

        _sync_next_run(name)
        return output if last_err is None else {"ok": False, "error": last_err, "attempts": attempt}
    finally:
        lock.release()


def create_or_update_job(
    name: str,
    workflow: str,
    schedule_spec: dict[str, Any],
    timezone_name: str = "Asia/Kolkata",
    missed_policy: str = "run_once",
    max_retries: int = 2,
    enabled: bool = True,
) -> dict[str, Any]:
    if workflow not in WORKFLOWS:
        raise ValueError(f"Unknown workflow '{workflow}'")
    if missed_policy not in {"skip", "run_once", "catch_up"}:
        raise ValueError("missed_policy must be skip, run_once, or catch_up")
    trigger = _build_trigger(schedule_spec, timezone_name)

    with session_scope() as session:
        job = session.query(ScheduledJob).filter(ScheduledJob.name == name).one_or_none()
        is_once = schedule_spec.get("type") == "once"
        if job is None:
            job = ScheduledJob(
                name=name,
                schedule=_schedule_string(schedule_spec),
                schedule_spec=schedule_spec,
                timezone=timezone_name,
                workflow=workflow,
                enabled=enabled,
                is_one_time=is_once,
                missed_policy=missed_policy,
                max_retries=max_retries,
            )
            session.add(job)
        else:
            job.schedule = _schedule_string(schedule_spec)
            job.schedule_spec = schedule_spec
            job.timezone = timezone_name
            job.workflow = workflow
            job.enabled = enabled
            job.is_one_time = is_once
            job.missed_policy = missed_policy
            job.max_retries = max_retries
        session.flush()

    if _scheduler is not None:
        if enabled:
            _scheduler.add_job(run_job, trigger=trigger, args=[name], id=name, replace_existing=True, misfire_grace_time=3600, max_instances=1)
        else:
            try:
                _scheduler.remove_job(name)
            except Exception:
                pass
        _sync_next_run(name)

    return next(j for j in list_jobs() if j["name"] == name)


def cancel_job(name: str) -> bool:
    _CANCELLED_JOBS.add(name)
    return set_job_enabled(name, False)


def set_job_enabled(name: str, enabled: bool) -> bool:
    with session_scope() as session:
        job = session.query(ScheduledJob).filter(ScheduledJob.name == name).one_or_none()
        if job is None:
            return False
        job.enabled = enabled
        spec = job.schedule_spec
        tz_name = job.timezone or "Asia/Kolkata"
        if not enabled:
            job.next_run_at = None

    if _scheduler is not None:
        if enabled and spec:
            trigger = _build_trigger(spec, tz_name)
            _scheduler.add_job(run_job, trigger=trigger, args=[name], id=name, replace_existing=True, misfire_grace_time=3600, max_instances=1)
            _sync_next_run(name)
        else:
            try:
                _scheduler.remove_job(name)
            except Exception:
                pass
    return True


def list_jobs() -> list[dict[str, Any]]:
    with session_scope() as session:
        jobs = session.execute(select(ScheduledJob).order_by(ScheduledJob.name)).scalars().all()
        return [{
            "id": j.id,
            "name": j.name,
            "schedule": j.schedule,
            "schedule_spec": j.schedule_spec,
            "timezone": j.timezone or "Asia/Kolkata",
            "workflow": j.workflow,
            "enabled": j.enabled,
            "is_one_time": bool(j.is_one_time),
            "missed_policy": j.missed_policy or "run_once",
            "max_retries": j.max_retries if j.max_retries is not None else 2,
            "last_run_at": j.last_run_at.isoformat() if j.last_run_at else None,
            "next_run_at": j.next_run_at.isoformat() if j.next_run_at else None,
            "last_status": j.last_status,
            "last_error": j.last_error,
            "last_output": j.last_output,
        } for j in jobs]


def recent_runs(limit: int = 50) -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(
            select(JobRun, ScheduledJob.name)
            .join(ScheduledJob, JobRun.job_id == ScheduledJob.id)
            .order_by(JobRun.started_at.desc(), JobRun.id.desc())
            .limit(limit)
        ).all()
        return [{
            "id": r.id,
            "job_id": r.job_id,
            "job_name": jname,
            "status": r.status,
            "attempt": r.attempt,
            "trigger_type": r.trigger_type,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "error": r.error,
            "output": r.output,
        } for r, jname in rows]
