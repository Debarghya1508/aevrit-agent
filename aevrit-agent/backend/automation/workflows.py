"""Deterministic scheduled workflows — no LLM when there is nothing new,
duplicate-safe, privacy-preserving, and never auto-sending emails/events.
"""
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select

from backend.database.models import (
    ActivityLog,
    Application,
    EmailCache,
    LocalDraft,
    Opportunity,
    PaperSource,
    ProfessorContact,
)
from backend.database.session import session_scope


def check_important_emails() -> dict[str, Any]:
    """Fetch unread emails, classify new IDs only, skip already-cached messages."""
    from backend.integrations.gmail import service as gmail
    try:
        messages, _ = gmail.list_messages(query="is:unread newer_than:1d", max_results=20)
    except gmail.GmailNotAuthorized as e:
        return {"ok": False, "transient": False, "error": "gmail_not_authorized", "detail": str(e)}
    except Exception as e:
        msg = str(e)
        is_transient = any(k in msg.lower() for k in ("ratelimit", "429", "timeout", "temporarily", "connection"))
        return {"ok": False, "transient": is_transient, "error": f"gmail_error: {msg}"}

    new_count, important = 0, []
    with session_scope() as session:
        known = {r[0] for r in session.execute(select(EmailCache.gmail_id)).all()}
        for m in messages:
            if m.id in known:
                continue
            cat = gmail.classify(m.from_addr, m.subject, m.snippet)
            session.add(EmailCache(
                gmail_id=m.id,
                thread_id=m.thread_id,
                from_addr=(m.from_addr or "")[:250],
                subject=(m.subject or "")[:490],
                category=cat,
                received_at=m.internal_date,
                processed_at=datetime.now(timezone.utc),
            ))
            new_count += 1
            if cat in {"recruiter", "interview", "deadline", "professor"}:
                important.append({"id": m.id, "from": m.from_addr, "subject": m.subject, "category": cat})
        session.add(ActivityLog(
            module="mail",
            event="scheduled_email_check",
            detail={"new": new_count, "important": len(important)},
        ))
    return {"ok": True, "llm_invoked": False, "new_emails": new_count, "important": important}


def discover_opportunities() -> dict[str, Any]:
    """Gmail-based discovery with dedup (deterministic, no LLM)."""
    from backend.career import discovery
    result = discovery.discover_from_gmail(max_results=25)
    with session_scope() as session:
        session.add(ActivityLog(
            module="career",
            event="scheduled_discovery",
            detail={"ok": result.get("ok"), "stored": result.get("stored", 0)},
        ))
    return {**result, "llm_invoked": False}


def morning_briefing() -> dict[str, Any]:
    """Morning brief — unread summary, deadlines, Calendar reminders, approvals, shortlisted."""
    from backend.approvals import service as approvals
    from backend.integrations.calendar import service as calendar_service

    try:
        inbox = _safe_inbox_summary()
    except Exception:
        inbox = {"error": "gmail_unavailable"}

    cal_reminders = calendar_service.get_reminders(days=7)
    deadlines = _upcoming_deadlines(days=7)
    with session_scope() as session:
        pending_apps = session.execute(
            select(func.count()).select_from(Application).where(
                Application.status.in_(["shortlisted", "interested", "preparing_application", "ready_for_review"])
            )
        ).scalar_one()
    pending_approvals = len(approvals.list_approvals(status="pending"))
    brief = {
        "ok": True,
        "llm_invoked": False,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "inbox": inbox,
        "deadlines_next_7_days": deadlines,
        "calendar_connected": cal_reminders["calendar_connected"],
        "calendar_reminders": cal_reminders["reminders"],
        "active_applications": pending_apps,
        "pending_approvals": pending_approvals,
    }
    with session_scope() as session:
        session.add(ActivityLog(module="flow", event="morning_briefing", detail=brief))
    return brief


def check_deadlines() -> dict[str, Any]:
    """Deadlines in next 3 days + due follow-ups + Calendar reminders."""
    from backend.career.applications import due_follow_ups
    from backend.integrations.calendar import service as calendar_service

    upcoming = _upcoming_deadlines(days=3)
    followups = due_follow_ups()
    cal_rem = calendar_service.get_reminders(days=3)
    return {
        "ok": True,
        "llm_invoked": False,
        "deadlines_next_3_days": upcoming,
        "due_follow_ups": len(followups),
        "calendar_connected": cal_rem["calendar_connected"],
        "calendar_reminders": cal_rem["reminders"],
    }


