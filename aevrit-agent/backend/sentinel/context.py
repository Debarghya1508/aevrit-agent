"""Bounded, in-memory context primitives; no HTTP or agent access is registered.

This module intentionally does not capture a screen or read the system clipboard.
An integration must establish a real user-consent boundary before invoking it.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PureWindowsPath
from threading import RLock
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
