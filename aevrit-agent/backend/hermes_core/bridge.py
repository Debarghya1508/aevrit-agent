"""Unified Hermes Core Bridge & Feedback-to-Memory loop.

Connects `backend/core/hermes_client.py` with `backend/memory/store.py` so that:
- Edits and rejections recorded via `Reject + Teach Agent` persist cleanly in SQLite memory.
- Both `prof_outreach/drafter.py` and `job_hunter/scorer.py` retrieve the exact same
  structured feedback rules on subsequent runs.
- Prompts dispatched to Hermes CLI can be enriched with those active feedback rules.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from backend.core import hermes_client
from backend.memory import store as memory_store

AGENT_TAG_ALIASES: dict[str, set[str]] = {
    "professor_email": {"professor_email", "prof_outreach"},
    "followup_email": {"followup_email", "professor_email", "prof_outreach"},
    "job_apply": {"job_apply", "job_hunter"},
}


def record_feedback_memory(
    agent_type: str,
    feedback: str,
    *,
    approval_id: str | None = None,
    category: str = "approved_preference",
    extra_tags: list[str] | None = None,
) -> dict[str, Any] | None:
    """Persist user rejection/edit feedback into memory tagged by `agent_type`."""
    clean_feedback = (feedback or "").strip()
    if not clean_feedback:
        return None
    norm_agent = (agent_type or "system_action").strip().lower()
    digest = hashlib.sha256(f"{norm_agent}:{clean_feedback}".encode("utf-8")).hexdigest()[:12]
    key = f"feedback:{norm_agent}:{approval_id[:8] if approval_id else digest}"
    tags = [norm_agent, "reject_teach_agent", *(extra_tags or [])]
    # Deduplicate tags preserving order
    dedup_tags = list(dict.fromkeys(str(t).strip().lower() for t in tags if str(t).strip()))

    entry = memory_store.upsert_memory(
        category=category,
        key=key,
        value=clean_feedback[:1200],
        provenance="user",
        approved=True,
        confidence=1.0,
        tags=dedup_tags,
    )
    return entry


def get_agent_feedback_rules(agent_type: str, limit: int = 8) -> list[str]:
    """Retrieve structured feedback rules from memory matching `agent_type`."""
    norm_agent = (agent_type or "").strip().lower()
    accepted_tags = AGENT_TAG_ALIASES.get(norm_agent, {norm_agent} if norm_agent else set())
    if not accepted_tags:
        return []
    try:
        entries = memory_store.list_memory(limit=100)
    except Exception:
        return []

    rules: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        tags = {str(t).strip().lower() for t in (entry.get("tags") or [])}
        if not (tags & accepted_tags):
            continue
        val = str(entry.get("value") or "").strip()
        if not val or val in seen:
            continue
        seen.add(val)
        rules.append(val)
        if len(rules) >= limit:
            break
    return rules


def run_hermes_prompt_with_memory(
    prompt: str,
    *,
    agent_type: str | None = None,
    model: str = "gemini-3.5-flash-lite",
    timeout_seconds: int = 120,
    cwd: Path | None = None,
    hermes_session_id: str | None = None,
) -> hermes_client.HermesResult:
    """Enrich a Hermes prompt with active feedback rules before invoking Hermes CLI."""
    final_prompt = prompt
    if agent_type:
        rules = get_agent_feedback_rules(agent_type, limit=8)
        if rules:
            rules_block = "\n".join(f"- {r}" for r in rules)
            final_prompt = (
                f"{prompt}\n\n"
                f"Active user feedback rules for {agent_type} (obey strictly):\n"
                f"{rules_block}"
            )
    return hermes_client.run_prompt(
        final_prompt,
        model=model,
        timeout_seconds=timeout_seconds,
        cwd=cwd,
        hermes_session_id=hermes_session_id,
    )


def get_hermes_bridge_status() -> dict[str, Any]:
    """Return Hermes CLI runtime health plus feedback memory rule counts."""
    status = hermes_client.runtime_status(live_probe=False)
    return {
        **status,
        "feedback_rule_counts": {
            "professor_email": len(get_agent_feedback_rules("professor_email", limit=50)),
            "followup_email": len(get_agent_feedback_rules("followup_email", limit=50)),
            "job_apply": len(get_agent_feedback_rules("job_apply", limit=50)),
        },
    }
