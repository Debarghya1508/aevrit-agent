"""AEVRIT SQLAlchemy models — durable local application state."""
from datetime import datetime, timezone
from sqlalchemy import (
    String, Integer, Float, Boolean, Text, DateTime, ForeignKey, JSON, UniqueConstraint, Index,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class IntegrationAccount(Base):
    """Registered external accounts (gmail, etc.) — no raw secrets here."""
    __tablename__ = "integration_accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), index=True)          # gmail | whatsapp | linkedin | instagram
    account_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="disconnected")  # connected|disconnected|error|expired
    scopes: Mapped[list | None] = mapped_column(JSON, nullable=True)
    token_expiry: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Approval(Base):
    """One-time approvals bound to the exact proposed external action."""
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)           # uuid4 hex
    action_type: Mapped[str] = mapped_column(String(64), index=True)        # gmail_send | social_post | ...
    agent_type: Mapped[str] = mapped_column(String(32), default="system_action", index=True)  # job_apply|professor_email|followup_email|system_action
    priority: Mapped[str] = mapped_column(String(16), default="normal")     # low|normal|high|urgent
    match_score: Mapped[float | None] = mapped_column(Float, nullable=True) # 0-100 fit score when applicable
    model_used: Mapped[str | None] = mapped_column(String(96), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_hash: Mapped[str] = mapped_column(String(64), index=True)       # sha256 of canonical payload
    payload: Mapped[dict] = mapped_column(JSON)                             # exact content, attachments & grounded_sources
    approval_token: Mapped[str | None] = mapped_column(String(256), nullable=True)
    execution_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # screenshots, message IDs, errors
    user_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)  # rejection reason / edit feedback
    account_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recipient: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)  # pending|approved|queued|executing|completed|succeeded|needs_human_handoff|failed|outcome_unknown|rejected|cancelled|expired
    source: Mapped[str | None] = mapped_column(String(128), nullable=True)  # which workflow/agent requested it
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExternalAction(Base):
    """Audit record of every executed external action (idempotency + history)."""
    __tablename__ = "external_actions"
    id: Mapped[int] = mapped_column(primary_key=True)
    approval_id: Mapped[str] = mapped_column(ForeignKey("approvals.id"), index=True)
    action_type: Mapped[str] = mapped_column(String(64), index=True)
    payload_hash: Mapped[str] = mapped_column(String(64), index=True)
    result: Mapped[dict] = mapped_column(JSON, nullable=True)               # provider response summary
    success: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Opportunity(Base):
    """Discovered internship/job opportunity with provenance."""
    __tablename__ = "opportunities"
    id: Mapped[int] = mapped_column(primary_key=True)
    dedup_key: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    company: Mapped[str | None] = mapped_column(String(255), nullable=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    required_skills: Mapped[list | None] = mapped_column(JSON, nullable=True)
    preferred_skills: Mapped[list | None] = mapped_column(JSON, nullable=True)
    eligibility: Mapped[str | None] = mapped_column(Text, nullable=True)     # confirmed text only; unknown stays null
    eligibility_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    remote: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    duration: Mapped[str | None] = mapped_column(String(128), nullable=True)
    stipend: Mapped[str | None] = mapped_column(String(128), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    application_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    source: Mapped[str] = mapped_column(String(64))                          # gmail | web | manual
    source_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)  # e.g. gmail message id
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class OpportunityScore(Base):
    """Explainable ranking result for an opportunity."""
    __tablename__ = "opportunity_scores"
    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id"), index=True)
    total: Mapped[float] = mapped_column(Float)
    skill_alignment: Mapped[float] = mapped_column(Float)
    interest_alignment: Mapped[float] = mapped_column(Float)
    eligibility_score: Mapped[float] = mapped_column(Float)
    experience_relevance: Mapped[float] = mapped_column(Float)
    location_score: Mapped[float] = mapped_column(Float)
    deadline_urgency: Mapped[float] = mapped_column(Float)
    matching_skills: Mapped[list | None] = mapped_column(JSON, nullable=True)
    missing_skills: Mapped[list | None] = mapped_column(JSON, nullable=True)
    reasons: Mapped[list | None] = mapped_column(JSON, nullable=True)
    concerns: Mapped[list | None] = mapped_column(JSON, nullable=True)
    suggested_action: Mapped[str | None] = mapped_column(String(255), nullable=True)
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


APPLICATION_STATUSES = [
    "discovered", "shortlisted", "interested", "preparing_application", "ready_for_review",
    "applied", "interview_scheduled", "assessment_pending", "offer_received",
    "rejected", "withdrawn", "archived",
]


class Application(Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id"), index=True)
    status: Mapped[str] = mapped_column(String(32), default="discovered", index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    opportunity: Mapped[Opportunity] = relationship()


class Document(Base):
    """Generated resume/cover-letter versions with provenance over verified profile facts."""
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    doc_type: Mapped[str] = mapped_column(String(32), index=True)            # resume | cover_letter | networking_draft
    opportunity_id: Mapped[int | None] = mapped_column(ForeignKey("opportunities.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(255))
    content_markdown: Mapped[str] = mapped_column(Text)
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    provenance: Mapped[dict | None] = mapped_column(JSON, nullable=True)     # which verified facts were used
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProfileFact(Base):
    """Verified user profile facts with provenance. Never inferred silently."""
    __tablename__ = "profile_facts"
    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(64), index=True)            # education|skill|experience|project|certification|preference|objective
    key: Mapped[str] = mapped_column(String(255))
    value: Mapped[str] = mapped_column(Text)
    provenance: Mapped[str | None] = mapped_column(String(255), nullable=True)  # e.g. "resume_import", "user_confirmed"
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (UniqueConstraint("category", "key", name="uq_fact_category_key"),)


class UserPreference(Base):
    """Learned, user-approved preferences (feedback loop output)."""
    __tablename__ = "user_preferences"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(255), unique=True)
    value: Mapped[str] = mapped_column(Text)
    learned_from: Mapped[str | None] = mapped_column(String(255), nullable=True)  # feedback event ref
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class FeedbackEvent(Base):
    __tablename__ = "feedback_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    target_type: Mapped[str] = mapped_column(String(64), index=True)         # opportunity|email|document
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    feedback: Mapped[str] = mapped_column(String(32))                        # shortlisted|rejected|edited|approved ...
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScheduledJob(Base):
    """Automation registry (APScheduler single scheduling authority with durable metadata)."""
    __tablename__ = "scheduled_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    schedule: Mapped[str] = mapped_column(String(64))                        # human summary
    schedule_spec: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # interval | cron | once
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    workflow: Mapped[str] = mapped_column(String(128))                       # workflow function name
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    is_one_time: Mapped[bool] = mapped_column(Boolean, default=False)
    missed_policy: Mapped[str] = mapped_column(String(24), default="run_once")  # skip | run_once | catch_up
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(32), nullable=True)  # success|failed|skipped|interrupted|cancelled
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_output: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JobRun(Base):
    __tablename__ = "job_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("scheduled_jobs.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="running")       # running|success|failed|skipped|interrupted|cancelled
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    trigger_type: Mapped[str] = mapped_column(String(24), default="scheduled")  # scheduled|manual|missed|recovery
    output: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class EmailCache(Base):
    """Minimal local email metadata cache (headers only — no bodies unless summarized)."""
    __tablename__ = "email_cache"
    id: Mapped[int] = mapped_column(primary_key=True)
    gmail_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    thread_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    from_addr: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # recruiter|deadline|newsletter|interview|other
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)


