"""Agent service — conversation sessions backed by the Hermes runtime.

Manages chat sessions in SQLite, invokes Hermes via the controlled
subprocess adapter, persists messages and tracks status.
"""
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from backend.core import hermes_client
from backend.database.models import ChatSession, ChatMessage
from backend.database.session import session_scope


class AgentServiceError(Exception):
    pass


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

    # Use Hermes session ID for true multi-turn context continuity
    result = hermes_client.run_prompt(
        message, 
        timeout_seconds=timeout_seconds,
        hermes_session_id=cs.hermes_session_id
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
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }
