"""AEVRIT FastAPI backend — Aevrit Studio API server (loopback only)."""
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.approvals import service as approvals
from backend.approvals.service import ApprovalError
from backend.core.configuration import get_settings
from backend.database.session import init_db, session_scope
from backend.database.models import Approval
from backend.integrations.gmail import auth as gmail_auth
from backend.integrations.gmail import service as gmail
from backend.career import discovery as career_discovery
from backend.career import applications as career_applications
from backend.career import profile as career_profile
from backend.career import ranking as career_ranking
from backend.documents import resume_generator
from backend.documents import cover_letter_generator
from backend.automation import scheduler as flow_scheduler
from backend.automation import workflows as flow_workflows

SETTINGS = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    approvals.expire_stale()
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
        "whatsapp": {"connected": False, "status": "not_configured"},
        "linkedin": {"connected": False, "status": "companion_only"},
        "instagram": {"connected": False, "status": "not_configured"},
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
# Gmail read APIs (Studio Smart Inbox)
# ---------------------------------------------------------------------------

@app.get("/api/gmail/messages")
def gmail_messages(query: str = "", max_results: int = 25, page_token: str | None = None,
                   label: str | None = None) -> dict[str, Any]:
    """Paginated message list with filters. Supports: is:unread, is:important, category:primary, etc."""
    try:
        messages, next_token = gmail.list_messages(query=query, max_results=max_results, page_token=page_token, label=label)
        return {"messages": [m.__dict__ for m in messages], "next_page_token": next_token}
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))


@app.get("/api/gmail/threads/{thread_id}")
def gmail_thread(thread_id: str) -> dict[str, Any]:
    """Full thread view for conversation threading."""
    try:
        return {"messages": gmail.get_thread(thread_id)}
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


@app.post("/api/gmail/reply/prepare")
def gmail_prepare_reply(message_id: str) -> dict[str, Any]:
    """Prepare a thread-aware reply skeleton (no send)."""
    try:
        return gmail.prepare_reply(message_id)
    except gmail.GmailNotAuthorized as e:
        raise HTTPException(status_code=401, detail=str(e))


@app.post("/api/approvals")
def create_approval(req: ApprovalIn) -> dict[str, Any]:
    """Model or Studio requests approval to send. Returns pending approval."""
    return approvals.request_approval(
        action_type="gmail_send",
        payload={"to": req.to, "subject": req.subject, "body": req.body},
        source="studio",
    )


@app.get("/api/approvals")
def list_approvals(status: str | None = None) -> dict[str, Any]:
    return {"approvals": approvals.list_approvals(status)}


class DecisionIn(BaseModel):
    decision: str  # approve | reject | cancel


@app.post("/api/approvals/{approval_id}/decision")
def decide_approval(approval_id: str, req: DecisionIn) -> dict[str, Any]:
    try:
        return approvals.decide(approval_id, req.decision)
    except ApprovalError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/approvals/{approval_id}/execute")
def execute_approval(approval_id: str) -> dict[str, Any]:
    """Execute an approved action exactly once. Verifies binding before sending."""
    with session_scope() as session:
        approval = session.get(Approval, approval_id)
        if approval is None:
            raise HTTPException(status_code=404, detail="Approval not found")
        if approval.status != "approved":
            raise HTTPException(status_code=400, detail=f"Approval not approved (status={approval.status})")
        payload = dict(approval.payload)
        action_type = approval.action_type
        ph = approval.payload_hash

    if approvals.has_executed(ph):
        raise HTTPException(status_code=409, detail="This action was already executed (idempotency guard)")

    try:
        if action_type == "gmail_send":
            result = gmail.send_approved(
                payload["to"], payload["subject"], payload["body"], payload.get("thread_id")
            )
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported action type: {action_type}")
        approvals.record_action(approval_id, action_type, ph, success=True, result=result)
        return {"executed": True, "result": result}
    except ApprovalError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        approvals.record_action(approval_id, action_type, ph, success=False, error=str(e))
        raise HTTPException(status_code=502, detail=f"Execution failed: {e}")


# ---------------------------------------------------------------------------
# Aevrit Career — opportunities, ranking, applications, profile
# ---------------------------------------------------------------------------

@app.post("/api/career/discover")
def career_discover() -> dict[str, Any]:
    """Scan authorized Gmail for new opportunities (deterministic dedup)."""
    return career_discovery.discover_from_gmail()


class OpportunityIn(BaseModel):
    title: str
    company: str | None = None
    url: str | None = None
    description: str | None = None
    deadline: str | None = None  # ISO date


@app.post("/api/career/opportunities")
def career_add_opportunity(req: OpportunityIn) -> dict[str, Any]:
    deadline = None
    if req.deadline:
        from datetime import datetime
        deadline = datetime.fromisoformat(req.deadline)
    return career_discovery.add_manual_opportunity(
        req.title, req.company, req.url, req.description, deadline
    )


@app.get("/api/career/opportunities")
def career_list_opportunities(limit: int = 100, source: str | None = None) -> dict[str, Any]:
    opps = career_discovery.list_opportunities(limit, source)
    profile = _ranking_profile()
    return {"opportunities": career_ranking.rank(opps, profile)}


def _ranking_profile() -> dict[str, Any]:
    """Build the ranking profile from verified facts + preferences."""
    facts = career_profile.verified_profile()
    skills = list(facts.get("skill", {}).keys())
    prefs = facts.get("preference", {})
    return {
        "skills": skills,
        "interests": career_ranking.DEFAULT_INTERESTS,
        "preferred_locations": [v for v in prefs.values()],
        "experience_keywords": list(facts.get("experience", {}).keys()),
    }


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
def documents_list() -> dict[str, Any]:
    from sqlalchemy import select
    from backend.database.models import Document
    with session_scope() as session:
        docs = session.execute(select(Document).order_by(Document.created_at.desc()).limit(50)).scalars().all()
        return {"documents": [{
            "id": d.id, "doc_type": d.doc_type, "title": d.title,
            "opportunity_id": d.opportunity_id, "version": d.version,
            "file_path": d.file_path,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        } for d in docs]}


# ---------------------------------------------------------------------------
# Aevrit Flow — scheduler status and control
# ---------------------------------------------------------------------------

@app.get("/api/flow/jobs")
def flow_jobs() -> dict[str, Any]:
    return {"jobs": flow_scheduler.list_jobs()}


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


@app.post("/api/flow/run/{job_name}")
def flow_run_now(job_name: str) -> dict[str, Any]:
    """Run a scheduled workflow immediately (manual trigger)."""
    output = flow_scheduler.run_job(job_name)
    if output is None:
        raise HTTPException(status_code=404, detail="Job not found or disabled")
    return output


# ---------------------------------------------------------------------------
# Agent Chat — Hermes-backed conversational assistant
# ---------------------------------------------------------------------------

from backend.core import agent_service as agent_svc  # noqa: E402
from backend.core.hermes_client import HermesError  # noqa: E402


class ChatSendIn(BaseModel):
    message: str
    timeout_seconds: int = 180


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


@app.post("/api/agent/sessions/{session_id}/messages")
def agent_send_message(session_id: str, req: ChatSendIn) -> dict[str, Any]:
    try:
        return agent_svc.send_message(session_id, req.message, req.timeout_seconds)
    except agent_svc.AgentServiceError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except HermesError as e:
        raise HTTPException(status_code=503, detail=str(e))


@app.get("/api/agent/runtime")
def agent_runtime_status() -> dict[str, Any]:
    return agent_svc.runtime_status()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=SETTINGS.host, port=SETTINGS.port)