def prepare_follow_up_drafts() -> dict[str, Any]:
    """Save follow-up drafts for due applications as LocalDrafts (duplicate-safe, never auto-sent)."""
    from backend.career.applications import due_follow_ups
    from backend.career.profile import verified_facts_by_category
    from backend.integrations.gmail import service as gmail

    items = due_follow_ups()
    facts = verified_facts_by_category()
    name = facts.get("basic", {}).get("name", "[Your Name]")

    created_drafts: list[dict[str, Any]] = []
    duplicates_skipped = 0

    for item in items:
        opp = item.get("opportunity", {})
        company = opp.get("company") or "your organization"
        role = opp.get("title") or "the open role"
        deadline = opp.get("deadline") or ""
        subject = f"Follow-up: {role}"

        with session_scope() as session:
            existing = session.execute(
                select(LocalDraft).where(LocalDraft.subject == subject)
            ).scalar_one_or_none()
            if existing is not None:
                duplicates_skipped += 1
                continue

        paragraphs = [
            f"Dear {company} team,",
            f"I wanted to follow up on my application for the {role} position. I remain very interested and would welcome any update.",
        ]
        if deadline:
            try:
                dt = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if (dt - datetime.now(timezone.utc)).days > 0:
                    paragraphs.append(f"With the timeline around {dt.strftime('%B %d, %Y')}, I wanted to check on next steps.")
            except ValueError:
                pass
        paragraphs.extend(["Thank you for your time and consideration.", f"Best regards,\n{name}"])
        draft_text = "\n\n".join(paragraphs)

        saved = gmail.local_draft_create(
            to=f"careers@{company.lower().replace(' ', '')}.example",
            subject=subject,
            body=draft_text,
        )
        created_drafts.append({
            "local_draft_id": saved["id"],
            "draft_type": "local_sqlite_draft",
            "is_gmail_draft": False,
            "application_id": item["id"],
            "opportunity": role,
            "status": item["status"],
        })

    return {
        "ok": True,
        "llm_invoked": False,
        "draft_follow_ups": created_drafts,
        "duplicates_skipped": duplicates_skipped,
        "note": "Saved as Local Drafts in SQLite only (NOT Gmail drafts, never auto-sent).",
    }


def daily_productivity_summary() -> dict[str, Any]:
    """Counts from local DB only (no external calls, no LLM)."""
    with session_scope() as session:
        opps = session.execute(select(func.count()).select_from(Opportunity)).scalar_one()
        apps = session.execute(select(func.count()).select_from(Application)).scalar_one()
        emails = session.execute(select(func.count()).select_from(EmailCache)).scalar_one()
        drafts = session.execute(select(func.count()).select_from(LocalDraft)).scalar_one()
    return {
        "ok": True,
        "llm_invoked": False,
        "opportunities_total": opps,
        "applications_total": apps,
        "emails_cached": emails,
        "local_drafts_total": drafts,
    }


def weekly_career_report() -> dict[str, Any]:
    """Weekly deltas from local DB (no external calls, no LLM)."""
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    with session_scope() as session:
        new_opps = session.execute(
            select(func.count()).select_from(Opportunity).where(Opportunity.discovered_at >= week_ago)
        ).scalar_one()
        apps_updated = session.execute(
            select(func.count()).select_from(Application).where(Application.updated_at >= week_ago)
        ).scalar_one()
    return {
        "ok": True,
        "llm_invoked": False,
        "new_opportunities_this_week": new_opps,
        "applications_updated_this_week": apps_updated,
    }