class SkillRecord(Base):
    """Reusable skills, including agent-learned candidates."""
    __tablename__ = "skill_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    origin: Mapped[str] = mapped_column(String(32), default="authored")      # authored|learned|bundled
    status: Mapped[str] = mapped_column(String(32), default="active")        # active|quarantined|disabled
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    last_executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    success_count: Mapped[int] = mapped_column(Integer, default=0)
    failure_count: Mapped[int] = mapped_column(Integer, default=0)


class NexusToolState(Base):
    """User-controlled state for fixed NEXUS tools; no dynamic executable code."""
    __tablename__ = "nexus_tool_states"
    tool_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ActivityLog(Base):
    __tablename__ = "activity_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    module: Mapped[str] = mapped_column(String(64), index=True)              # mail|career|connect|flow|cortex
    event: Mapped[str] = mapped_column(String(128))
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ConnectDraft(Base):
    """Saved drafts for companion workflows (WhatsApp, etc.)."""
    __tablename__ = "connect_drafts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)    # whatsapp | linkedin | instagram
    contact: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    tone: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ConnectHistory(Base):
    """Outreach history for LinkedIn."""
    __tablename__ = "connect_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)    # linkedin
    job_title: Mapped[str] = mapped_column(String(255))
    company: Mapped[str] = mapped_column(String(255))
    draft: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ConnectCalendar(Base):
    """Content calendar for Instagram."""
    __tablename__ = "connect_calendar"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)    # instagram
    date: Mapped[str] = mapped_column(String(16), index=True)        # YYYY-MM-DD
    caption: Mapped[str] = mapped_column(Text)
    hashtags: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(32), default="scheduled")  # scheduled | posted
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChatSession(Base):
    """Agent Chat conversation session (Hermes-backed)."""
    __tablename__ = "chat_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(128), default="New conversation")
    hermes_session_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_status: Mapped[str | None] = mapped_column(String(32), nullable=True)


