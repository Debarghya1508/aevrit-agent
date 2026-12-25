"""AEVRIT FastAPI backend — Aevrit Studio API server (loopback only)."""
from contextlib import asynccontextmanager
from typing import Any
import secrets
import time
import hashlib
import json

from fastapi import FastAPI, HTTPException, Request, Response, Cookie, Header, Depends, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from backend.approvals import service as approvals
from backend.approvals.executor import assert_executable_approval
from backend.approvals.guards import GuardViolationError
from backend.approvals.service import ApprovalConflictError, ApprovalError
from backend.core.configuration import get_settings
from backend.core import runtime_config as runtime_config_svc
from backend.database.session import init_db, session_scope
from backend.database.models import Approval
from backend.integrations.gmail import auth as gmail_auth
from backend.integrations.gmail import service as gmail
from backend.integrations.calendar import auth as calendar_auth
from backend.integrations.calendar import service as calendar_service
from backend.career import discovery as career_discovery
from backend.career import applications as career_applications
from backend.career import profile as career_profile
from backend.career import ranking as career_ranking
from backend.database.models import Opportunity, OpportunityScore, UserPreference, SkillRecord, ConnectDraft, ConnectHistory, ConnectCalendar
from backend.documents import resume_generator
from backend.documents import cover_letter_generator
from backend.automation import scheduler as flow_scheduler
from backend.automation import workflows as flow_workflows
from backend.integrations.connect import social as social_connect
from backend.memory import store as memory_store
from backend.skills import manager as skills_manager
from backend.knowledge import ingest as kb_ingest, retriever as kb_retriever, rag as kb_rag
from backend.agents import registry as agent_registry, coordinator as agent_coordinator
from backend.tasks import planner as task_planner
from backend.browser_intel import service as browser_intel
from backend.notifications import proactive as proactive_svc
from backend.routing import capabilities as model_capabilities, router as model_router
from backend.research import engine as deep_research
from backend.forge import builder as forge_builder
from backend.vault import policy as vault_policy
from backend.cognition import planner as cognition_planner, validator as cognition_validator

SETTINGS = get_settings()

# Human approval token store - for pending approvals awaiting human review
# Maps approval_id -> human_confirmation_token (valid for 10 minutes)
PENDING_HUMAN_CONFIRMATIONS: dict[str, dict] = {}
MAX_HUMAN_CONFIRMATION_AGE = 10 * 60  # 10 minutes

# Authenticated approval sessions - HttpOnly cookies
# Maps session_token -> {account_email, created_at, approvals: [approval_ids]}
HUMAN_AUTH_SESSIONS: dict[str, dict] = {}
SESSION_TTL_SECONDS = 30 * 60


def _cleanup_human_sessions() -> None:
    now = time.time()
    expired_sessions = [k for k, v in HUMAN_AUTH_SESSIONS.items() if now - v["created_at"] > SESSION_TTL_SECONDS]
    for k in expired_sessions:
        HUMAN_AUTH_SESSIONS.pop(k, None)
    expired_confirmations = [k for k, v in PENDING_HUMAN_CONFIRMATIONS.items() if now - v["created_at"] > MAX_HUMAN_CONFIRMATION_AGE]
    for k in expired_confirmations:
        PENDING_HUMAN_CONFIRMATIONS.pop(k, None)


def _resolve_gmail_account() -> str | None:
    """Server-side Gmail account resolution - cannot be spoofed by client."""
    try:
        status = gmail.connection_status()
        if status.get("connected") and status.get("email"):
            return status["email"]
    except Exception:
        pass
    return None


def _generate_approval_confirmation(approval_id: str) -> str:
    """Generate a one-time token for human confirmation of a specific approval."""
    token = secrets.token_urlsafe(32)
    PENDING_HUMAN_CONFIRMATIONS[token] = {
        "approval_id": approval_id,
        "created_at": time.time(),
        "account_email": _resolve_gmail_account(),  # Server-resolved
    }
    return token


def _verify_human_confirmation(token: str) -> dict | None:
    """Verify and consume a human confirmation token.
    
    Returns the confirmation dict if valid, None otherwise.
    Token is single-use (removed after successful verification).
    """
    if not token:
        return None
    _cleanup_human_sessions()
    
    confirmation = PENDING_HUMAN_CONFIRMATIONS.pop(token, None)
    if confirmation is None:
        return None
    if time.time() - confirmation["created_at"] > MAX_HUMAN_CONFIRMATION_AGE:
        return None
    
    return confirmation


def _create_human_auth_session(account_email: str) -> str:
    """Create a session for a human who has authenticated via the browser.
    
    This local session is not independent proof of human presence.
    """
    _cleanup_human_sessions()
    token = secrets.token_urlsafe(32)
    HUMAN_AUTH_SESSIONS[token] = {
        "created_at": time.time(),
        "account_email": account_email,
    }
    return token


def _verify_human_auth_session(session_token: str | None) -> dict | None:
    """Verify a human authentication session.
    
    Returns session dict if valid, None otherwise.
    """
    if not session_token:
        return None
    _cleanup_human_sessions()
    
    session = HUMAN_AUTH_SESSIONS.get(session_token)
    if not session:
        return None
    if time.time() - session["created_at"] > SESSION_TTL_SECONDS:
        HUMAN_AUTH_SESSIONS.pop(session_token, None)
        return None
    
    return session


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    agent_svc.recover_interrupted_runs()
    task_planner.recover_interrupted_plans()
    agent_coordinator.recover_interrupted_missions()
    approvals.expire_stale()
    skills_manager.ensure_default_skills()
    flow_workflows.register_all()
    flow_scheduler.start_scheduler()
    yield
    flow_scheduler.stop_scheduler()


app = FastAPI(title="AEVRIT", version=SETTINGS.app_version, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[SETTINGS.frontend_url],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "app": SETTINGS.app_name, "version": SETTINGS.app_version}


@app.get("/api/integrations")
def integrations() -> dict[str, Any]:
    return {
        "gmail": gmail.connection_status(),
        "calendar": calendar_service.connection_status(),
        "linkedin": social_connect.linkedin_connection_status(),
    }


# ---------------------------------------------------------------------------
# Gmail OAuth flow (browser-based, local callback server)
# ---------------------------------------------------------------------------

@app.post("/api/gmail/auth/start")
def gmail_auth_start() -> dict[str, Any]:
    """Return the Google consent URL. The user opens it in their browser."""
    try:
        url, state = gmail_auth.build_authorization_url()
        return {"authorization_url": url, "state": state}
    except gmail_auth.GmailAuthError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/gmail/auth/status")
def gmail_auth_status() -> dict[str, Any]:
    return gmail.connection_status()


@app.delete("/api/gmail/auth")
def gmail_disconnect() -> dict[str, Any]:
    return {"revoked": gmail_auth.revoke_and_forget()}


# ---------------------------------------------------------------------------
# Google Calendar (minimum-scope OAuth, events, reminders, editable drafts)
# ---------------------------------------------------------------------------

CALENDAR_OAUTH_STATES: set[str] = set()


class CalendarAuthStartIn(BaseModel):
    include_write_scope: bool = False


class CalendarCallbackIn(BaseModel):
    code: str
    state: str


class CalendarDraftIn(BaseModel):
    title: str
    event_date: str
    start_time: str = "10:00"
    end_time: str = "11:00"
    timezone: str = "Asia/Kolkata"
    notes: str | None = None
    source_type: str = "manual"
    source_ref: str | None = None


class CalendarDraftUpdate(BaseModel):
    title: str | None = None
    event_date: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    timezone: str | None = None
    notes: str | None = None


class CalendarSuggestIn(BaseModel):
    source_type: str  # opportunity | email
    source_id: str
    timezone: str = "Asia/Kolkata"


@app.get("/api/calendar/auth/status")
def calendar_auth_status() -> dict[str, Any]:
    return calendar_service.connection_status()


@app.post("/api/calendar/auth/start")
def calendar_auth_start(req: CalendarAuthStartIn | None = None) -> dict[str, Any]:
    try:
        url, state = calendar_auth.build_authorization_url(
            include_write_scope=bool(req and req.include_write_scope)
        )
        CALENDAR_OAUTH_STATES.add(state)
        return {"authorization_url": url, "state": state}
    except calendar_auth.CalendarAuthError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/calendar/auth/callback")
def calendar_auth_callback(req: CalendarCallbackIn) -> dict[str, Any]:
    if req.state not in CALENDAR_OAUTH_STATES:
        raise HTTPException(status_code=400, detail="Invalid or expired Calendar OAuth state")
    CALENDAR_OAUTH_STATES.discard(req.state)
    try:
        return calendar_auth.exchange_code(req.code, req.state)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Calendar OAuth exchange failed: {e}")


@app.delete("/api/calendar/auth")
def calendar_disconnect() -> dict[str, Any]:
    return {"revoked": calendar_auth.revoke_and_forget()}


@app.get("/api/calendar/events")
def calendar_events(days: int = 14, timezone: str = "Asia/Kolkata") -> dict[str, Any]:
    try:
        return calendar_service.list_upcoming_events(days=days, timezone_name=timezone)
    except calendar_service.CalendarNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/calendar/reminders")
def calendar_reminders(days: int = 14, timezone: str = "Asia/Kolkata") -> dict[str, Any]:
    try:
        return calendar_service.get_reminders(days=days, timezone_name=timezone)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/calendar/drafts")
def calendar_drafts_list() -> dict[str, Any]:
    return {"drafts": calendar_service.draft_list(), "writes_enabled": calendar_service.calendar_writes_enabled()}


@app.post("/api/calendar/drafts")
def calendar_drafts_create(req: CalendarDraftIn) -> dict[str, Any]:
    try:
        return calendar_service.draft_create(
            req.title, req.event_date, req.start_time, req.end_time,
            req.timezone, req.notes, req.source_type, req.source_ref,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/calendar/drafts/suggest")
def calendar_drafts_suggest(req: CalendarSuggestIn) -> dict[str, Any]:
    try:
        return calendar_service.suggest_event_draft(req.source_type, req.source_id, req.timezone)
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.patch("/api/calendar/drafts/{draft_id}")
def calendar_drafts_update(draft_id: int, req: CalendarDraftUpdate) -> dict[str, Any]:
    try:
        res = calendar_service.draft_update(draft_id, **req.model_dump(exclude_unset=True))
        if res is None:
            raise HTTPException(status_code=404, detail="Calendar draft not found")
        return res
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/calendar/drafts/{draft_id}")
def calendar_drafts_delete(draft_id: int) -> dict[str, Any]:
    if not calendar_service.draft_delete(draft_id):
        raise HTTPException(status_code=404, detail="Calendar draft not found")
    return {"deleted": True}


@app.get("/api/calendar/drafts/{draft_id}/ics")
def calendar_drafts_ics(draft_id: int):
    try:
        filename, ics = calendar_service.draft_export_ics(draft_id)
        return Response(
            content=ics,
            media_type="text/calendar; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ---------------------------------------------------------------------------
# Gmail read APIs (Studio Smart Inbox)
#
# PRIVACY BOUNDARY NOTE: These endpoints serve the human's own Studio UI over
# loopback — the human reading their own inbox locally is NOT a cloud-exposure
# path, so no synthetic filtering is applied here (filtering here would break
# the Smart Inbox requirement while adding no privacy).
#
# The MODEL path is protected separately and strictly: every Gmail MCP tool
# result passes through backend.core.privacy.filter_tool_result inside
# call_tool() (see mcp_servers + backend/integrations/gmail/tools.py) BEFORE it
# can reach Hermes → Gemini. With allow_cloud_processing=False (default),
# PRIVATE tools (list/search/summary/classify/deadlines/drafts/message/thread/
# prepare_reply) return synthetic fixtures and RESTRICTED tools (attachments)
# are blocked entirely. This was verified with synthetic canaries.
# ---------------------------------------------------------------------------

@app.get("/api/gmail/messages")
def gmail_messages(query: str = "", max_results: int = 25, page_token: str | None = None,
                   label: str | None = None) -> dict[str, Any]:
    """Paginated message list with filters. Supports: is:unread, is:important, etc."""
    try:
        messages, next_token = gmail.list_messages(query=query, max_results=max_results, page_token=page_token, label=label)
        return {"messages": [gmail.serialize_message(m) for m in messages], "next_page_token": next_token}
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))
    except gmail.GmailPartialFetchError as e:
        if not e.messages:
            raise HTTPException(status_code=502, detail="Gmail message details could not be retrieved. Please retry.")
        return {"messages": [gmail.serialize_message(m) for m in e.messages],
                "next_page_token": e.next_page_token, "partial": True,
                "failed_count": e.failed_count}
    except Exception as e:
        msg = str(e)
        if "rateLimitExceeded" in msg or "Quota exceeded" in msg or "429" in msg:
            raise HTTPException(status_code=429, detail="Gmail API rate limit reached. Please wait a few seconds and retry.")
        raise HTTPException(status_code=502, detail=f"Gmail request failed: {msg}")


@app.get("/api/gmail/threads/{thread_id}")
def gmail_thread(thread_id: str) -> dict[str, Any]:
    """Full thread view for conversation threading."""
    try:
        return {"messages": gmail.get_thread(thread_id, include_body=True)}
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/gmail/messages/{message_id}")
def gmail_message(message_id: str) -> dict[str, Any]:
    try:
        return gmail.get_message(message_id)
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))


@app.get("/api/gmail/summary")
def gmail_summary(max_results: int = 10) -> dict[str, Any]:
    try:
        return gmail.summarize_inbox(max_results)
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))


@app.get("/api/gmail/deadlines")
def gmail_deadlines() -> dict[str, Any]:
    try:
        return {"deadlines": gmail.extract_deadlines()}
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))
    except gmail.GmailPartialFetchError as e:
        if not e.messages:
            raise HTTPException(status_code=502, detail="Gmail deadline scan could not retrieve message details. Please retry.")
        return {"deadlines": [], "partial": True, "failed_count": e.failed_count}
    except Exception as e:
        msg = str(e)
        if "rateLimitExceeded" in msg or "Quota exceeded" in msg or "429" in msg:
            raise HTTPException(status_code=429, detail="Gmail API rate limit reached. Please wait a few seconds and retry.")
        raise HTTPException(status_code=502, detail=f"Gmail deadline scan failed: {msg}")


@app.get("/api/gmail/classify")
def gmail_classify(max_results: int = 50) -> dict[str, Any]:
    """Classify recent messages by category (recruiter, interview, deadline, etc.)."""
    try:
        messages, _ = gmail.list_messages(max_results=max_results)
        partial = False
        failed_count = 0
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))
    except gmail.GmailPartialFetchError as e:
        if not e.messages:
            raise HTTPException(status_code=502, detail="Gmail message details could not be retrieved. Please retry.")
        messages = e.messages
        partial = True
        failed_count = e.failed_count
    except Exception as e:
        msg = str(e)
        if "rateLimitExceeded" in msg or "Quota exceeded" in msg or "429" in msg:
            raise HTTPException(status_code=429, detail="Gmail API rate limit reached. Please wait a few seconds and retry.")
        raise HTTPException(status_code=502, detail=f"Gmail classify request failed: {msg}")

    classified = []
    for m in messages:
        cat = gmail.classify(m.from_addr, m.subject, m.snippet)
        classified.append({
            "id": m.id, "thread_id": m.thread_id, "from": m.from_addr,
            "subject": m.subject, "snippet": m.snippet,
            "date": m.internal_date.isoformat() if m.internal_date else None,
            "labels": m.labels, "category": cat
        })
    result: dict[str, Any] = {"classified": classified}
    if partial:
        result["partial"] = True
        result["failed_count"] = failed_count
    return result


class PrepareReplyIn(BaseModel):
    message_id: str


@app.post("/api/gmail/prepare-reply")
def gmail_prepare_reply(req: PrepareReplyIn) -> dict[str, Any]:
    """Prepare a thread-aware reply skeleton (no send)."""
    try:
        return gmail.prepare_reply(req.message_id)
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))


# ---------------------------------------------------------------------------
# Drafts + approval-gated send
# ---------------------------------------------------------------------------

class DraftIn(BaseModel):
    to: str
    subject: str
    body: str


class ApprovalIn(BaseModel):
    to: str
    subject: str
    body: str


class LocalDraftIn(BaseModel):
    to: str
    subject: str
    body: str
    thread_id: str | None = None
    source_message_id: str | None = None


class LocalDraftUpdate(BaseModel):
    to: str | None = None
    subject: str | None = None
    body: str | None = None
    thread_id: str | None = None


@app.post("/api/gmail/drafts")
def gmail_draft(draft: DraftIn) -> dict[str, Any]:
    try:
        return gmail.create_draft(draft.to, draft.subject, draft.body)
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))


@app.get("/api/gmail/drafts")
def gmail_drafts(max_results: int = 25) -> dict[str, Any]:
    try:
        return {"drafts": gmail.list_drafts(max_results)}
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))


# =====================================================================
# Local Drafts (saved in AEVRIT SQLite — NOT Gmail drafts)
# =====================================================================

@app.post("/api/drafts/local")
def local_draft_create(draft: LocalDraftIn) -> dict[str, Any]:
    """Create a local draft saved in AEVRIT SQLite (private, no Gmail API call)."""
    return gmail.local_draft_create(
        draft.to, draft.subject, draft.body, draft.thread_id, draft.source_message_id
    )


@app.get("/api/drafts/local")
def local_draft_list() -> dict[str, Any]:
    return {"drafts": gmail.local_draft_list()}


