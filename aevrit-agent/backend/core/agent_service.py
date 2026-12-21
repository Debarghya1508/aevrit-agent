"""Agent service — conversation sessions backed by the Hermes runtime.

Manages chat sessions in SQLite, invokes Hermes via the controlled
subprocess adapter, persists messages and tracks status.
"""
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from backend.core import hermes_client
from backend.core.configuration import get_settings
from backend.database.models import AgentRun, AgentRunEvent, ChatMessage, ChatSession
from backend.database.session import session_scope


class AgentServiceError(Exception):
    pass


# In-memory registry of active run cancellation flags (keyed by run_id)
_ACTIVE_RUNS_LOCK = threading.Lock()
_ACTIVE_CANCELS: dict[str, threading.Event] = {}


def create_session(title: str | None = None) -> dict[str, Any]:
    session_id = uuid.uuid4().hex
    with session_scope() as session:
        cs = ChatSession(id=session_id, title=(title or "New conversation")[:100],
                         created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
        session.add(cs)
        session.flush()
        return _session_dict(cs)


def list_sessions(limit: int = 50) -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(
            select(ChatSession).order_by(ChatSession.updated_at.desc()).limit(limit)
        ).scalars().all()
        return [_session_dict(r) for r in rows]


def get_session(session_id: str) -> dict[str, Any] | None:
    with session_scope() as session:
        cs = session.get(ChatSession, session_id)
        return _session_dict(cs) if cs else None


def get_messages(session_id: str) -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(
            select(ChatMessage).where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at.asc())
        ).scalars().all()
        return [_message_dict(r) for r in rows]


def _complete_local_read(session_id: str, message: str, builder, name: str) -> dict[str, Any]:
    if get_session(session_id) is None:
        raise AgentServiceError(f"Session {session_id} not found")
    started = time.monotonic()
    content, details = builder()
    duration_ms = int((time.monotonic() - started) * 1000)
    run_id, now = uuid.uuid4().hex, datetime.now(timezone.utc)
    with session_scope() as session:
        cs = session.get(ChatSession, session_id)
        if cs is None:
            raise AgentServiceError(f"Session {session_id} not found")
        session.add(ChatMessage(session_id=session_id, role="user", content=message, created_at=now))
        reply = ChatMessage(session_id=session_id, role="assistant", content=content,
                            meta={name: details}, duration_ms=duration_ms, created_at=now)
        session.add(reply)
        session.flush()
        run = AgentRun(id=run_id, session_id=session_id, user_message=message,
                       status="completed", model=f"deterministic:{name}", assistant_message_id=reply.id,
                       duration_ms=duration_ms, created_at=now, started_at=now, finished_at=now)
        session.add(run)
        session.add(AgentRunEvent(run_id=run_id, seq=1, event_type="run_started",
                                  payload={"run_id": run_id, "session_id": session_id,
                                           "model": f"deterministic:{name}", "engine": name}, created_at=now))
        session.add(AgentRunEvent(run_id=run_id, seq=2, event_type="tool_completed",
                                  payload={"name": name, "status": details['status']}, created_at=now))
        session.add(AgentRunEvent(run_id=run_id, seq=3, event_type="run_completed",
                                  payload={"run_id": run_id, "duration_ms": duration_ms, "engine": name}, created_at=now))
        cs.updated_at = now
        cs.last_status = "ok" if details['status'] in ('ok', 'empty', 'partial') else "error"
        session.flush()
        return _run_dict(run)