class ChatMessage(Base):
    """One message within an Agent Chat session."""
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))                            # user|assistant|system
    content: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # structured payload (e.g. brief cards)


class LocalDraft(Base):
    """Locally saved draft text (not a Gmail draft). Distinct from Gmail drafts.

    Key distinction:
    - Gmail draft: created via Gmail API, visible in Gmail UI, requires OAuth.
    - Local draft: JSON text saved in SQLite, private to AEVRIT, no OAuth needed.
    """
    __tablename__ = "local_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    to: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text)
    thread_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_message_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_gmail_draft: Mapped[bool] = mapped_column(default=False)  # if true, also pushed to Gmail
    gmail_draft_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MemoryEntry(Base):
    """User-controlled persistent memory across preferences, outcomes, and procedures.

    Verified profile facts remain in ProfileFact (A14). Inferred preferences stay
    separate (`approved=False`) and never masquerade as verified facts.
    """
    __tablename__ = "memory_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(48), index=True)  # approved_preference|inferred_preference|task_outcome|reusable_procedure
    key: Mapped[str] = mapped_column(String(255), index=True)
    value: Mapped[str] = mapped_column(Text)
    provenance: Mapped[str] = mapped_column(String(255), default="user")
    approved: Mapped[bool] = mapped_column(Boolean, default=True)
    tags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    sensitivity: Mapped[str] = mapped_column(String(24), default="private")  # public|private|restricted
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_doc_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    superseded_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SkillVersion(Base):
    """Version history for SKILL.md procedures (supports rollback)."""
    __tablename__ = "skill_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skill_records.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    content_markdown: Mapped[str] = mapped_column(Text)
    required_tools: Mapped[list | None] = mapped_column(JSON, nullable=True)
    required_permissions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    changelog: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SkillCandidateRecord(Base):
    """Proposed skill extracted from a verified task outcome, awaiting user review."""
    __tablename__ = "skill_candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), index=True)
    description: Mapped[str] = mapped_column(Text)
    content_markdown: Mapped[str] = mapped_column(Text)
    required_tools: Mapped[list | None] = mapped_column(JSON, nullable=True)
    required_permissions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    source_task: Mapped[str] = mapped_column(String(255))
    provenance: Mapped[str] = mapped_column(String(255), default="task_learning")
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)  # pending|approved|rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CalendarEventDraft(Base):
    """Locally stored editable calendar event draft (never auto-written to Google Calendar)."""
    __tablename__ = "calendar_event_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    event_date: Mapped[str] = mapped_column(String(16))         # YYYY-MM-DD
    start_time: Mapped[str] = mapped_column(String(8), default="10:00")  # HH:MM
    end_time: Mapped[str] = mapped_column(String(8), default="11:00")    # HH:MM
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), default="manual")  # manual | email | opportunity
    source_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="draft")  # draft | approved_pending_write | created
    google_event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class CalendarDeadlineDraftMarker(Base):
    """Remember automated drafts even after a user deletes the draft."""
    __tablename__ = "calendar_deadline_draft_markers"
    opportunity_id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AgentRun(Base):
    """Durable execution record for an agent turn (supports SSE streaming, cancellation & recovery)."""
    __tablename__ = "agent_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id"), index=True)
    user_message: Mapped[str] = mapped_column(Text)
    assistant_message_id: Mapped[int | None] = mapped_column(ForeignKey("chat_messages.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)  # queued|running|completed|failed|cancelled|interrupted
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    hermes_session_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    external_action_occurred: Mapped[bool] = mapped_column(Boolean, default=False)
    tokens: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentRunEvent(Base):
    """Ordered, replayable event log for an AgentRun."""
    __tablename__ = "agent_run_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("agent_runs.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer, index=True)
    event_type: Mapped[str] = mapped_column(String(32), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class KnowledgeSource(Base):
    """Explicitly authorized local folder or document source for KB indexing."""
    __tablename__ = "knowledge_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(String(1024), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sensitivity: Mapped[str] = mapped_column(String(24), default="private")  # public|private|restricted
    last_indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    doc_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default="pending")  # pending|indexed|error|missing
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class KnowledgeDocument(Base):
    """Indexed local document with incremental content hash & metadata."""
    __tablename__ = "knowledge_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_sources.id"), nullable=True, index=True)
    file_path: Mapped[str] = mapped_column(String(1024), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(32), index=True)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    mtime: Mapped[float] = mapped_column(Float, default=0.0)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sensitivity: Mapped[str] = mapped_column(String(24), default="private")
    excluded: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default="indexed")  # indexed|error|excluded
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    indexed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class KnowledgeChunk(Base):
    """Chunked document segment with local vector representation for hybrid retrieval."""
    __tablename__ = "knowledge_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    heading: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content: Mapped[str] = mapped_column(Text)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    embedding_model: Mapped[str] = mapped_column(String(96), default="BAAI/bge-small-en-v1.5")
    vector_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MultiAgentMission(Base):
    """Supervisor-coordinated multi-agent objective execution record (Phase 12)."""
    __tablename__ = "multi_agent_missions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    objective: Mapped[str] = mapped_column(Text)
    supervisor_agent: Mapped[str] = mapped_column(String(32), default="prime")
    status: Mapped[str] = mapped_column(String(24), default="running", index=True)  # running|completed|failed
    selected_agents: Mapped[list | None] = mapped_column(JSON, nullable=True)
    final_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    conflicts_resolved: Mapped[list | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentDelegation(Base):
    """Recorded bounded delegation from supervisor to a specialist agent."""
    __tablename__ = "agent_delegations"
    id: Mapped[int] = mapped_column(primary_key=True)
    mission_id: Mapped[str] = mapped_column(ForeignKey("multi_agent_missions.id"), index=True)
    agent_id: Mapped[str] = mapped_column(String(32), index=True)
    parent_agent_id: Mapped[str] = mapped_column(String(32), default="prime")
    depth: Mapped[int] = mapped_column(Integer, default=1)
    task_description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)  # queued|running|completed|failed|blocked
    permitted_tools_used: Mapped[list | None] = mapped_column(JSON, nullable=True)
    output_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utcnow)