def _inspect_thread_reply(thread_id: str, professor_email: str) -> dict[str, Any] | None:
    """Check Gmail (read-only) for any reply on `thread_id`.

    Returns `{"message_id": ..., "subject": ..., "snippet": ...}` if a reply is detected,
    or None if no reply exists yet.
    """
    from backend.integrations.gmail import service as gmail

    svc = gmail._service()
    thread = svc.users().threads().get(
        userId="me",
        id=thread_id,
        format="metadata",
        metadataHeaders=["From", "Subject", "Date"],
    ).execute()
    messages = thread.get("messages") or []
    if len(messages) <= 1:
        return None
    prof_email_low = (professor_email or "").strip().lower()
    for msg in messages[1:]:
        headers = {
            str(h.get("name", "")).lower(): str(h.get("value", ""))
            for h in (msg.get("payload", {}).get("headers") or [])
        }
        sender = headers.get("from", "").lower()
        labels = [str(lb).upper() for lb in (msg.get("labelIds") or [])]
        if (prof_email_low and prof_email_low in sender) or ("SENT" not in labels):
            return {
                "message_id": str(msg.get("id") or f"reply:{thread_id}"),
                "subject": headers.get("subject", ""),
                "snippet": str(msg.get("snippet") or ""),
            }
    return None


def _thread_has_reply(thread_id: str, professor_email: str) -> bool:
    """Backwards-compatible boolean wrapper over `_inspect_thread_reply`."""
    return _inspect_thread_reply(thread_id, professor_email) is not None


def _build_followup_body(prof_name: str, paper_title: str | None = None) -> str:
    """Compose a concise (< 100 words), polite follow-up referencing the original thread/paper."""
    short_name = (prof_name or "Professor").strip()
    if not short_name.lower().startswith(("prof", "dr")):
        short_name = f"Professor {short_name.split()[-1]}"
    paper_ref = f' regarding "{paper_title}"' if paper_title else ""
    return (
        f"Hi {short_name},\n\n"
        f"I wanted to briefly follow up on my previous note{paper_ref}. "
        "I remain very interested in learning whether your group might have space for a research intern.\n\n"
        "If helpful, I am glad to share a short summary of my relevant projects. "
        "Thank you for your time.\n\n"
        "Best regards"
    )


async def _trigger_lab_dossier_on_reply(
    professor_id: int,
    *,
    reply_msg_id: str,
    reply_text: str,
) -> int | None:
    """Auto-generate a lab-meeting prep dossier + stage Calendar prep block + Telegram alert."""
    from backend.core.runtime_config import get_runtime_config

    if not bool(get_runtime_config().get("auto_prep_dossier", True)):
        return None
    from backend.agents.prep_dossier.calendar_stager import stage_calendar_prep_blocks
    from backend.agents.prep_dossier.generator import generate_lab_meeting_dossier
    from backend.integrations.telegram.bot import TelegramApprovalBot

    dossier = await generate_lab_meeting_dossier(
        professor_id,
        trigger_message_id=reply_msg_id,
        reply_text=reply_text,
    )
    dossier_id = dossier.get("id")
    if dossier_id is not None:
        cal_res = stage_calendar_prep_blocks(int(dossier_id))
        try:
            bot = TelegramApprovalBot()
            if bot.enabled:
                await bot.send_dossier_ready_alert(dossier, cal_res.get("approval_ids"))
        except Exception:
            pass
    return dossier_id