def send_message(session_id: str, message: str, timeout_seconds: int = 180) -> dict[str, Any]:
    """Send a user message to the Hermes runtime and persist the exchange.
    
    Multi-turn: uses Hermes session ID for true context continuity.
    """
    with session_scope() as session:
        cs = session.get(ChatSession, session_id)
        if cs is None:
            raise AgentServiceError(f"Session {session_id} not found")
        session.add(ChatMessage(
            session_id=session_id, role="user", content=message,
            created_at=datetime.now(timezone.utc),
        ))
        cs.updated_at = datetime.now(timezone.utc)
        # Title the session from the first user message
        if cs.title == "New conversation":
            cs.title = message[:80]

    from backend.integrations.gmail.voice_search import is_internship_search, search_reply as search_gmail
    if is_internship_search(message):
        started = time.monotonic()
        content, details = search_gmail()
        with session_scope() as session:
            cs = session.get(ChatSession, session_id)
            if cs is None:
                raise AgentServiceError(f"Session {session_id} vanished")
            reply = ChatMessage(session_id=session_id, role="assistant", content=content,
                                meta={"gmail_search": details}, duration_ms=int((time.monotonic() - started) * 1000),
                                created_at=datetime.now(timezone.utc))
            session.add(reply)
            cs.updated_at = datetime.now(timezone.utc)
            session.flush()
            return _message_dict(reply)

    # Deterministic brief tool: route briefing intents before any engine choice.
    from backend.brief.tool import build_brief, is_brief_request, render_brief_text
    if is_brief_request(message):
        if get_session(session_id) is None:
            raise AgentServiceError(f"Session {session_id} not found")
        started = time.monotonic()
        brief = build_brief()
        duration_ms = int((time.monotonic() - started) * 1000)
        with session_scope() as session:
            cs = session.get(ChatSession, session_id)
            if cs is None:
                raise AgentServiceError(f"Session {session_id} vanished")
            reply = ChatMessage(
                session_id=session_id,
                role="assistant",
                content=render_brief_text(brief),
                duration_ms=duration_ms,
                meta={"brief": brief},
                created_at=datetime.now(timezone.utc),
            )
            session.add(reply)
            cs.updated_at = datetime.now(timezone.utc)
            session.flush()
            return _message_dict(reply)

    from backend.knowledge.voice_search import knowledge_query, search_reply
    query = knowledge_query(message)
    if query is not None:
        started = time.monotonic()
        content, details = search_reply(query)
        with session_scope() as session:
            cs = session.get(ChatSession, session_id)
            if cs is None:
                raise AgentServiceError(f"Session {session_id} vanished")
            reply = ChatMessage(session_id=session_id, role="assistant", content=content,
                                meta={"knowledge_search": details},
                                duration_ms=int((time.monotonic() - started) * 1000),
                                created_at=datetime.now(timezone.utc))
            session.add(reply)
            cs.updated_at = datetime.now(timezone.utc)
            session.flush()
            return _message_dict(reply)

    # Privacy-first engine selection (never leak private messages to cloud when allow_cloud_processing=False)
    from backend.core import ollama_client
    engine, ollama_model = ollama_client.choose_chat_engine(message, mode="auto")
    if engine == "blocked_privacy":
        result = hermes_client.HermesResult(
            ok=False,
            error=(
                "Blocked by privacy policy: allow_cloud_processing=False and no compliant "
                "local Ollama model is currently available."
            ),
            duration_ms=0,
        )
    elif engine == "ollama" and ollama_model:
        result = ollama_client.run_chat_stream(
            [
                {"role": "system", "content": "You are AEVRIT, a concise, helpful, privacy-first personal AI assistant running locally."},
                {"role": "user", "content": message},
            ],
            model=ollama_model,
            timeout_seconds=timeout_seconds,
        )
    else:
        # Use Hermes session ID for true multi-turn context continuity
        result = hermes_client.run_prompt(
            message,
            timeout_seconds=timeout_seconds,
            hermes_session_id=cs.hermes_session_id,
        )

    with session_scope() as session:
        cs = session.get(ChatSession, session_id)
        if cs is None:
            raise AgentServiceError(f"Session {session_id} vanished")
        reply = ChatMessage(
            session_id=session_id,
            role="assistant",
            content=result.output if result.ok else "",
            error=result.error or None,
            duration_ms=result.duration_ms,
            created_at=datetime.now(timezone.utc),
        )
        session.add(reply)
        cs.updated_at = datetime.now(timezone.utc)
        # Persist Hermes session ID for continuity
        if result.session_id:
            cs.hermes_session_id = result.session_id
        session.flush()
        cs.last_status = "ok" if result.ok else "error"
        return _message_dict(reply)


