"""Persisted RuntimeConfig service — live SQLite source of truth for safety & rate-limit settings.

Non-secret operational settings (`dry_run`, daily caps, cooldowns) are persisted in the
`runtime_config` SQLite table so changes via `PATCH /api/config/runtime` survive restarts.
On first boot (missing rows), values fall back to `Settings` defaults from `.env` / code.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from backend.core.configuration import get_settings
from backend.database.models import RuntimeConfig
from backend.database.session import session_scope

EDITABLE_KEYS = (
    "dry_run",
    "daily_email_cap",
    "daily_job_app_cap",
    "professor_cooldown_days",
    "followup_delay_days",
    "auto_tailor_resume",
    "auto_prep_dossier",
    "voice_enabled",
    "voice_tts_enabled",
    "telegram_voice_reply",
    "playwright_sandbox_mode",
)


def is_hmac_key_explicitly_configured() -> bool:
    """Return True only if AEVRIT_APPROVAL_HMAC_KEY is explicitly set in environment or Settings."""
    if os.environ.get("AEVRIT_APPROVAL_HMAC_KEY", "").strip():
        return True
    settings = get_settings()
    return bool(settings.approval_hmac_key.strip())


def _defaults() -> dict[str, Any]:
    s = get_settings()
    return {
        "dry_run": bool(s.dry_run),
        "daily_email_cap": int(s.daily_email_cap),
        "daily_job_app_cap": int(s.daily_job_app_cap),
        "professor_cooldown_days": int(s.professor_cooldown_days),
        "followup_delay_days": int(s.followup_delay_days),
        "auto_tailor_resume": True,
        "auto_prep_dossier": True,
        "voice_enabled": True,
        "voice_tts_enabled": True,
        "telegram_voice_reply": False,
        "playwright_sandbox_mode": "auto",
    }


def _coerce_value(key: str, raw: Any) -> Any:
    if key in ("dry_run", "auto_tailor_resume", "auto_prep_dossier", "voice_enabled", "voice_tts_enabled", "telegram_voice_reply"):
        if not isinstance(raw, bool):
            raise ValueError(f"{key} must be a boolean")
        return raw
    if key in ("daily_email_cap", "daily_job_app_cap", "professor_cooldown_days", "followup_delay_days"):
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValueError(f"{key} must be an integer")
        if raw < 1 or raw > 1000:
            raise ValueError(f"{key} must be between 1 and 1000")
        return raw
    if key == "playwright_sandbox_mode":
        if not isinstance(raw, str) or raw.strip().lower() not in {"auto", "docker_required", "local"}:
            raise ValueError("playwright_sandbox_mode must be one of: auto, docker_required, local")
        return raw.strip().lower()
    raise ValueError(f"Unsupported runtime config key: {key}")


def get_runtime_config() -> dict[str, Any]:
    """Read live runtime config from SQLite, falling back to Settings defaults for unset keys."""
    cfg = _defaults()
    updated_at: str | None = None
    with session_scope() as session:
        rows = session.execute(select(RuntimeConfig)).scalars().all()
        for row in rows:
            if row.key in EDITABLE_KEYS and isinstance(row.value_json, dict) and "value" in row.value_json:
                cfg[row.key] = row.value_json["value"]
            if row.updated_at is not None:
                iso = row.updated_at.isoformat()
                if updated_at is None or iso > updated_at:
                    updated_at = iso

    settings = get_settings()
    cfg["allow_cloud_processing"] = bool(settings.allow_cloud_processing)
    cfg["hmac_key_configured"] = is_hmac_key_explicitly_configured()
    cfg["effective_calendar_writes_enabled"] = (not cfg["dry_run"]) and bool(settings.calendar_writes_enabled)
    cfg["effective_linkedin_publishes_enabled"] = (not cfg["dry_run"]) and bool(settings.linkedin_publishes_enabled)
    cfg["updated_at"] = updated_at
    return cfg


def update_runtime_config(updates: dict[str, Any]) -> dict[str, Any]:
    """Validate and persist runtime config overrides into SQLite.

    Fail-closed invariant: rejects setting `dry_run=False` with ValueError (mapped to HTTP 400)
    if `AEVRIT_APPROVAL_HMAC_KEY` is not explicitly configured in the environment.
    """
    if not updates:
        return get_runtime_config()

    validated: dict[str, Any] = {}
    for key, val in updates.items():
        if key not in EDITABLE_KEYS:
            raise ValueError(f"Unsupported runtime config key: {key}")
        if val is None:
            continue
        validated[key] = _coerce_value(key, val)

    if validated.get("dry_run") is False and not is_hmac_key_explicitly_configured():
        raise ValueError(
            "Cannot disable DRY_RUN: AEVRIT_APPROVAL_HMAC_KEY is not explicitly configured in the environment."
        )

    now = datetime.now(timezone.utc)
    with session_scope() as session:
        for key, val in validated.items():
            existing = session.get(RuntimeConfig, key)
            if existing is None:
                session.add(RuntimeConfig(key=key, value_json={"value": val}, updated_at=now))
            else:
                existing.value_json = {"value": val}
                existing.updated_at = now
        session.flush()

    return get_runtime_config()
