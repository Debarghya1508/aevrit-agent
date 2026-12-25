"""Bounded, in-memory context primitives; no HTTP or agent access is registered.

This module intentionally does not capture a screen or read the system clipboard.
An integration must establish a real user-consent boundary before invoking it.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PureWindowsPath
from threading import RLock
import secrets
import time
from typing import Protocol
from uuid import uuid4

MAX_TEXT_CHARS = 100_000
MAX_ITEMS = 20


@dataclass(frozen=True)
class ForegroundWindow:
    title: str
    process_id: int
    executable: str


class DesktopProvider(Protocol):
    def foreground(self) -> ForegroundWindow | None: ...
    def displays(self) -> list[dict[str, int]]: ...


class ContextDenied(PermissionError):
    """The request does not have explicit local authorization."""


class ContextStore:
    """Explicitly supplied text only, held in memory until stopped or deleted."""

    def __init__(self, provider: DesktopProvider, exclusions: set[str] | None = None):
        self._provider = provider
        self._excluded = {self._name(value) for value in exclusions or set()}
        self._items: dict[str, dict[str, str]] = {}
        self._active = False
        self._lock = RLock()

    @staticmethod
    def _name(path: str) -> str:
        return PureWindowsPath(path).name.casefold()

    def start(self, *, user_authorized: bool = False) -> None:
        if not user_authorized:
            raise ContextDenied("Explicit user authorization required")
        with self._lock:
            self._active = True

    def stop(self) -> None:
        with self._lock:
            self._active = False
            self._items.clear()

    def _require_active(self) -> None:
        if not self._active:
            raise ContextDenied("Desktop context is disabled")

    def desktop_snapshot(self) -> dict:
        with self._lock:
            self._require_active()
            window = self._provider.foreground()
            if window and self._name(window.executable) in self._excluded:
                raise ContextDenied("Foreground application is excluded")
            return {"foreground": window, "displays": self._provider.displays()}

    def attach_text(self, text: str, *, source: str) -> str:
        """Store only caller-supplied text; never read the clipboard or disk."""
        if source not in {"user_text", "user_clipboard"}:
            raise ValueError("Unrecognized context source")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise ValueError("Text is empty or exceeds the context size limit")
        with self._lock:
            self._require_active()
            if len(self._items) >= MAX_ITEMS:
                raise ValueError("Context item limit reached")
            item_id = uuid4().hex
            self._items[item_id] = {"text": text, "source": source}
            return item_id

    def get(self, item_id: str) -> dict[str, str] | None:
        with self._lock:
            self._require_active()
            item = self._items.get(item_id)
            return item.copy() if item else None

    def delete(self, item_id: str) -> bool:
        with self._lock:
            self._require_active()
            return self._items.pop(item_id, None) is not None


class SessionContextRegistry:
    """In-process, capability-scoped temporary text; not a human-authentication system.

    The caller must bind session capabilities and agent identities to a trusted
    transport before exposing this registry to the UI or an agent.
    """

    def __init__(self, ttl_seconds: float = 600, clock=time.monotonic):
        if ttl_seconds <= 0:
            raise ValueError("Session lifetime must be positive")
        self._ttl = ttl_seconds
        self._clock = clock
        self._sessions: dict[str, dict] = {}
        self._lock = RLock()

    def _purge(self) -> None:
        now = self._clock()
        for token in [key for key, session in self._sessions.items() if session["expires"] <= now]:
            del self._sessions[token]

    def create(self) -> str:
        with self._lock:
            self._purge()
            token = secrets.token_urlsafe(32)
            self._sessions[token] = {"expires": self._clock() + self._ttl, "items": {}, "grants": {}}
            return token

    def _session(self, token: str) -> dict:
        self._purge()
        session = self._sessions.get(token)
        if session is None:
            raise ContextDenied("Session is missing or expired")
        return session

    def put(self, token: str, text: str, source: str) -> str:
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise ValueError("Text is empty or exceeds the context size limit")
        if source not in {"user_text", "user_clipboard", "user_imported_image"}:
            raise ValueError("Unrecognized context source")
        with self._lock:
            session = self._session(token)
            if len(session["items"]) >= MAX_ITEMS:
                raise ValueError("Context item limit reached")
            item_id = uuid4().hex
            session["items"][item_id] = {"text": text, "source": source}
            return item_id

    def grant(self, token: str, item_id: str, agent_id: str) -> None:
        if not agent_id or len(agent_id) > 64:
            raise ValueError("Invalid agent ID")
        with self._lock:
            session = self._session(token)
            if item_id not in session["items"]:
                raise ContextDenied("Context not found")
            session["grants"].setdefault(item_id, set()).add(agent_id)

    def retrieve(self, token: str, item_id: str, agent_id: str) -> dict[str, str]:
        with self._lock:
            session = self._session(token)
            item = session["items"].get(item_id)
            if item is None or agent_id not in session["grants"].get(item_id, set()):
                raise ContextDenied("Context access denied")
            return item.copy()

    def delete(self, token: str, item_id: str) -> bool:
        with self._lock:
            session = self._session(token)
            session["grants"].pop(item_id, None)
            return session["items"].pop(item_id, None) is not None

    def close(self, token: str) -> None:
        with self._lock:
            self._purge()
            self._sessions.pop(token, None)
