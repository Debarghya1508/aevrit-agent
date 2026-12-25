"""Safety guards enforcing rate limits, deduplication, cooldowns, and citation grounding.

All guards read live values from the persisted `RuntimeConfig` SQLite table rather than
stale module-level `Settings` snapshots.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select

from backend.core.runtime_config import get_runtime_config
from backend.database.models import Approval, JobApplicationRun, PaperSource, ProfessorContact
from backend.database.session import session_scope

EMAIL_AGENT_TYPES = {"professor_email", "followup_email"}
EMAIL_ACTION_TYPES = {"gmail_send", "professor_email", "followup_email"}
ALLOWED_CITATION_APIS = {"openalex", "semantic_scholar", "arxiv"}

ACTIVE_DEDUP_STATUSES = {
    "pending",
    "approved",
    "queued",
    "executing",
    "completed",
    "succeeded",
    "needs_human_handoff",
    "outcome_unknown",
}

CAP_COUNTED_STATUSES = {
    "approved",
    "queued",
    "executing",
    "completed",
    "succeeded",
    "needs_human_handoff",
    "outcome_unknown",
}


class GuardViolationError(Exception):
    """Raised when a safety invariant (cooldown, cap, duplicate URL, or citation check) fails."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def normalize_url(raw_url: str) -> str:
    """Normalize a job application URL for reliable deduplication."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    parts = urlsplit(cleaned)
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    path = parts.path.rstrip("/")
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def check_email_cooldown(
    recipient_email: str,
    *,
    agent_type: str = "professor_email",
    exclude_approval_id: str | None = None,
    now: datetime | None = None,
) -> None:
    """Block queuing or sending an email to the same professor address within cooldown window.

    Rules:
    - Cold `professor_email` outreach is strictly blocked for `professor_cooldown_days` (default 30).
    - `followup_email` on an existing contacted thread is allowed **max 1 time per contact**
      once `followup_delay_days` (default 10) have elapsed since `last_contacted_at`.
    """
    email = (recipient_email or "").strip().lower()
    if not email:
        return

    cfg = get_runtime_config()
    cooldown_days = int(cfg["professor_cooldown_days"])
    followup_delay_days = int(cfg["followup_delay_days"])
    ts_now = _aware(now or datetime.now(timezone.utc))
    cutoff = ts_now - timedelta(days=cooldown_days)
    is_followup = agent_type == "followup_email"

    with session_scope() as session:
        prof = session.execute(
            select(ProfessorContact).where(ProfessorContact.email == email)
        ).scalar_one_or_none()

        # Check existing approval records targeting the same recipient.
        rows = session.execute(
            select(Approval).where(
                Approval.status.in_(ACTIVE_DEDUP_STATUSES),
            )
        ).scalars().all()

        existing_followups = 0
        for row in rows:
            if exclude_approval_id and row.id == exclude_approval_id:
                continue
            is_email = (row.agent_type in EMAIL_AGENT_TYPES) or (row.action_type in EMAIL_ACTION_TYPES)
            if not is_email:
                continue
            row_recipient = (row.recipient or row.payload.get("to") or "").strip().lower()
            if row_recipient != email:
                continue
            if row.agent_type == "followup_email" or row.action_type == "followup_email":
                existing_followups += 1
            if not is_followup:
                row_time = row.executed_at or row.decided_at or row.created_at
                if row_time and _aware(row_time) > cutoff:
                    raise GuardViolationError(
                        "professor_cooldown",
                        f"Professor email to {email} is already queued/sent within the last "
                        f"{cooldown_days} days (approval {row.id}).",
                    )

        if is_followup:
            if existing_followups >= 1:
                raise GuardViolationError(
                    "followup_limit",
                    f"Follow-up cap reached for {email}: maximum 1 follow-up allowed per contact.",
                )
            if prof is not None and prof.last_contacted_at is not None:
                earliest = _aware(prof.last_contacted_at) + timedelta(days=followup_delay_days)
                if ts_now < earliest:
                    raise GuardViolationError(
                        "followup_too_early",
                        f"Follow-up for {email} is not due until {earliest.isoformat()} "
                        f"({followup_delay_days}-day delay rule).",
                    )
            return

        if prof is not None:
            if prof.cooldown_until and _aware(prof.cooldown_until) > ts_now:
                raise GuardViolationError(
                    "professor_cooldown",
                    f"Cooldown active for {email} until {_aware(prof.cooldown_until).isoformat()} "
                    f"({cooldown_days}-day rule).",
                )
            if prof.last_contacted_at and _aware(prof.last_contacted_at) > cutoff:
                raise GuardViolationError(
                    "professor_cooldown",
                    f"Already contacted {email} within the last {cooldown_days} days.",
                )


def check_daily_cap(
    agent_type: str,
    *,
    action_type: str | None = None,
    exclude_approval_id: str | None = None,
    now: datetime | None = None,
) -> None:
    """Enforce live daily outbound email cap and daily job application cap from RuntimeConfig."""
    cfg = get_runtime_config()
    ts_now = _aware(now or datetime.now(timezone.utc))
    day_start = ts_now.replace(hour=0, minute=0, second=0, microsecond=0)

    is_email = (agent_type in EMAIL_AGENT_TYPES) or (action_type in EMAIL_ACTION_TYPES)
    is_job = agent_type == "job_apply" or action_type == "job_apply"
    if not is_email and not is_job:
        return

    with session_scope() as session:
        rows = session.execute(
            select(Approval).where(Approval.status.in_(CAP_COUNTED_STATUSES))
        ).scalars().all()

        count = 0
        for row in rows:
            if exclude_approval_id and row.id == exclude_approval_id:
                continue
            ts = row.executed_at or row.decided_at or row.created_at
            if not ts or _aware(ts) < day_start:
                continue
            if is_email and ((row.agent_type in EMAIL_AGENT_TYPES) or (row.action_type in EMAIL_ACTION_TYPES)):
                count += 1
            elif is_job and (row.agent_type == "job_apply" or row.action_type == "job_apply"):
                count += 1

    if is_email:
        cap = int(cfg["daily_email_cap"])
        if count >= cap:
            raise GuardViolationError(
                "daily_email_cap",
                f"Daily outbound email cap reached ({count}/{cap}). Try again tomorrow or adjust RuntimeConfig.",
            )
    elif is_job:
        cap = int(cfg["daily_job_app_cap"])
        if count >= cap:
            raise GuardViolationError(
                "daily_job_app_cap",
                f"Daily job application cap reached ({count}/{cap}). Try again tomorrow or adjust RuntimeConfig.",
            )


def check_duplicate_job_url(
    application_url: str,
    *,
    exclude_approval_id: str | None = None,
) -> None:
    """Reject duplicate job application URLs across approvals and execution runs."""
    norm = normalize_url(application_url)
    if not norm:
        return

    with session_scope() as session:
        runs = session.execute(select(JobApplicationRun)).scalars().all()
        for run in runs:
            if exclude_approval_id and run.approval_id == exclude_approval_id:
                continue
            if normalize_url(run.application_url) == norm:
                raise GuardViolationError(
                    "duplicate_job_url",
                    f"Duplicate job URL blocked: {norm} already exists in job_application_runs.",
                )

        approvals = session.execute(
            select(Approval).where(
                Approval.agent_type == "job_apply",
                Approval.status.in_(ACTIVE_DEDUP_STATUSES),
            )
        ).scalars().all()
        for row in approvals:
            if exclude_approval_id and row.id == exclude_approval_id:
                continue
            existing_url = str((row.payload or {}).get("application_url") or "")
            if normalize_url(existing_url) == norm:
                raise GuardViolationError(
                    "duplicate_job_url",
                    f"Duplicate job URL blocked: {norm} already queued in approval {row.id}.",
                )


def verify_grounded_citations(
    payload: dict[str, Any],
    *,
    require_non_empty: bool = True,
) -> list[dict[str, Any]]:
    """Verify every cited source in `payload['grounded_sources']` matches a stored PaperSource.

    Zero-hallucination invariant: professor outreach emails may only reference papers verified
    from OpenAlex, Semantic Scholar, or arXiv API responses stored in `paper_sources`.
    """
    sources = payload.get("grounded_sources")
    if not isinstance(sources, list) or len(sources) == 0:
        if require_non_empty:
            raise GuardViolationError(
                "ungrounded_citations",
                "Professor outreach email must include at least one verified paper in payload['grounded_sources'].",
            )
        return []

    verified: list[dict[str, Any]] = []
    with session_scope() as session:
        for idx, src in enumerate(sources):
            if not isinstance(src, dict):
                raise GuardViolationError(
                    "ungrounded_citations",
                    f"grounded_sources[{idx}] must be an object with source_api and external_id.",
                )
            api = str(src.get("source_api") or "").strip().lower()
            ext_id = str(src.get("external_id") or "").strip()
            if api not in ALLOWED_CITATION_APIS:
                raise GuardViolationError(
                    "ungrounded_citations",
                    f"grounded_sources[{idx}] has unsupported source_api '{api}' "
                    f"(allowed: {sorted(ALLOWED_CITATION_APIS)}).",
                )
            if not ext_id:
                raise GuardViolationError(
                    "ungrounded_citations",
                    f"grounded_sources[{idx}] is missing external_id.",
                )
            match = session.execute(
                select(PaperSource).where(
                    PaperSource.source_api == api,
                    PaperSource.external_id == ext_id,
                )
            ).scalar_one_or_none()
            if match is None:
                raise GuardViolationError(
                    "ungrounded_citations",
                    f"Citation ({api}:{ext_id}) is not verified in paper_sources.",
                )
            verified.append({
                "id": match.id,
                "source_api": match.source_api,
                "external_id": match.external_id,
                "title": match.title,
                "year": match.year,
                "url": match.url,
            })

    return verified


def run_staging_guards(
    *,
    agent_type: str,
    action_type: str,
    payload: dict[str, Any],
    recipient: str | None = None,
    exclude_approval_id: str | None = None,
) -> None:
    """Run all applicable Phase 2 guards before staging or approving an action."""
    if agent_type == "professor_email":
        target = recipient or str(payload.get("to") or "")
        check_email_cooldown(target, exclude_approval_id=exclude_approval_id)
        check_daily_cap(agent_type, action_type=action_type, exclude_approval_id=exclude_approval_id)
        verify_grounded_citations(payload, require_non_empty=True)
    elif agent_type == "followup_email":
        target = recipient or str(payload.get("to") or "")
        check_email_cooldown(
            target,
            agent_type="followup_email",
            exclude_approval_id=exclude_approval_id,
        )
        check_daily_cap(agent_type, action_type=action_type, exclude_approval_id=exclude_approval_id)
    elif action_type == "gmail_send":
        target = recipient or str(payload.get("to") or "")
        check_daily_cap(agent_type, action_type=action_type, exclude_approval_id=exclude_approval_id)
        if payload.get("grounded_sources") is not None:
            verify_grounded_citations(payload, require_non_empty=False)
        if target and payload.get("enforce_cooldown"):
            check_email_cooldown(target, exclude_approval_id=exclude_approval_id)
    elif agent_type == "job_apply" or action_type == "job_apply":
        url = str(payload.get("application_url") or "")
        check_duplicate_job_url(url, exclude_approval_id=exclude_approval_id)
        check_daily_cap("job_apply", action_type=action_type, exclude_approval_id=exclude_approval_id)