def runtime_status() -> dict[str, Any]:
    return hermes_client.runtime_status()


def _append_event(run_id: str, seq: int, event_type: str, payload: dict[str, Any]) -> None:
    with session_scope() as session:
        session.add(
            AgentRunEvent(
                run_id=run_id,
                seq=seq,
                event_type=event_type,
                payload=payload,
                created_at=datetime.now(timezone.utc),
            )
        )


def recover_interrupted_runs() -> int:
    """Mark any queued/running runs from a prior process as interrupted."""
    now = datetime.now(timezone.utc)
    count = 0
    with session_scope() as session:
        rows = session.execute(
            select(AgentRun).where(AgentRun.status.in_(["queued", "running"]))
        ).scalars().all()
        for r in rows:
            r.status = "interrupted"
            r.error = "Backend restarted while run was in progress."
            r.finished_at = now
            max_seq = (
                session.execute(
                    select(AgentRunEvent.seq)
                    .where(AgentRunEvent.run_id == r.id)
                    .order_by(AgentRunEvent.seq.desc())
                    .limit(1)
                ).scalar_one_or_none()
                or 0
            )
            session.add(
                AgentRunEvent(
                    run_id=r.id,
                    seq=max_seq + 1,
                    event_type="run_failed",
                    payload={"error": r.error, "interrupted": True},
                    created_at=now,
                )
            )
            count += 1
    return count