def run_professor_followup_sweep(
    *,
    now: datetime | None = None,
    reply_checker: Any | None = None,
    dossier_trigger: Any | None = None,
) -> dict[str, Any]:
    """Daily 10-day professor follow-up sweep (reply-checked, stage-only).

    1. Finds `ProfessorContact` rows where `status == "contacted"`, `followup_due_at <= now`,
       and `last_thread_id` is non-empty.
    2. Checks Gmail (read-only) for any reply on `last_thread_id` first.
       - If replied: marks `status = "replied"`, clears `followup_due_at` (no follow-up staged),
         and auto-triggers lab-meeting Prep Dossier + stage-only Calendar approval when enabled.
       - If no reply: drafts a concise (< 100 words) follow-up, stages a pending `Approval`
         (`agent_type="followup_email"` with `thread_id` in payload), and clears `followup_due_at`
         so it can never duplicate.
    """
    import asyncio
    import logging

    from backend.approvals import service as approval_service
    from backend.approvals.guards import GuardViolationError, check_daily_cap, check_email_cooldown

    log = logging.getLogger("aevrit.workflows.followup_sweep")
    ts_now = now or datetime.now(timezone.utc)
    if ts_now.tzinfo is None:
        ts_now = ts_now.replace(tzinfo=timezone.utc)
    checker = reply_checker or _inspect_thread_reply

    candidates: list[dict[str, Any]] = []
    with session_scope() as session:
        rows = session.execute(
            select(ProfessorContact).where(
                ProfessorContact.status == "contacted",
                ProfessorContact.followup_due_at.is_not(None),
                ProfessorContact.last_thread_id.is_not(None),
            )
        ).scalars().all()
        for prof in rows:
            due = prof.followup_due_at
            if due is None:
                continue
            due_aware = due if due.tzinfo else due.replace(tzinfo=timezone.utc)
            if due_aware <= ts_now:
                paper = session.execute(
                    select(PaperSource)
                    .where(PaperSource.professor_id == prof.id)
                    .order_by(PaperSource.year.desc().nullslast())
                    .limit(1)
                ).scalar_one_or_none()
                candidates.append({
                    "id": prof.id,
                    "name": prof.name,
                    "email": prof.email,
                    "institution": prof.institution,
                    "thread_id": prof.last_thread_id,
                    "paper": {
                        "source_api": paper.source_api,
                        "external_id": paper.external_id,
                        "title": paper.title,
                        "year": paper.year,
                        "url": paper.url,
                    } if paper else None,
                })

    replied_ids: list[int] = []
    dossiers_created: list[int] = []
    staged: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for item in candidates:
        pid = int(item["id"])
        email = str(item.get("email") or "").strip().lower()
        thread_id = str(item.get("thread_id") or "").strip()
        if not email or not thread_id:
            skipped.append({"professor_id": pid, "reason": "missing_email_or_thread"})
            continue

        try:
            reply_info = checker(thread_id, email)
            has_reply = bool(reply_info)
        except Exception as exc:
            errors.append({"professor_id": pid, "error": f"reply_check_failed: {exc}"})
            continue

        if has_reply:
            with session_scope() as session:
                prof = session.get(ProfessorContact, pid)
                if prof is not None:
                    prof.status = "replied"
                    prof.followup_due_at = None
            replied_ids.append(pid)

            reply_msg_id = (
                str(reply_info.get("message_id") or f"reply:{thread_id}")
                if isinstance(reply_info, dict)
                else f"reply:{thread_id}"
            )
            reply_text = (
                f"{reply_info.get('subject', '')}\n{reply_info.get('snippet', '')}".strip()
                if isinstance(reply_info, dict)
                else ""
            )
            try:
                if dossier_trigger is not None:
                    did = dossier_trigger(pid, reply_msg_id=reply_msg_id, reply_text=reply_text)
                    if did is not None:
                        dossiers_created.append(int(did))
                else:
                    try:
                        asyncio.get_running_loop()
                        log.warning(
                            "Skipping inline asyncio.run for lab dossier on active loop (prof %s); "
                            "use run_professor_followup_sweep_async instead.",
                            pid,
                        )
                    except RuntimeError:
                        did = asyncio.run(
                            _trigger_lab_dossier_on_reply(
                                pid, reply_msg_id=reply_msg_id, reply_text=reply_text
                            )
                        )
                        if did is not None:
                            dossiers_created.append(int(did))
            except Exception as exc:
                log.warning("Auto lab dossier trigger failed for prof %s: %s", pid, exc)
            continue

        try:
            check_email_cooldown(email, agent_type="followup_email", now=ts_now)
            check_daily_cap("followup_email", action_type="followup_email", now=ts_now)
        except GuardViolationError as exc:
            skipped.append({"professor_id": pid, "reason": exc.code, "detail": exc.message})
            continue

        paper = item.get("paper")
        subject = f"Following up: research internship ({item.get('institution') or 'your group'})"
        body = _build_followup_body(item["name"], paper["title"] if paper else None)
        payload: dict[str, Any] = {
            "professor_id": pid,
            "professor_name": item["name"],
            "institution": item.get("institution"),
            "to": email,
            "subject": subject,
            "body": body,
            "thread_id": thread_id,
            "grounded_sources": [paper] if paper else [],
            "word_count": len(body.split()),
        }
        approval = approval_service.request_approval(
            action_type="followup_email",
            payload=payload,
            summary=f"Follow-up email to {item['name']} ({email})",
            recipient=email,
            agent_type="followup_email",
            priority="normal",
            model_used="deterministic:followup_template",
        )
        with session_scope() as session:
            prof = session.get(ProfessorContact, pid)
            if prof is not None:
                prof.followup_due_at = None
        staged.append({
            "professor_id": pid,
            "approval_id": approval.get("id"),
            "email": email,
            "thread_id": thread_id,
        })

    return {
        "ok": True,
        "checked": len(candidates),
        "replied_skipped": replied_ids,
        "dossiers_created": dossiers_created,
        "staged_followups": staged,
        "skipped": skipped,
        "errors": errors,
    }


