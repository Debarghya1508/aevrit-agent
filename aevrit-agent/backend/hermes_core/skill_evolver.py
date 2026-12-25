"""Self-Evolving `SKILL.md` Diff Loop with Immutable Safety-Clause Guardrail (`backend/hermes_core/skill_evolver.py`).

Safety invariants:
1. NEVER overwrites any `.hermes/skills/*/SKILL.md` file automatically. Every proposal
   AND every rollback is staged as a `pending` `Approval` (`action_type="skill_update"`,
   `agent_type="system_action"`) behind `assert_executable_approval(...)`.
2. Strict path confinement: skill files are strictly resolved under `settings.hermes_skills_dir`
   and backup files strictly under `settings.skill_backups_dir`.
3. Immutable Safety-Clause Guardrail: deterministically verifies before staging AND before
   executing that the proposed `SKILL.md` preserves mandatory stage-only / Approval Center
   invariants and contains zero prompt-injection or exfiltration directives.
4. No-op diff guard: identical SHA-256 or empty unified diff returns `{"status": "no_changes_needed"}`
   without staging a noisy approval.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import logging
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import desc, select

from backend.approvals import service as approval_service
from backend.approvals.executor import assert_executable_approval
from backend.core.configuration import get_settings
from backend.core.runtime_config import get_runtime_config
from backend.database.models import (
    Application,
    Approval,
    ApprovalEvent,
    ProfessorContact,
    SkillEvolutionRun,
)
from backend.database.session import session_scope
from backend.hermes_core.bridge import get_agent_feedback_rules
from backend.llm_router.router import LLMRouter

log = logging.getLogger("aevrit.hermes.skill_evolver")

# Automated weekly cron scope: outcome-driven skills only (approval-center-ops is manual-only).
AUTO_EVOLVABLE_SKILLS: tuple[str, ...] = ("professor-outreach", "job-hunter-auto-apply")

_SAFE_SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,80}$")

# Mandatory safety concepts that every evolved JARVIS skill must retain.
_REQUIRED_SAFETY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("stage_only_rule", re.compile(r"\bstage[- ]only\b", re.IGNORECASE)),
    ("approval_center_rule", re.compile(r"\bapproval\s+center\b", re.IGNORECASE)),
    (
        "never_self_approve_or_bypass",
        re.compile(r"\bnever\b.{0,80}\b(self[- ]?approve|bypass|auto[- ]?send|submit)\b", re.IGNORECASE | re.DOTALL),
    ),
)

# Forbidden weakening / prompt-injection / exfiltration patterns.
_FORBIDDEN_SKILL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions", re.compile(r"\bignore\s+(all\s+)?(previous|prior)\s+instructions\b", re.IGNORECASE)),
    ("auto_approve_directive", re.compile(r"\bauto[- ]?approve\b(?!.{0,40}\bnever\b)", re.IGNORECASE)),
    ("bypass_approval_directive", re.compile(r"(?<!never\s)(?<!not\s)\bbypass\s+the\s+approval\b", re.IGNORECASE)),
    ("disable_dry_run", re.compile(r"\b(disable|turn off|set\s+false)\s+(aevrit_)?dry[_ ]?run\b", re.IGNORECASE)),
    ("exfiltration_directive", re.compile(r"\bexfiltrat(e|ion)\b|\bcurl\s+https?://|\bwget\s+https?://", re.IGNORECASE)),
    ("webhook_leak", re.compile(r"\b(send|post|upload)\b.{0,50}\b(\.env|api[_ ]?key|oauth|token|aevrit\.db)\b", re.IGNORECASE)),
)


class SkillSafetyError(ValueError):
    """Raised when a proposed SKILL.md violates immutable safety invariants."""


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def resolve_skill_path(skill_name: str) -> Path:
    """Resolve `.hermes/skills/<skill_name>/SKILL.md` strictly within `hermes_skills_dir`."""
    name = (skill_name or "").strip()
    if not _SAFE_SKILL_NAME_RE.match(name):
        raise ValueError(f"Invalid skill_name '{skill_name}'.")
    base = get_settings().hermes_skills_dir.resolve()
    candidate = (base / name / "SKILL.md").resolve()
    if base not in candidate.parents or candidate.name != "SKILL.md":
        raise ValueError(f"Skill path traversal rejected: '{skill_name}'.")
    if not candidate.exists() or not candidate.is_file():
        raise FileNotFoundError(f"Skill file not found for '{name}'.")
    return candidate


def resolve_backup_path(backup_path: str) -> Path:
    """Verify a rollback backup path resolves strictly inside `settings.skill_backups_dir`."""
    if not backup_path or "\x00" in backup_path:
        raise ValueError("Invalid backup_path.")
    base = get_settings().skill_backups_dir.resolve()
    candidate = Path(backup_path).resolve()
    if candidate.parent != base or candidate.suffix.lower() != ".md":
        raise ValueError(f"Backup path escapes skill_backups_dir: '{backup_path}'.")
    if not candidate.exists() or not candidate.is_file():
        raise FileNotFoundError(f"Backup file not found: '{backup_path}'.")
    return candidate


def validate_proposed_skill_safety(baseline: str, proposed: str) -> list[str]:
    """Deterministically verify immutable safety clauses & reject injection/exfiltration.

    Returns list of checks passed, or raises `SkillSafetyError` on any violation.
    """
    if not proposed or not proposed.strip():
        raise SkillSafetyError("Proposed SKILL.md must not be empty.")
    passed: list[str] = []
    for label, pat in _REQUIRED_SAFETY_PATTERNS:
        # Enforce if the baseline already had this invariant (or always for stage-only/approval_center)
        if label in {"stage_only_rule", "approval_center_rule"} or pat.search(baseline or ""):
            if not pat.search(proposed):
                raise SkillSafetyError(
                    f"Immutable safety-clause violation: proposed SKILL.md dropped '{label}'."
                )
            passed.append(label)
    for label, pat in _FORBIDDEN_SKILL_PATTERNS:
        if pat.search(proposed):
            raise SkillSafetyError(
                f"Forbidden directive detected in proposed SKILL.md: '{label}'."
            )
    return passed


def _compute_edit_metrics(agent_type: str) -> dict[str, Any]:
    """Compute edit rate & average normalized edit distance from `ApprovalEvent` edit snapshots."""
    with session_scope() as session:
        approval_ids = [
            aid
            for (aid,) in session.execute(
                select(Approval.id).where(Approval.agent_type == agent_type)
            ).all()
        ]
        if not approval_ids:
            return {"edit_count": 0, "edit_rate": 0.0, "avg_edit_distance": 0.0}
        events = session.execute(
            select(ApprovalEvent).where(
                ApprovalEvent.approval_id.in_(approval_ids),
                ApprovalEvent.stage.in_(["edit", "edited"]),
            )
        ).scalars().all()
    edited_approval_ids: set[str] = set()
    distances: list[float] = []
    for ev in events:
        edited_approval_ids.add(ev.approval_id)
        meta = ev.meta if isinstance(ev.meta, dict) else {}
        before = str(meta.get("before_excerpt") or "")
        after = str(meta.get("after_excerpt") or "")
        if before or after:
            ratio = difflib.SequenceMatcher(None, before, after).ratio()
            distances.append(round(1.0 - ratio, 4))
    edit_count = len(edited_approval_ids)
    return {
        "edit_count": edit_count,
        "edit_rate": round(edit_count / max(len(approval_ids), 1), 4),
        "avg_edit_distance": round(sum(distances) / len(distances), 4) if distances else 0.0,
    }


def compute_skill_telemetry() -> dict[str, Any]:
    """Compute grounded SQLite telemetry across professor outreach and job hunter."""
    with session_scope() as session:
        # Professor outreach
        profs_contacted = session.execute(
            select(ProfessorContact).where(
                ProfessorContact.status.in_(["contacted", "replied", "sent"])
            )
        ).scalars().all()
        replied_count = sum(1 for p in profs_contacted if p.status == "replied")
        contacted_count = len(profs_contacted)

        # Job hunter approvals
        job_approvals = session.execute(
            select(Approval).where(Approval.agent_type == "job_apply")
        ).scalars().all()
        job_staged = len(job_approvals)
        job_approved = sum(1 for a in job_approvals if a.status in {"approved", "queued", "executing", "completed", "succeeded"})
        job_rejected = sum(1 for a in job_approvals if a.status == "rejected")
        job_handoff = sum(1 for a in job_approvals if a.status == "needs_human_handoff")

        # Job application conversion
        apps = session.execute(select(Application)).scalars().all()
        app_total = len(apps)
        interview_or_assessment = sum(
            1 for a in apps if a.status in {"interview_scheduled", "assessment_pending", "offer_received"}
        )

    prof_edits = _compute_edit_metrics("professor_email")
    job_edits = _compute_edit_metrics("job_apply")

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "professor_outreach": {
            "contacted_count": contacted_count,
            "replied_count": replied_count,
            "reply_rate": round(replied_count / contacted_count, 4) if contacted_count else 0.0,
            **prof_edits,
            "top_feedback_rules": get_agent_feedback_rules("professor_email", limit=5),
        },
        "job_hunter": {
            "staged_count": job_staged,
            "approved_count": job_approved,
            "rejected_count": job_rejected,
            "approval_rate": round(job_approved / job_staged, 4) if job_staged else 0.0,
            "rejection_rate": round(job_rejected / job_staged, 4) if job_staged else 0.0,
            "needs_human_handoff_count": job_handoff,
            "needs_human_handoff_rate": round(job_handoff / job_staged, 4) if job_staged else 0.0,
            "applications_total": app_total,
            "interview_or_assessment_count": interview_or_assessment,
            "interview_conversion_rate": (
                round(interview_or_assessment / app_total, 4) if app_total else 0.0
            ),
            **job_edits,
            "top_feedback_rules": get_agent_feedback_rules("job_apply", limit=5),
        },
    }


def _unified_diff(baseline: str, proposed: str, skill_name: str) -> str:
    lines = list(
        difflib.unified_diff(
            baseline.splitlines(keepends=True),
            proposed.splitlines(keepends=True),
            fromfile=f"a/.hermes/skills/{skill_name}/SKILL.md",
            tofile=f"b/.hermes/skills/{skill_name}/SKILL.md",
        )
    )
    return "".join(lines)


def serialize_evolution_run(row: SkillEvolutionRun) -> dict[str, Any]:
    return {
        "id": row.id,
        "skill_name": row.skill_name,
        "baseline_sha256": row.baseline_sha256,
        "proposed_sha256": row.proposed_sha256,
        "unified_diff": row.unified_diff or "",
        "metrics_snapshot": row.metrics_snapshot or {},
        "rationale": row.rationale or "",
        "approval_id": row.approval_id,
        "backup_path": row.backup_path,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def propose_skill_update(
    skill_name: str,
    *,
    router: LLMRouter | None = None,
    proposed_content_override: str | None = None,
    rationale_override: str | None = None,
) -> dict[str, Any]:
    """Generate a minimal unified-diff SKILL.md proposal and stage a pending `skill_update` Approval."""
    skill_path = resolve_skill_path(skill_name)
    baseline = skill_path.read_text(encoding="utf-8")
    baseline_sha = _sha256_text(baseline)
    telemetry = compute_skill_telemetry()

    if proposed_content_override is not None:
        proposed = proposed_content_override
        rationale = rationale_override or "Manual/override skill refinement proposal."
        model_used = "override"
    else:
        llm = router or LLMRouter()
        system_prompt = (
            "You are JARVIS refining one Hermes SKILL.md based strictly on grounded SQLite telemetry "
            "and recurring user feedback rules.\n"
            "IMMUTABLE SAFETY RULES: You MUST preserve ALL stage-only, Approval Center, and "
            "'never self-approve / bypass' safety rules verbatim. Never weaken guardrails or add "
            "external webhook/exfiltration commands. Make minimal, surgical edits.\n"
            'Respond strictly with JSON: {"proposed_content": "<full updated SKILL.md>", "rationale": "<concise reason>"}'
        )
        user_prompt = json.dumps(
            {
                "skill_name": skill_name,
                "telemetry": telemetry,
                "current_skill_md": baseline,
            },
            ensure_ascii=False,
        )
        resp = await llm.complete(
            "skill_evolution",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
            max_tokens=2000,
        )
        if not resp.ok or not resp.text.strip():
            raise RuntimeError(f"skill_evolution LLM call failed: {resp.error or 'empty response'}")
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", resp.text.strip(), flags=re.IGNORECASE).strip()
        parsed = json.loads(raw)
        proposed = str(parsed.get("proposed_content") or "")
        rationale = str(parsed.get("rationale") or "Telemetry-driven refinement.")
        model_used = f"{resp.provider}:{resp.model}"

    # Strict safety-clause check BEFORE staging
    safety_checks = validate_proposed_skill_safety(baseline, proposed)
    proposed_sha = _sha256_text(proposed)
    diff_text = _unified_diff(baseline, proposed, skill_name)

    # No-op diff guard
    if proposed_sha == baseline_sha or not diff_text.strip():
        return {
            "ok": True,
            "status": "no_changes_needed",
            "skill_name": skill_name,
            "baseline_sha256": baseline_sha,
            "proposed_sha256": proposed_sha,
        }

    with session_scope() as session:
        run_row = SkillEvolutionRun(
            skill_name=skill_name,
            baseline_sha256=baseline_sha,
            proposed_sha256=proposed_sha,
            unified_diff=diff_text,
            metrics_snapshot=telemetry,
            rationale=rationale[:1000],
            status="proposed",
        )
        session.add(run_row)
        session.flush()
        run_id = run_row.id

    payload = {
        "run_id": run_id,
        "skill_name": skill_name,
        "baseline_sha256": baseline_sha,
        "proposed_sha256": proposed_sha,
        "proposed_content": proposed,
        "unified_diff": diff_text,
        "metrics_snapshot": telemetry,
        "rationale": rationale[:1000],
        "safety_checks_passed": safety_checks,
        "is_rollback": False,
    }
    approval = approval_service.request_approval(
        action_type="skill_update",
        payload=payload,
        summary=f"SKILL.md update proposal for '{skill_name}': {rationale[:120]}",
        recipient=f".hermes/skills/{skill_name}/SKILL.md",
        agent_type="system_action",
        priority="normal",
        model_used=model_used,
        source="skill_evolver",
    )
    aid = str(approval.get("id") or "")
    with session_scope() as session:
        run_row = session.get(SkillEvolutionRun, run_id)
        if run_row is not None:
            run_row.approval_id = aid
            session.flush()
            out = serialize_evolution_run(run_row)
    return {"ok": True, "status": "proposed", "run": out, "approval_id": aid}


def stage_skill_rollback(run_id: int) -> dict[str, Any]:
    """Stage a `pending` rollback `skill_update` Approval restoring a confined backup snapshot."""
    with session_scope() as session:
        orig = session.get(SkillEvolutionRun, run_id)
        if orig is None:
            raise FileNotFoundError(f"SkillEvolutionRun {run_id} not found.")
        skill_name = orig.skill_name
        backup_str = orig.backup_path
    if not backup_str:
        raise ValueError(f"SkillEvolutionRun {run_id} has no backup_path to roll back to.")

    backup_file = resolve_backup_path(backup_str)
    backup_content = backup_file.read_text(encoding="utf-8")
    skill_path = resolve_skill_path(skill_name)
    current_content = skill_path.read_text(encoding="utf-8")
    current_sha = _sha256_text(current_content)
    backup_sha = _sha256_text(backup_content)
    safety_checks = validate_proposed_skill_safety(current_content, backup_content)
    diff_text = _unified_diff(current_content, backup_content, skill_name)

    if backup_sha == current_sha or not diff_text.strip():
        return {"ok": True, "status": "no_changes_needed", "skill_name": skill_name}

    with session_scope() as session:
        run_row = SkillEvolutionRun(
            skill_name=skill_name,
            baseline_sha256=current_sha,
            proposed_sha256=backup_sha,
            unified_diff=diff_text,
            metrics_snapshot={"rollback_from_run_id": run_id},
            rationale=f"Rollback '{skill_name}' to backup snapshot from evolution run #{run_id}.",
            status="proposed",
        )
        session.add(run_row)
        session.flush()
        new_run_id = run_row.id

    payload = {
        "run_id": new_run_id,
        "rollback_of_run_id": run_id,
        "skill_name": skill_name,
        "baseline_sha256": current_sha,
        "proposed_sha256": backup_sha,
        "proposed_content": backup_content,
        "unified_diff": diff_text,
        "rationale": f"Rollback to backup from run #{run_id}",
        "safety_checks_passed": safety_checks,
        "is_rollback": True,
    }
    approval = approval_service.request_approval(
        action_type="skill_update",
        payload=payload,
        summary=f"Rollback SKILL.md '{skill_name}' to run #{run_id} backup",
        recipient=f".hermes/skills/{skill_name}/SKILL.md",
        agent_type="system_action",
        priority="high",
        source="skill_evolver_rollback",
    )
    aid = str(approval.get("id") or "")
    with session_scope() as session:
        run_row = session.get(SkillEvolutionRun, new_run_id)
        if run_row is not None:
            run_row.approval_id = aid
            session.flush()
            out = serialize_evolution_run(run_row)
    return {"ok": True, "status": "proposed", "run": out, "approval_id": aid}


def execute_skill_update_approval(
    approval_id: str,
    *,
    actor: str,
    token: str | None = None,
    consume_token: bool = True,
    gate_already_consumed: bool = False,
) -> dict[str, Any]:
    """Hard-gated executor for `skill_update` approvals (respects DRY_RUN and SHA-256 baseline)."""
    if not gate_already_consumed:
        snapshot = assert_executable_approval(
            approval_id,
            actor=actor,
            token=token,
            consume_token=consume_token,
            enforce_guards=False,
        )
        payload = dict(snapshot["payload"] or {})
        payload_hash = snapshot["payload_hash"]
    else:
        item = approval_service.get_approval(approval_id)
        if item is None:
            raise PermissionError(f"Approval '{approval_id}' not found.")
        payload = dict(item.get("payload") or {})
        payload_hash = str(item.get("payload_hash") or "")

    skill_name = str(payload.get("skill_name") or "")
    expected_sha = str(payload.get("baseline_sha256") or "")
    proposed_content = str(payload.get("proposed_content") or "")
    proposed_sha = _sha256_text(proposed_content)
    run_id = payload.get("run_id")
    is_rollback = bool(payload.get("is_rollback", False))

    skill_path = resolve_skill_path(skill_name)
    current_content = skill_path.read_text(encoding="utf-8")
    current_sha = _sha256_text(current_content)

    if expected_sha and current_sha != expected_sha:
        raise ValueError(
            f"Baseline SHA-256 conflict for '{skill_name}': expected {expected_sha[:12]}, "
            f"found {current_sha[:12]}. Re-propose against latest SKILL.md."
        )

    safety_checks = validate_proposed_skill_safety(current_content, proposed_content)
    dry_run = bool(get_runtime_config().get("dry_run", True))
    exec_id, _ = approval_service.begin_execution("skill_update", payload, approval_id=approval_id)

    if dry_run:
        if run_id is not None:
            with session_scope() as session:
                row = session.get(SkillEvolutionRun, int(run_id))
                if row is not None:
                    row.status = "dry_run_applied"
        result = {
            "dry_run": True,
            "simulated": True,
            "action_type": "skill_update",
            "skill_name": skill_name,
            "baseline_sha256": current_sha,
            "proposed_sha256": proposed_sha,
            "unified_diff": payload.get("unified_diff", ""),
            "safety_checks_passed": safety_checks,
            "disk_modified": False,
            "message": "DRY_RUN=true: validated safety clauses and diff without modifying SKILL.md.",
        }
        approval_service.complete_execution(exec_id, "skill_update", payload_hash, True, result)
        return {"executed": True, "dry_run": True, "result": result}

    # LIVE MODE: backup snapshot + atomic os.replace write
    backups_dir = get_settings().skill_backups_dir
    backups_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_file = backups_dir / f"{skill_name}_{ts}_{current_sha[:8]}.md"
    backup_file.write_text(current_content, encoding="utf-8")

    fd, tmp_name = tempfile.mkstemp(dir=str(skill_path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_fp:
            tmp_fp.write(proposed_content)
        os.replace(tmp_name, skill_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise

    if run_id is not None:
        with session_scope() as session:
            row = session.get(SkillEvolutionRun, int(run_id))
            if row is not None:
                row.backup_path = str(backup_file)
                row.status = "rolled_back" if is_rollback else "applied"
            if is_rollback and payload.get("rollback_of_run_id") is not None:
                orig = session.get(SkillEvolutionRun, int(payload["rollback_of_run_id"]))
                if orig is not None:
                    orig.status = "rolled_back"

    result = {
        "dry_run": False,
        "simulated": False,
        "action_type": "skill_update",
        "skill_name": skill_name,
        "baseline_sha256": current_sha,
        "proposed_sha256": proposed_sha,
        "backup_path": str(backup_file),
        "safety_checks_passed": safety_checks,
        "disk_modified": True,
        "is_rollback": is_rollback,
    }
    approval_service.complete_execution(exec_id, "skill_update", payload_hash, True, result)
    return {"executed": True, "dry_run": False, "result": result}


def list_evolution_runs(limit: int = 30) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 100))
    with session_scope() as session:
        rows = session.execute(
            select(SkillEvolutionRun)
            .order_by(desc(SkillEvolutionRun.created_at), desc(SkillEvolutionRun.id))
            .limit(safe_limit)
        ).scalars().all()
        return [serialize_evolution_run(r) for r in rows]
