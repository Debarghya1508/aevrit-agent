"""Payload-bound, expiring, single-use approval execution tokens with anti-replay & self-approval guards."""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from typing import Any

_EPHEMERAL_SECRET = secrets.token_bytes(32)
_USED_NONCES: set[str] = set()
_NONCE_LOCK = threading.Lock()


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
    approval_id: int,
    action_type: str,
    destination: str,
    payload: dict[str, Any],
    actor: str,
    ttl_seconds: int = 300,
    artifact_hashes: list[str] | None = None,
) -> dict[str, Any]:
    """Issue a single-use HMAC-bound token tied to exact action, destination, payload, artifacts, actor, and expiry."""
    clean_actor = (actor or "").strip()
    low_actor = clean_actor.lower()
    if not clean_actor or low_actor.startswith("agent:") or "aevrit" in low_actor or low_actor == "system":
        raise PermissionError("Agent self-approval is forbidden; an explicit human identity is required.")

    nonce = secrets.token_urlsafe(16)
    exp = int(time.time()) + max(10, int(ttl_seconds))
    p_hash = _canonical_payload_hash(action_type, destination, payload, artifact_hashes=artifact_hashes)
    msg = f"{approval_id}|{p_hash}|{clean_actor}|{exp}|{nonce}".encode("utf-8")
    key = os.environ.get("AEVRIT_APPROVAL_HMAC_KEY", "").encode("utf-8") or _EPHEMERAL_SECRET
    sig = hmac.new(key, msg, hashlib.sha256).hexdigest()
    token = f"{approval_id}.{exp}.{nonce}.{sig}"
    return {"token": token, "expires_at": exp, "payload_hash": p_hash, "nonce": nonce}


def consume_execution_token(
    token: str,
    approval_id: int,
    action_type: str,
    destination: str,
    payload: dict[str, Any],
    actor: str,
    artifact_hashes: list[str] | None = None,
) -> bool:
    """Verify signature, payload/artifact binding, actor binding, expiry, and single-use nonce atomically."""
    parts = (token or "").split(".")
    if len(parts) != 4:
        raise ValueError("Malformed approval execution token")
    tok_aid_str, exp_str, nonce, sig = parts
    if int(tok_aid_str) != int(approval_id):
        raise ValueError("Token approval_id mismatch")
    if int(exp_str) < int(time.time()):
        raise ValueError("Approval execution token expired")

    clean_actor = (actor or "").strip()
    p_hash = _canonical_payload_hash(action_type, destination, payload, artifact_hashes=artifact_hashes)
    msg = f"{approval_id}|{p_hash}|{clean_actor}|{exp_str}|{nonce}".encode("utf-8")
    key = os.environ.get("AEVRIT_APPROVAL_HMAC_KEY", "").encode("utf-8") or _EPHEMERAL_SECRET
    expected_sig = hmac.new(key, msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise ValueError("Token signature or bound payload/destination/actor mismatch")

    with _NONCE_LOCK:
        if nonce in _USED_NONCES:
            raise ValueError("Execution token already consumed (replay blocked)")
        _USED_NONCES.add(nonce)
    return True