async def run_professor_followup_sweep_async(
    *,
    now: datetime | None = None,
    reply_checker: Any | None = None,
) -> dict[str, Any]:
    """Async-safe entry point for FastAPI/async callers that awaits lab-meeting dossier creation."""
    pending_dossiers: list[tuple[int, str, str]] = []

    def _capture_trigger(pid: int, *, reply_msg_id: str, reply_text: str) -> None:
        pending_dossiers.append((pid, reply_msg_id, reply_text))
        return None

    res = run_professor_followup_sweep(
        now=now,
        reply_checker=reply_checker,
        dossier_trigger=_capture_trigger,
    )
    created: list[int] = []
    for pid, reply_msg_id, reply_text in pending_dossiers:
        try:
            did = await _trigger_lab_dossier_on_reply(
                pid, reply_msg_id=reply_msg_id, reply_text=reply_text
            )
            if did is not None:
                created.append(int(did))
        except Exception:
            pass
    res["dossiers_created"] = created
    return res


def scheduled_job_discovery_and_score() -> dict[str, Any]:
    """Daily Job Discovery & Score (stage-only: never submits applications)."""
    import asyncio

    from backend.agents.job_hunter.discovery import discover_jobs
    from backend.agents.job_hunter.scorer import score_and_stage_opportunities

    disc = asyncio.run(discover_jobs())
    score = asyncio.run(score_and_stage_opportunities(limit=10))
    return {"ok": True, "stage_only": True, "discovery": disc, "scoring": score}


def scheduled_professor_discovery_and_draft() -> dict[str, Any]:
    """Weekly Professor Discovery & Grounded Drafts (stage-only: never sends emails)."""
    import asyncio

    from backend.agents.prof_outreach.discovery import discover_professors

    disc = asyncio.run(discover_professors(max_per_topic=10))
    return {"ok": True, "stage_only": True, "discovery": disc}


def scheduled_gmail_app_tracker() -> dict[str, Any]:
    """Twice-daily read-only Gmail application status tracker."""
    import asyncio

    from backend.agents.job_hunter.gmail_tracker import track_gmail_applications

    return asyncio.run(track_gmail_applications(max_results=25))


async def run_daily_arxiv_preprint_radar_async(
    *,
    lookback_hours: int | None = None,
    min_radar_score: int | None = None,
    max_pdfs: int | None = None,
    push_telegram: bool = True,
) -> dict[str, Any]:
    """Daily arXiv Preprint Radar scan -> score -> index top PDFs -> 5-bullet briefing.

    Never auto-sends emails or creates approvals automatically.
    """
    from backend.agents.arxiv_radar.briefing import generate_morning_briefing, score_preprints
    from backend.agents.arxiv_radar.rag_index import download_preprint_pdf, index_preprint_pdf
    from backend.agents.arxiv_radar.watcher import fetch_recent_preprints, load_radar_config
    from backend.database.models import ArxivPreprint

    cfg = load_radar_config()
    eff_min_score = int(min_radar_score if min_radar_score is not None else cfg["min_radar_score"])
    eff_max_pdfs = int(max_pdfs if max_pdfs is not None else cfg["max_pdfs_to_index"])

    fetch_res = await fetch_recent_preprints(lookback_hours=lookback_hours)
    preprint_ids: list[int] = list(fetch_res.get("preprint_ids") or [])
    score_res = await score_preprints(preprint_ids) if preprint_ids else {"ok": True, "scored_count": 0}

    # Index top-scoring PDFs up to eff_max_pdfs.
    indexed_ids: list[int] = []
    index_errors: list[dict[str, Any]] = []
    if preprint_ids:
        with session_scope() as session:
            candidates = session.execute(
                select(ArxivPreprint)
                .where(
                    ArxivPreprint.id.in_(preprint_ids),
                    ArxivPreprint.relevance_score >= eff_min_score,
                    ArxivPreprint.indexed_at.is_(None),
                )
                .order_by(ArxivPreprint.relevance_score.desc())
                .limit(eff_max_pdfs)
            ).scalars().all()
            to_index = [(c.id, c.arxiv_id, c.pdf_url) for c in candidates if c.pdf_url]

        for pid, aid, pdf_url in to_index:
            try:
                pdf_path = await download_preprint_pdf(pdf_url, aid)
                index_preprint_pdf(pid, pdf_path)
                indexed_ids.append(pid)
            except Exception as exc:
                index_errors.append({"preprint_id": pid, "arxiv_id": aid, "error": str(exc)})

    briefing_res = await generate_morning_briefing(
        preprint_ids=preprint_ids or None,
        push_telegram=push_telegram,
    )
    return {
        "ok": True,
        "stage_only": True,
        "fetch": fetch_res,
        "scoring": score_res,
        "indexed_ids": indexed_ids,
        "index_errors": index_errors,
        "briefing": briefing_res.get("briefing"),
        "telegram": briefing_res.get("telegram"),
    }