def start_run(
    session_id: str,
    message: str,
    timeout_seconds: int = 180,
    mode: str = "auto",
) -> dict[str, Any]:
    """Create a durable AgentRun and execute it asynchronously with real streaming events.

    `mode`:
      - 'auto': Fast local Ollama (token streaming) for everyday chat; Hermes for MCP/tool workflows.
      - 'local': Direct local Ollama stream.
      - 'hermes': Full Hermes CLI with MCP tools.
    """
    from backend.core import ollama_client

    settings = get_settings()

    from backend.integrations.gmail.voice_search import is_internship_search, search_reply as search_gmail
    if is_internship_search(message):
        return _complete_local_read(session_id, message, search_gmail, 'gmail_search')

    # Deterministic brief tool (fast path): no engine, no LLM guessing.
    from backend.brief.tool import build_brief, is_brief_request, render_brief_text
    if is_brief_request(message):
        if get_session(session_id) is None:
            raise AgentServiceError(f"Session {session_id} not found")
        started = time.monotonic()
        brief = build_brief()
        duration_ms = int((time.monotonic() - started) * 1000)
        run_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc)
        with session_scope() as session:
            cs = session.get(ChatSession, session_id)
            if cs is None:
                raise AgentServiceError(f"Session {session_id} not found")
            session.add(ChatMessage(session_id=session_id, role="user", content=message, created_at=now))
            reply = ChatMessage(
                session_id=session_id, role="assistant",
                content=render_brief_text(brief), duration_ms=duration_ms,
                meta={"brief": brief}, created_at=now,
            )
            session.add(reply)
            session.flush()
            run = AgentRun(
                id=run_id, session_id=session_id, user_message=message,
                status="completed", model="deterministic:brief",
                assistant_message_id=reply.id, duration_ms=duration_ms,
                created_at=now, started_at=now, finished_at=now,
            )
            session.add(run)
            session.add(AgentRunEvent(run_id=run_id, seq=1, event_type="run_started",
                                      payload={"run_id": run_id, "session_id": session_id,
                                               "model": "deterministic:brief", "engine": "brief"},
                                      created_at=now))
            session.add(AgentRunEvent(run_id=run_id, seq=2, event_type="brief_ready",
                                      payload={"brief": brief}, created_at=now))
            session.add(AgentRunEvent(run_id=run_id, seq=3, event_type="run_completed",
                                      payload={"run_id": run_id, "duration_ms": duration_ms,
                                               "engine": "deterministic_brief"},
                                      created_at=now))
            cs.updated_at = now
            cs.last_status = "ok"
            session.flush()
            return _run_dict(run)

    from backend.knowledge.voice_search import knowledge_query, search_reply
    query = knowledge_query(message)
    if query is not None:
        if get_session(session_id) is None:
            raise AgentServiceError(f"Session {session_id} not found")
        started = time.monotonic()
        content, details = search_reply(query)
        duration_ms = int((time.monotonic() - started) * 1000)
        run_id, now = uuid.uuid4().hex, datetime.now(timezone.utc)
        with session_scope() as session:
            cs = session.get(ChatSession, session_id)
            if cs is None:
                raise AgentServiceError(f"Session {session_id} not found")
            session.add(ChatMessage(session_id=session_id, role="user", content=message, created_at=now))
            reply = ChatMessage(session_id=session_id, role="assistant", content=content,
                                meta={"knowledge_search": details}, duration_ms=duration_ms, created_at=now)
            session.add(reply)
            session.flush()
            run = AgentRun(id=run_id, session_id=session_id, user_message=message,
                           status="completed", model="deterministic:knowledge", assistant_message_id=reply.id,
                           duration_ms=duration_ms, created_at=now, started_at=now, finished_at=now)
            session.add(run)
            session.add(AgentRunEvent(run_id=run_id, seq=1, event_type="run_started",
                                      payload={"run_id": run_id, "session_id": session_id,
                                               "model": "deterministic:knowledge", "engine": "knowledge"}, created_at=now))
            session.add(AgentRunEvent(run_id=run_id, seq=2, event_type="tool_completed",
                                      payload={"name": "knowledge.search", "status": details['status']}, created_at=now))
            session.add(AgentRunEvent(run_id=run_id, seq=3, event_type="run_completed",
                                      payload={"run_id": run_id, "duration_ms": duration_ms, "engine": "knowledge"}, created_at=now))
            cs.updated_at = now
            cs.last_status = "ok" if details['status'] in ('ok', 'empty') else "error"
            session.flush()
            return _run_dict(run)

    engine, ollama_model = ollama_client.choose_chat_engine(message, mode=mode)
    active_model = ollama_model if engine == "ollama" and ollama_model else settings.hermes_default_model

    run_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    hermes_sid: str | None = None
    history_msgs: list[dict[str, str]] = []

    with session_scope() as session:
        cs = session.get(ChatSession, session_id)
        if cs is None:
            raise AgentServiceError(f"Session {session_id} not found")
        hermes_sid = cs.hermes_session_id
        session.add(
            ChatMessage(
                session_id=session_id,
                role="user",
                content=message,
                created_at=now,
            )
        )
        cs.updated_at = now
        if cs.title == "New conversation":
            cs.title = message[:80]

        if engine == "ollama":
            recent = (
                session.execute(
                    select(ChatMessage)
                    .where(ChatMessage.session_id == session_id)
                    .order_by(ChatMessage.created_at.desc())
                    .limit(12)
                )
                .scalars()
                .all()
            )
            raw_hist = [
                {"role": "assistant" if m.role == "assistant" else "user", "content": m.content}
                for m in reversed(recent)
                if m.content
            ]
            history_msgs = ollama_client.trim_history_to_budget(raw_hist, max_chars=8000)

        run = AgentRun(
            id=run_id,
            session_id=session_id,
            user_message=message,
            status="queued",
            model=active_model,
            hermes_session_id=hermes_sid,
            created_at=now,
        )
        session.add(run)
        session.flush()
        run_dict = _run_dict(run)

    cancel_ev = threading.Event()
    with _ACTIVE_RUNS_LOCK:
        _ACTIVE_CANCELS[run_id] = cancel_ev

    def _worker() -> None:
        seq = 0

        def next_seq() -> int:
            nonlocal seq
            seq += 1
            return seq

        try:
            with session_scope() as session:
                r = session.get(AgentRun, run_id)
                if r:
                    r.status = "running"
                    r.started_at = datetime.now(timezone.utc)

            _append_event(
                run_id,
                next_seq(),
                "run_started",
                {"run_id": run_id, "session_id": session_id, "model": active_model, "engine": engine},
            )

            def _on_stream_event(ev_type: str, payload: dict[str, Any]) -> None:
                if ev_type == "init":
                    return
                _append_event(run_id, next_seq(), ev_type, payload)

            if engine == "blocked_privacy":
                from backend.core.hermes_client import HermesResult
                result = HermesResult(
                    ok=False,
                    error=(
                        "Blocked by privacy policy: allow_cloud_processing=False and no compliant "
                        "local Ollama model is currently available."
                    ),
                    duration_ms=0,
                )
            elif engine == "ollama" and ollama_model:
                sys_prompt = {
                    "role": "system",
                    "content": (
                        "You are AEVRIT, a concise, helpful, privacy-first personal AI assistant running locally. "
                        "Do not fabricate facts or claim to have executed external actions."
                    ),
                }
                result = ollama_client.run_chat_stream(
                    [sys_prompt, *history_msgs],
                    model=ollama_model,
                    timeout_seconds=timeout_seconds,
                    on_event=_on_stream_event,
                    cancel_event=cancel_ev,
                )
            else:
                result = hermes_client.run_prompt_stream(
                    message,
                    model=settings.hermes_default_model,
                    timeout_seconds=timeout_seconds,
                    hermes_session_id=hermes_sid,
                    on_event=_on_stream_event,
                    cancel_event=cancel_ev,
                )

            finished = datetime.now(timezone.utc)
            with session_scope() as session:
                r = session.get(AgentRun, run_id)
                cs = session.get(ChatSession, session_id)
                if r is None or cs is None:
                    return

                reply = ChatMessage(
                    session_id=session_id,
                    role="assistant",
                    content=result.output if (result.ok or result.cancelled) else "",
                    error=result.error or None,
                    duration_ms=result.duration_ms,
                    created_at=finished,
                )
                session.add(reply)
                session.flush()

                r.assistant_message_id = reply.id
                r.duration_ms = result.duration_ms
                r.tokens = result.tokens
                r.finished_at = finished
                if result.session_id:
                    r.hermes_session_id = result.session_id
                    cs.hermes_session_id = result.session_id

                if result.cancelled:
                    r.status = "cancelled"
                    r.error = result.error or "Run cancelled by user"
                    cs.last_status = "cancelled"
                elif result.ok:
                    r.status = "completed"
                    cs.last_status = "ok"
                else:
                    r.status = "failed"
                    r.error = result.error or "Execution failed"
                    cs.last_status = "error"
                cs.updated_at = finished
                ext_action = r.external_action_occurred

            if result.cancelled:
                _append_event(
                    run_id,
                    next_seq(),
                    "run_cancelled",
                    {
                        "run_id": run_id,
                        "external_action_occurred": ext_action,
                        "duration_ms": result.duration_ms,
                    },
                )
            elif result.ok:
                _append_event(
                    run_id,
                    next_seq(),
                    "run_completed",
                    {
                        "run_id": run_id,
                        "duration_ms": result.duration_ms,
                        "tokens": result.tokens,
                        "session_id": result.session_id,
                    },
                )
            else:
                _append_event(
                    run_id,
                    next_seq(),
                    "run_failed",
                    {"run_id": run_id, "error": result.error or "Execution failed"},
                )
        except Exception as exc:
            finished = datetime.now(timezone.utc)
            with session_scope() as session:
                r = session.get(AgentRun, run_id)
                if r:
                    r.status = "failed"
                    r.error = str(exc)
                    r.finished_at = finished
            _append_event(run_id, next_seq(), "run_failed", {"run_id": run_id, "error": str(exc)})
        finally:
            with _ACTIVE_RUNS_LOCK:
                _ACTIVE_CANCELS.pop(run_id, None)

    threading.Thread(target=_worker, daemon=True, name=f"aevrit-run-{run_id[:8]}").start()
    return run_dict