@app.get("/api/drafts/local/{draft_id}")
def local_draft_get(draft_id: int) -> dict[str, Any]:
    result = gmail.local_draft_get(draft_id)
    if not result:
        raise HTTPException(status_code=404, detail="Local draft not found")
    return result


@app.patch("/api/drafts/local/{draft_id}")
def local_draft_update(draft_id: int, patch: LocalDraftUpdate) -> dict[str, Any]:
    result = gmail.local_draft_update(draft_id, **patch.model_dump(exclude_unset=True))
    if not result:
        raise HTTPException(status_code=404, detail="Local draft not found")
    return result


@app.delete("/api/drafts/local/{draft_id}")
def local_draft_delete(draft_id: int) -> dict[str, Any]:
    deleted = gmail.local_draft_delete(draft_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Local draft not found")
    return {"deleted": True}


@app.post("/api/drafts/local/{draft_id}/push-gmail")
def local_draft_push_gmail(draft_id: int) -> dict[str, Any]:
    """Push a local draft to Gmail as a real Gmail draft (requires OAuth)."""
    result = gmail.local_draft_push_to_gmail(draft_id)
    if not result:
        raise HTTPException(status_code=404, detail="Local draft not found")
    return result


# ---------------------------------------------------------------------------
# Human Authentication for Approval Centre
# 
# THREAT MODEL & DESIGN:
# In a local loopback-only architecture (127.0.0.1 only), we cannot
# achieve a truly robust human authentication boundary because:
#
# 1. Scripts running on the same machine CAN receive HttpOnly cookies
#    via browser automation or curl with cookie jar
# 2. Server-side account resolution prevents spoofing, but doesn't prevent
#    an agent with browser automation from creating sessions
#
# THEREFORE: We implement a "fail closed, manual override" approach:
# - Drafts can be created and saved locally
# - Approval requests require manual browser authentication
# - Sends through the approval flow are DISABLED by default (safe default)
# - User can enable sends via explicit configuration change
#
# This ensures that even if an agent bypasses the browser check,
# no real sends can occur without explicit user configuration.
# ---------------------------------------------------------------------------

class HumanSessionOut(BaseModel):
    expires_in: int


@app.post("/api/human/session/init")
def human_init_session(response: Response) -> HumanSessionOut:
    """Human visits Approval Centre and clicks "Start review session".

    In live mode (`dry_run=False`), requires Gmail OAuth to be connected.
    In `DRY_RUN=true` mode, falls back to a local-only review identity
    (`local-dry-run@localhost`) so the Approval Centre can be inspected,
    edited, and dry-run tested before connecting Gmail OAuth.
    """
    account_email = _resolve_gmail_account()
    if not account_email:
        rt_cfg = runtime_config_svc.get_runtime_config()
        if bool(rt_cfg.get("dry_run", True)):
            account_email = "local-dry-run@localhost"
        else:
            raise HTTPException(
                status_code=400,
                detail="Gmail must be connected before starting a live approval session. Complete OAuth first.",
            )

    token = _create_human_auth_session(account_email)
    response.set_cookie(
        key="human_session",
        value=token,
        httponly=True,
        secure=False,  # loopback only
        samesite="strict",  # Only same-site requests allowed
        max_age=SESSION_TTL_SECONDS,
        path="/",
    )
    return HumanSessionOut(expires_in=SESSION_TTL_SECONDS)


@app.delete("/api/human/session")
def human_delete_session(response: Response, human_session: str | None = Cookie(default=None)) -> dict[str, Any]:
    """End human session."""
    if human_session and human_session in HUMAN_AUTH_SESSIONS:
        HUMAN_AUTH_SESSIONS.pop(human_session, None)
    response.delete_cookie(key="human_session", path="/")
    return {"logged_out": True}


@app.get("/api/human/session/status")
def human_session_status(human_session: str | None = Cookie(default=None)) -> dict[str, Any]:
    """Check human session validity and bound account."""
    session = _verify_human_auth_session(human_session)
    if session:
        return {"valid": True, "account_email": session.get("account_email")}
    return {"valid": False, "account_email": None}


def _get_human_session(request: Request | None) -> dict | None:
    """Return the verified human session dict if present and valid, else None."""
    if request is None:
        return None
    token = request.cookies.get("human_session")
    return _verify_human_auth_session(token)


def _require_human_session(human_session: str | None = Cookie(default=None)) -> dict:
    """Dependency to require valid human session."""
    session = _verify_human_auth_session(human_session)
    if not session:
        raise HTTPException(
            status_code=401, 
            detail="Human authorization required. In your browser, go to the Approval Centre and click 'Authenticate' to approve actions."
        )
    return session


# ---------------------------------------------------------------------------
# Approval endpoints with human authentication
# ---------------------------------------------------------------------------

SENDS_ENABLED = False  # Fail-safe default: real sends disabled
PUBLISHES_ENABLED = SETTINGS.linkedin_publishes_enabled  # Explicit opt-in; approval required.

@app.post("/api/approvals")
def create_approval(req: ApprovalIn) -> dict[str, Any]:
    """Model or Studio requests approval to send. Returns pending approval."""
    # Server-side account resolution - cannot be spoofed
    account_email = _resolve_gmail_account()
    
    approval = approvals.request_approval(
        action_type="gmail_send",
        payload={"to": req.to, "subject": req.subject, "body": req.body, "thread_id": None},
        source="studio",
        account_email=account_email,
        recipient=req.to,
    )
    
    # Generate human confirmation token
    confirmation_token = _generate_approval_confirmation(approval["id"])
    approval["confirmation_token"] = confirmation_token
    
    # If sends are disabled, mark this as non-executable by default
    if not SENDS_ENABLED:
        approval["sends_enabled"] = False
        approval["note"] = "Sends are disabled (fail-safe). Enable SENDS_ENABLED=True to allow execution."
    
    return approval


@app.get("/api/approvals")
def list_approvals(
    status: str | None = None,
    agent_type: str | None = None,
    priority: str | None = None,
    limit: int = 100,
    human_session: dict = Depends(_require_human_session),
) -> dict[str, Any]:
    return {
        "approvals": approvals.list_approvals(
            status=status,
            limit=limit,
            agent_type=agent_type,
            priority=priority,
        ),
        "runtime_config": runtime_config_svc.get_runtime_config(),
    }


@app.get("/api/approvals/{approval_id}")
def get_approval_detail(
    approval_id: str,
    human_session: dict = Depends(_require_human_session),
) -> dict[str, Any]:
    item = approvals.get_approval(approval_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    item["events"] = approvals.list_approval_events(approval_id)
    return item


class ApprovalEditIn(BaseModel):
    payload: dict[str, Any]
    summary: str | None = None


@app.patch("/api/approvals/{approval_id}")
def edit_approval(
    approval_id: str,
    req: ApprovalEditIn,
    human_session: dict = Depends(_require_human_session),
) -> dict[str, Any]:
    try:
        return approvals.edit_approval_payload(approval_id, req.payload, summary=req.summary)
    except ApprovalConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ApprovalError as e:
        raise HTTPException(status_code=400, detail=str(e))


class EditAndApproveIn(BaseModel):
    payload: dict[str, Any] | None = None
    summary: str | None = None


@app.post("/api/approvals/{approval_id}/edit-and-approve")
def edit_and_approve_approval(
    approval_id: str,
    req: EditAndApproveIn,
    human_session: dict = Depends(_require_human_session),
) -> dict[str, Any]:
    actor = (human_session.get("account_email") or "human:studio").strip()
    try:
        return approvals.edit_and_approve(
            approval_id,
            actor=actor,
            payload=req.payload,
            summary=req.summary,
        )
    except ApprovalConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ApprovalError as e:
        raise HTTPException(status_code=400, detail=str(e))


class DecisionIn(BaseModel):
    decision: str  # approve | reject | cancel
    user_feedback: str | None = None
    teach_agent: bool = False


@app.post("/api/approvals/{approval_id}/decision")
def decide_approval(
    approval_id: str,
    req: DecisionIn,
    request: Request,
    human_session: dict = Depends(_require_human_session),
) -> dict[str, Any]:
    actor = (human_session.get("account_email") or "human:studio").strip()
    client_ip = request.client.host if request.client else None
    try:
        return approvals.decide(
            approval_id,
            req.decision,
            requester_ip=client_ip,
            actor=actor if req.decision == "approve" else None,
            user_feedback=req.user_feedback,
            teach_agent=req.teach_agent,
        )
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ApprovalError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/approvals/{approval_id}/events")
def get_approval_events(
    approval_id: str,
    limit: int = 200,
    human_session: dict = Depends(_require_human_session),
) -> dict[str, Any]:
    item = approvals.get_approval(approval_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    return {"approval_id": approval_id, "events": approvals.list_approval_events(approval_id, limit=limit)}


@app.get("/api/approvals/{approval_id}/stream")
async def stream_approval_events(
    approval_id: str,
    request: Request,
    human_session: dict = Depends(_require_human_session),
) -> StreamingResponse:
    """Server-Sent Events stream of live execution logs for one approval."""
    import asyncio as _asyncio

    if approvals.get_approval(approval_id) is None:
        raise HTTPException(status_code=404, detail="Approval not found")

    async def event_gen():
        backlog = approvals.list_approval_events(approval_id, limit=100)
        for ev in backlog:
            yield f"data: {json.dumps(ev)}\n\n"
        queue = approvals.subscribe_events(approval_id)
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await _asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {json.dumps(ev)}\n\n"
                except _asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            approvals.unsubscribe_events(queue, approval_id)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.websocket("/ws/approvals")
async def ws_approvals(websocket: WebSocket) -> None:
    """WebSocket stream broadcasting approval lifecycle and execution events."""
    import asyncio as _asyncio

    await websocket.accept()
    queue = approvals.subscribe_events(None)
    try:
        while True:
            try:
                ev = await _asyncio.wait_for(queue.get(), timeout=20.0)
                await websocket.send_json(ev)
            except _asyncio.TimeoutError:
                await websocket.send_json({"type": "keepalive"})
    except WebSocketDisconnect:
        pass
    finally:
        approvals.unsubscribe_events(queue, None)


class RuntimeConfigPatchIn(BaseModel):
    dry_run: bool | None = None
    daily_email_cap: int | None = None
    daily_job_app_cap: int | None = None
    professor_cooldown_days: int | None = None
    followup_delay_days: int | None = None
    auto_tailor_resume: bool | None = None
    auto_prep_dossier: bool | None = None
    voice_enabled: bool | None = None
    voice_tts_enabled: bool | None = None
    telegram_voice_reply: bool | None = None
    playwright_sandbox_mode: str | None = None


@app.get("/api/config/runtime")
def get_runtime_config_endpoint() -> dict[str, Any]:
    """Return live persisted runtime configuration (never returns raw secrets)."""
    return runtime_config_svc.get_runtime_config()


@app.patch("/api/config/runtime")
def patch_runtime_config_endpoint(
    req: RuntimeConfigPatchIn,
    human_session: dict = Depends(_require_human_session),
) -> dict[str, Any]:
    """Update persisted runtime safety config. Rejects dry_run=false without explicit HMAC key."""
    updates = req.model_dump(exclude_none=True)
    try:
        return runtime_config_svc.update_runtime_config(updates)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/models/usage")
def get_models_usage_endpoint(limit: int = 50) -> dict[str, Any]:
    """Return aggregated multi-model router token, latency, failover, and cost telemetry."""
    summary = model_router.get_llm_usage_summary(limit=limit)
    summary["allow_cloud_processing"] = bool(SETTINGS.allow_cloud_processing)
    if not SETTINGS.allow_cloud_processing:
        summary["cloud_warning"] = (
            "AEVRIT_ALLOW_CLOUD_PROCESSING is false. Cloud providers (Gemini/OpenAI) are blocked "
            "and router calls will fall back to local Ollama or fail with explicit warnings."
        )
    return summary


# ---------------------------------------------------------------------------
# Phase 3: Academic Professor Outreach & User Profile API
# ---------------------------------------------------------------------------

class ProfDiscoverIn(BaseModel):
    topics: list[str] | None = None
    institutions: list[str] | None = None
    per_source_limit: int = 5


class ProfUpdateIn(BaseModel):
    email: str | None = None
    email_verified: bool | None = None
    homepage_url: str | None = None
    department: str | None = None
    notes: str | None = None
    status: str | None = None


class ProfDraftIn(BaseModel):
    professor_id: int
    resume_pdf_path: str | None = None
    paper_count: int | None = None


class ProfileYamlIn(BaseModel):
    content: str


@app.post("/api/prof-outreach/discover")
async def prof_outreach_discover(req: ProfDiscoverIn | None = None) -> dict[str, Any]:
    """Discover faculty & verbatim papers via OpenAlex, Semantic Scholar (429 fallback), and arXiv."""
    from backend.agents.prof_outreach import discovery as prof_discovery

    body = req or ProfDiscoverIn()
    return await prof_discovery.discover_professors(
        topics=body.topics,
        institutions=body.institutions,
        per_source_limit=body.per_source_limit,
    )


@app.get("/api/prof-outreach/professors")
def prof_outreach_list(status: str | None = None, verified_only: bool = False) -> dict[str, Any]:
    from backend.agents.prof_outreach import discovery as prof_discovery

    return {"professors": prof_discovery.list_professors(status=status, verified_only=verified_only)}


@app.patch("/api/prof-outreach/professors/{professor_id}")
def prof_outreach_update(professor_id: int, req: ProfUpdateIn) -> dict[str, Any]:
    from backend.agents.prof_outreach import discovery as prof_discovery

    try:
        return prof_discovery.update_professor(
            professor_id,
            email=req.email,
            email_verified=req.email_verified,
            homepage_url=req.homepage_url,
            department=req.department,
            notes=req.notes,
            status=req.status,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/prof-outreach/professors/{professor_id}/papers")
def prof_outreach_papers(professor_id: int) -> dict[str, Any]:
    from backend.agents.prof_outreach import discovery as prof_discovery

    return {"professor_id": professor_id, "papers": prof_discovery.list_professor_papers(professor_id)}


@app.post("/api/prof-outreach/draft")
async def prof_outreach_draft(
    req: ProfDraftIn,
    request: Request,
) -> dict[str, Any]:
    """Generate a grounded anti-cliché draft and stage an independent pending Approval."""
    from backend.agents.prof_outreach import drafter as prof_drafter

    sess = _get_human_session(request)
    account_email = sess.get("account_email") if sess else None
    try:
        return await prof_drafter.draft_and_stage_professor_email(
            req.professor_id,
            account_email=account_email,
            resume_pdf_path=req.resume_pdf_path,
            paper_count=req.paper_count,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except GuardViolationError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except prof_drafter.DraftValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/prof-outreach/followup-sweep")
def api_prof_outreach_followup_sweep() -> dict[str, Any]:
    """Run the reply-checked 10-day professor follow-up sweep (stage-only)."""
    from backend.automation.workflows import run_professor_followup_sweep

    return run_professor_followup_sweep()


@app.get("/api/prof-outreach/crm")
def prof_outreach_crm() -> dict[str, Any]:
    from backend.agents.prof_outreach import discovery as prof_discovery

    return prof_discovery.get_crm_summary()


@app.get("/api/profile")
def get_user_profile_yaml() -> dict[str, Any]:
    """Read `data/user_profile.yaml` raw text and parsed structure."""
    import yaml as _yaml

    path = SETTINGS.user_profile_file
    if not path.exists():
        return {"path": str(path), "content": "", "parsed": {}}
    text = path.read_text(encoding="utf-8")
    try:
        parsed = _yaml.safe_load(text) or {}
    except Exception:
        parsed = {}
    return {"path": str(path), "content": text, "parsed": parsed}


@app.put("/api/profile")
def update_user_profile_yaml(
    req: ProfileYamlIn,
    human_session: dict = Depends(_require_human_session),
) -> dict[str, Any]:
    """Validate and save `data/user_profile.yaml`."""
    import yaml as _yaml

    try:
        parsed = _yaml.safe_load(req.content)
        if not isinstance(parsed, dict):
            raise ValueError("Profile YAML must be a mapping (top-level key: value pairs).")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid YAML: {e}")

    path = SETTINGS.user_profile_file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(req.content, encoding="utf-8")
    return {"saved": True, "path": str(path), "parsed": parsed}


# ---------------------------------------------------------------------------
# Phase 4: Job Hunter & Auto-Apply Agent + Screenshot Artifacts
# ---------------------------------------------------------------------------

class JobDiscoverIn(BaseModel):
    greenhouse_boards: list[str] | None = None
    lever_boards: list[str] | None = None
    ashby_boards: list[str] | None = None
    rss_feeds: list[str] | None = None
    career_pages: list[str] | None = None
    apply_profile_filters: bool = True


class JobScoreStageIn(BaseModel):
    opportunity_ids: list[int] | None = None
    min_match_score: float | None = None
    limit: int = 10
    resume_pdf_path: str | None = None


class JobTrackGmailIn(BaseModel):
    max_results: int = 20


@app.post("/api/job-hunter/discover")
async def job_hunter_discover(req: JobDiscoverIn | None = None) -> dict[str, Any]:
    """Discover roles from public ATS APIs (Greenhouse/Lever/Ashby), RSS feeds, and public pages."""
    from backend.agents.job_hunter import discovery as job_discovery

    body = req or JobDiscoverIn()
    return await job_discovery.discover_jobs(
        greenhouse_boards=body.greenhouse_boards,
        lever_boards=body.lever_boards,
        ashby_boards=body.ashby_boards,
        rss_feeds=body.rss_feeds,
        career_pages=body.career_pages,
        apply_profile_filters=body.apply_profile_filters,
    )


@app.post("/api/job-hunter/score-and-stage")
async def job_hunter_score_and_stage(
    req: JobScoreStageIn | None = None,
    request: Request = None,
) -> dict[str, Any]:
    """Score discovered opportunities via LLMRouter (Gemini primary) and stage Approvals."""
    from backend.agents.job_hunter import scorer as job_scorer
    from backend.agents.job_hunter.profile_loader import ResumeUploadError

    body = req or JobScoreStageIn()
    sess = _get_human_session(request) if request is not None else None
    account_email = sess.get("account_email") if sess else None
    try:
        return await job_scorer.score_and_stage_opportunities(
            opportunity_ids=body.opportunity_ids,
            min_match_score=body.min_match_score,
            limit=body.limit,
            account_email=account_email,
            resume_pdf_path=body.resume_pdf_path,
        )
    except ResumeUploadError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except GuardViolationError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.get("/api/job-hunter/runs")
def job_hunter_runs(limit: int = 50) -> dict[str, Any]:
    """List recent JobApplicationRun records (dry-run & live)."""
    from backend.database.models import JobApplicationRun
    from sqlalchemy import select as _select

    with session_scope() as session:
        rows = session.execute(
            _select(JobApplicationRun).order_by(JobApplicationRun.started_at.desc()).limit(max(1, min(limit, 200)))
        ).scalars().all()
        runs = [
            {
                "id": r.id,
                "opportunity_id": r.opportunity_id,
                "approval_id": r.approval_id,
                "application_url": r.application_url,
                "ats_type": r.ats_type,
                "status": r.status,
                "dry_run": bool(r.dry_run),
                "screenshot_paths": r.screenshot_paths or [],
                "form_fields": r.form_fields or {},
                "handoff_reason": r.handoff_reason,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            }
            for r in rows
        ]
    return {"runs": runs}


@app.post("/api/job-hunter/track-gmail")
async def job_hunter_track_gmail(req: JobTrackGmailIn | None = None) -> dict[str, Any]:
    """Scan read-only Gmail for tracked job application status updates idempotently."""
    from backend.agents.job_hunter import gmail_tracker

    body = req or JobTrackGmailIn()
    return await gmail_tracker.track_gmail_applications(max_results=body.max_results)


@app.get("/api/artifacts/screenshots/{filename}")
def get_artifact_screenshot(filename: str):
    """Serve PNG/JPG screenshots inside `data/screenshots/` with strict path-traversal guards."""
    from fastapi.responses import FileResponse

    # Reject any path separator, null byte, or parent-directory reference immediately.
    if (
        not filename
        or ".." in filename
        or "/" in filename
        or "\\" in filename
        or "\x00" in filename
        or filename.startswith(".")
    ):
        raise HTTPException(status_code=400, detail="Invalid screenshot filename.")

    allowed_exts = {".png", ".jpg", ".jpeg"}
    base_dir = SETTINGS.screenshots_dir.resolve()
    candidate = (base_dir / filename).resolve()

    if candidate.parent != base_dir or candidate.suffix.lower() not in allowed_exts:
        raise HTTPException(status_code=403, detail="Access denied.")
    if not candidate.exists() or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Screenshot not found.")

    media_type = "image/png" if candidate.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(path=str(candidate), media_type=media_type, filename=candidate.name)


@app.get("/api/artifacts/resumes/{filename}")
def get_artifact_resume_pdf(filename: str):
    """Serve tailored 1-page PDFs inside `data/resumes/tailored/` with strict path-traversal guards."""
    from fastapi.responses import FileResponse

    if (
        not filename
        or ".." in filename
        or "/" in filename
        or "\\" in filename
        or "\x00" in filename
        or filename.startswith(".")
    ):
        raise HTTPException(status_code=400, detail="Invalid resume filename.")

    base_dir = SETTINGS.resumes_tailored_dir.resolve()
    candidate = (base_dir / filename).resolve()

    if candidate.parent != base_dir or candidate.suffix.lower() != ".pdf":
        raise HTTPException(status_code=403, detail="Access denied.")
    if not candidate.exists() or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Tailored resume PDF not found.")

    return FileResponse(
        path=str(candidate),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{candidate.name}"'},
    )


@app.get("/api/artifacts/dossiers/{filename}")
def get_artifact_dossier_markdown(filename: str):
    """Serve generated Prep Dossier Markdown files inside `data/dossiers/` with strict path-traversal guards."""
    from fastapi.responses import FileResponse

    if (
        not filename
        or ".." in filename
        or "/" in filename
        or "\\" in filename
        or "\x00" in filename
        or filename.startswith(".")
    ):
        raise HTTPException(status_code=400, detail="Invalid dossier filename.")

    base_dir = SETTINGS.dossiers_dir.resolve()
    candidate = (base_dir / filename).resolve()

    if candidate.parent != base_dir or candidate.suffix.lower() != ".md":
        raise HTTPException(status_code=403, detail="Access denied.")
    if not candidate.exists() or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Prep dossier markdown not found.")

    return FileResponse(
        path=str(candidate),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{candidate.name}"'},
    )


# ── Phase 6D: Interview & Lab-Meeting Prep Dossiers ──────────────────────────

class PrepDossierGenerateIn(BaseModel):
    dossier_type: str  # lab_meeting | job_interview
    professor_id: int | None = None
    application_id: int | None = None
    stage_calendar: bool = True
    event_datetime: str | None = None
    reply_text: str | None = None
    force: bool = False


class PrepDossierStatusIn(BaseModel):
    status: str  # ready | archived


@app.get("/api/prep-dossiers")
def list_prep_dossiers_endpoint(
    dossier_type: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """List Prep Dossiers ordered by `created_at DESC, id DESC`."""
    from sqlalchemy import desc, select as sa_select

    from backend.agents.prep_dossier.generator import serialize_dossier
    from backend.database.models import PrepDossier

    safe_limit = max(1, min(int(limit), 200))
    with session_scope() as session:
        stmt = sa_select(PrepDossier)
        if dossier_type:
            stmt = stmt.where(PrepDossier.dossier_type == dossier_type.strip())
        if status:
            stmt = stmt.where(PrepDossier.status == status.strip())
        stmt = stmt.order_by(desc(PrepDossier.created_at), desc(PrepDossier.id)).limit(safe_limit)
        rows = session.execute(stmt).scalars().all()
        items = [serialize_dossier(r) for r in rows]
    return {"ok": True, "count": len(items), "dossiers": items}


@app.get("/api/prep-dossiers/{dossier_id}")
def get_prep_dossier_endpoint(dossier_id: int) -> dict[str, Any]:
    from backend.agents.prep_dossier.generator import serialize_dossier
    from backend.database.models import PrepDossier

    with session_scope() as session:
        row = session.get(PrepDossier, dossier_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Prep dossier not found.")
        return {"ok": True, "dossier": serialize_dossier(row)}


@app.patch("/api/prep-dossiers/{dossier_id}")
def update_prep_dossier_status_endpoint(dossier_id: int, req: PrepDossierStatusIn) -> dict[str, Any]:
    """Toggle dossier status between `ready` and `archived`."""
    from datetime import datetime, timezone

    from backend.agents.prep_dossier.generator import serialize_dossier
    from backend.database.models import PrepDossier

    new_status = (req.status or "").strip().lower()
    if new_status not in {"ready", "archived"}:
        raise HTTPException(status_code=400, detail="status must be 'ready' or 'archived'.")
    with session_scope() as session:
        row = session.get(PrepDossier, dossier_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Prep dossier not found.")
        row.status = new_status
        row.updated_at = datetime.now(timezone.utc)
        session.flush()
        return {"ok": True, "dossier": serialize_dossier(row)}


@app.post("/api/prep-dossiers/generate")
async def generate_prep_dossier_endpoint(req: PrepDossierGenerateIn) -> dict[str, Any]:
    """Generate a grounded Prep Dossier and optionally stage pending Calendar prep block(s)."""
    from datetime import datetime, timezone

    from backend.agents.prep_dossier.calendar_stager import stage_calendar_prep_blocks
    from backend.agents.prep_dossier.generator import (
        generate_job_interview_dossier,
        generate_lab_meeting_dossier,
    )

    dtype = (req.dossier_type or "").strip().lower()
    parsed_dt: datetime | None = None
    if req.event_datetime:
        try:
            parsed_dt = datetime.fromisoformat(req.event_datetime.replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid event_datetime ISO string: {exc}")

    try:
        if dtype == "lab_meeting":
            if req.professor_id is None:
                raise HTTPException(status_code=400, detail="professor_id is required for lab_meeting dossiers.")
            dossier = await generate_lab_meeting_dossier(
                int(req.professor_id),
                reply_text=req.reply_text,
                event_datetime=parsed_dt,
                force=bool(req.force),
            )
        elif dtype == "job_interview":
            if req.application_id is None:
                raise HTTPException(status_code=400, detail="application_id is required for job_interview dossiers.")
            dossier = await generate_job_interview_dossier(
                int(req.application_id),
                reply_text=req.reply_text,
                event_datetime=parsed_dt,
                force=bool(req.force),
            )
        else:
            raise HTTPException(status_code=400, detail="dossier_type must be 'lab_meeting' or 'job_interview'.")
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    cal_result = None
    if req.stage_calendar and dossier.get("id") is not None:
        cal_result = stage_calendar_prep_blocks(int(dossier["id"]), event_datetime=parsed_dt)
        dossier["calendar_approval_ids"] = cal_result.get("approval_ids", [])

    return {"ok": True, "dossier": dossier, "calendar_staging": cal_result}


@app.post("/api/prep-dossiers/{dossier_id}/stage-calendar")
def stage_prep_dossier_calendar_endpoint(dossier_id: int) -> dict[str, Any]:
    """Manually stage pending Calendar prep block approval(s) for an existing Prep Dossier."""
    from backend.agents.prep_dossier.calendar_stager import stage_calendar_prep_blocks

    try:
        return stage_calendar_prep_blocks(int(dossier_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ── Phase 6E: Self-Evolving SKILL.md Diff Loop & Docker Playwright Sandbox ──

class SkillEvolutionProposeIn(BaseModel):
    skill_name: str
    proposed_content_override: str | None = None
    rationale_override: str | None = None


@app.get("/api/skills/evolution/metrics")
def get_skill_evolution_metrics_endpoint(limit: int = 30) -> dict[str, Any]:
    """Return grounded SQLite edit-distance/reply/conversion telemetry & evolution run history."""
    from backend.hermes_core.skill_evolver import (
        AUTO_EVOLVABLE_SKILLS,
        compute_skill_telemetry,
        list_evolution_runs,
    )

    return {
        "ok": True,
        "auto_evolvable_skills": list(AUTO_EVOLVABLE_SKILLS),
        "telemetry": compute_skill_telemetry(),
        "runs": list_evolution_runs(limit=limit),
    }


@app.post("/api/skills/evolution/propose")
async def propose_skill_evolution_endpoint(req: SkillEvolutionProposeIn) -> dict[str, Any]:
    """Propose a minimal unified-diff SKILL.md update and stage a pending `skill_update` Approval."""
    from backend.hermes_core.skill_evolver import SkillSafetyError, propose_skill_update

    try:
        return await propose_skill_update(
            req.skill_name,
            proposed_content_override=req.proposed_content_override,
            rationale_override=req.rationale_override,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (SkillSafetyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/skills/evolution/{run_id}/rollback")
def stage_skill_rollback_endpoint(run_id: int) -> dict[str, Any]:
    """Stage a pending rollback `skill_update` Approval restoring a confined backup snapshot."""
    from backend.hermes_core.skill_evolver import SkillSafetyError, stage_skill_rollback

    try:
        return stage_skill_rollback(int(run_id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (SkillSafetyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/sandbox/status")
def get_sandbox_status_endpoint() -> dict[str, Any]:
    """Return Docker CLI, daemon reachability, sandbox image status, and active sandbox mode."""
    from backend.agents.job_hunter.sandbox_runner import detect_docker_sandbox_status

    return {"ok": True, **detect_docker_sandbox_status()}


class TailorPreviewIn(BaseModel):
    approval_id: str


@app.post("/api/resumes/tailor-preview")
async def tailor_resume_preview_endpoint(
    req: TailorPreviewIn,
    human_session: dict = Depends(_require_human_session),
) -> dict[str, Any]:
    """Re-run 1-page LaTeX resume tailoring on demand for an existing `pending` approval.

    Updates `payload`, recomputes `payload_hash`, and clears any stale token.
    Rejects with HTTP 409 if the approval is not in `pending` status.
    """
    from backend.agents.job_hunter.profile_loader import (
        load_user_profile,
        resolve_resume_pdf_path,
        validate_resume_pdf_upload,
    )
    from backend.documents.latex_compiler import tailor_resume_for_target

    existing = approvals.get_approval(req.approval_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Approval '{req.approval_id}' not found.")
    if existing.get("status") != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot re-tailor approval in status '{existing.get('status')}'; only 'pending' approvals may be edited.",
        )

    payload = dict(existing.get("payload") or {})
    agent_type = str(existing.get("agent_type") or existing.get("action_type") or "job_apply")
    profile = load_user_profile()

    # Determine base PDF path (prefer previously recorded base_pdf_path, else profile master_pdf_path).
    prev_tailoring = payload.get("resume_tailoring") if isinstance(payload.get("resume_tailoring"), dict) else {}
    raw_base = (
        prev_tailoring.get("base_pdf_path")
        or payload.get("resume_pdf_path")
        or payload.get("attachment_path")
        or resolve_resume_pdf_path(profile)
    )
    resolved_base, _warn = validate_resume_pdf_upload(raw_base) if raw_base else (None, None)

    if agent_type == "professor_email":
        slug = f"prof_{payload.get('professor_id') or existing['id'][:8]}_{payload.get('professor_name') or 'faculty'}"
        sources = payload.get("grounded_sources") or []
        papers_text = "\n".join(
            f"- {s.get('title', '')} ({s.get('year') or 'n.d.'}) [{s.get('source_api', '')}:{s.get('external_id', '')}]"
            for s in sources
            if isinstance(s, dict)
        )
        context = (
            f"Professor: {payload.get('professor_name', '')} ({payload.get('institution', '')})\n"
            f"Research papers:\n{papers_text}\n\nDraft email:\n{payload.get('body', '')}"
        )
        path_key = "attachment_path"
    else:
        slug = f"{payload.get('company') or 'company'}_{payload.get('title') or existing['id'][:8]}"
        context = (
            f"Company: {payload.get('company', '')}\n"
            f"Role: {payload.get('title', '')}\n"
            f"Matched skills: {', '.join(payload.get('matched_skills') or [])}\n"
            f"Cover letter:\n{payload.get('cover_letter') or payload.get('body') or ''}"
        )
        path_key = "resume_pdf_path"

    try:
        tailoring = await tailor_resume_for_target(
            target_type=agent_type,
            slug=slug,
            target_context=context,
            profile=profile,
            base_pdf_path=resolved_base,
            force=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    payload["resume_tailoring"] = tailoring
    if tailoring.get("using_tailored_pdf") and tailoring.get("pdf_path"):
        payload[path_key] = tailoring["pdf_path"]
    elif resolved_base:
        payload[path_key] = resolved_base

    try:
        updated = approvals.edit_approval_payload(req.approval_id, payload)
    except ApprovalConflictError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ApprovalError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {"approval": updated, "resume_tailoring": tailoring}


# ---------------------------------------------------------------------------
# Phase 6B — Daily arXiv Preprint Radar, Local RAG & 48h Grounded Outreach
# ---------------------------------------------------------------------------

class RadarScanIn(BaseModel):
    lookback_hours: int | None = None
    min_radar_score: int | None = None
    max_pdfs: int | None = None
    push_telegram: bool = False


class RadarAskIn(BaseModel):
    query: str
    arxiv_id: str | None = None
    top_k: int = 5


class RadarStageOutreachIn(BaseModel):
    email_override: str | None = None
    verify_email: bool = False


@app.post("/api/research-radar/scan")
async def research_radar_scan_endpoint(
    req: RadarScanIn | None = None,
) -> dict[str, Any]:
    """Scan arXiv (HTTPS), score relevance, index top PDFs, and build morning briefing."""
    from backend.automation.workflows import run_daily_arxiv_preprint_radar_async

    body = req or RadarScanIn()
    return await run_daily_arxiv_preprint_radar_async(
        lookback_hours=body.lookback_hours,
        min_radar_score=body.min_radar_score,
        max_pdfs=body.max_pdfs,
        push_telegram=bool(body.push_telegram),
    )


@app.get("/api/research-radar/preprints")
def research_radar_list_preprints_endpoint(
    min_score: float | None = None,
    indexed_only: bool = False,
    category: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """List fresh arXiv preprints with optional filters."""
    from sqlalchemy import select as sa_select

    from backend.database.models import ArxivPreprint

    safe_limit = max(1, min(int(limit), 200))
    with session_scope() as session:
        stmt = sa_select(ArxivPreprint)
        if min_score is not None:
            stmt = stmt.where(ArxivPreprint.relevance_score >= float(min_score))
        if indexed_only:
            stmt = stmt.where(ArxivPreprint.indexed_at.is_not(None))
        stmt = stmt.order_by(
            ArxivPreprint.relevance_score.desc().nullslast(),
            ArxivPreprint.published_at.desc().nullslast(),
        ).limit(safe_limit * 2 if category else safe_limit)
        rows = session.execute(stmt).scalars().all()

        items: list[dict[str, Any]] = []
        cat_filter = (category or "").strip().lower()
        for r in rows:
            cats = list(r.categories or [])
            if cat_filter and not any(cat_filter == c.lower() for c in cats):
                continue
            items.append({
                "id": r.id,
                "arxiv_id": r.arxiv_id,
                "version": r.version,
                "title": r.title,
                "authors": list(r.authors or []),
                "categories": cats,
                "abstract": r.abstract,
                "pdf_url": r.pdf_url,
                "abs_url": r.abs_url,
                "published_at": r.published_at.isoformat() if r.published_at else None,
                "relevance_score": r.relevance_score,
                "relevance_rationale": r.relevance_rationale,
                "matched_topics": list(r.matched_topics or []),
                "local_pdf_path": r.local_pdf_path,
                "indexed": r.indexed_at is not None,
                "indexed_at": r.indexed_at.isoformat() if r.indexed_at else None,
                "outreach_approval_id": r.outreach_approval_id,
            })
            if len(items) >= safe_limit:
                break

    return {"ok": True, "count": len(items), "preprints": items}


@app.get("/api/research-radar/briefings/latest")
def research_radar_latest_briefing_endpoint() -> dict[str, Any]:
    """Return the newest morning briefing ordered by `created_at DESC, id DESC`."""
    from backend.agents.arxiv_radar.briefing import get_latest_briefing

    return {"ok": True, "briefing": get_latest_briefing()}


@app.post("/api/research-radar/ask")
async def research_radar_ask_endpoint(req: RadarAskIn) -> dict[str, Any]:
    """Grounded RAG Q&A over indexed arXiv PDFs (returns empty-hit refusal when unmatched)."""
    from backend.agents.arxiv_radar.rag_index import query_preprint_rag

    if not (req.query or "").strip():
        raise HTTPException(status_code=400, detail="Query must not be empty.")
    return await query_preprint_rag(
        req.query.strip(),
        arxiv_id=req.arxiv_id.strip() if req.arxiv_id else None,
        top_k=max(1, min(int(req.top_k), 15)),
    )


@app.post("/api/research-radar/preprints/{preprint_id}/stage-outreach")
async def research_radar_stage_outreach_endpoint(
    preprint_id: int,
    req: RadarStageOutreachIn | None = None,
) -> dict[str, Any]:
    """Stage a grounded 48-hour professor outreach draft into the Approval Center (pending only)."""
    from backend.agents.arxiv_radar.outreach_bridge import stage_preprint_outreach
    from backend.agents.prof_outreach.drafter import DraftValidationError
    from backend.approvals.guards import GuardViolationError

    body = req or RadarStageOutreachIn()
    try:
        return await stage_preprint_outreach(
            preprint_id,
            email_override=body.email_override,
            verify_email=bool(body.verify_email),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (ValueError, DraftValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except GuardViolationError as exc:
        raise HTTPException(status_code=409, detail=exc.message)


@app.post("/api/approvals/{approval_id}/execute")
def execute_approval(
    approval_id: str,
    human_session: dict = Depends(_require_human_session),
) -> dict[str, Any]:
    """Execute an approved action exactly once under the hard cryptographic approval gate.

    Enforces:
    - Live RuntimeConfig dry_run flag (default true: simulates without dispatching).
    - assert_executable_approval(): status == 'approved', non-null decided_at, human actor,
      matching canonical payload_hash, valid single-use HMAC approval_token.
    - All Phase 2 safety guards (cooldown, daily cap, duplicate job URL, grounded citations).
    """
    with session_scope() as session:
        approval = session.get(Approval, approval_id)
        if approval is None:
            raise HTTPException(status_code=404, detail="Approval not found")
        if approval.status != "approved":
            raise HTTPException(status_code=400, detail=f"Approval not approved (status={approval.status})")
        session_email = human_session.get("account_email")
        if not approval.account_email:
            raise HTTPException(
                status_code=403,
                detail="Approval has no account binding - cannot execute",
            )
        if not session_email or approval.account_email != session_email:
            raise HTTPException(
                status_code=403,
                detail=f"Account mismatch: approval for {approval.account_email}, session for {session_email}",
            )
        payload = dict(approval.payload)
        action_type = approval.action_type
        ph = approval.payload_hash

    rt_cfg = runtime_config_svc.get_runtime_config()
    dry_run = bool(rt_cfg["dry_run"])

    try:
        assert_executable_approval(
            approval_id,
            actor=human_session.get("account_email"),
            payload=payload,
            consume_token=True,
            enforce_guards=True,
        )
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except GuardViolationError as e:
        raise HTTPException(status_code=409, detail=str(e))

    if not dry_run:
        if action_type == "gmail_send" and not SENDS_ENABLED:
            raise HTTPException(
                status_code=403,
                detail="Real sends are disabled by default for security. Set SENDS_ENABLED=True in configuration to enable.",
            )
        if action_type == "calendar_create" and not rt_cfg["effective_calendar_writes_enabled"]:
            raise HTTPException(status_code=403, detail="Calendar writes are disabled.")
        if action_type == "linkedin_post" and not rt_cfg["effective_linkedin_publishes_enabled"]:
            raise HTTPException(status_code=403, detail="LinkedIn publishing is disabled.")
    if action_type not in {"gmail_send", "calendar_create", "linkedin_post", "professor_email", "followup_email", "job_apply"}:
        raise HTTPException(status_code=400, detail="Unsupported action type")
    if not dry_run and action_type == "linkedin_post":
        status = social_connect.linkedin_connection_status()
        if not status.get("connected") or not status.get("has_publish_scope") or status.get("member_urn") != payload.get("member_urn"):
            raise HTTPException(status_code=409, detail="LinkedIn account or publish permission changed; request a new approval.")
    if approvals.has_executed(ph) or approvals.has_uncertain_outcome(ph):
        raise HTTPException(status_code=409, detail="This action already succeeded or has an uncertain outcome; review it before retrying")

    if action_type in {"professor_email", "followup_email"}:
        from backend.agents.prof_outreach import executor as prof_executor

        try:
            return prof_executor.execute_professor_email_approval(
                approval_id,
                actor=human_session.get("account_email") or "human:studio",
                gate_already_consumed=True,
            )
        except (PermissionError,) as e:
            raise HTTPException(status_code=403, detail=str(e))
        except GuardViolationError as e:
            raise HTTPException(status_code=409, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception:
            raise HTTPException(status_code=502, detail="Execution failed. Review the action status before retrying.")

    if action_type == "job_apply":
        from backend.agents.job_hunter import executor as job_executor
        from backend.agents.job_hunter.profile_loader import ResumeUploadError

        try:
            return job_executor.execute_job_apply_approval(
                approval_id,
                actor=human_session.get("account_email") or "human:studio",
                gate_already_consumed=True,
            )
        except PermissionError as e:
            raise HTTPException(status_code=403, detail=str(e))
        except GuardViolationError as e:
            raise HTTPException(status_code=409, detail=str(e))
        except (ResumeUploadError, ValueError) as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception:
            raise HTTPException(status_code=502, detail="Job application execution failed. Review status before retrying.")

    if action_type == "skill_update":
        from backend.hermes_core.skill_evolver import SkillSafetyError, execute_skill_update_approval

        try:
            return execute_skill_update_approval(
                approval_id,
                actor=human_session.get("account_email") or "human:studio",
                gate_already_consumed=True,
            )
        except PermissionError as e:
            raise HTTPException(status_code=403, detail=str(e))
        except (SkillSafetyError, ValueError) as e:
            raise HTTPException(status_code=400, detail=str(e))
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception:
            raise HTTPException(status_code=502, detail="Skill update execution failed. Review status before retrying.")

    exec_approval_id = None
    try:
        exec_approval_id, approval_dict = approvals.begin_execution(action_type, payload, approval_id=approval_id)
        if exec_approval_id != approval_id:
            raise ApprovalError("Approval identity mismatch")
        if dry_run:
            approvals.append_approval_event(
                exec_approval_id,
                f"DRY_RUN enabled: simulating {action_type} without external dispatch.",
                stage="dry_run",
                meta={"action_type": action_type, "payload_hash": ph},
            )
            result = {
                "dry_run": True,
                "simulated": True,
                "action_type": action_type,
                "payload_hash": ph,
                "message": "Simulated execution succeeded (DRY_RUN=true; no external side effect dispatched).",
            }
            approvals.complete_execution(exec_approval_id, action_type, ph, True, result)
            return {"executed": True, "dry_run": True, "result": result}
        if action_type == "gmail_send":
            result = gmail.send_approved(
                payload["to"], payload["subject"], payload["body"], payload.get("thread_id")
            )
        elif action_type == "calendar_create":
            result = calendar_service.create_approved_event(payload["draft_id"], approval_id=exec_approval_id)
        else:
            result = social_connect.linkedin_create_post(payload["body"], payload["visibility"], expected_member_urn=payload["member_urn"], approval_id=exec_approval_id)
            if not result.get("published"):
                raise RuntimeError("LinkedIn provider did not confirm publishing")
        approvals.complete_execution(exec_approval_id, action_type, ph, True, result)
        return {"executed": True, "result": result}
    except ApprovalError as e:
        if exec_approval_id:
            approvals.complete_execution(exec_approval_id, action_type, ph, False, error="ApprovalError")
        raise HTTPException(status_code=400, detail=str(e))
    except calendar_service.CalendarApprovalRequired as e:
        if exec_approval_id:
            approvals.complete_execution(exec_approval_id, action_type, ph, False, error="CalendarApprovalRequired")
        raise HTTPException(status_code=409, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        if exec_approval_id:
            approvals.complete_execution(exec_approval_id, action_type, ph, False, error=type(e).__name__, outcome_unknown=True)
        raise HTTPException(status_code=502, detail="Execution failed. Review the action status before retrying.")


@app.post("/api/calendar/drafts/{draft_id}/approve-create")
def calendar_drafts_approve_create(draft_id: int, human_session: dict = Depends(_require_human_session)) -> dict[str, Any]:
    try:
        if not calendar_service.calendar_writes_enabled():
            raise calendar_service.CalendarWriteDisabled("Calendar writes are disabled.")
        status = calendar_service.connection_status()
        if not status.get("connected") or not status.get("can_write_events"):
            raise calendar_service.CalendarNotAuthorized("Google Calendar write permission is required.")
        account = status.get("account_email")
        if not account or account != human_session.get("account_email"):
            raise HTTPException(status_code=403, detail="Calendar and approval-session accounts must match.")
        payload = calendar_service.calendar_approval_payload(draft_id)
        approval = approvals.request_approval("calendar_create", payload, source="calendar", account_email=account, recipient=account)
        return {"approval_id": approval["id"], "status": approval["status"], "created": False}
    except calendar_service.CalendarWriteDisabled as e:
        raise HTTPException(status_code=403, detail=str(e))
    except calendar_service.CalendarNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ---------------------------------------------------------------------------
# Aevrit Career — opportunities, ranking, applications, profile
# ---------------------------------------------------------------------------

@app.post("/api/career/discover")
def career_discover() -> dict[str, Any]:
    """Scan authorized Gmail for new opportunities (deterministic dedup)."""
    return career_discovery.discover_from_gmail()


class PublicFeedIn(BaseModel):
    feeds: list[dict[str, str]] | None = None


@app.post("/api/career/discover/public")
def career_discover_public(req: PublicFeedIn | None = None) -> dict[str, Any]:
    """Scan permitted public JSON/RSS/Atom career feeds (no scraping)."""
    return career_discovery.discover_from_public_feeds(req.feeds if req else None)


class GoogleXRayIn(BaseModel):
    role: str
    location: str | None = None
    remote_only: bool = False
    sites: list[str] | None = None
    skills: list[str] | None = None
    max_results_per_site: int = 10


@app.post("/api/career/discover/google-xray")
def career_discover_google_xray(req: GoogleXRayIn) -> dict[str, Any]:
    """Build Google X-Ray search queries and optionally run them via official Google Custom Search JSON API."""
    return career_discovery.discover_from_google_xray(
        role=req.role,
        location=req.location,
        remote_only=req.remote_only,
        sites=req.sites,
        skills=req.skills,
        max_results_per_site=req.max_results_per_site,
    )


class OpportunityIn(BaseModel):
    title: str
    company: str | None = None
    url: str | None = None
    description: str | None = None
    deadline: str | None = None  # ISO date
    location: str | None = None
    remote: bool | None = None
    eligibility: str | None = None
    eligibility_confirmed: bool = False
    required_skills: list[str] | None = None
    source: str = "manual"  # manual | synthetic_fixture


@app.post("/api/career/opportunities")
def career_add_opportunity(req: OpportunityIn) -> dict[str, Any]:
    deadline = None
    if req.deadline:
        from datetime import datetime
        deadline = datetime.fromisoformat(req.deadline)
    allowed_source = req.source if req.source in {"manual", "synthetic_fixture"} else "manual"
    return career_discovery.add_manual_opportunity(
        req.title,
        req.company,
        req.url,
        req.description,
        deadline,
        location=req.location,
        remote=req.remote,
        eligibility=req.eligibility,
        eligibility_confirmed=req.eligibility_confirmed,
        required_skills=req.required_skills,
        source=allowed_source,
    )


@app.get("/api/career/opportunities")
def career_list_opportunities(limit: int = 100, source: str | None = None, status: str | None = None) -> dict[str, Any]:
    opps = career_discovery.list_opportunities(limit, source, status)
    profile = career_ranking.build_ranking_profile()
    genuine = [o for o in opps if o.get("source") != "synthetic_fixture"]
    demos = [o for o in opps if o.get("source") == "synthetic_fixture"]
    return {"opportunities": career_ranking.rank(genuine, profile) + demos}


@app.get("/api/career/opportunities/{opportunity_id}")
def career_get_opportunity(opportunity_id: int) -> dict[str, Any]:
    opp = career_discovery.get_opportunity(opportunity_id)
    if opp is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    if opp.get("source") == "synthetic_fixture":
        return {"opportunity": opp}
    profile = career_ranking.build_ranking_profile()
    ranked = career_ranking.rank([opp], profile)[0]
    return {"opportunity": ranked}


class FollowUpDraftIn(BaseModel):
    recipient: str | None = None
    custom_note: str | None = None


@app.post("/api/career/opportunities/{opportunity_id}/followup-draft")
def career_prepare_followup_draft(opportunity_id: int, req: FollowUpDraftIn | None = None) -> dict[str, Any]:
    """Prepare a truthful follow-up message from verified profile + opportunity facts and save as LocalDraft."""
    opp = career_discovery.get_opportunity(opportunity_id)
    if opp is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    facts = career_profile.verified_profile()
    name = (facts.get("basic") or {}).get("name") or "[Your Name]"
    edu = facts.get("education") or {}
    edu_line = edu.get("degree") or next(iter(edu.values()), "")
    company = opp.get("company") or "Hiring Team"
    recipient = (req.recipient if req and req.recipient else None) or f"hiring@{company.lower().replace(' ', '')}.example"
    subject = f"Follow-up: {opp['title']}"
    lines = [
        f"Dear {company} Team,",
        "",
        f"I am writing to follow up on my interest in the {opp['title']} role"
        + (f" ({edu_line})" if edu_line else "")
        + ".",
    ]
    if req and req.custom_note:
        lines.extend(["", req.custom_note.strip()])
    if opp.get("deadline"):
        lines.extend(["", f"I noted the listed timeline/deadline ({opp['deadline'][:10]}) and remain very interested in next steps."])
    lines.extend(["", "Thank you for your time and consideration.", "", f"Best regards,\n{name}"])
    body = "\n".join(lines)
    saved = gmail.local_draft_create(
        to=recipient,
        subject=subject,
        body=body,
        source_message_id=opp.get("source_ref") if opp.get("source") == "gmail" else None,
    )
    return {"draft": saved, "note": "Saved as Local Draft in AEVRIT SQLite (never auto-sent, not in Gmail)."}


class ApplicationIn(BaseModel):
    opportunity_id: int
    status: str
    notes: str | None = None
    follow_up_at: str | None = None


@app.post("/api/career/applications")
def career_update_application(req: ApplicationIn) -> dict[str, Any]:
    from datetime import datetime
    follow_up = datetime.fromisoformat(req.follow_up_at) if req.follow_up_at else None
    try:
        return career_applications.create_or_update(req.opportunity_id, req.status, req.notes, follow_up)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/career/applications")
def career_list_applications(status: str | None = None) -> dict[str, Any]:
    return {"applications": career_applications.list_applications(status)}


@app.get("/api/career/kanban")
def career_kanban() -> dict[str, Any]:
    return career_applications.kanban()


@app.get("/api/career/followups")
def career_followups() -> dict[str, Any]:
    return {"followups": career_applications.due_follow_ups()}


class InternshipSearchIn(BaseModel):
    keywords: str = "software engineering internship"
    location: str | None = None
    remote_only: bool = False
    limit: int = 10


@app.post("/api/career/internships/discover")
def career_discover_internships(req: InternshipSearchIn) -> dict[str, Any]:
    """Report unavailable until a genuine internship search provider is configured."""
    jobs = career_applications.discover_internships(
        keywords=req.keywords,
        location=req.location,
        remote_only=req.remote_only,
        limit=req.limit,
    )
    return {"jobs": [j.model_dump() for j in jobs], "count": len(jobs),
            "available": False, "reason": "no_live_internship_search_provider"}


# ---------------------------------------------------------------------------
# Career Feedback Loop — adjust ranking weights from human feedback (A13)
# ---------------------------------------------------------------------------

from sqlalchemy import select

FEEDBACK_TYPES = [
    "interested", "not_interested", "shortlisted", "rejected",
    "applied", "interview", "offer", "withdrawn",
]


class FeedbackIn(BaseModel):
    target_type: str  # opportunity | email | document
    target_id: int
    feedback: str  # one of FEEDBACK_TYPES
    detail: str | None = None


@app.post("/api/career/feedback")
def career_feedback(req: FeedbackIn) -> dict[str, Any]:
    """Record feedback on an opportunity; adjusts ranking weights for future discoveries."""
    if req.feedback not in FEEDBACK_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid feedback type. Must be one of: {FEEDBACK_TYPES}")
    if req.target_type != "opportunity":
        raise HTTPException(status_code=400, detail="Currently only target_type=opportunity is supported")

    from backend.database.session import session_scope
    from backend.database.models import FeedbackEvent, Opportunity, UserPreference, OpportunityScore
    from backend.career import ranking as career_ranking

    ranking_prof = career_ranking.build_ranking_profile()
    with session_scope() as session:
        # Verify opportunity exists
        opp = session.get(Opportunity, req.target_id)
        if opp is None:
            raise HTTPException(status_code=404, detail="Opportunity not found")

        # Record feedback event
        event = FeedbackEvent(
            target_type=req.target_type,
            target_id=req.target_id,
            feedback=req.feedback,
            detail=req.detail,
        )
        session.add(event)
        session.flush()
        event_id = event.id

        # Compute live score when no cached OpportunityScore exists yet
        opp_dict = career_discovery.serialize_opportunity(opp)
        live_score = career_ranking.score_opportunity(opp_dict, ranking_prof)
        score = session.execute(
            select(OpportunityScore).where(OpportunityScore.opportunity_id == req.target_id)
        ).scalar_one_or_none()
        if score is None:
            comps = live_score["components"]
            score = OpportunityScore(
                opportunity_id=opp.id,
                total=live_score["total"],
                skill_alignment=comps["skill_alignment"],
                interest_alignment=comps["interest_alignment"],
                eligibility_score=comps["eligibility"],
                experience_relevance=comps["experience_relevance"],
                location_score=comps["location"],
                deadline_urgency=comps["deadline_urgency"],
                matching_skills=live_score["matching_skills"],
                missing_skills=live_score["missing_skills"],
                reasons=live_score["reasons"],
                concerns=live_score["concerns"],
                suggested_action=live_score["suggested_action"],
            )
            session.add(score)
            session.flush()

        weight_adjustments = _compute_weight_adjustment(req.feedback, opp, score)

    if weight_adjustments:
        _apply_weight_adjustments(weight_adjustments)

    return {
        "recorded": True,
        "event_id": event_id,
        "feedback": req.feedback,
        "weight_adjustments": weight_adjustments or {},
    }


def _compute_weight_adjustment(feedback: str, opportunity: Opportunity, score: OpportunityScore | None) -> dict[str, float]:
    """Compute weight deltas from feedback and opportunity characteristics.
    Positive feedback -> boost weights for high-scoring components.
    Negative feedback -> reduce weights for components present on this rejected item."""
    if not score:
        return {}

    positive = feedback in ("interested", "shortlisted", "applied", "interview", "offer")
    negative = feedback in ("not_interested", "rejected", "withdrawn")
    if not positive and not negative:
        return {}

    delta = 0.03 if positive else -0.03
    adjustments: dict[str, float] = {}

    if score.matching_skills:
        adjustments["skill_alignment"] = delta
    if score.reasons and any("Aligned interests" in r for r in score.reasons):
        adjustments["interest_alignment"] = delta
    if score.eligibility_score == 1.0:
        adjustments["eligibility"] = delta
    if score.location_score == 1.0:
        adjustments["location"] = delta
    if score.deadline_urgency > 0.7:
        adjustments["deadline_urgency"] = delta
    # Ensure feedback on opportunities without matching skills still adjusts experience/interest
    if not adjustments:
        adjustments["skill_alignment"] = delta

    return {k: round(v, 4) for k, v in adjustments.items() if v != 0}


def _apply_weight_adjustments(adjustments: dict[str, float]) -> None:
    """Persist adjusted weights to UserPreference table (learned + approved by default)."""
    from backend.database.session import session_scope
    from backend.database.models import UserPreference
    from backend.career.ranking import DEFAULT_WEIGHTS

    with session_scope() as session:
        current = dict(DEFAULT_WEIGHTS)
        for key in list(current.keys()):
            pref = session.execute(
                select(UserPreference).where(UserPreference.key == f"ranking_weight_{key}")
            ).scalar_one_or_none()
            if pref and pref.approved:
                current[key] = float(pref.value)

        for key, delta in adjustments.items():
            if key in current:
                new_val = max(0.0, min(1.0, current[key] + delta))
                # Renormalize to sum 1.0
                current[key] = new_val

        # Renormalize
        total = sum(current.values())
        if total > 0:
            current = {k: round(v / total, 4) for k, v in current.items()}

        for key, value in current.items():
            pref = session.execute(
                select(UserPreference).where(UserPreference.key == f"ranking_weight_{key}")
            ).scalar_one_or_none()
            if pref is None:
                pref = UserPreference(key=f"ranking_weight_{key}", value=str(value), learned_from="feedback", approved=True)
                session.add(pref)
            else:
                pref.value = str(value)
                pref.learned_from = "feedback"
                pref.approved = True


@app.get("/api/career/ranking/weights")
def career_ranking_weights() -> dict[str, Any]:
    """Get current effective ranking weights (defaults + learned overrides)."""
    from backend.database.session import session_scope
    from backend.database.models import UserPreference
    from backend.career.ranking import DEFAULT_WEIGHTS
    from sqlalchemy import select

    effective = dict(DEFAULT_WEIGHTS)
    with session_scope() as session:
        for key in list(effective.keys()):
            pref = session.execute(
                select(UserPreference).where(UserPreference.key == f"ranking_weight_{key}")
            ).scalar_one_or_none()
            if pref and pref.approved:
                effective[key] = float(pref.value)

    return {"weights": effective, "default": DEFAULT_WEIGHTS}


@app.post("/api/career/ranking/weights/reset")
def career_reset_weights() -> dict[str, Any]:
    """Reset learned weights to defaults."""
    from backend.database.session import session_scope
    from backend.database.models import UserPreference
    from backend.career.ranking import DEFAULT_WEIGHTS
    from sqlalchemy import delete

    with session_scope() as session:
        for key in DEFAULT_WEIGHTS.keys():
            session.execute(delete(UserPreference).where(UserPreference.key == f"ranking_weight_{key}"))
    return {"reset": True, "weights": DEFAULT_WEIGHTS}


@app.get("/api/profile/facts")
def profile_facts(category: str | None = None) -> dict[str, Any]:
    return {"facts": career_profile.get_facts(category)}


class FactIn(BaseModel):
    category: str
    key: str
    value: str
    verified: bool = True


@app.post("/api/profile/facts")
def profile_upsert_fact(req: FactIn) -> dict[str, Any]:
    try:
        return career_profile.upsert_fact(req.category, req.key, req.value, verified=req.verified)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/profile/facts/{fact_id}")
def profile_delete_fact(fact_id: int) -> dict[str, Any]:
    return {"deleted": career_profile.delete_fact(fact_id)}


@app.get("/api/profile/verified")
def profile_verified() -> dict[str, Any]:
    return {"profile": career_profile.verified_profile()}


# ---------------------------------------------------------------------------
# User Preferences — learned settings separate from verified facts
# ---------------------------------------------------------------------------

class PreferenceIn(BaseModel):
    key: str
    value: str
    approved: bool = True

@app.get("/api/preferences")
def preferences_list() -> dict[str, Any]:
    """Get all user preferences (approved only)."""
    with session_scope() as session:
        prefs = session.execute(
            select(UserPreference).where(UserPreference.approved == True)
        ).scalars().all()
        return {
            "preferences": {p.key: {"value": p.value, "learned_from": p.learned_from} for p in prefs}
        }

@app.post("/api/preferences")
def preference_upsert(req: PreferenceIn) -> dict[str, Any]:
    """Set or update a user preference."""
    with session_scope() as session:
        pref = session.execute(
            select(UserPreference).where(UserPreference.key == req.key)
        ).scalar_one_or_none()
        if pref is None:
            pref = UserPreference(key=req.key, value=req.value, approved=req.approved)
            session.add(pref)
        else:
            pref.value = req.value
            pref.approved = req.approved
        return {"key": req.key, "value": req.value, "saved": True}

@app.delete("/api/preferences/{key}")
def preference_delete(key: str) -> dict[str, Any]:
    """Delete a user preference."""
    with session_scope() as session:
        pref = session.execute(
            select(UserPreference).where(UserPreference.key == key)
        ).scalar_one_or_none()
        if pref is None:
            raise HTTPException(status_code=404, detail="Preference not found")
        session.delete(pref)
        return {"deleted": True}


@app.get("/api/prefs/career")
def career_preferences() -> dict[str, Any]:
    """Get career-specific preferences (locations, interests, etc.)."""
    with session_scope() as session:
        from backend.career.ranking import DEFAULT_WEIGHTS
        
        locs = session.execute(
            select(UserPreference).where(UserPreference.key.like("career_pref_%"))
        ).scalars().all()
        
        return {
            "preferred_locations": [p.value for p in locs if p.key == "career_pref_locations"],
            "preferred_interest_areas": [p.value for p in locs if p.key == "career_pref_interest_areas"],
            "ranking_weights": DEFAULT_WEIGHTS,  # served from career_ranking_weights
        }


class ResumeImportIn(BaseModel):
    text: str


@app.post("/api/profile/import-resume")
def profile_import_resume(req: ResumeImportIn) -> dict[str, Any]:
    """Deterministic import — facts land unverified until user confirms."""
    return {"imported": career_profile.import_resume_text(req.text)}


# ---------------------------------------------------------------------------
# Aevrit Career — document generation (verified facts only)
# ---------------------------------------------------------------------------

class ResumeGenIn(BaseModel):
    opportunity_id: int | None = None
    job_description: str = ""


@app.post("/api/documents/resume")
def documents_resume(req: ResumeGenIn) -> dict[str, Any]:
    try:
        return resume_generator.build_tailored_resume(req.opportunity_id, req.job_description)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


class CoverLetterIn(BaseModel):
    opportunity_id: int | None = None
    job_description: str = ""
    company: str | None = None
    role: str | None = None


@app.post("/api/documents/cover-letter")
def documents_cover_letter(req: CoverLetterIn) -> dict[str, Any]:
    try:
        return cover_letter_generator.build_cover_letter(
            req.opportunity_id, req.job_description, req.company, req.role
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/documents")
def documents_list(opportunity_id: int | None = None) -> dict[str, Any]:
    return {"documents": resume_generator.list_versions(opportunity_id)}


@app.get("/api/documents/{document_id}")
def documents_get(document_id: int) -> dict[str, Any]:
    doc = resume_generator.get_document(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


class DocEditIn(BaseModel):
    content: str
    title: str | None = None


@app.post("/api/documents/{document_id}/edit")
def documents_edit(document_id: int, req: DocEditIn) -> dict[str, Any]:
    try:
        return resume_generator.save_edited_version(document_id, req.content, req.title)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/documents/{document_id}/download")
def documents_download(document_id: int, format: str = "docx"):
    from pathlib import Path
    from fastapi.responses import FileResponse
    doc = resume_generator.get_document(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    fp = doc.get("file_path")
    if format == "docx" and fp and Path(fp).exists():
        return FileResponse(
            fp,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename=Path(fp).name,
        )
    safe_name = f"{doc['doc_type']}_v{doc['version']}.md"
    return Response(
        content=doc["content"],
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


# ---------------------------------------------------------------------------
# Aevrit Flow — scheduler status and control
# ---------------------------------------------------------------------------

class FlowJobIn(BaseModel):
    name: str
    workflow: str
    schedule_spec: dict[str, Any]
    timezone: str = "Asia/Kolkata"
    missed_policy: str = "run_once"
    max_retries: int = 2
    enabled: bool = True


@app.get("/api/flow/jobs")
def flow_jobs() -> dict[str, Any]:
    flow_scheduler.ensure_default_jobs()
    return {"jobs": flow_scheduler.list_jobs(), "workflows": sorted(flow_scheduler.WORKFLOWS.keys())}


@app.post("/api/flow/jobs")
def flow_upsert_job(req: FlowJobIn) -> dict[str, Any]:
    try:
        return flow_scheduler.create_or_update_job(
            req.name, req.workflow, req.schedule_spec, req.timezone,
            req.missed_policy, req.max_retries, req.enabled,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/flow/runs")
def flow_runs(limit: int = 25) -> dict[str, Any]:
    return {"runs": flow_scheduler.recent_runs(limit)}


class JobToggleIn(BaseModel):
    enabled: bool


@app.post("/api/flow/jobs/{job_name}/toggle")
def flow_toggle_job(job_name: str, req: JobToggleIn) -> dict[str, Any]:
    if not flow_scheduler.set_job_enabled(job_name, req.enabled):
        raise HTTPException(status_code=404, detail="Job not found")
    return {"ok": True, "name": job_name, "enabled": req.enabled}


@app.post("/api/flow/jobs/{job_name}/cancel")
def flow_cancel_job(job_name: str) -> dict[str, Any]:
    if not flow_scheduler.cancel_job(job_name):
        raise HTTPException(status_code=404, detail="Job not found")
    return {"cancelled": True, "name": job_name}


@app.post("/api/flow/run/{job_name}")
def flow_run_now(job_name: str) -> dict[str, Any]:
    """Run a scheduled workflow immediately (manual trigger)."""
    output = flow_scheduler.run_job(job_name, trigger_type="manual")
    if output is None:
        raise HTTPException(status_code=404, detail="Job not found or disabled")
    return output


# ---------------------------------------------------------------------------
# User-Controlled Persistent Memory (Preferences, Outcomes, Procedures)
# ---------------------------------------------------------------------------

class MemoryEntryIn(BaseModel):
    category: str
    key: str
    value: str
    provenance: str = "user"
    approved: bool | None = None
    tags: list[str] | None = None
    confidence: float = 1.0
    sensitivity: str = "private"
    ttl_hours: int | None = None
    source_doc_id: int | None = None


class MemoryEntryUpdate(BaseModel):
    value: str | None = None
    approved: bool | None = None
    category: str | None = None
    tags: list[str] | None = None


@app.get("/api/memory")
def memory_list(category: str | None = None, search: str | None = None, limit: int = 100) -> dict[str, Any]:
    return {"entries": memory_store.list_memory(category=category, search=search, limit=limit)}


@app.post("/api/memory")
def memory_create(req: MemoryEntryIn) -> dict[str, Any]:
    try:
        return memory_store.upsert_memory(
            req.category,
            req.key,
            req.value,
            req.provenance,
            req.approved,
            req.tags,
            confidence=req.confidence,
            sensitivity=req.sensitivity,
            ttl_hours=req.ttl_hours,
            source_doc_id=req.source_doc_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/memory/consolidate")
def memory_consolidate() -> dict[str, int]:
    return memory_store.consolidate_memories()


@app.get("/api/memory/retrieve")
def memory_retrieve(query: str = "", limit: int = 5, include_inferred: bool = False) -> dict[str, Any]:
    return memory_store.retrieve_relevant(query, limit=limit, include_inferred=include_inferred)


@app.get("/api/memory/export")
def memory_export() -> dict[str, Any]:
    return memory_store.export_memory()


@app.patch("/api/memory/{entry_id}")
def memory_update(entry_id: int, req: MemoryEntryUpdate) -> dict[str, Any]:
    try:
        res = memory_store.update_memory(
            entry_id, value=req.value, approved=req.approved, category=req.category, tags=req.tags
        )
        if res is None:
            raise HTTPException(status_code=404, detail="Memory entry not found")
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/memory/{entry_id}")
def memory_delete(entry_id: int) -> dict[str, Any]:
    if not memory_store.delete_memory(entry_id):
        raise HTTPException(status_code=404, detail="Memory entry not found")
    return {"deleted": True}


# ---------------------------------------------------------------------------
# Personal Knowledge Base & Grounded RAG (Phase 11)
# ---------------------------------------------------------------------------

class KnowledgeSourceIn(BaseModel):
    path: str
    label: str | None = None
    sensitivity: str = "private"
    auto_index: bool = True


class KnowledgeExcludeIn(BaseModel):
    excluded: bool = True


class KnowledgeQueryIn(BaseModel):
    query: str
    limit: int = 5
    synthesize_with_hermes: bool = False


@app.get("/api/knowledge/stats")
def knowledge_get_stats() -> dict[str, Any]:
    return kb_ingest.knowledge_stats()


@app.get("/api/knowledge/sources")
def knowledge_list_sources() -> dict[str, Any]:
    return {"sources": kb_ingest.list_sources()}


@app.post("/api/knowledge/sources")
def knowledge_add_source(req: KnowledgeSourceIn) -> dict[str, Any]:
    try:
        return kb_ingest.add_source(
            req.path, label=req.label, sensitivity=req.sensitivity, auto_index=req.auto_index
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/knowledge/sources/{source_id}/reindex")
def knowledge_reindex_source(source_id: int) -> dict[str, Any]:
    try:
        return kb_ingest.index_source(source_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.delete("/api/knowledge/sources/{source_id}")
def knowledge_delete_source(source_id: int) -> dict[str, Any]:
    if not kb_ingest.remove_source(source_id):
        raise HTTPException(status_code=404, detail="Knowledge source not found")
    return {"deleted": True}


@app.get("/api/knowledge/documents")
def knowledge_list_documents(
    source_id: int | None = None, search: str | None = None, include_excluded: bool = False
) -> dict[str, Any]:
    return {
        "documents": kb_ingest.list_documents(
            source_id=source_id, search=search, include_excluded=include_excluded
        )
    }


@app.get("/api/knowledge/documents/{doc_id}")
def knowledge_get_document(doc_id: int) -> dict[str, Any]:
    preview = kb_ingest.get_document_preview(doc_id)
    if preview is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found")
    return preview


@app.post("/api/knowledge/documents/{doc_id}/exclude")
def knowledge_exclude_document(doc_id: int, req: KnowledgeExcludeIn) -> dict[str, Any]:
    res = kb_ingest.set_document_excluded(doc_id, req.excluded)
    if res is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found")
    return res


@app.delete("/api/knowledge/documents/{doc_id}")
def knowledge_delete_document(doc_id: int) -> dict[str, Any]:
    if not kb_ingest.delete_document(doc_id):
        raise HTTPException(status_code=404, detail="Knowledge document not found")
    return {"deleted": True}


@app.get("/api/knowledge/search")
def knowledge_search(
    query: str = "",
    limit: int = 6,
    file_type: str | None = None,
    source_id: int | None = None,
    sensitivity: str | None = None,
) -> dict[str, Any]:
    return kb_retriever.hybrid_search(
        query, limit=limit, file_type=file_type, source_id=source_id, sensitivity=sensitivity
    )


@app.post("/api/knowledge/query")
def knowledge_grounded_query(req: KnowledgeQueryIn) -> dict[str, Any]:
    return kb_rag.grounded_query(
        req.query, limit=req.limit, synthesize_with_hermes=req.synthesize_with_hermes
    )


# ---------------------------------------------------------------------------
# Multi-Agent Intelligence (Phase 12)
# ---------------------------------------------------------------------------

class MultiAgentMissionIn(BaseModel):
    objective: str
    agents: list[str] | None = None
    use_model: bool = True
    execution_mode: str = "supervisor_multi_agent"
    allow_stage_approvals: bool = False


@app.get("/api/agents")
def agents_list() -> dict[str, Any]:
    return {"agents": agent_registry.list_agents()}


@app.get("/api/agents/missions")
def agents_list_missions(limit: int = 20) -> dict[str, Any]:
    return {"missions": agent_coordinator.list_missions(limit=limit)}


@app.post("/api/agents/missions/preview")
def agents_preview_mission(req: MultiAgentMissionIn) -> dict[str, Any]:
    return agent_coordinator.select_execution_mode(
        req.objective,
        allow_model=req.use_model,
        allow_stage_approvals=req.allow_stage_approvals,
    )


@app.post("/api/agents/missions")
def agents_run_mission(req: MultiAgentMissionIn) -> dict[str, Any]:
    try:
        return agent_coordinator.run_mission(
            req.objective,
            requested_agents=req.agents,
            use_model=req.use_model,
            execution_mode=req.execution_mode,
            allow_stage_approvals=req.allow_stage_approvals,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/agents/benchmark")
def agents_benchmark(req: MultiAgentMissionIn) -> dict[str, Any]:
    try:
        return agent_coordinator.benchmark_single_vs_multi(req.objective, use_model=req.use_model)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/agents/missions/{mission_id}")
def agents_get_mission(mission_id: str) -> dict[str, Any]:
    m = agent_coordinator.get_mission(mission_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    return m


# ---------------------------------------------------------------------------
# Autonomous Task Planning & Execution — Mission Board (Phase 13)
# ---------------------------------------------------------------------------

class TaskPlanIn(BaseModel):
    goal: str
    steps: list[dict[str, Any]] | None = None
    max_steps: int = 12
    max_runtime_seconds: int = 180
    max_tool_calls: int = 20
    background: bool = True
    planning_mode: str = "deterministic"  # deterministic | dynamic


@app.get("/api/cognition/tools")
def cognition_tools() -> dict[str, Any]:
    return {"catalog": cognition_validator.known_tool_catalog()}


class CognitionPlanIn(BaseModel):
    goal: str
    mode: str = "dynamic"  # dynamic | deterministic
    model: str | None = None


@app.post("/api/cognition/plan")
def cognition_generate_plan(req: CognitionPlanIn) -> dict[str, Any]:
    try:
        return cognition_planner.generate_cognitive_plan(req.goal, mode=req.mode, model=req.model)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/tasks/plans")
def tasks_list_plans(limit: int = 20) -> dict[str, Any]:
    return {"plans": task_planner.list_plans(limit=limit)}


@app.post("/api/tasks/plans")
def tasks_create_plan(req: TaskPlanIn) -> dict[str, Any]:
    try:
        step_defs = req.steps
        max_steps = req.max_steps
        max_rt = req.max_runtime_seconds
        max_tools = req.max_tool_calls
        cog_meta: dict[str, Any] | None = None

        if step_defs is None and req.planning_mode == "dynamic":
            cog_res = cognition_planner.generate_cognitive_plan(req.goal, mode="dynamic")
            cog_plan = cog_res["plan"]
            from backend.cognition.schemas import CognitivePlan
            step_defs = cognition_validator.cognitive_plan_to_step_defs(CognitivePlan.model_validate(cog_plan))
            budget = cog_plan.get("execution_budget", {})
            max_steps = min(max_steps, int(budget.get("max_steps", max_steps)))
            max_rt = min(max_rt, int(budget.get("max_runtime_seconds", max_rt)))
            max_tools = min(max_tools, int(budget.get("max_tool_calls", max_tools)))
            cog_meta = {
                "planner_source": cog_res.get("planner_source"),
                "intent_summary": cog_plan.get("intent_summary"),
                "constraints": cog_plan.get("constraints"),
                "fallback_reason": cog_res.get("fallback_reason"),
            }

        if req.background:
            out = task_planner.start_plan_background(
                req.goal,
                steps=step_defs,
                max_steps=max_steps,
                max_runtime_seconds=max_rt,
                max_tool_calls=max_tools,
            )
        else:
            created = task_planner.create_plan(
                req.goal,
                steps=step_defs,
                max_steps=max_steps,
                max_runtime_seconds=max_rt,
                max_tool_calls=max_tools,
            )
            out = task_planner.execute_plan(created["id"])
        if cog_meta:
            out["cognition"] = cog_meta
        return out
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/tasks/plans/{plan_id}")
def tasks_get_plan(plan_id: str) -> dict[str, Any]:
    p = task_planner.get_plan(plan_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Task plan not found")
    return p


@app.post("/api/tasks/plans/{plan_id}/pause")
def tasks_pause_plan(plan_id: str) -> dict[str, Any]:
    p = task_planner.pause_plan(plan_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Task plan not found")
    return p


@app.post("/api/tasks/plans/{plan_id}/resume")
def tasks_resume_plan(plan_id: str, background: bool = True) -> dict[str, Any]:
    p = task_planner.resume_plan(plan_id, background=background)
    if p is None:
        raise HTTPException(status_code=404, detail="Task plan not found")
    return p


@app.post("/api/tasks/plans/{plan_id}/cancel")
def tasks_cancel_plan(plan_id: str) -> dict[str, Any]:
    p = task_planner.cancel_plan(plan_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Task plan not found")
    return p


class ReplanIn(BaseModel):
    reason: str = "bounded_recovery"


@app.post("/api/tasks/plans/{plan_id}/replan")
def tasks_replan(plan_id: str, req: ReplanIn | None = None) -> dict[str, Any]:
    try:
        p = task_planner.replan_plan(plan_id, reason=req.reason if req else "bounded_recovery")
        if p is None:
            raise HTTPException(status_code=404, detail="Task plan not found")
        return p
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/tasks/plans/{plan_id}/artifacts")
def tasks_plan_artifacts(plan_id: str) -> dict[str, Any]:
    arts = task_planner.get_plan_artifacts(plan_id)
    if arts is None:
        raise HTTPException(status_code=404, detail="Task plan not found")
    return {"plan_id": plan_id, "artifacts": arts}


# ---------------------------------------------------------------------------
# Browser Intelligence — Authorized Read-Only Research (Phase 14)
# ---------------------------------------------------------------------------

class BrowserTaskIn(BaseModel):
    objective: str
    urls: list[str]
    authorized: bool = False
    allowed_domains: list[str] | None = None


@app.get("/api/browser/policies")
def browser_policies() -> dict[str, Any]:
    return {
        "mode": "read_only",
        "allowed_domains": browser_intel.DEFAULT_ALLOWED_DOMAINS,
        "blocked_domains": sorted(browser_intel.BLOCKED_DOMAINS),
    }


@app.get("/api/browser/tasks")
def browser_list_tasks(limit: int = 20) -> dict[str, Any]:
    return {"tasks": browser_intel.list_tasks(limit=limit)}


@app.post("/api/browser/tasks")
def browser_run_task(req: BrowserTaskIn) -> dict[str, Any]:
    try:
        return browser_intel.run_browser_task(
            req.objective,
            urls=req.urls,
            authorized=req.authorized,
            allowed_domains=req.allowed_domains,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ---------------------------------------------------------------------------
# Proactive Intelligence — Notifications & Daily Briefing (Phase 15)
# ---------------------------------------------------------------------------

class ProactiveEventIn(BaseModel):
    event_type: str
    title: str
    body: str
    dedup_key: str
    priority: str | None = None
    deep_link: str | None = None
    recommended_action: str | None = None
    cursor_source: str | None = None
    cursor_value: str | None = None


class SnoozeIn(BaseModel):
    minutes: int = 60


@app.get("/api/notifications")
def notifications_list(include_dismissed: bool = False, limit: int = 40) -> dict[str, Any]:
    items = proactive_svc.list_notifications(include_dismissed=include_dismissed, limit=limit)
    return {
        "notifications": items,
        "unread_count": len([n for n in items if not n["is_read"]]),
    }


@app.post("/api/notifications/events")
def notifications_ingest_event(req: ProactiveEventIn) -> dict[str, Any]:
    try:
        return proactive_svc.ingest_event(
            event_type=req.event_type,
            title=req.title,
            body=req.body,
            dedup_key=req.dedup_key,
            priority=req.priority,
            deep_link=req.deep_link,
            recommended_action=req.recommended_action,
            cursor_source=req.cursor_source,
            cursor_value=req.cursor_value,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/notifications/scan")
def notifications_scan() -> dict[str, int]:
    return proactive_svc.scan_proactive_signals()


@app.post("/api/notifications/{notif_id}/read")
def notifications_mark_read(notif_id: int) -> dict[str, Any]:
    res = proactive_svc.mark_read(notif_id)
    if res is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return res


@app.post("/api/notifications/{notif_id}/snooze")
def notifications_snooze(notif_id: int, req: SnoozeIn) -> dict[str, Any]:
    res = proactive_svc.snooze_notification(notif_id, minutes=req.minutes)
    if res is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return res


@app.post("/api/notifications/{notif_id}/dismiss")
def notifications_dismiss(notif_id: int) -> dict[str, Any]:
    res = proactive_svc.dismiss_notification(notif_id)
    if res is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return res


@app.get("/api/briefing/daily")
def briefing_daily() -> dict[str, Any]:
    return proactive_svc.generate_daily_briefing()


# ---------------------------------------------------------------------------
# Intelligent Model Routing (Phase 17)
# ---------------------------------------------------------------------------

class RouteEvaluateIn(BaseModel):
    task_label: str = "manual_route_check"
    complexity: str = "lightweight"   # deterministic | lightweight | complex_reasoning
    sensitivity: str = "private"      # public | private | restricted
    requires_tools: bool = False
    requires_structured_json: bool = False
    context_chars: int = 0
    allow_cloud_override: bool | None = None


class LocalBenchmarkIn(BaseModel):
    model_name: str = "qwen2.5:3b-instruct-q4_K_M"


@app.get("/api/routing/capabilities")
def routing_capabilities() -> dict[str, Any]:
    return {"registry": model_capabilities.CAPABILITY_REGISTRY}


@app.post("/api/routing/benchmark")
def routing_benchmark(req: LocalBenchmarkIn) -> dict[str, Any]:
    return model_capabilities.benchmark_local_model(req.model_name)


# ---------------------------------------------------------------------------
# AEVRIT DEEP RESEARCH (Phase 26)
# ---------------------------------------------------------------------------

class DeepResearchIn(BaseModel):
    objective: str
    mode: str = "quick"  # quick | technical | academic | comparative | career | extended
    urls: list[str] | None = None
    authorized: bool = False


@app.get("/api/research/reports")
def research_list_reports(limit: int = 20) -> dict[str, Any]:
    return {"reports": deep_research.list_reports(limit=limit)}


@app.post("/api/research/run")
def research_run(req: DeepResearchIn) -> dict[str, Any]:
    try:
        return deep_research.run_deep_research(
            req.objective,
            mode=req.mode,
            urls=req.urls,
            authorized=req.authorized,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/research/reports/{report_id}/export")
def research_export(report_id: str, fmt: str = "md") -> Any:
    from fastapi.responses import FileResponse
    try:
        media_type, payload = deep_research.export_report(report_id, fmt=fmt)
        if fmt == "docx":
            return FileResponse(payload, media_type=media_type, filename=f"research_{report_id[:10]}.docx")
        return PlainTextResponse(payload, media_type=media_type)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ---------------------------------------------------------------------------
# AEVRIT FORGE — Natural-Language Workflow Builder (Phase 27)
# ---------------------------------------------------------------------------

class ForgeCompileIn(BaseModel):
    prompt: str
    name: str | None = None
    workflow_id: str | None = None


class ForgeRollbackIn(BaseModel):
    version: int


@app.get("/api/forge/workflows")
def forge_list_workflows() -> dict[str, Any]:
    return {"workflows": forge_builder.list_workflows()}


@app.post("/api/forge/preview")
def forge_preview(req: ForgeCompileIn) -> dict[str, Any]:
    try:
        spec = forge_builder.compile_natural_language(req.prompt, name=req.name)
        dry = forge_builder.dry_run_workflow(spec)
        return {"spec": spec.model_dump(), "dry_run": dry}
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/forge/workflows")
def forge_save(req: ForgeCompileIn) -> dict[str, Any]:
    try:
        return forge_builder.save_workflow(req.prompt, name=req.name, workflow_id=req.workflow_id)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/forge/workflows/{workflow_id}/rollback")
def forge_rollback(workflow_id: str, req: ForgeRollbackIn) -> dict[str, Any]:
    try:
        return forge_builder.rollback_workflow(workflow_id, req.version)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/forge/workflows/{workflow_id}/schedule")
def forge_schedule(workflow_id: str) -> dict[str, Any]:
    try:
        return forge_builder.register_in_scheduler(workflow_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/forge/workflows/{workflow_id}/run-nexus")
def forge_run_nexus(workflow_id: str) -> dict[str, Any]:
    try:
        return forge_builder.run_nexus_workflow(workflow_id)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ---------------------------------------------------------------------------
# AEVRIT VAULT — Privacy & Scoped Memory Audit (Phase 28)
# ---------------------------------------------------------------------------

@app.get("/api/vault/audit")
def vault_audit() -> dict[str, Any]:
    return vault_policy.vault_privacy_audit()


@app.get("/api/diagnostics/summary")
def diagnostics_summary() -> dict[str, Any]:
    """Redacted observability summary with correlation ID, DB integrity, scheduler, and Hermes health."""
    import uuid
    from backend.core import hermes_client
    from backend.database.backup import check_database_integrity, detect_orphaned_artifacts
    from backend.database.models import JobRun, ScheduledJob
    from backend.database.session import session_scope

    cid = uuid.uuid4().hex[:12]
    db_health = check_database_integrity()
    orphans = detect_orphaned_artifacts()
    hermes = hermes_client.runtime_status(live_probe=False)
    kb = kb_ingest.knowledge_stats()
    route_logs = model_router.list_route_logs(limit=10)

    with session_scope() as session:
        jobs = session.execute(select(ScheduledJob)).scalars().all()
        job_names = {j.id: j.name for j in jobs}
        failed_runs = session.execute(
            select(JobRun).where(JobRun.status == "failed").order_by(JobRun.id.desc()).limit(5)
        ).scalars().all()
        failed_list = [
            {"id": r.id, "job_id": r.job_id, "job_name": job_names.get(r.job_id, f"job_{r.job_id}"), "error": (r.error or "")[:160]}
            for r in failed_runs
        ]

    return {
        "correlation_id": cid,
        "backend_health": {"ok": True, "version": SETTINGS.app_version},
        "hermes": {"available": hermes.get("available"), "configured_model": hermes.get("configured_model"), "probe_mode": hermes.get("probe_mode")},
        "integrations": {
            "gmail_connected": gmail_auth.get_credentials() is not None,
            "calendar_connected": calendar_auth.get_credentials() is not None,
            "linkedin_connected": bool(social_connect.linkedin_connection_status().get("connected")),
            "sends_enabled": SENDS_ENABLED,
            "publishes_enabled": PUBLISHES_ENABLED,
            "calendar_writes_enabled": calendar_service.calendar_writes_enabled(),
        },
        "scheduler": {"total_jobs": len(jobs), "enabled_jobs": sum(1 for j in jobs if j.enabled), "recent_failed_runs": failed_list},
        "database": db_health,
        "orphaned_artifacts": {"missing_on_disk_count": orphans["missing_on_disk_count"], "unreferenced_files_count": orphans["unreferenced_files_count"]},
        "knowledge": kb,
        "recent_model_routes": [
            {"task_label": l["task_label"], "decision": l["decision"], "latency_ms": l["latency_ms"], "allowed": l["allowed"]}
            for l in route_logs
        ],
    }


@app.post("/api/diagnostics/backup")
def diagnostics_backup() -> dict[str, Any]:
    """Trigger a verified SQLite online backup."""
    from backend.database.backup import create_verified_backup
    return create_verified_backup()


@app.get("/api/routing/providers")
def routing_providers() -> dict[str, Any]:
    return model_router.get_providers_status()


@app.get("/api/routing/logs")
def routing_logs(limit: int = 30) -> dict[str, Any]:
    return {"logs": model_router.list_route_logs(limit=limit)}


@app.post("/api/routing/evaluate")
def routing_evaluate(req: RouteEvaluateIn) -> dict[str, Any]:
    return model_router.route_task(
        task_label=req.task_label,
        complexity=req.complexity,
        sensitivity=req.sensitivity,
        requires_tools=req.requires_tools,
        context_chars=req.context_chars,
        allow_cloud_override=req.allow_cloud_override,
    )


# ---------------------------------------------------------------------------
# Skills Library — real Hermes SKILL.md management & governed learning
# ---------------------------------------------------------------------------

class SkillIn(BaseModel):
    name: str
    description: str | None = None
    code: str
    origin: str = "authored"  # authored | learned | bundled
    status: str = "active"    # active | quarantined | disabled
    required_tools: list[str] | None = None
    required_permissions: list[str] | None = None


class SkillPatchIn(BaseModel):
    description: str | None = None
    code: str | None = None
    status: str | None = None
    changelog: str | None = None


class CandidateProposeIn(BaseModel):
    name: str
    description: str
    source_task: str
    procedure_steps: list[str]
    required_tools: list[str] | None = None
    required_permissions: list[str] | None = None


class CandidateReviewIn(BaseModel):
    decision: str  # approve | reject
    edited_content: str | None = None


class SkillExecuteIn(BaseModel):
    context: dict[str, Any] | None = None
    use_hermes: bool = False


class SkillRollbackIn(BaseModel):
    version: int


@app.get("/api/skills")
def skills_list() -> dict[str, Any]:
    skills_manager.ensure_default_skills()
    return {"skills": skills_manager.sync_skills_from_disk()}


@app.post("/api/skills")
def skills_create(req: SkillIn) -> dict[str, Any]:
    try:
        return skills_manager.create_skill(
            req.name, req.description, req.code, req.origin, req.status,
            req.required_tools, req.required_permissions,
        )
    except skills_manager.SkillSecurityError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        code = 409 if "already exists" in str(e) else 400
        raise HTTPException(status_code=code, detail=str(e))


@app.get("/api/skills/candidates")
def skills_candidates(status: str | None = None) -> dict[str, Any]:
    return {"candidates": skills_manager.list_candidates(status=status)}


@app.post("/api/skills/candidates")
def skills_candidates_extract() -> dict[str, Any]:
    return {"candidates": skills_manager.extract_candidates_from_outcomes()}


@app.post("/api/skills/candidates/propose")
def skills_candidates_propose(req: CandidateProposeIn) -> dict[str, Any]:
    try:
        return skills_manager.propose_skill_candidate(
            req.name, req.description, req.source_task, req.procedure_steps,
            req.required_tools, req.required_permissions,
        )
    except skills_manager.SkillSecurityError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/skills/candidates/{candidate_id}/review")
def skills_candidates_review(candidate_id: int, req: CandidateReviewIn) -> dict[str, Any]:
    try:
        return skills_manager.review_candidate(candidate_id, req.decision, req.edited_content)
    except skills_manager.SkillSecurityError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.patch("/api/skills/{skill_id}")
def skills_update(skill_id: int, req: SkillPatchIn) -> dict[str, Any]:
    try:
        res = skills_manager.update_skill(
            skill_id, description=req.description, content=req.code,
            status=req.status, changelog=req.changelog,
        )
        if res is None:
            raise HTTPException(status_code=404, detail="Skill not found")
        return res
    except skills_manager.SkillSecurityError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/skills/{skill_id}")
def skills_delete(skill_id: int) -> dict[str, Any]:
    if not skills_manager.delete_skill(skill_id):
        raise HTTPException(status_code=404, detail="Skill not found")
    return {"deleted": True}


@app.get("/api/skills/{skill_id}/versions")
def skills_versions(skill_id: int) -> dict[str, Any]:
    return {"versions": skills_manager.list_skill_versions(skill_id)}


@app.post("/api/skills/{skill_id}/rollback")
def skills_rollback(skill_id: int, req: SkillRollbackIn) -> dict[str, Any]:
    try:
        return skills_manager.rollback_skill(skill_id, req.version)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/skills/{skill_id}/execute")
def skills_execute(skill_id: int, req: SkillExecuteIn | None = None) -> dict[str, Any]:
    try:
        return skills_manager.execute_skill(
            skill_id,
            req.context if req else None,
            use_hermes=bool(req and req.use_hermes),
        )
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


class SkillEvalIn(BaseModel):
    workload_name: str = "representative_workload"
    success: bool = True
    duration_ms: int = 0
    tokens_used: int = 0
    tool_calls: int = 0
    repeated_errors: int = 0
    user_corrections: int = 0
    notes: str | None = None
    skill_version: int | None = None


class SkillOptimizeIn(BaseModel):
    improvement_note: str
    proposed_markdown: str | None = None


@app.post("/api/skills/{skill_id}/eval")
def skills_record_eval(skill_id: int, req: SkillEvalIn) -> dict[str, Any]:
    try:
        return skills_manager.record_skill_eval(
            skill_id=skill_id,
            workload_name=req.workload_name,
            success=req.success,
            duration_ms=req.duration_ms,
            tokens_used=req.tokens_used,
            tool_calls=req.tool_calls,
            repeated_errors=req.repeated_errors,
            user_corrections=req.user_corrections,
            notes=req.notes,
            skill_version=req.skill_version,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/skills/{skill_id}/metrics")
def skills_get_metrics(skill_id: int) -> dict[str, Any]:
    try:
        return skills_manager.get_skill_metrics(skill_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/skills/{skill_id}/compare")
def skills_compare_versions(skill_id: int, v_before: int = 1, v_after: int = 2) -> dict[str, Any]:
    try:
        return skills_manager.compare_skill_versions(skill_id, v_before=v_before, v_after=v_after)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/skills/{skill_id}/optimize")
def skills_propose_optimization(skill_id: int, req: SkillOptimizeIn) -> dict[str, Any]:
    try:
        return skills_manager.propose_skill_optimization(
            skill_id,
            improvement_note=req.improvement_note,
            proposed_markdown=req.proposed_markdown,
        )
    except skills_manager.SkillSecurityError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ---------------------------------------------------------------------------
# Aevrit Connect — Companion workflow persistence
# ---------------------------------------------------------------------------

from backend.database.models import ConnectDraft, ConnectHistory, ConnectCalendar
from sqlalchemy import select


class WhatsAppDraftIn(BaseModel):
    id: str
    contact: str
    body: str
    tone: str
    created: str


@app.get("/api/connect/whatsapp/drafts")
def connect_whatsapp_drafts() -> dict[str, Any]:
    with session_scope() as session:
        drafts = session.execute(
            select(ConnectDraft).where(ConnectDraft.platform == 'whatsapp')
            .order_by(ConnectDraft.created_at.desc())
        ).scalars().all()
        return {"drafts": [{"id": d.id, "contact": d.contact, "body": d.body, "tone": d.tone, "created": d.created_at.isoformat() if d.created_at else None} for d in drafts]}


@app.post("/api/connect/whatsapp/drafts")
def connect_whatsapp_drafts_create(req: WhatsAppDraftIn) -> dict[str, Any]:
    from datetime import datetime, timezone
    with session_scope() as session:
        draft = ConnectDraft(
            id=req.id,
            platform='whatsapp',
            contact=req.contact,
            body=req.body,
            tone=req.tone,
            created_at=datetime.now(timezone.utc),
        )
        session.add(draft)
        return {"saved": True, "id": req.id}


@app.delete("/api/connect/whatsapp/drafts/{draft_id}")
def connect_whatsapp_drafts_delete(draft_id: str) -> dict[str, Any]:
    with session_scope() as session:
        draft = session.get(ConnectDraft, draft_id)
        if draft is None:
            raise HTTPException(status_code=404, detail="Draft not found")
        session.delete(draft)
        return {"deleted": True}


class LinkedInAnalyzeIn(BaseModel):
    title: str
    company: str
    description: str
    tone: str = "professional"


@app.post("/api/connect/linkedin/analyze")
def connect_linkedin_analyze(req: LinkedInAnalyzeIn) -> dict[str, Any]:
    """Analyze user-provided LinkedIn JD against verified profile facts (never scrapes LinkedIn)."""
    facts = career_profile.verified_profile()
    skills = list((facts.get("skill") or {}).values())
    name = (facts.get("basic") or {}).get("name") or "[Your Name]"
    extracted = career_discovery.extract_skills_from_text(f"{req.title} {req.description}")
    user_l = {s.lower(): s for s in skills}
    matching = [s for s in extracted if s.lower() in user_l]
    missing = [s for s in extracted if s.lower() not in user_l]
    skills_phrase = ", ".join(matching[:4]) if matching else (", ".join(skills[:3]) or "AI/ML projects")
    greeting = "Hi [Name]," if req.tone != "direct" else "Hello [Name],"
    closing = (
        "Would you be open to a brief 10-minute chat or sharing any tips on the hiring process?"
        if req.tone == "warm"
        else "I'd welcome the chance to discuss how my verified work aligns with your team."
    )
    outreach = (
        f"{greeting}\n\n"
        f"I noticed the {req.title} role at {req.company} and was excited by the focus on "
        f"{', '.join(extracted[:4]) or 'applied AI'}. My verified background includes hands-on work with {skills_phrase}.\n\n"
        f"{closing}\n\nBest regards,\n{name}"
    )
    return {
        "extracted_skills": extracted,
        "matching_skills": matching,
        "missing_skills": missing,
        "outreach_draft": outreach,
    }


class LinkedInHistoryIn(BaseModel):
    jobTitle: str
    company: str
    draft: str
    created: str


@app.get("/api/connect/linkedin/history")
def connect_linkedin_history() -> dict[str, Any]:
    with session_scope() as session:
        history = session.execute(
            select(ConnectHistory).where(ConnectHistory.platform == 'linkedin')
            .order_by(ConnectHistory.created_at.desc())
        ).scalars().all()
        return {"history": [{"id": h.id, "jobTitle": h.job_title, "company": h.company, "draft": h.draft, "created": h.created_at.isoformat() if h.created_at else None} for h in history]}


@app.post("/api/connect/linkedin/history")
def connect_linkedin_history_create(req: LinkedInHistoryIn) -> dict[str, Any]:
    from datetime import datetime, timezone
    with session_scope() as session:
        record = ConnectHistory(
            platform='linkedin',
            job_title=req.jobTitle,
            company=req.company,
            draft=req.draft,
            created_at=datetime.now(timezone.utc),
        )
        session.add(record)
        session.flush()
        return {"saved": True, "id": record.id}


@app.delete("/api/connect/linkedin/history/{item_id}")
def connect_linkedin_history_delete(item_id: int) -> dict[str, Any]:
    with session_scope() as session:
        rec = session.get(ConnectHistory, item_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="History item not found")
        session.delete(rec)
        return {"deleted": True}


# ---------------------------------------------------------------------------
# Agent Chat — Hermes-backed conversational assistant
# ---------------------------------------------------------------------------

from backend.core import agent_service as agent_svc  # noqa: E402
from backend.core.hermes_client import HermesError  # noqa: E402


class ChatSendIn(BaseModel):
    message: str
    timeout_seconds: int = 180
    mode: str = "auto"


@app.get("/api/agent/engines")
def agent_engines() -> dict[str, Any]:
    """Report available chat engines (fast local Ollama streaming vs Hermes MCP tools)."""
    from backend.core import ollama_client
    local_models = [str(m.get("name") or "") for m in ollama_client.list_models(use_cache=False) if m.get("name")]
    return {
        "ollama_available": len(local_models) > 0,
        "ollama_models": local_models,
        "default_local_model": ollama_client.select_fast_model(),
        "hermes_model": get_settings().hermes_default_model,
    }


@app.post("/api/agent/sessions")
def agent_create_session(req: dict[str, Any] | None = None) -> dict[str, Any]:
    title = (req or {}).get("title")
    return agent_svc.create_session(title)


@app.get("/api/agent/sessions")
def agent_list_sessions(limit: int = 50) -> dict[str, Any]:
    return {"sessions": agent_svc.list_sessions(limit)}


@app.get("/api/agent/sessions/{session_id}")
def agent_get_session(session_id: str) -> dict[str, Any]:
    cs = agent_svc.get_session(session_id)
    if cs is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return cs


@app.get("/api/agent/sessions/{session_id}/messages")
def agent_get_messages(session_id: str) -> dict[str, Any]:
    if agent_svc.get_session(session_id) is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"messages": agent_svc.get_messages(session_id)}


@app.delete("/api/agent/sessions/{session_id}")
def agent_delete_session(session_id: str):
    """Delete a chat session, its runs/events, and its messages."""
    from backend.database.session import session_scope
    from sqlalchemy import delete, select
    from backend.database.models import AgentRun, AgentRunEvent, ChatMessage, ChatSession

    with session_scope() as session:
        run_ids = session.execute(
            select(AgentRun.id).where(AgentRun.session_id == session_id)
        ).scalars().all()
        if run_ids:
            session.execute(delete(AgentRunEvent).where(AgentRunEvent.run_id.in_(run_ids)))
            session.execute(delete(AgentRun).where(AgentRun.id.in_(run_ids)))
        session.execute(delete(ChatMessage).where(ChatMessage.session_id == session_id))
        result = session.execute(delete(ChatSession).where(ChatSession.id == session_id))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Session not found")
    return {"deleted": session_id}


@app.post("/api/agent/sessions/{session_id}/messages")
def agent_send_message(session_id: str, req: ChatSendIn) -> dict[str, Any]:
    try:
        return agent_svc.send_message(session_id, req.message, req.timeout_seconds)
    except agent_svc.AgentServiceError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except HermesError as e:
        raise HTTPException(status_code=503, detail=str(e))


@app.post("/api/agent/sessions/{session_id}/runs")
def agent_start_run(session_id: str, req: ChatSendIn) -> dict[str, Any]:
    try:
        return agent_svc.start_run(session_id, req.message, req.timeout_seconds, mode=req.mode)
    except agent_svc.AgentServiceError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except HermesError as e:
        raise HTTPException(status_code=503, detail=str(e))


@app.get("/api/agent/sessions/{session_id}/runs")
def agent_list_session_runs(session_id: str, limit: int = 25) -> dict[str, Any]:
    if agent_svc.get_session(session_id) is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"runs": agent_svc.list_session_runs(session_id, limit)}


@app.get("/api/agent/runs/{run_id}")
def agent_get_run(run_id: str) -> dict[str, Any]:
    run = agent_svc.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@app.post("/api/agent/runs/{run_id}/cancel")
def agent_cancel_run(run_id: str) -> dict[str, Any]:
    try:
        return agent_svc.cancel_run(run_id)
    except agent_svc.AgentServiceError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/agent/runs/{run_id}/stream")
async def agent_stream_run(run_id: str, after_seq: int = 0):
    """Server-Sent Events stream for durable AgentRun execution updates."""
    import asyncio
    import json as _json
    from fastapi.responses import StreamingResponse

    if agent_svc.get_run(run_id) is None:
        raise HTTPException(status_code=404, detail="Run not found")

    async def event_generator():
        last_seq = after_seq
        terminal_statuses = {"completed", "failed", "cancelled", "interrupted"}
        idle_ticks = 0
        while True:
            status, events = agent_svc.get_run_events(run_id, last_seq)
            if status is None:
                break
            for ev in events:
                last_seq = max(last_seq, ev["seq"])
                data = _json.dumps(ev)
                yield f"id: {ev['seq']}\nevent: {ev['event_type']}\ndata: {data}\n\n"
                idle_ticks = 0
            if status in terminal_statuses and not events:
                break
            idle_ticks += 1
            if idle_ticks % 40 == 0:
                yield ": keepalive\n\n"
            await asyncio.sleep(0.15)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# Social platform authorized connections (WhatsApp / LinkedIn)
# ---------------------------------------------------------------------------

class SocialCallbackIn(BaseModel):
    code: str
    state: str


class WhatsAppSendIn(BaseModel):
    to: str
    body: str
    approval_id: str | None = None


class LinkedInPostIn(BaseModel):
    commentary: str
    visibility: str = "CONNECTIONS"
    approval_id: str | None = None


@app.get("/api/connect/whatsapp/auth/status")
def whatsapp_auth_status() -> dict[str, Any]:
    return social_connect.whatsapp_connection_status()


@app.get("/api/connect/whatsapp/webhook")
def whatsapp_webhook_verify(
    request: Request,
    hub_mode: str = "",
    hub_verify_token: str = "",
    hub_challenge: str = "",
) -> Any:
    """Meta webhook verification endpoint (accepts Meta's dotted hub.* query params and hub_*)."""
    qp = request.query_params
    mode = qp.get("hub.mode") or hub_mode
    token = qp.get("hub.verify_token") or hub_verify_token
    challenge_in = qp.get("hub.challenge") or hub_challenge
    challenge = social_connect.whatsapp_verify_webhook(
        mode, token, challenge_in, SETTINGS.whatsapp_verify_token
    )
    if challenge is None:
        raise HTTPException(status_code=403, detail="Webhook verification failed")
    return PlainTextResponse(challenge)


@app.post("/api/connect/whatsapp/webhook")
async def whatsapp_webhook_inbound(request: Request) -> Any:
    """Receive WhatsApp webhook POST events.

    - Validates Meta's ``X-Hub-Signature-256`` HMAC-SHA256 signature when
      ``AEVRIT_WHATSAPP_APP_SECRET`` is configured (fails closed otherwise).
    - Parses Cloud API v23.0 ``messages`` payloads and persists normalized
      inbound messages with message-id deduplication.
    - Always returns 200 quickly (Meta retries on non-200).
    """
    raw = await request.body()
    signature = request.headers.get("x-hub-signature-256", "")
    if not social_connect.whatsapp_verify_signature(raw, signature):
        raise HTTPException(status_code=403, detail="Invalid or missing X-Hub-Signature-256")
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed JSON payload")
    messages = social_connect.whatsapp_parse_inbound_event(payload)
    saved = []
    for m in messages:
        if m.get("message_id") and social_connect.inbound_store.save_dedup(m):
            saved.append(m["message_id"])
    return {"received": len(messages), "saved": saved}


@app.get("/api/connect/whatsapp/inbound")
def whatsapp_inbound_list(limit: int = 25) -> dict[str, Any]:
    """Recently received WhatsApp messages (deduplicated)."""
    return {"messages": social_connect.inbound_store.recent(limit)}


@app.get("/api/connect/whatsapp/conversations")
def whatsapp_conversations(limit: int = 25) -> dict[str, Any]:
    """Grouped inbound WhatsApp conversations (real received data only)."""
    return {"conversations": social_connect.inbound_store.list_conversations(limit)}


@app.get("/api/connect/whatsapp/conversations/{wa_from}/messages")
def whatsapp_conversation_messages(wa_from: str, limit: int = 50) -> dict[str, Any]:
    return {"wa_from": wa_from, "messages": social_connect.inbound_store.get_messages(wa_from, limit)}


@app.get("/api/connect/capabilities")
def connect_capabilities() -> dict[str, Any]:
    """Unified Communication & Social Platform Capability Registry (AEVRIT 3.4)."""
    from backend.integrations.connect import registry as connect_registry
    return connect_registry.build_capability_registry(
        sends_enabled=SENDS_ENABLED,
        publishes_enabled=PUBLISHES_ENABLED,
    )


@app.get("/api/connect/hub/summary")
def connect_hub_summary() -> dict[str, Any]:
    """Unified Communication Centre summary (real API & local draft counts only)."""
    from backend.integrations.connect import registry as connect_registry
    caps = connect_registry.build_capability_registry(
        sends_enabled=SENDS_ENABLED,
        publishes_enabled=PUBLISHES_ENABLED,
    )
    with session_scope() as session:
        li_hist = session.execute(select(ConnectHistory).where(ConnectHistory.platform == "linkedin")).scalars().all()
    return {
        "capabilities": caps,
        "counts": {
            "linkedin_history_items": len(li_hist),
        },
    }


# ---------------------------------------------------------------------------
# AEVRIT 3.5 — Unified Communication Intelligence & Evening Briefing
# ---------------------------------------------------------------------------

class CommClassifyIn(BaseModel):
    subject: str = ""
    body: str = ""
    sender: str = ""
    use_local_llm: bool = False


class CommSmartReplyIn(BaseModel):
    sender: str = ""
    subject: str = ""
    incoming_text: str
    tone: str = "professional"
    custom_instruction: str = ""


@app.get("/api/comm/overview")
def comm_overview(limit: int = 30) -> dict[str, Any]:
    from backend.comm import intelligence as comm_intel
    return comm_intel.unified_comm_overview(limit=limit)


@app.post("/api/comm/classify")
def comm_classify(req: CommClassifyIn) -> dict[str, Any]:
    from backend.comm import intelligence as comm_intel
    return comm_intel.classify_message(
        subject=req.subject,
        body=req.body,
        sender=req.sender,
        use_local_llm=req.use_local_llm,
    )


@app.post("/api/comm/smart-reply")
def comm_smart_reply(req: CommSmartReplyIn) -> dict[str, Any]:
    from backend.comm import intelligence as comm_intel
    return comm_intel.generate_smart_reply(
        sender=req.sender,
        subject=req.subject,
        incoming_text=req.incoming_text,
        tone=req.tone,
        custom_instruction=req.custom_instruction,
    )


@app.get("/api/briefing/evening")
def briefing_evening() -> dict[str, Any]:
    from backend.comm import intelligence as comm_intel
    return comm_intel.generate_evening_briefing()


@app.post("/api/connect/whatsapp/send")
def whatsapp_send(req: WhatsAppSendIn, request: Request) -> dict[str, Any]:
    """Send WhatsApp text — requires active human approval session + SENDS_ENABLED.

    Blocked by default: WhatsApp real sends require the same trustworthy human-approval
    boundary as Gmail sends (still unqualified; see SECURITY.md limitation #1).
    """
    raise HTTPException(status_code=403, detail="WhatsApp sending is unavailable until Approval Centre execution is qualified.")


@app.get("/api/connect/linkedin/auth/status")
def linkedin_auth_status() -> dict[str, Any]:
    return social_connect.linkedin_connection_status()


@app.delete("/api/connect/linkedin/auth")
def linkedin_disconnect() -> dict[str, Any]:
    social_connect._forget("linkedin")
    return {"disconnected": True}


@app.get("/api/connect/linkedin/auth/start")
def linkedin_auth_start() -> dict[str, Any]:
    try:
        url, state = social_connect.linkedin_build_authorization_url()
        return {"authorization_url": url, "state": state}
    except social_connect.SocialAuthError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/connect/linkedin/auth/callback")
def linkedin_auth_callback(req: SocialCallbackIn) -> dict[str, Any]:
    try:
        return social_connect.linkedin_exchange_code(req.code, req.state)
    except social_connect.SocialAuthError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"LinkedIn OAuth exchange failed: {social_connect._redact_secrets(e)}")


@app.post("/api/connect/linkedin/post")
def linkedin_post(req: LinkedInPostIn, request: Request) -> dict[str, Any]:
    """Prepare an account-bound post for review; never publish from this route."""
    if not PUBLISHES_ENABLED:
        raise HTTPException(status_code=403, detail="LinkedIn publishing is disabled.")
    human_session = _verify_human_auth_session(request.cookies.get("human_session"))
    if not human_session or not human_session.get("account_email"):
        raise HTTPException(status_code=403, detail="Open Approval Centre and authenticate before preparing a post.")
    commentary = req.commentary.strip()
    if not commentary or len(commentary) > 3000 or req.visibility not in {"PUBLIC", "CONNECTIONS"} or req.approval_id:
        raise HTTPException(status_code=400, detail="Provide post text up to 3000 characters and a supported audience.")
    status = social_connect.linkedin_connection_status()
    member = status.get("member_urn")
    if not status.get("connected") or not status.get("has_publish_scope") or not member:
        raise HTTPException(status_code=403, detail="Connect LinkedIn with posting permission first.")
    name = str((status.get("account") or {}).get("name") or "LinkedIn account")[:120]
    payload = {"subject": "LinkedIn post", "to": f"{name} ({member}) · {req.visibility}", "body": commentary,
               "visibility": req.visibility, "member_urn": member}
    record = approvals.request_approval("linkedin_post", payload, source="linkedin", account_email=human_session["account_email"], recipient=member)
    return {"approval_id": record["id"], "status": record["status"], "published": False}


@app.get("/api/agent/runtime")
def agent_runtime_status() -> dict[str, Any]:
    return agent_svc.runtime_status()


# ---------------------------------------------------------------------------
# Desktop / Production Static Frontend Serving (Phase 18)
# ---------------------------------------------------------------------------

class SentinelOcrIn(BaseModel):
    image_base64: str


class VoiceAudioIn(BaseModel):
    audio_base64: str = Field(max_length=1_400_000)


class VoiceSpeechIn(BaseModel):
    text: str = Field(min_length=1, max_length=1500)


class VoiceTtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    voice: str | None = None


class VoiceCommandIn(BaseModel):
    transcript: str = Field(min_length=1, max_length=2000)


@app.get("/api/voice/status")
def voice_status() -> dict[str, Any]:
    from backend.voice.stt import get_stt_status
    from backend.voice.transcription import voice_status as get_voice_status
    from backend.voice.tts import get_tts_status

    base = get_voice_status()
    rt_cfg = runtime_config_svc.get_runtime_config()
    stt = get_stt_status()
    tts = get_tts_status()
    return {
        **base,
        **stt,
        **tts,
        "voice_enabled": bool(rt_cfg.get("voice_enabled", True)),
        "voice_tts_enabled": bool(rt_cfg.get("voice_tts_enabled", True)),
        "telegram_voice_reply": bool(rt_cfg.get("telegram_voice_reply", False)),
    }


@app.post("/api/voice/transcribe")
async def voice_transcribe(request: Request) -> dict[str, Any]:
    from pydantic import ValidationError as PydanticValidationError
    from backend.voice.stt import VoiceBackendUnavailableError, transcribe_audio_bytes
    from backend.voice.transcription import transcribe_audio

    rt_cfg = runtime_config_svc.get_runtime_config()
    if not bool(rt_cfg.get("voice_enabled", True)):
        raise HTTPException(status_code=403, detail="Voice commands are disabled in Settings.")

    ctype = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in ctype:
        form = await request.form()
        upload = form.get("file") or form.get("audio")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(status_code=400, detail="Missing multipart audio file field ('file').")
        raw_bytes = await upload.read()
        raw_dur = form.get("duration_seconds")
        dur_val: float | None = None
        if raw_dur is not None and str(raw_dur).strip():
            try:
                dur_val = float(str(raw_dur))
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid duration_seconds value.")
        try:
            res = await transcribe_audio_bytes(
                raw_bytes,
                content_type=getattr(upload, "content_type", None),
                filename=getattr(upload, "filename", None),
                duration_seconds=dur_val,
            )
            return {**res, "text": res["transcript"]}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except VoiceBackendUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc))

    # Legacy JSON payload: {"audio_base64": "..."}
    try:
        body = await request.json()
        req = VoiceAudioIn.model_validate(body)
    except (ValueError, PydanticValidationError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON voice payload: {exc}")
    try:
        return transcribe_audio(req.audio_base64)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.post("/api/voice/speak")
def voice_speak(req: VoiceSpeechIn) -> Response:
    from backend.voice.transcription import synthesize_speech
    try:
        return Response(synthesize_speech(req.text), media_type="audio/wav", headers={"Cache-Control": "no-store"})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.post("/api/voice/tts")
async def voice_tts(req: VoiceTtsIn) -> Response:
    from backend.voice.tts import VoiceTTSUnavailableError, synthesize_neural_speech

    try:
        audio_bytes, backend_name = await synthesize_neural_speech(req.text, voice=req.voice)
        return Response(
            audio_bytes,
            media_type="audio/mpeg",
            headers={
                "Cache-Control": "no-store",
                "X-JARVIS-TTS-Backend": backend_name,
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except VoiceTTSUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.post("/api/voice/command")
async def voice_command(request: Request) -> dict[str, Any]:
    from pydantic import ValidationError as PydanticValidationError
    from backend.voice.intent_router import route_voice_command
    from backend.voice.stt import VoiceBackendUnavailableError, transcribe_audio_bytes

    rt_cfg = runtime_config_svc.get_runtime_config()
    if not bool(rt_cfg.get("voice_enabled", True)):
        raise HTTPException(status_code=403, detail="Voice commands are disabled in Settings.")

    ctype = (request.headers.get("content-type") or "").lower()
    transcript = ""
    if "multipart/form-data" in ctype:
        form = await request.form()
        upload = form.get("file") or form.get("audio")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(status_code=400, detail="Missing multipart audio file field ('file').")
        raw_bytes = await upload.read()
        raw_dur = form.get("duration_seconds")
        dur_val: float | None = None
        if raw_dur is not None and str(raw_dur).strip():
            try:
                dur_val = float(str(raw_dur))
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid duration_seconds value.")
        try:
            stt_res = await transcribe_audio_bytes(
                raw_bytes,
                content_type=getattr(upload, "content_type", None),
                filename=getattr(upload, "filename", None),
                duration_seconds=dur_val,
            )
            transcript = str(stt_res.get("transcript") or "")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except VoiceBackendUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
    else:
        try:
            body = await request.json()
            req = VoiceCommandIn.model_validate(body)
            transcript = req.transcript
        except (ValueError, PydanticValidationError) as exc:
            raise HTTPException(status_code=400, detail=f"Invalid JSON voice command payload: {exc}")

    return await route_voice_command(transcript)


class NexusToolTestIn(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


class NexusToolStateIn(BaseModel):
    enabled: bool


@app.get("/api/nexus/tools")
def nexus_tools() -> dict[str, Any]:
    from backend.nexus.catalog import list_tools
    return {"tools": list_tools()}


@app.post("/api/nexus/knowledge/search")
def nexus_knowledge_search(req: NexusToolTestIn) -> dict[str, Any]:
    from backend.nexus.catalog import studio_knowledge_search
    try:
        return studio_knowledge_search(req.arguments)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/nexus/tools/{tool_id}/test")
def nexus_test_builtin(tool_id: str, req: NexusToolTestIn) -> dict[str, Any]:
    """Run only fixed, non-sensitive, read-only built-ins; no agent identity is accepted."""
    from backend.nexus.catalog import execute_builtin
    try:
        return execute_builtin(tool_id, req.arguments)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Local tool execution failed") from exc


@app.post("/api/nexus/tools/{tool_id}/state")
def nexus_set_tool_state(tool_id: str, req: NexusToolStateIn) -> dict[str, Any]:
    from backend.nexus.catalog import set_enabled
    try:
        return set_enabled(tool_id, req.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class NexusRoutineIn(BaseModel):
    command: str = Field(max_length=200)


@app.post("/api/nexus/prime/routine")
def nexus_prime_routine(req: NexusRoutineIn) -> dict[str, Any]:
    try:
        return agent_coordinator.execute_nexus_routine(req.command)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Local tool execution failed") from exc


@app.get("/api/nexus/activity")
def nexus_activity() -> dict[str, Any]:
    from sqlalchemy import select
    from backend.database.models import ActivityLog
    with session_scope() as session:
        rows = session.execute(select(ActivityLog).where(ActivityLog.module == "nexus")
                               .order_by(ActivityLog.id.desc()).limit(50)).scalars().all()
        return {"activity": [{"id": row.id, "event": row.event, "detail": row.detail,
                              "created_at": row.created_at.isoformat()} for row in rows]}


@app.post("/api/nexus/servers/bundled-reference/register")
def nexus_register_bundled_reference() -> dict[str, Any]:
    """Probe and register only the bundled, read-only reference server."""
    from backend.nexus.catalog import register_reference
    try:
        return register_reference()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Bundled MCP probe failed") from exc


class SentinelTextIn(BaseModel):
    text: str
    task: str = "summarize"
    source: str = "user-imported image"


@app.post("/api/sentinel/analyze")
def sentinel_analyze(req: SentinelTextIn) -> dict[str, Any]:
    from backend.sentinel import intelligence
    try:
        if req.task == "dates":
            return {"ok": True, **intelligence.dates(req.text)}
        if req.task == "profile":
            return {"ok": True, **intelligence.match_profile(req.text)}
        return intelligence.analyze(req.text, req.task)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sentinel/save-note")
def sentinel_save_note(req: SentinelTextIn) -> dict[str, Any]:
    from backend.sentinel import intelligence
    try:
        return intelligence.save_note(req.text, req.source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sentinel/ocr")
def sentinel_ocr(req: SentinelOcrIn) -> dict[str, Any]:
    """Process only an explicitly supplied image; this endpoint cannot capture a screen."""
    try:
        from backend.sentinel.ocr import extract_image
        return extract_image(req.image_base64)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (RuntimeError, ImportError) as exc:
        raise HTTPException(status_code=503, detail="Local OCR is unavailable") from exc

def _mount_frontend_spa() -> None:
    from pathlib import Path
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    index_html = dist_dir / "index.html"
    assets_dir = dist_dir / "assets"
    if not index_html.exists():
        return
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> Any:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        candidate = (dist_dir / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(dist_dir.resolve())):
            return FileResponse(str(candidate))
        return FileResponse(str(index_html))


# Retire the integration endpoints without deleting their stored data or credentials.
app.router.routes[:] = [route for route in app.router.routes
                        if not getattr(route, "path", "").startswith("/api/connect/whatsapp/")]
_mount_frontend_spa()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=SETTINGS.host, port=SETTINGS.port)
