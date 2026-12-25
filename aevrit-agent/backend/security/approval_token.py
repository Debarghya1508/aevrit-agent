"""Payload-bound, expiring, single-use approval execution tokens.

Security invariants:
- No hardcoded fallback secret for AEVRIT_APPROVAL_HMAC_KEY.
- When DRY_RUN=false, AEVRIT_APPROVAL_HMAC_KEY (env or protected key file) MUST be set or
  token operations fail closed with PermissionError.
- In DRY_RUN=true, a random key is auto-generated and persisted under secrets/approval_hmac.key.
- Consumed nonces are persisted in SQLite (`used_approval_nonces`) so replay protection
  survives restarts and multi-process access.
- Supports UUID string approval IDs (and numeric IDs coerced to string).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.core.configuration import BASE_DIR, get_settings
from backend.database.models import UsedApprovalNonce
from backend.database.session import session_scope

_KEY_FILE = BASE_DIR / "secrets" / "approval_hmac.key"


def _resolve_hmac_key(*, allow_generate: bool = True) -> bytes:
    """Resolve HMAC signing key strictly from env or protected local key file (never hardcoded)."""
    env_key = os.environ.get("AEVRIT_APPROVAL_HMAC_KEY", "").strip()
    if env_key:
        return env_key.encode("utf-8")

    settings = get_settings()
    if settings.approval_hmac_key.strip():
        return settings.approval_hmac_key.strip().encode("utf-8")

    if _KEY_FILE.exists():
        stored = _KEY_FILE.read_text(encoding="utf-8").strip()
        if stored:
            return stored.encode("utf-8")

    if not settings.dry_run:
        raise PermissionError(
            "AEVRIT_APPROVAL_HMAC_KEY is required when DRY_RUN=false. "
            "Configure it in .env before executing live approvals."
        )

    if not allow_generate:
        raise PermissionError("Approval HMAC signing key is not initialized.")

    _KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    generated = secrets.token_urlsafe(48)
    _KEY_FILE.write_text(generated, encoding="utf-8")
    try:
        os.chmod(_KEY_FILE, 0o600)
    except OSError:
        # Windows ACLs govern file permissions; ignore POSIX chmod failure gracefully.
        pass
    return generated.encode("utf-8")


def _canonical_payload_hash(
    action_type: str,
    destination: str,
    payload: dict[str, Any],
    artifact_hashes: list[str] | None = None,
) -> str:
    canonical = json.dumps(
        {
            "action_type": action_type,
            "destination": destination,
            "payload": payload,
            "artifact_hashes": sorted(artifact_hashes or []),
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def issue_execution_token(
    approval_id: str | int,
    action_type: str,
    destination: str,
    payload: dict[str, Any],
    actor: str,
    ttl_seconds: int = 300,
    artifact_hashes: list[str] | None = None,
) -> dict[str, Any]:
    """Issue a single-use HMAC-bound token tied to exact approval, action, destination, payload, actor, and expiry."""
    clean_actor = (actor or "").strip()
    low_actor = clean_actor.lower()
    if (
        not clean_actor
        or low_actor.startswith("agent:")
        or "aevrit" in low_actor
        or "jarvis" in low_actor
        or low_actor == "system"
    ):
        raise PermissionError("Agent self-approval is forbidden; an explicit human identity is required.")

    aid = str(approval_id).strip()
    if not aid or "." in aid:
        raise ValueError("Invalid approval_id")

    nonce = secrets.token_urlsafe(16)
    exp = int(time.time()) + max(10, int(ttl_seconds))
    p_hash = _canonical_payload_hash(action_type, destination, payload, artifact_hashes=artifact_hashes)
    msg = f"{aid}|{p_hash}|{clean_actor}|{exp}|{nonce}".encode("utf-8")
    key = _resolve_hmac_key(allow_generate=True)
    sig = hmac.new(key, msg, hashlib.sha256).hexdigest()
    token = f"{aid}.{exp}.{nonce}.{sig}"
    return {"token": token, "expires_at": exp, "payload_hash": p_hash, "nonce": nonce}


def _record_consumed_nonce(nonce: str, approval_id: str) -> None:
    """Atomically insert nonce into SQLite `used_approval_nonces` to block replays across restarts."""
    try:
        with session_scope() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            session.add(
                UsedApprovalNonce(
                    nonce=nonce,
                    approval_id=approval_id,
                    consumed_at=datetime.now(timezone.utc),
                )
            )
            session.flush()
    except IntegrityError as exc:
        raise ValueError("Execution token already consumed (replay blocked)") from exc


def consume_execution_token(
    token: str,
    approval_id: str | int,
    action_type: str,
    destination: str,
    payload: dict[str, Any],
    actor: str,
    artifact_hashes: list[str] | None = None,
) -> bool:
    """Verify signature, payload/artifact binding, actor binding, expiry, and DB-persisted single-use nonce."""
    parts = (token or "").split(".")
    if len(parts) != 4:
        raise ValueError("Malformed approval execution token")
    tok_aid, exp_str, nonce, sig = parts
    aid = str(approval_id).strip()
    if tok_aid != aid:
        raise ValueError("Token approval_id mismatch")
    try:
        exp_int = int(exp_str)
    except ValueError as exc:
        raise ValueError("Malformed token expiry") from exc
    if exp_int < int(time.time()):
        raise ValueError("Approval execution token expired")

    clean_actor = (actor or "").strip()
    p_hash = _canonical_payload_hash(action_type, destination, payload, artifact_hashes=artifact_hashes)
    msg = f"{aid}|{p_hash}|{clean_actor}|{exp_str}|{nonce}".encode("utf-8")
    key = _resolve_hmac_key(allow_generate=False)
    expected_sig = hmac.new(key, msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise ValueError("Token signature or bound payload/destination/actor mismatch")

    _record_consumed_nonce(nonce, aid)
    return True