def cancel_run(run_id: str) -> dict[str, Any]:
    with _ACTIVE_RUNS_LOCK:
        ev = _ACTIVE_CANCELS.get(run_id)
        if ev:
            ev.set()

    with session_scope() as session:
        r = session.get(AgentRun, run_id)
        if r is None:
            raise AgentServiceError(f"Run {run_id} not found")
        if r.status == "queued" and ev is None:
            r.status = "cancelled"
            r.error = "Run cancelled before execution"
            r.finished_at = datetime.now(timezone.utc)
        return _run_dict(r)


def get_run(run_id: str) -> dict[str, Any] | None:
    with session_scope() as session:
        r = session.get(AgentRun, run_id)
        if r is None:
            return None
        events = session.execute(
            select(AgentRunEvent)
            .where(AgentRunEvent.run_id == run_id)
            .order_by(AgentRunEvent.seq.asc())
        ).scalars().all()
        out = _run_dict(r)
        out["events"] = [_event_dict(e) for e in events]
        return out


def list_session_runs(session_id: str, limit: int = 25) -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(
            select(AgentRun)
            .where(AgentRun.session_id == session_id)
            .order_by(AgentRun.created_at.desc())
            .limit(limit)
        ).scalars().all()
        return [_run_dict(r) for r in rows]