class TaskPlan(Base):
    """Autonomous multi-step DAG goal & execution budget record (Phase 13)."""
    __tablename__ = "task_plans"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    goal: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)  # queued|planning|running|waiting|approval_required|succeeded|failed|interrupted|cancelled
    max_steps: Mapped[int] = mapped_column(Integer, default=12)
    max_runtime_seconds: Mapped[int] = mapped_column(Integer, default=180)
    max_tool_calls: Mapped[int] = mapped_column(Integer, default=20)
    steps_executed: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls_used: Mapped[int] = mapped_column(Integer, default=0)
    checkpoint_seq: Mapped[int] = mapped_column(Integer, default=0)
    replan_count: Mapped[int] = mapped_column(Integer, default=0)
    max_replans: Mapped[int] = mapped_column(Integer, default=2)
    replan_history: Mapped[list | None] = mapped_column(JSON, nullable=True)
    artifacts_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    goal_contract_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    verification_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaskStep(Base):
    """Individual DAG node with dependencies, checkpoints, retry & idempotency policy."""
    __tablename__ = "task_steps"
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("task_plans.id"), index=True)
    step_key: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(255))
    assigned_agent: Mapped[str] = mapped_column(String(32), default="research")
    tool_name: Mapped[str] = mapped_column(String(64), default="knowledge_query")
    depends_on: Mapped[list | None] = mapped_column(JSON, nullable=True)
    idempotent: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    failure_class: Mapped[str | None] = mapped_column(String(48), nullable=True)
    checkpoint_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    deliverable_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BrowserTask(Base):
    """Authorized read-only browser intelligence & research task (Phase 14)."""
    __tablename__ = "browser_tasks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    objective: Mapped[str] = mapped_column(Text)
    authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    mode: Mapped[str] = mapped_column(String(24), default="read_only")
    allowed_domains: Mapped[list | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)  # queued|running|completed|blocked|failed
    visited_sources: Mapped[list | None] = mapped_column(JSON, nullable=True)
    extracted_evidence: Mapped[list | None] = mapped_column(JSON, nullable=True)
    report_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    required_decisions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BrowserActionLog(Base):
    """Immutable audit log of every browser fetch/block action (no cookies or credentials)."""
    __tablename__ = "browser_action_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("browser_tasks.id"), index=True)
    url: Mapped[str] = mapped_column(String(1024))
    domain: Mapped[str] = mapped_column(String(255), index=True)
    action_type: Mapped[str] = mapped_column(String(32))  # fetch_public|extract_structured|policy_blocked
    status: Mapped[str] = mapped_column(String(24))       # allowed|blocked|error
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class NotificationRecord(Base):
    """Persistent proactive notification with deduplication, snooze & deep links (Phase 15)."""
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    dedup_key: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    event_type: Mapped[str] = mapped_column(String(48), index=True)  # important_email|recruiter_response|deadline_approaching|new_opportunity|calendar_conflict|followup_reminder|automation_failure
    priority: Mapped[str] = mapped_column(String(16), default="medium", index=True)  # critical|high|medium|low
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    deep_link: Mapped[str | None] = mapped_column(String(128), nullable=True)
    recommended_action: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    dismissed: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class EventWatermark(Base):
    """Restart-safe event processing watermark so events are not re-emitted after restarts."""
    __tablename__ = "event_watermarks"
    source_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    last_cursor: Mapped[str] = mapped_column(String(255))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SkillEvalRun(Base):
    """Measured workload evaluation for a specific skill version (Phase 16)."""
    __tablename__ = "skill_eval_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skill_records.id"), index=True)
    skill_version: Mapped[int] = mapped_column(Integer, default=1)
    workload_name: Mapped[str] = mapped_column(String(128), index=True)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    repeated_errors: Mapped[int] = mapped_column(Integer, default=0)
    user_corrections: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModelRouteLog(Base):
    """Recorded model routing decision & latency measurement (Phase 17)."""
    __tablename__ = "model_route_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_label: Mapped[str] = mapped_column(String(128))
    complexity: Mapped[str] = mapped_column(String(32))  # deterministic|lightweight|complex_reasoning
    sensitivity: Mapped[str] = mapped_column(String(24))  # public|private|restricted
    decision: Mapped[str] = mapped_column(String(48), index=True)  # deterministic|local_ollama|authorized_cloud|refused_no_compliant_provider
    provider: Mapped[str] = mapped_column(String(48))
    model: Mapped[str] = mapped_column(String(128))
    allowed: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str] = mapped_column(Text)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ResearchReport(Base):
    """Persisted Deep Research report with verified citations & export support (Phase 26)."""
    __tablename__ = "research_reports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    objective: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(24), default="quick", index=True)  # quick|technical|academic|comparative|career|extended
    status: Mapped[str] = mapped_column(String(24), default="completed")
    questions_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    sources_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    report_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    report_markdown: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ForgeWorkflow(Base):
    """Natural-language compiled & versioned workflow (Phase 27)."""
    __tablename__ = "forge_workflows"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    natural_language_prompt: Mapped[str] = mapped_column(Text)
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    spec_json: Mapped[dict] = mapped_column(JSON)
    scheduled_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="draft")  # draft|scheduled|disabled
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ForgeWorkflowVersion(Base):
    """Version snapshot for ForgeWorkflow rollback."""
    __tablename__ = "forge_workflow_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("forge_workflows.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    spec_json: Mapped[dict] = mapped_column(JSON)
    changelog: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UsedApprovalNonce(Base):
    """SQLite-persisted single-use nonce registry preventing approval token replay across restarts."""
    __tablename__ = "used_approval_nonces"
    nonce: Mapped[str] = mapped_column(String(128), primary_key=True)
    approval_id: Mapped[str] = mapped_column(String(36), index=True)
    consumed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ApprovalEvent(Base):
    """Structured execution & review event log powering SSE/WebSocket live approval streams."""
    __tablename__ = "approval_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    approval_id: Mapped[str] = mapped_column(ForeignKey("approvals.id"), index=True)
    level: Mapped[str] = mapped_column(String(16), default="info")  # debug|info|warning|error
    stage: Mapped[str] = mapped_column(String(48), default="lifecycle")
    message: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RuntimeConfig(Base):
    """Persisted non-secret runtime overrides (dry_run, daily caps, cooldowns) surviving restarts."""
    __tablename__ = "runtime_config"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value_json: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class LLMUsageLog(Base):
    """Per-request token, latency, failover, and estimated cost log for the multi-model router."""
    __tablename__ = "llm_usage_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    agent_type: Mapped[str] = mapped_column(String(48), index=True)
    provider: Mapped[str] = mapped_column(String(48), index=True)
    model: Mapped[str] = mapped_column(String(128))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProfessorContact(Base):
    """Academic outreach CRM record with 30-day cooldown & reply-checked follow-up tracking."""
    __tablename__ = "professor_contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    institution: Mapped[str | None] = mapped_column(String(255), nullable=True)
    department: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    homepage_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    openalex_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    semantic_scholar_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    research_topics: Mapped[list | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="discovered", index=True)  # discovered|drafted|sent|replied|cooldown|declined
    last_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    followup_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_thread_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PaperSource(Base):
    """Verified academic paper stored verbatim from OpenAlex, Semantic Scholar, or arXiv."""
    __tablename__ = "paper_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    professor_id: Mapped[int] = mapped_column(ForeignKey("professor_contacts.id"), index=True)
    source_api: Mapped[str] = mapped_column(String(32), index=True)  # openalex|semantic_scholar|arxiv
    external_id: Mapped[str] = mapped_column(String(255), index=True)
    title: Mapped[str] = mapped_column(String(512))
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    venue: Mapped[str | None] = mapped_column(String(255), nullable=True)
    url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    abstract_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_response: Mapped[dict] = mapped_column(JSON)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JobApplicationRun(Base):
    """Audit & screenshot log of each dry-run or live Playwright job application execution."""
    __tablename__ = "job_application_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id"), index=True)
    approval_id: Mapped[str] = mapped_column(ForeignKey("approvals.id"), index=True)
    application_url: Mapped[str] = mapped_column(String(1024), index=True)
    ats_type: Mapped[str | None] = mapped_column(String(32), nullable=True)  # greenhouse|lever|ashby|rss|generic
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)  # queued|executing|completed|needs_human_handoff|failed
    dry_run: Mapped[bool] = mapped_column(Boolean, default=True)
    screenshot_paths: Mapped[list | None] = mapped_column(JSON, nullable=True)
    form_fields: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    handoff_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ArxivPreprint(Base):
    """Fresh arXiv preprint tracked by the daily Research Radar watcher."""
    __tablename__ = "arxiv_preprints"
    id: Mapped[int] = mapped_column(primary_key=True)
    arxiv_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # canonical without vN
    version: Mapped[str] = mapped_column(String(16), default="v1")
    title: Mapped[str] = mapped_column(String(1024))
    authors: Mapped[list | None] = mapped_column(JSON, nullable=True)
    categories: Mapped[list | None] = mapped_column(JSON, nullable=True)
    abstract: Mapped[str] = mapped_column(Text, default="")
    pdf_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    abs_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    relevance_score: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    relevance_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    matched_topics: Mapped[list | None] = mapped_column(JSON, nullable=True)
    local_pdf_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outreach_approval_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("approvals.id", ondelete="SET NULL"), nullable=True
    )
    raw_xml: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PreprintChunk(Base):
    """Page-level overlapping text chunk extracted from an indexed arXiv PDF."""
    __tablename__ = "preprint_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    preprint_id: Mapped[int] = mapped_column(
        ForeignKey("arxiv_preprints.id", ondelete="CASCADE"), index=True
    )
    page_number: Mapped[int] = mapped_column(Integer, default=1)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    content: Mapped[str] = mapped_column(Text)
    embedding_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ResearchBriefing(Base):
    """Generated 5-bullet morning research briefing over fresh arXiv preprints."""
    __tablename__ = "research_briefings"
    id: Mapped[int] = mapped_column(primary_key=True)
    briefing_date: Mapped[str] = mapped_column(String(16), index=True)  # YYYY-MM-DD
    headline: Mapped[str] = mapped_column(String(512), default="")
    bullets: Mapped[list | None] = mapped_column(JSON, nullable=True)
    top_preprint_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    model_used: Mapped[str | None] = mapped_column(String(128), nullable=True)
    telegram_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PrepDossier(Base):
    """Reply-triggered or manual Interview & Lab-Meeting Prep Dossier (Phase 6D)."""
    __tablename__ = "prep_dossiers"
    id: Mapped[int] = mapped_column(primary_key=True)
    dossier_type: Mapped[str] = mapped_column(String(32), index=True)  # job_interview | lab_meeting
    professor_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("professor_contacts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    application_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("applications.id", ondelete="SET NULL"), nullable=True, index=True
    )
    opportunity_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    trigger_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(255))
    event_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    structured_content: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    grounded_sources: Mapped[list | None] = mapped_column(JSON, nullable=True)
    markdown_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    calendar_approval_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    model_used: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="ready", index=True)  # ready | archived
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SkillEvolutionRun(Base):
    """Auditable SKILL.md self-evolution diff proposal & rollback record (Phase 6E)."""
    __tablename__ = "skill_evolution_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    skill_name: Mapped[str] = mapped_column(String(128), index=True)
    baseline_sha256: Mapped[str] = mapped_column(String(64))
    proposed_sha256: Mapped[str] = mapped_column(String(64))
    unified_diff: Mapped[str] = mapped_column(Text, default="")
    metrics_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rationale: Mapped[str] = mapped_column(Text, default="")
    approval_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("approvals.id", ondelete="SET NULL"), nullable=True, index=True
    )
    backup_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="proposed", index=True)  # proposed|applied|dry_run_applied|rejected|rolled_back
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


Index("ix_opportunity_deadline", Opportunity.deadline)