def run_daily_arxiv_preprint_radar() -> dict[str, Any]:
    """Synchronous APScheduler wrapper for `daily_arxiv_preprint_radar`."""
    import asyncio

    return asyncio.run(run_daily_arxiv_preprint_radar_async(push_telegram=True))


def weekly_skill_evolution_review() -> dict[str, Any]:
    """Weekly SKILL.md self-evolution review (stage-only: never auto-applies).

    Evaluates ONLY the 2 outcome-driven skills (`professor-outreach` and
    `job-hunter-auto-apply`). `approval-center-ops` is manual-only.
    """
    import asyncio

    from backend.hermes_core.skill_evolver import AUTO_EVOLVABLE_SKILLS, propose_skill_update

    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for skill_name in AUTO_EVOLVABLE_SKILLS:
        try:
            res = asyncio.run(propose_skill_update(skill_name))
            results.append({"skill_name": skill_name, "status": res.get("status"), "approval_id": res.get("approval_id")})
        except Exception as exc:
            errors.append({"skill_name": skill_name, "error": str(exc)})
    return {"ok": True, "stage_only": True, "results": results, "errors": errors}


def register_all() -> None:
    """Register all deterministic workflows with the Aevrit Flow scheduler."""
    from backend.automation.scheduler import register_workflow
    from backend.integrations.calendar.service import prepare_internship_deadline_drafts
    register_workflow("prepare_internship_calendar_drafts", prepare_internship_deadline_drafts)
    register_workflow("check_important_emails", check_important_emails)
    register_workflow("discover_opportunities", discover_opportunities)
    register_workflow("morning_briefing", morning_briefing)
    register_workflow("check_deadlines", check_deadlines)
    register_workflow("prepare_follow_up_drafts", prepare_follow_up_drafts)
    register_workflow("daily_productivity_summary", daily_productivity_summary)
    register_workflow("weekly_career_report", weekly_career_report)
    # Phase 5 JARVIS-Hermes workflows (all write-capable workflows are stage-only)
    register_workflow("daily_job_discovery_and_score", scheduled_job_discovery_and_score)
    register_workflow("weekly_professor_discovery_and_draft", scheduled_professor_discovery_and_draft)
    register_workflow("twice_daily_gmail_app_tracker", scheduled_gmail_app_tracker)
    register_workflow("daily_professor_followup_sweep", run_professor_followup_sweep)
    # Phase 6B Daily arXiv Preprint Radar (stage-only / read-only briefing)
    register_workflow("daily_arxiv_preprint_radar", run_daily_arxiv_preprint_radar)
    # Phase 6E Weekly SKILL.md evolution review (stage-only, outcome-driven skills only)
    register_workflow("weekly_skill_evolution_review", weekly_skill_evolution_review)


def _safe_inbox_summary() -> dict[str, Any]:
    from backend.integrations.gmail import service as gmail
    return gmail.summarize_inbox(max_results=10)


def _upcoming_deadlines(days: int) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=days)
    with session_scope() as session:
        rows = session.execute(
            select(Opportunity).where(
                Opportunity.deadline.is_not(None),
                Opportunity.deadline <= horizon,
                Opportunity.deadline >= now,
            ).order_by(Opportunity.deadline.asc())
        ).scalars().all()
        return [{
            "id": o.id,
            "title": o.title,
            "company": o.company,
            "deadline": o.deadline.isoformat() if o.deadline else None,
        } for o in rows]
