"""Hard approval gate & safe execution guard layer.

NON-NEGOTIABLE INVARIANT:
No external side effect may execute unless the corresponding `Approval` row in SQLite has:
  - `status == "approved"`
  - non-null `decided_at`
  - non-empty human `actor` (never agent/system/jarvis/aevrit)
  - valid cryptographic `approval_token` bound to exact payload, action_type, destination, and actor
  - matching canonical `payload_hash` (blocks stale hash after inline edits)

Any violation raises `PermissionError`.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from backend.approvals.guards import run_staging_guards
from backend.core.runtime_config import get_runtime_config
from backend.database.models import Approval
from backend.database.session import session_scope
from backend.security.approval_token import consume_execution_token


def _canonical_approval_hash(payload: dict[str, Any]) -> str:
    canonical_payload = {k: v for k, v in (payload or {}).items() if v is not None}
    encoded = json.dumps(canonical_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _validate_human_actor(actor: str | None) -> str:
    clean = (actor or "").strip()
    low = clean.lower()
    if (
        not clean
        or low.startswith("agent:")
        or "aevrit" in low
        or "jarvis" in low
        or low == "system"
    ):
        raise PermissionError(
            "Hard approval gate violation: explicit human actor is required (agent/system actors rejected)."
        )
    return clean


def approval_destination(approval: Approval) -> str:
    """Derive canonical destination string bound into the HMAC approval token."""
    payload = approval.payload or {}
    if approval.recipient:
        return str(approval.recipient).strip()
    if payload.get("to"):
        return str(payload["to"]).strip()
    if payload.get("application_url"):
        return str(payload["application_url"]).strip()
    return str(approval.action_type).strip()


def assert_executable_approval(
    approval_id: str,
    *,
    actor: str | None,
    payload: dict[str, Any] | None = None,
    destination: str | None = None,
    token: str | None = None,
    consume_token: bool = True,
    artifact_hashes: list[str] | None = None,
    enforce_guards: bool = True,
) -> dict[str, Any]:
    """Verify the hard approval gate before any external side effect.

    Raises `PermissionError` on ANY gate violation (status, decided_at, actor, missing/invalid/
    replayed token, or stale payload hash).
    """
    clean_actor = _validate_human_actor(actor)

    with session_scope() as session:
        approval = session.get(Approval, approval_id)
        if approval is None:
            raise PermissionError(f"Hard approval gate violation: approval '{approval_id}' not found.")
        if approval.status != "approved":
            raise PermissionError(
                f"Hard approval gate violation: approval '{approval_id}' status is '{approval.status}', expected 'approved'."
            )
        if approval.decided_at is None:
            raise PermissionError(
                f"Hard approval gate violation: approval '{approval_id}' has null decided_at timestamp."
            )

        stored_payload = dict(approval.payload or {})
        effective_payload = dict(payload) if payload is not None else stored_payload
        expected_hash = _canonical_approval_hash(effective_payload)
        stored_hash = _canonical_approval_hash(stored_payload)
        if approval.payload_hash != stored_hash or approval.payload_hash != expected_hash:
            raise PermissionError(
                f"Hard approval gate violation: payload hash mismatch for approval '{approval_id}' "
                "(stale hash or payload mutated after approval)."
            )

        tok = (token if token is not None else approval.approval_token or "").strip()
        if not tok:
            raise PermissionError(
                f"Hard approval gate violation: approval '{approval_id}' is missing cryptographic approval_token."
            )

        dest = (destination if destination is not None else approval_destination(approval)).strip()
        action_type = approval.action_type
        agent_type = approval.agent_type
        recipient = approval.recipient

        snapshot = {
            "id": approval.id,
            "action_type": action_type,
            "agent_type": agent_type,
            "payload": stored_payload,
            "payload_hash": approval.payload_hash,
            "destination": dest,
            "recipient": recipient,
            "account_email": approval.account_email,
            "status": approval.status,
            "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
        }

    # Verify cryptographic token signature, payload/destination/actor binding, and expiry.
    # If consume_token=True, atomically records the nonce in SQLite `used_approval_nonces`.
    if consume_token:
        try:
            consume_execution_token(
                token=tok,
                approval_id=approval_id,
                action_type=action_type,
                destination=dest,
                payload=stored_payload,
                actor=clean_actor,
                artifact_hashes=artifact_hashes,
            )
        except Exception as exc:
            raise PermissionError(f"Hard approval gate violation: {exc}") from exc
    else:
        # Non-consuming verification check (for preflight inspection)
        from backend.security.approval_token import _canonical_payload_hash, _resolve_hmac_key
        import hashlib as _hl
        import hmac as _hmac
        import time as _time

        parts = tok.split(".")
        if len(parts) != 4:
            raise PermissionError("Hard approval gate violation: malformed approval token.")
        tok_aid, exp_str, nonce, sig = parts
        if tok_aid != str(approval_id).strip():
            raise PermissionError("Hard approval gate violation: token approval_id mismatch.")
        try:
            exp_int = int(exp_str)
        except ValueError as exc:
            raise PermissionError("Hard approval gate violation: malformed token expiry.") from exc
        if exp_int < int(_time.time()):
            raise PermissionError("Hard approval gate violation: approval token expired.")
        p_hash = _canonical_payload_hash(action_type, dest, stored_payload, artifact_hashes=artifact_hashes)
        msg = f"{tok_aid}|{p_hash}|{clean_actor}|{exp_str}|{nonce}".encode("utf-8")
        key = _resolve_hmac_key(allow_generate=False)
        expected_sig = _hmac.new(key, msg, _hl.sha256).hexdigest()
        if not _hmac.compare_digest(sig, expected_sig):
            raise PermissionError("Hard approval gate violation: token signature or binding mismatch.")

    if enforce_guards:
        run_staging_guards(
            agent_type=agent_type,
            action_type=action_type,
            payload=stored_payload,
            recipient=recipient,
            exclude_approval_id=approval_id,
        )

    snapshot["dry_run"] = bool(get_runtime_config()["dry_run"])
    return snapshot
