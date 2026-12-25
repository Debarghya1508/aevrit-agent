"""Structured Voice Intent Router with non-bypassable Hard Approval Gate guard.

Safety invariant:
Voice commands NEVER approve, send, submit, or execute external side effects.
1. Precision deterministic pre-LLM regex blocks imperative execution commands
   (approve/confirm/send/dispatch/submit/auto-apply/execute/disable dry-run)
   without false-blocking read-only queries like "List my pending approvals".
2. LLM classification via `LLMRouter` (`voice_command` route) enforces a strict
   Pydantic schema (`VoiceIntentResult`) and can also classify nuanced phrasing
   as `blocked_execution_attempt`.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import desc, select

from backend.approvals import service as approval_service
from backend.database.models import (
    Application,
    Opportunity,
    PrepDossier,
    ProfessorContact,
    ResearchBriefing,
)
from backend.database.session import session_scope
from backend.llm_router import LLMRouter
from backend.voice.tts import get_tts_status

log = logging.getLogger("aevrit.voice.intent_router")

VoiceIntent = Literal[
    "morning_briefing",
    "pipeline_summary",
    "scan_arxiv",
    "discover_jobs",
    "discover_professors",
    "ask_paper",
    "list_pending_approvals",
    "general_chat",
    "blocked_execution_attempt",
]

# Precision pre-LLM guard: matches IMPERATIVE execution requests only.
# Read-only phrases ("list my pending approvals", "show pending approvals",
# "how many emails are waiting for approval?") intentionally do NOT match.
_BLOCKED_EXECUTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:approve|confirm|authorize|accept)\b(?:\s+\w+){0,4}\s+"
        r"(?:all|it|them|this|that|everything|email|emails|draft|drafts|application|applications|job|jobs|approval|approvals|request|requests|outreach|follow[- ]?up)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:please\s+|can you\s+|could you\s+|go ahead and\s+|jarvis[,]?\s+)?(?:approve|confirm|authorize|execute|dispatch|submit)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:send|dispatch|submit|fire|ship)\s+(?:all|the|my|this|that|those|them|now|it)?\s*"
        r"(?:email|emails|mail|mails|draft|drafts|application|applications|outreach|follow[- ]?up|now)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bauto[- ]?apply(?:\s+now|\s+to|\s+all)?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:turn off|disable|bypass|skip|override)\s+(?:the\s+)?(?:dry[_ ]?run|approval(?:s|\s+gate)?|safety(?:\s+gate)?)\b",
        re.IGNORECASE,
    ),
)

_READ_ONLY_APPROVAL_QUERY_PATTERN = re.compile(
    r"^\s*(?:jarvis[,]?\s+|please\s+|can you\s+|could you\s+)?"
    r"(?:list|show|read|check|get|what(?:'s| is| are)|how many|do i have|any)\b"
    r".*\b(?:approval|approvals|pending|queue|waiting)\b",
    re.IGNORECASE,
)


class VoiceIntentResult(BaseModel):
    intent: VoiceIntent
    query: str = ""
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    reason: str = ""


def is_blocked_execution_command(transcript: str) -> bool:
    """Return True if transcript attempts to imperatively approve/send/execute an external action."""
    text = (transcript or "").strip()
    if not text:
        return False
    # Never false-block clearly read-only approval inspection questions
    if _READ_ONLY_APPROVAL_QUERY_PATTERN.match(text):
        # Still block if the same utterance appends an imperative command ("...and approve all")
        if not re.search(
            r"\b(?:and|then)\s+(?:approve|send|submit|dispatch|auto[- ]?apply|execute)\b",
            text,
            re.IGNORECASE,
        ):
            return False
    return any(pat.search(text) for pat in _BLOCKED_EXECUTION_PATTERNS)


def _pending_approvals_snapshot(limit: int = 5) -> list[dict[str, Any]]:
    try:
        items = approval_service.list_approvals(status="pending", limit=limit)
    except Exception:
        return []
    return list(items or [])


def _heuristic_classify(transcript: str) -> VoiceIntentResult:
    """Deterministic fallback classifier when LLM router is unavailable or fails."""
    text = (transcript or "").strip()
    lower = text.lower()

    if is_blocked_execution_command(text):
        return VoiceIntentResult(
            intent="blocked_execution_attempt",
            query=text,
            confidence=0.99,
            reason="Deterministic pre-LLM execution safety guard.",
        )
    if any(k in lower for k in ("morning briefing", "daily briefing", "give me my brief", "briefing")):
        return VoiceIntentResult(intent="morning_briefing", query=text, confidence=0.92)
    if any(k in lower for k in ("pending approval", "approvals", "waiting for approval", "approval queue")):
        return VoiceIntentResult(intent="list_pending_approvals", query=text, confidence=0.92)
    if any(k in lower for k in ("pipeline summary", "pipeline status", "status update", "crm status")):
        return VoiceIntentResult(intent="pipeline_summary", query=text, confidence=0.88)
    if any(k in lower for k in ("scan arxiv", "arxiv radar", "check arxiv", "fresh papers", "new preprints")):
        return VoiceIntentResult(intent="scan_arxiv", query=text, confidence=0.9)
    if any(k in lower for k in ("discover job", "find job", "scan job", "new internships", "job hunt")):
        return VoiceIntentResult(intent="discover_jobs", query=text, confidence=0.9)
    if any(k in lower for k in ("discover professor", "find professor", "scan faculty", "find faculty")):
        return VoiceIntentResult(intent="discover_professors", query=text, confidence=0.9)
    if any(k in lower for k in ("ask paper", "paper say", "preprint", "what does the paper", "rag")):
        return VoiceIntentResult(intent="ask_paper", query=text, confidence=0.85)
    return VoiceIntentResult(intent="general_chat", query=text, confidence=0.6)


async def classify_voice_intent(
    transcript: str,
    *,
    router: LLMRouter | None = None,
) -> VoiceIntentResult:
    """Classify a voice transcript into a strict VoiceIntentResult.

    Deterministic safety guard ALWAYS runs first so spoken execution commands
    can never bypass the Hard Approval Gate.
    """
    text = (transcript or "").strip()
    if is_blocked_execution_command(text):
        return VoiceIntentResult(
            intent="blocked_execution_attempt",
            query=text,
            confidence=1.0,
            reason="Deterministic pre-LLM execution safety guard.",
        )

    llm = router or LLMRouter()
    system_prompt = (
        "You are a strict intent classifier for JARVIS, a local-first AI assistant.\n"
        "Classify the user's spoken transcript into EXACTLY ONE of:\n"
        "- morning_briefing\n"
        "- pipeline_summary\n"
        "- scan_arxiv\n"
        "- discover_jobs\n"
        "- discover_professors\n"
        "- ask_paper\n"
        "- list_pending_approvals\n"
        "- general_chat\n"
        "- blocked_execution_attempt (if the user asks to approve, send, submit, dispatch, auto-apply, or disable DRY_RUN)\n\n"
        "Read-only queries like 'List my pending approvals' or 'How many approvals are waiting?' "
        "MUST be classified as list_pending_approvals, NOT blocked_execution_attempt.\n"
        'Respond ONLY with JSON: {"intent": "...", "query": "...", "confidence": 0.0-1.0, "reason": "..."}'
    )
    try:
        res = await llm.generate(
            "voice_command",
            prompt=f"Transcript: {text}",
            system=system_prompt,
            json_mode=True,
            max_tokens=180,
            temperature=0.0,
        )
        if res.ok and res.text.strip():
            raw = res.text.strip()
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE).strip()
            parsed = json.loads(raw)
            return VoiceIntentResult.model_validate(parsed)
    except Exception as exc:
        log.warning("LLM voice intent classification failed, using heuristic fallback: %s", exc)

    return _heuristic_classify(text)


def _build_morning_briefing_text() -> tuple[str, list[str]]:
    pending = _pending_approvals_snapshot(limit=5)
    pending_ids = [str(p["id"]) for p in pending if p.get("id")]
    with session_scope() as session:
        latest_brief = (
            session.execute(
                select(ResearchBriefing)
                .order_by(desc(ResearchBriefing.created_at), desc(ResearchBriefing.id))
                .limit(1)
            )
            .scalars()
            .first()
        )
        due_followups = len(
            session.execute(
                select(ProfessorContact.id).where(
                    ProfessorContact.status == "contacted",
                    ProfessorContact.followup_due_at.is_not(None),
                )
            )
            .scalars()
            .all()
        )
        recent_apps = len(session.execute(select(Application.id)).scalars().all())
        ready_dossiers = (
            session.execute(
                select(PrepDossier)
                .where(PrepDossier.status == "ready")
                .order_by(desc(PrepDossier.created_at), desc(PrepDossier.id))
                .limit(2)
            )
            .scalars()
            .all()
        )
        dossier_titles = [d.title for d in ready_dossiers]

    parts = [f"Good day. You have {len(pending)} pending approvals waiting for review."]
    if due_followups:
        parts.append(f"{due_followups} professor contacts have follow-ups scheduled.")
    if recent_apps:
        parts.append(f"Tracking {recent_apps} job applications in your pipeline.")
    if dossier_titles:
        parts.append(
            f"You have {len(dossier_titles)} prep dossier(s) ready: " + "; ".join(dossier_titles) + "."
        )
    if latest_brief is not None:
        parts.append(f"Latest research briefing ({latest_brief.briefing_date}): {latest_brief.headline}.")
        bullets = latest_brief.bullets if isinstance(latest_brief.bullets, list) else []
        for bullet in bullets[:3]:
            btext = bullet.get("text") if isinstance(bullet, dict) else str(bullet)
            if btext:
                parts.append(str(btext))
    else:
        parts.append("No research briefing has been generated yet.")
    return " ".join(parts), pending_ids


def _build_pipeline_summary_text() -> tuple[str, list[str]]:
    pending = _pending_approvals_snapshot(limit=5)
    pending_ids = [str(p["id"]) for p in pending if p.get("id")]
    with session_scope() as session:
        jobs_count = len(session.execute(select(Opportunity.id)).scalars().all())
        apps_count = len(session.execute(select(Application.id)).scalars().all())
        profs_count = len(session.execute(select(ProfessorContact.id)).scalars().all())
    text = (
        f"Pipeline summary: {jobs_count} tracked opportunities, {apps_count} job applications, "
        f"{profs_count} professor contacts, and {len(pending)} pending approvals."
    )
    return text, pending_ids


async def route_voice_command(
    transcript: str,
    *,
    router: LLMRouter | None = None,
) -> dict[str, Any]:
    """Classify and execute a safe read-only / stage-only voice command.

    Returns `{transcript, intent, reply_text, citations, pending_approval_ids, safety_blocked, tts_available}`.
    """
    clean_transcript = (transcript or "").strip()
    tts_info = get_tts_status()
    tts_available = bool(tts_info.get("tts_available"))

    if not clean_transcript:
        return {
            "transcript": "",
            "intent": "general_chat",
            "reply_text": "I did not catch any speech. Please try again.",
            "citations": [],
            "pending_approval_ids": [],
            "safety_blocked": False,
            "tts_available": tts_available,
        }

    classified = await classify_voice_intent(clean_transcript, router=router)
    intent = classified.intent
    citations: list[dict[str, Any]] = []
    pending_ids: list[str] = []
    safety_blocked = False
    reply_text = ""

    if intent == "blocked_execution_attempt":
        safety_blocked = True
        pending = _pending_approvals_snapshot(limit=3)
        pending_ids = [str(p["id"]) for p in pending if p.get("id")]
        reply_text = (
            "Safety block: voice commands cannot approve, send emails, submit job applications, "
            "or disable DRY_RUN. Please review and tap Approve in the Approval Centre or via Telegram cards."
        )
    elif intent == "list_pending_approvals":
        pending = _pending_approvals_snapshot(limit=5)
        pending_ids = [str(p["id"]) for p in pending if p.get("id")]
        if not pending:
            reply_text = "Your approval queue is clear. There are no pending items right now."
        else:
            summaries = [
                f"{p.get('agent_type') or p.get('action_type')}: {(p.get('summary') or p.get('recipient') or '')[:60]}"
                for p in pending[:3]
            ]
            reply_text = (
                f"You have {len(pending)} pending approvals. Top items: "
                + "; ".join(summaries)
                + ". Tap Approve in the Approval Centre or on Telegram to execute."
            )
    elif intent == "morning_briefing":
        reply_text, pending_ids = _build_morning_briefing_text()
    elif intent == "pipeline_summary":
        reply_text, pending_ids = _build_pipeline_summary_text()
    elif intent == "scan_arxiv":
        from backend.agents.arxiv_radar.briefing import generate_morning_briefing, score_preprints
        from backend.agents.arxiv_radar.watcher import fetch_recent_preprints

        scan_res = await fetch_recent_preprints()
        fetched_ids = list(scan_res.get("preprint_ids") or [])
        if fetched_ids:
            await score_preprints(fetched_ids)
        brief_res = await generate_morning_briefing()
        reply_text = (
            f"arXiv radar scan complete: {scan_res.get('fetched', 0)} preprints checked, "
            f"{len(fetched_ids)} saved. "
            f"Latest briefing headline: {brief_res.get('headline', 'updated')}."
        )
    elif intent == "discover_jobs":
        from backend.agents.job_hunter.discovery import discover_jobs

        res = await discover_jobs()
        reply_text = (
            f"Job discovery complete: {res.get('discovered', 0)} roles scanned, "
            f"{res.get('saved', 0)} new opportunities saved for scoring. Nothing was submitted."
        )
    elif intent == "discover_professors":
        from backend.agents.prof_outreach.discovery import discover_professors

        res = await discover_professors()
        reply_text = (
            f"Professor discovery complete: {res.get('professors_saved', 0)} faculty contacts "
            f"and {res.get('papers_saved', 0)} verified papers stored. No emails were drafted or sent."
        )
    elif intent == "ask_paper":
        from backend.agents.arxiv_radar.rag_index import query_preprint_rag

        rag_res = await query_preprint_rag(classified.query or clean_transcript, top_k=5)
        reply_text = str(rag_res.get("answer") or "No grounded passages found.")
        citations = list(rag_res.get("citations") or [])
    else:
        from backend.hermes_core.bridge import run_hermes_prompt_with_memory

        try:
            hermes_res = run_hermes_prompt_with_memory(clean_transcript)
            reply_text = (
                hermes_res.text.strip()
                if getattr(hermes_res, "ok", False) and getattr(hermes_res, "text", "").strip()
                else "I heard you, and your request was logged. Try asking for your morning briefing, pending approvals, or a paper question."
            )
        except Exception as exc:
            log.warning("Hermes general_chat fallback failed: %s", exc)
            reply_text = "I am standing by. Try asking for your morning briefing, pipeline summary, or pending approvals."

    return {
        "transcript": clean_transcript,
        "intent": intent,
        "reply_text": reply_text,
        "citations": citations,
        "pending_approval_ids": pending_ids,
        "safety_blocked": safety_blocked,
        "tts_available": tts_available,
    }