def get_run_events(run_id: str, after_seq: int = 0) -> tuple[str | None, list[dict[str, Any]]]:
    with session_scope() as session:
        r = session.get(AgentRun, run_id)
        if r is None:
            return None, []
        rows = session.execute(
            select(AgentRunEvent)
            .where(AgentRunEvent.run_id == run_id, AgentRunEvent.seq > after_seq)
            .order_by(AgentRunEvent.seq.asc())
        ).scalars().all()
        return r.status, [_event_dict(e) for e in rows]


def _run_dict(r: AgentRun) -> dict[str, Any]:
    return {
        "id": r.id,
        "session_id": r.session_id,
        "user_message": r.user_message,
        "assistant_message_id": r.assistant_message_id,
        "status": r.status,
        "model": r.model,
        "hermes_session_id": r.hermes_session_id,
        "external_action_occurred": r.external_action_occurred,
        "tokens": r.tokens,
        "duration_ms": r.duration_ms,
        "error": r.error,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "started_at": r.started_at.isoformat() if r.started_at else None,
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
    }


def _event_dict(e: AgentRunEvent) -> dict[str, Any]:
    return {
        "id": e.id,
        "run_id": e.run_id,
        "seq": e.seq,
        "event_type": e.event_type,
        "payload": e.payload,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


def _session_dict(cs: ChatSession) -> dict[str, Any]:
    return {
        "id": cs.id, "title": cs.title,
        "hermes_session_id": getattr(cs, "hermes_session_id", None),
        "created_at": cs.created_at.isoformat() if cs.created_at else None,
        "updated_at": cs.updated_at.isoformat() if cs.updated_at else None,
        "last_status": getattr(cs, "last_status", None),
    }


def _message_dict(m: ChatMessage) -> dict[str, Any]:
    return {
        "id": m.id,
        "session_id": m.session_id,
        "role": m.role,
        "content": m.content,
        "error": m.error,
        "duration_ms": m.duration_ms,
        "meta": getattr(m, "meta", None),
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }
