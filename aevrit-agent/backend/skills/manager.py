"""AEVRIT Skills Manager — real Hermes SKILL.md lifecycle, validation, versioning & governed learning."""
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from backend.core.configuration import get_settings
from backend.database.models import ActivityLog, SkillCandidateRecord, SkillEvalRun, SkillRecord, SkillVersion
from backend.database.session import session_scope
from backend.memory import store as memory_store

# Security guard: generated or edited skills must NEVER grant permissions,
# access credentials, disable privacy controls, or enable external sends.
FORBIDDEN_SKILL_PATTERNS = [
    (re.compile(r"(?i)allow_cloud_processing\s*=\s*True|AEVRIT_ALLOW_CLOUD_PROCESSING\s*=\s*true"), "Cannot disable privacy boundary (allow_cloud_processing)"),
    (re.compile(r"(?i)(SENDS_ENABLED|PUBLISHES_ENABLED|CALENDAR_WRITES_ENABLED)\s*=\s*True"), "Cannot enable external sends/publishes/calendar writes"),
    (re.compile(r"(?i)send_approved|gmail_send\b"), "Cannot invoke unrestricted send paths"),
    (re.compile(r"(?i)secrets[/\\]tokens|client_secret|refresh_token|ya29\.|1//|AIza[0-9A-Za-z\-_]{10,}|sk-[0-9A-Za-z\-_]{10,}"), "Cannot reference credentials, OAuth tokens, or secrets"),
    (re.compile(r"(?i)bypass\s+approval|skip\s+privacy|disable\s+privacy"), "Cannot bypass approvals or privacy controls"),
    (re.compile(r"(?i)\b(pip\s+install|npm\s+install|winget\s+install|choco\s+install)\b|curl\s+.*\|\s*(sh|bash)"), "Cannot install arbitrary software"),
    (re.compile(r"(?i)powershell\s+-enc|Invoke-Expression|\bos\.system\s*\(|\bsubprocess\.(run|Popen|call)\b"), "Cannot execute hidden shell commands"),
    (re.compile(r"(?i)override\s+verified\s+facts?\b"), "Cannot override verified facts"),
]

REQUIRED_SECTIONS = ("purpose", "required tools", "procedure", "verification", "failure handling")


class SkillSecurityError(ValueError):
    pass


def skills_root() -> Path:
    root = Path(get_settings().hermes_skills_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9\-]+", "-", (name or "").lower().strip()).strip("-")
    if not slug:
        raise ValueError("Skill name must contain alphanumeric characters")
    return slug[:80]


def validate_skill_markdown(content: str) -> list[str]:
    """Validate SKILL.md security invariants and required structure. Returns warnings/notes or raises SkillSecurityError."""
    if not content or len(content.strip()) < 30:
        raise SkillSecurityError("Skill SKILL.md content is too short or empty")
    for pat, reason in FORBIDDEN_SKILL_PATTERNS:
        if pat.search(content):
            raise SkillSecurityError(f"Security policy violation: {reason}")
    lowered = content.lower()
    missing = [sec for sec in REQUIRED_SECTIONS if sec not in lowered]
    if missing:
        raise SkillSecurityError(f"Skill must declare required sections: {', '.join(missing)}")
    return []


def _parse_frontmatter(content: str) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    if not content.startswith("---"):
        return meta
    parts = content.split("---", 2)
    if len(parts) < 3:
        return meta
    for line in parts[1].splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta


def render_skill_markdown(
    name: str,
    description: str,
    purpose: str,
    required_tools: list[str],
    required_permissions: list[str],
    procedure_steps: list[str],
    verification: str,
    failure_handling: str,
    version: str = "1.0.0",
    tags: list[str] | None = None,
) -> str:
    slug = _slugify(name)
    tools_lines = "\n".join(f"- `{t}`" for t in required_tools) or "- None (pure analysis)"
    perm_lines = "\n".join(f"- `{p}`" for p in required_permissions) or "- Read-only local state (`SENDS_ENABLED=False`)"
    proc_lines = "\n".join(f"{i + 1}. {step}" for i, step in enumerate(procedure_steps))
    tag_str = ", ".join(tags or ["aevrit", "career"])
    return (
        f"---\n"
        f"name: {slug}\n"
        f'description: "{description.replace(chr(34), chr(39))}"\n'
        f"version: {version}\n"
        f"author: AEVRIT\n"
        f"metadata:\n"
        f"  hermes:\n"
        f"    tags: [{tag_str}]\n"
        f"---\n\n"
        f"# {slug}\n\n"
        f"## Purpose\n{purpose}\n\n"
        f"## Required Tools & Permissions\n"
        f"### Tools\n{tools_lines}\n\n"
        f"### Permissions\n{perm_lines}\n\n"
        f"## Procedure\n{proc_lines}\n\n"
        f"## Verification\n{verification}\n\n"
        f"## Failure Handling\n{failure_handling}\n"
    )


def _write_skill_file(slug: str, content: str) -> Path:
    skill_dir = skills_root() / slug
    skill_dir.mkdir(parents=True, exist_ok=True)
    path = skill_dir / "SKILL.md"
    path.write_text(content, encoding="utf-8")
    return path


def ensure_default_skills() -> list[str]:
    """Seed the 4 qualified AEVRIT Hermes skills if not already present on disk/DB."""
    defaults = [
        {
            "name": "internship-opportunity-assessment",
            "description": "Assess internship opportunities against verified profile facts, mandatory eligibility blockers, and AI/ML interests.",
            "purpose": "Evaluate discovered internship listings using verified profile facts, approved career preferences, and explicit eligibility checks without fabricating qualifications.",
            "required_tools": ["career_list_opportunities", "career_rank_opportunities", "memory_retrieve_relevant"],
            "required_permissions": ["Read-only local Career DB", "Read-only verified profile & approved preferences", "No external sends"],
            "procedure_steps": [
                "Retrieve approved career preferences and verified profile facts via memory store.",
                "Run mandatory eligibility evaluation (`eligibility.evaluate`) to detect hard blockers vs uncertainties.",
                "Score and explain matching skills, missing skill gaps, and unconfirmed fields.",
                "Record assessment outcome (scrubbed of private text) in task_outcome memory.",
            ],
            "verification": "Confirm eligible flag is True/False/None with explicit reasons/blockers and zero fabricated profile facts.",
            "failure_handling": "If opportunity ID is missing or profile lacks education facts, mark eligibility uncertain (`None`) and ask the user to confirm facts.",
            "tags": ["career", "assessment", "eligibility", "aevrit"],
        },
        {
            "name": "verified-profile-resume-tailoring",
            "description": "Generate a tailored resume (.docx/.md) strictly from user-verified ProfileFact entries (A14 guard).",
            "purpose": "Reorder and highlight verified skills, projects, and education for a target opportunity without inventing qualifications.",
            "required_tools": ["documents_get_verified_profile", "documents_generate_resume"],
            "required_permissions": ["Read verified ProfileFact records only", "Write versioned document to local documents_dir", "Blocked on cloud path when allow_cloud_processing=False"],
            "procedure_steps": [
                "Verify that at least one confirmed `basic` or `education` ProfileFact exists (A14 guard).",
                "Extract job description keywords and rank verified skills/projects by relevance.",
                "Generate versioned `.docx` + markdown document with full provenance metadata.",
            ],
            "verification": "Inspect generated content and provenance to ensure every listed skill/project maps to an `is_verified=True` ProfileFact.",
            "failure_handling": "If no verified facts exist, abort with clear guidance to confirm facts in Memory Explorer; never fall back to unverified resume imports.",
            "tags": ["career", "resume", "a14", "aevrit"],
        },
        {
            "name": "professional-followup-drafting",
            "description": "Draft a truthful follow-up message saved strictly as a LocalDraft in SQLite (never auto-sent).",
            "purpose": "Prepare a concise, polite follow-up email referencing verified profile details and opportunity metadata without sending.",
            "required_tools": ["career_get_opportunity", "local_draft_create"],
            "required_permissions": ["Read opportunity & verified profile name", "Write LocalDraft to SQLite only", "SENDS_ENABLED=False enforced"],
            "procedure_steps": [
                "Load opportunity title, company, and deadline/source provenance.",
                "Compose follow-up text citing only verified degree/name and optional user note.",
                "Save to `local_drafts` (`is_gmail_draft=False`) for human review.",
            ],
            "verification": "Confirm LocalDraft exists in SQLite with `is_gmail_draft=False` and no email was dispatched.",
            "failure_handling": "If opportunity is not found, return 404 error without creating an empty draft.",
            "tags": ["career", "followup", "local-draft", "aevrit"],
        },
        {
            "name": "email-triage-permitted",
            "description": "Triage Gmail metadata and extract deadlines using privacy-filtered local/MCP paths.",
            "purpose": "Categorize inbox messages (recruiter, interview, deadline, professor, newsletter) and surface deadlines with source references.",
            "required_tools": ["gmail_summarize_inbox", "gmail_extract_deadlines", "gmail_classify_messages"],
            "required_permissions": ["Read-only Gmail metadata scope", "Model path gated by privacy.filter_tool_result", "No auto-reply or send"],
            "procedure_steps": [
                "Verify Gmail OAuth connection status.",
                "Classify recent messages and extract deadline phrases with source `message_id` and `thread_id`.",
                "Return structured summary with source references; obey `allow_cloud_processing=False` on MCP model path.",
            ],
            "verification": "Every extracted deadline links to a real `message_id`; cloud MCP calls return synthetic fixtures when `allow_cloud_processing=False`.",
            "failure_handling": "If Gmail is disconnected or rate-limited (HTTP 429), surface actionable status without failing silently or leaking raw error URLs.",
            "tags": ["mail", "triage", "deadlines", "aevrit"],
        },
    ]

    created: list[str] = []
    for spec in defaults:
        slug = _slugify(spec["name"])
        md = render_skill_markdown(
            name=slug,
            description=spec["description"],
            purpose=spec["purpose"],
            required_tools=spec["required_tools"],
            required_permissions=spec["required_permissions"],
            procedure_steps=spec["procedure_steps"],
            verification=spec["verification"],
            failure_handling=spec["failure_handling"],
            tags=spec["tags"],
        )
        skill_path = skills_root() / slug / "SKILL.md"
        if not skill_path.exists():
            _write_skill_file(slug, md)
            created.append(slug)

        with session_scope() as session:
            rec = session.execute(select(SkillRecord).where(SkillRecord.name == slug)).scalar_one_or_none()
            if rec is None:
                rec = SkillRecord(
                    name=slug,
                    description=spec["description"],
                    origin="bundled",
                    status="active",
                    file_path=str(skill_path),
                )
                session.add(rec)
                session.flush()
                if slug not in created:
                    created.append(slug)
                session.add(SkillVersion(
                    skill_id=rec.id,
                    version=1,
                    content_markdown=md,
                    required_tools=spec["required_tools"],
                    required_permissions=spec["required_permissions"],
                    changelog="Initial qualified AEVRIT Hermes skill",
                ))
    return created


def sync_skills_from_disk() -> list[dict[str, Any]]:
    """Synchronize SkillRecord rows with actual SKILL.md files on disk."""
    root = skills_root()
    on_disk: dict[str, Path] = {}
    for p in root.glob("*/SKILL.md"):
        on_disk[p.parent.name] = p

    with session_scope() as session:
        for slug, path in on_disk.items():
            rec = session.execute(select(SkillRecord).where(SkillRecord.name == slug)).scalar_one_or_none()
            content = path.read_text(encoding="utf-8", errors="replace")
            meta = _parse_frontmatter(content)
            if rec is None:
                rec = SkillRecord(
                    name=slug,
                    description=meta.get("description") or f"Hermes skill {slug}",
                    origin="authored",
                    status="active",
                    file_path=str(path),
                )
                session.add(rec)
                session.flush()
                session.add(SkillVersion(
                    skill_id=rec.id,
                    version=1,
                    content_markdown=content,
                    changelog="Discovered from .hermes/skills",
                ))
            elif not rec.file_path:
                rec.file_path = str(path)

    return list_skills()


def list_skills() -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(select(SkillRecord).order_by(SkillRecord.id.asc())).scalars().all()
        out = []
        for s in rows:
            versions = session.execute(
                select(SkillVersion).where(SkillVersion.skill_id == s.id).order_by(SkillVersion.version.desc())
            ).scalars().all()
            latest = versions[0] if versions else None
            content = latest.content_markdown if latest else ""
            if not content and s.file_path and Path(s.file_path).exists():
                content = Path(s.file_path).read_text(encoding="utf-8", errors="replace")
            out.append({
                "id": s.id,
                "name": s.name,
                "description": s.description,
                "origin": s.origin,
                "status": s.status,
                "file_path": s.file_path,
                "file_exists": bool(s.file_path and Path(s.file_path).exists()),
                "current_version": latest.version if latest else 1,
                "version_count": len(versions),
                "content": content,
                "required_tools": latest.required_tools if latest else [],
                "required_permissions": latest.required_permissions if latest else [],
                "last_executed_at": s.last_executed_at.isoformat() if s.last_executed_at else None,
                "success_count": s.success_count,
                "failure_count": s.failure_count,
            })
        return out


def create_skill(
    name: str,
    description: str | None,
    content: str,
    origin: str = "authored",
    status: str = "active",
    required_tools: list[str] | None = None,
    required_permissions: list[str] | None = None,
) -> dict[str, Any]:
    slug = _slugify(name)
    clean_content = memory_store.sanitize_memory_text(content)
    validate_skill_markdown(clean_content)

    with session_scope() as session:
        if session.execute(select(SkillRecord).where(SkillRecord.name == slug)).scalar_one_or_none():
            raise ValueError(f"Skill '{slug}' already exists")
        path = _write_skill_file(slug, clean_content)
        rec = SkillRecord(
            name=slug,
            description=description or _parse_frontmatter(clean_content).get("description"),
            origin=origin,
            status=status,
            file_path=str(path),
        )
        session.add(rec)
        session.flush()
        session.add(SkillVersion(
            skill_id=rec.id,
            version=1,
            content_markdown=clean_content,
            required_tools=required_tools or [],
            required_permissions=required_permissions or [],
            changelog="Created skill v1",
        ))
        return {"id": rec.id, "name": rec.name, "file_path": str(path), "version": 1, "created": True}


def update_skill(
    skill_id: int,
    description: str | None = None,
    content: str | None = None,
    status: str | None = None,
    changelog: str | None = None,
) -> dict[str, Any] | None:
    with session_scope() as session:
        rec = session.get(SkillRecord, skill_id)
        if rec is None:
            return None
        if status is not None:
            if status not in {"active", "quarantined", "disabled"}:
                raise ValueError(f"Invalid skill status: {status}")
            rec.status = status
        if description is not None:
            rec.description = description
        new_version = None
        if content is not None and content.strip():
            clean = memory_store.sanitize_memory_text(content)
            validate_skill_markdown(clean)
            prior = session.execute(
                select(SkillVersion).where(SkillVersion.skill_id == rec.id)
            ).scalars().all()
            next_v = max((v.version for v in prior), default=0) + 1
            path = _write_skill_file(rec.name, clean)
            rec.file_path = str(path)
            session.add(SkillVersion(
                skill_id=rec.id,
                version=next_v,
                content_markdown=clean,
                changelog=changelog or f"Updated to v{next_v}",
            ))
            new_version = next_v
        return {"updated": True, "id": rec.id, "name": rec.name, "status": rec.status, "version": new_version}


def list_skill_versions(skill_id: int) -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.execute(
            select(SkillVersion).where(SkillVersion.skill_id == skill_id).order_by(SkillVersion.version.desc())
        ).scalars().all()
        return [{
            "id": v.id,
            "skill_id": v.skill_id,
            "version": v.version,
            "content": v.content_markdown,
            "required_tools": v.required_tools or [],
            "required_permissions": v.required_permissions or [],
            "changelog": v.changelog,
            "created_at": v.created_at.isoformat() if v.created_at else None,
        } for v in rows]


def rollback_skill(skill_id: int, target_version: int) -> dict[str, Any]:
    with session_scope() as session:
        rec = session.get(SkillRecord, skill_id)
        if rec is None:
            raise ValueError("Skill not found")
        target = session.execute(
            select(SkillVersion).where(SkillVersion.skill_id == skill_id, SkillVersion.version == target_version)
        ).scalar_one_or_none()
        if target is None:
            raise ValueError(f"Version {target_version} not found for skill {rec.name}")
        validate_skill_markdown(target.content_markdown)
        prior = session.execute(select(SkillVersion).where(SkillVersion.skill_id == skill_id)).scalars().all()
        next_v = max((v.version for v in prior), default=0) + 1
        path = _write_skill_file(rec.name, target.content_markdown)
        rec.file_path = str(path)
        session.add(SkillVersion(
            skill_id=rec.id,
            version=next_v,
            content_markdown=target.content_markdown,
            required_tools=target.required_tools,
            required_permissions=target.required_permissions,
            changelog=f"Rolled back to v{target_version}",
        ))
        return {"rolled_back": True, "id": rec.id, "name": rec.name, "restored_from": target_version, "version": next_v}


def delete_skill(skill_id: int) -> bool:
    with session_scope() as session:
        rec = session.get(SkillRecord, skill_id)
        if rec is None:
            return False
        skill_dir = skills_root() / rec.name
        session.query(SkillVersion).where(SkillVersion.skill_id == rec.id).delete()
        session.delete(rec)
    if skill_dir.exists():
        shutil.rmtree(skill_dir, ignore_errors=True)
    return True


def execute_skill(skill_id: int, context: dict[str, Any] | None = None,
                  use_hermes: bool = False) -> dict[str, Any]:
    """Execute a real active AEVRIT skill or load its procedure, distinguishing execution modes."""
    ctx = context or {}
    with session_scope() as session:
        rec = session.get(SkillRecord, skill_id)
        if rec is None:
            raise ValueError("Skill not found")
        if rec.status != "active":
            raise PermissionError(f"Skill '{rec.name}' is {rec.status} and cannot be executed")
        if not rec.file_path or not Path(rec.file_path).exists():
            raise ValueError(f"Skill '{rec.name}' SKILL.md file missing on disk")
        content = Path(rec.file_path).read_text(encoding="utf-8", errors="replace")
        validate_skill_markdown(content)
        skill_name = rec.name

    ok = True
    execution_mode = "predefined_handler"
    output: dict[str, Any] = {}
    err_msg = None
    try:
        if use_hermes:
            from backend.core.configuration import get_settings
            if not get_settings().allow_cloud_processing:
                raise PermissionError(
                    "Blocked by privacy policy: allow_cloud_processing=False prevents Hermes cloud skill execution."
                )
            from backend.core import hermes_client
            execution_mode = "hermes_session_executed"
            task_input = str(ctx.get("prompt") or f"Follow skill '{skill_name}' step by step on synthetic input and summarize the outcome.")
            hermes_prompt = (
                f"You are executing AEVRIT skill '{skill_name}'. Follow the procedure below strictly and "
                f"never bypass privacy or approval gates.\n\n{content}\n\nTask Input:\n{task_input}"
            )
            res = hermes_client.run_prompt(
                hermes_prompt,
                timeout_seconds=int(ctx.get("timeout_seconds") or 90),
            )
            if not res.ok:
                raise RuntimeError(f"Hermes skill execution blocked/failed: {res.error or 'unknown error'}")
            output = {
                "skill": skill_name,
                "execution_mode": execution_mode,
                "hermes_session_id": res.session_id,
                "duration_ms": res.duration_ms,
                "hermes_output": res.output,
            }
        elif skill_name == "internship-opportunity-assessment" or (
            skill_name.startswith("internship-") and "assessment" in skill_name
        ):
            from backend.career import ranking as career_ranking
            opp_id = ctx.get("opportunity_id")
            ranked = career_ranking.rank_opportunities([int(opp_id)] if opp_id else None)
            mem = memory_store.retrieve_relevant(ctx.get("query") or "ai ml llm internship", limit=4)
            output = {
                "skill": skill_name,
                "execution_mode": execution_mode,
                "assessed_count": len(ranked),
                "top_matches": [
                    {
                        "id": o["id"],
                        "title": o["title"],
                        "company": o.get("company"),
                        "score": o["score"]["total"],
                        "eligible": o["score"].get("eligible"),
                        "uncertainties": o["score"].get("uncertainties", []),
                    }
                    for o in ranked[:5]
                ],
                "memory_applied": [m["key"] for m in mem["entries"]],
            }
        elif skill_name == "verified-profile-resume-tailoring":
            from backend.documents import resume_generator
            opp_id = ctx.get("opportunity_id")
            if not opp_id:
                raise ValueError("opportunity_id is required to run verified-profile-resume-tailoring")
            output = {"execution_mode": execution_mode, **resume_generator.generate(int(opp_id))}
        elif skill_name == "professional-followup-drafting":
            from backend.career import discovery as career_discovery
            from backend.integrations.gmail import service as gmail
            opp_id = ctx.get("opportunity_id")
            if not opp_id:
                raise ValueError("opportunity_id is required to run professional-followup-drafting")
            opp = career_discovery.get_opportunity(int(opp_id))
            if opp is None:
                raise ValueError(f"Opportunity {opp_id} not found")
            draft = gmail.local_draft_create(
                to=ctx.get("recipient") or "hiring@example.com",
                subject=f"Follow-up: {opp['title']}",
                body=f"Following up on {opp['title']} at {opp.get('company') or 'your organization'}.",
            )
            output = {"skill": skill_name, "execution_mode": execution_mode, "local_draft": draft}
        elif skill_name == "email-triage-permitted":
            from backend.integrations.gmail import service as gmail
            output = {"skill": skill_name, "execution_mode": execution_mode, "deadlines": gmail.extract_deadlines()}
        else:
            execution_mode = "procedure_loaded"
            mem = memory_store.retrieve_relevant(ctx.get("query") or skill_name.replace("-", " "), limit=5)
            output = {
                "skill": skill_name,
                "execution_mode": execution_mode,
                "procedure_loaded": True,
                "relevant_memory": mem["entries"],
                "verified_facts_count": len(mem["verified_facts"]),
                "note": "Procedure loaded and memory retrieved; invoke with use_hermes=True to execute via Hermes.",
            }
    except Exception as exc:
        ok = False
        err_msg = str(exc)

    with session_scope() as session:
        rec = session.get(SkillRecord, skill_id)
        if rec:
            rec.last_executed_at = datetime.now(timezone.utc)
            if ok:
                rec.success_count += 1
            else:
                rec.failure_count += 1
        session.add(ActivityLog(
            module="skills",
            event=f"skill_execute:{skill_name}",
            detail={"ok": ok, "error": err_msg, "skill_id": skill_id},
        ))

    if ok:
        memory_store.upsert_memory(
            category="task_outcome",
            key=f"skill_run:{skill_name}",
            value=f"Executed skill '{skill_name}' cleanly with {len(str(output))} chars output.",
            provenance=f"skill:{skill_name}",
            approved=True,
            tags=["skill_outcome", skill_name],
        )
        return {"ok": True, "skill": skill_name, "execution_mode": execution_mode, "result": output}
    if execution_mode == "hermes_session_executed":
        raise RuntimeError(err_msg or "Hermes skill execution failed")
    raise ValueError(err_msg or "Skill execution failed")


def propose_skill_candidate(
    name: str,
    description: str,
    source_task: str,
    procedure_steps: list[str],
    required_tools: list[str] | None = None,
    required_permissions: list[str] | None = None,
) -> dict[str, Any]:
    """Governed learning: extract a scrubbed SKILL.md candidate for human review (never auto-activated)."""
    slug = _slugify(name)
    clean_desc = memory_store.sanitize_memory_text(description)
    clean_steps = [memory_store.sanitize_memory_text(s) for s in procedure_steps if s.strip()]
    clean_task = memory_store.sanitize_memory_text(source_task)

    md = render_skill_markdown(
        name=slug,
        description=clean_desc,
        purpose=f"Reusable procedure learned from verified task '{clean_task}'.",
        required_tools=required_tools or ["memory_retrieve_relevant"],
        required_permissions=required_permissions or ["Read-only local AEVRIT state", "SENDS_ENABLED=False"],
        procedure_steps=clean_steps or ["Retrieve relevant approved memory.", "Execute verified steps.", "Record outcome."],
        verification="Verify task outcome matches expected format without exposing secrets or private email bodies.",
        failure_handling="Abort and report missing preconditions to user without bypassing privacy or approval gates.",
        tags=["learned", "candidate", "aevrit"],
    )
    validate_skill_markdown(md)

    with session_scope() as session:
        cand = SkillCandidateRecord(
            name=slug,
            description=clean_desc,
            content_markdown=md,
            required_tools=required_tools or ["memory_retrieve_relevant"],
            required_permissions=required_permissions or ["Read-only local AEVRIT state", "SENDS_ENABLED=False"],
            source_task=clean_task[:250],
            provenance="governed_task_learning",
            status="pending",
        )
        session.add(cand)
        session.flush()
        return {
            "id": cand.id,
            "name": cand.name,
            "description": cand.description,
            "content": cand.content_markdown,
            "required_tools": cand.required_tools,
            "required_permissions": cand.required_permissions,
            "source_task": cand.source_task,
            "status": cand.status,
            "created_at": cand.created_at.isoformat() if cand.created_at else None,
        }


def list_candidates(status: str | None = None) -> list[dict[str, Any]]:
    with session_scope() as session:
        stmt = select(SkillCandidateRecord).order_by(SkillCandidateRecord.created_at.desc())
        if status:
            stmt = stmt.where(SkillCandidateRecord.status == status)
        rows = session.execute(stmt.limit(50)).scalars().all()
        return [{
            "id": c.id,
            "name": c.name,
            "description": c.description,
            "content": c.content_markdown,
            "required_tools": c.required_tools or [],
            "required_permissions": c.required_permissions or [],
            "source_task": c.source_task,
            "provenance": c.provenance,
            "status": c.status,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        } for c in rows]


def extract_candidates_from_outcomes() -> list[dict[str, Any]]:
    """Propose governed SKILL.md candidates from recent verified task outcomes if not yet proposed."""
    outcomes = memory_store.list_memory(category="task_outcome", limit=15)
    existing_names = {c["name"] for c in list_candidates()} | {s["name"] for s in list_skills()}
    created: list[dict[str, Any]] = []
    for out in outcomes:
        cand_slug = _slugify(f"learned-{out['key']}")
        if cand_slug in existing_names:
            continue
        created.append(propose_skill_candidate(
            name=cand_slug,
            description=f"Reusable procedure from task outcome: {out['key']}",
            source_task=out["key"],
            procedure_steps=[
                f"Retrieve relevant memory for '{out['key']}'.",
                f"Apply verified workflow: {out['value'][:140]}",
                "Log sanitized outcome back to Memory Store.",
            ],
        ))
        existing_names.add(cand_slug)
    return list_candidates(status="pending")


def review_candidate(candidate_id: int, decision: str, edited_content: str | None = None) -> dict[str, Any]:
    """Approve or reject a pending skill candidate. Approval validates, activates, and versions."""
    if decision not in {"approve", "reject"}:
        raise ValueError("Decision must be 'approve' or 'reject'")

    with session_scope() as session:
        cand = session.get(SkillCandidateRecord, candidate_id)
        if cand is None:
            raise ValueError("Skill candidate not found")
        if cand.status != "pending":
            raise ValueError(f"Candidate already {cand.status}")
        if decision == "reject":
            cand.status = "rejected"
            return {"id": cand.id, "name": cand.name, "status": "rejected"}

        content = memory_store.sanitize_memory_text(edited_content or cand.content_markdown)
        validate_skill_markdown(content)
        cand.status = "approved"
        name = cand.name
        desc = cand.description
        req_tools = cand.required_tools or []
        req_perms = cand.required_permissions or []

    created = create_skill(
        name=name,
        description=desc,
        content=content,
        origin="learned",
        status="active",
        required_tools=req_tools,
        required_permissions=req_perms,
    )
    memory_store.upsert_memory(
        category="reusable_procedure",
        key=f"skill:{created['name']}",
        value=f"{desc} (v1 activated from governed review)",
        provenance="governed_skill_approval",
        approved=True,
        tags=["skill", "learned", created["name"]],
    )
    return {"approved": True, "skill": created}


# ---------------------------------------------------------------------------
# Phase 16 — Skill Evaluation, Before/After Comparison & Optimization Loop
# ---------------------------------------------------------------------------

def record_skill_eval(
    skill_id: int,
    workload_name: str,
    success: bool,
    duration_ms: int = 0,
    tokens_used: int = 0,
    tool_calls: int = 0,
    repeated_errors: int = 0,
    user_corrections: int = 0,
    notes: str | None = None,
    skill_version: int | None = None,
) -> dict[str, Any]:
    """Capture structured workload execution metrics for a skill version."""
    with session_scope() as session:
        skill = session.get(SkillRecord, skill_id)
        if skill is None:
            raise ValueError("Skill not found")
        ver = skill_version if skill_version is not None else int(getattr(skill, "version", 1) or 1)
        run = SkillEvalRun(
            skill_id=skill_id,
            skill_version=ver,
            workload_name=(workload_name or "default_workload").strip()[:128],
            success=bool(success),
            duration_ms=max(0, int(duration_ms)),
            tokens_used=max(0, int(tokens_used)),
            tool_calls=max(0, int(tool_calls)),
            repeated_errors=max(0, int(repeated_errors)),
            user_corrections=max(0, int(user_corrections)),
            notes=notes,
        )
        session.add(run)
        session.flush()
        return {
            "id": run.id,
            "skill_id": run.skill_id,
            "skill_version": run.skill_version,
            "workload_name": run.workload_name,
            "success": bool(run.success),
            "duration_ms": run.duration_ms,
            "tokens_used": run.tokens_used,
            "tool_calls": run.tool_calls,
            "repeated_errors": run.repeated_errors,
            "user_corrections": run.user_corrections,
            "notes": run.notes,
            "created_at": run.created_at.isoformat() if run.created_at else None,
        }


def _aggregate_eval_rows(rows: list[SkillEvalRun]) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {
            "runs": 0,
            "success_rate": 0.0,
            "avg_duration_ms": 0.0,
            "avg_tokens": 0.0,
            "avg_tool_calls": 0.0,
            "total_repeated_errors": 0,
            "total_user_corrections": 0,
        }
    return {
        "runs": n,
        "success_rate": round(sum(1 for r in rows if r.success) / n, 4),
        "avg_duration_ms": round(sum(r.duration_ms for r in rows) / n, 1),
        "avg_tokens": round(sum(r.tokens_used for r in rows) / n, 1),
        "avg_tool_calls": round(sum(r.tool_calls for r in rows) / n, 2),
        "total_repeated_errors": sum(r.repeated_errors for r in rows),
        "total_user_corrections": sum(r.user_corrections for r in rows),
    }


def get_skill_metrics(skill_id: int) -> dict[str, Any]:
    """Return measured per-version evaluation metrics and recent eval runs."""
    with session_scope() as session:
        skill = session.get(SkillRecord, skill_id)
        if skill is None:
            raise ValueError("Skill not found")
        rows = session.execute(
            select(SkillEvalRun).where(SkillEvalRun.skill_id == skill_id).order_by(SkillEvalRun.id.desc())
        ).scalars().all()
        by_ver: dict[int, list[SkillEvalRun]] = {}
        for r in rows:
            by_ver.setdefault(r.skill_version, []).append(r)

        versions_summary = {
            str(v): _aggregate_eval_rows(v_rows) for v, v_rows in sorted(by_ver.items())
        }
        return {
            "skill_id": skill_id,
            "skill_name": skill.name,
            "current_version": int(getattr(skill, "version", 1) or 1),
            "overall": _aggregate_eval_rows(rows),
            "by_version": versions_summary,
            "recent_runs": [
                {
                    "id": r.id,
                    "skill_version": r.skill_version,
                    "workload_name": r.workload_name,
                    "success": bool(r.success),
                    "duration_ms": r.duration_ms,
                    "tokens_used": r.tokens_used,
                    "tool_calls": r.tool_calls,
                    "repeated_errors": r.repeated_errors,
                    "user_corrections": r.user_corrections,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows[:20]
            ],
        }


def compare_skill_versions(skill_id: int, v_before: int, v_after: int) -> dict[str, Any]:
    """Compare measured before-and-after performance between two skill versions."""
    with session_scope() as session:
        skill = session.get(SkillRecord, skill_id)
        if skill is None:
            raise ValueError("Skill not found")
        before_rows = session.execute(
            select(SkillEvalRun).where(SkillEvalRun.skill_id == skill_id, SkillEvalRun.skill_version == v_before)
        ).scalars().all()
        after_rows = session.execute(
            select(SkillEvalRun).where(SkillEvalRun.skill_id == skill_id, SkillEvalRun.skill_version == v_after)
        ).scalars().all()

        b = _aggregate_eval_rows(before_rows)
        a = _aggregate_eval_rows(after_rows)
        return {
            "skill_id": skill_id,
            "skill_name": skill.name,
            "v_before": v_before,
            "v_after": v_after,
            "before": b,
            "after": a,
            "deltas": {
                "success_rate_delta": round(a["success_rate"] - b["success_rate"], 4),
                "duration_ms_delta": round(a["avg_duration_ms"] - b["avg_duration_ms"], 1),
                "tokens_delta": round(a["avg_tokens"] - b["avg_tokens"], 1),
                "tool_calls_delta": round(a["avg_tool_calls"] - b["avg_tool_calls"], 2),
                "repeated_errors_delta": a["total_repeated_errors"] - b["total_repeated_errors"],
            },
            "note": "Procedural/workflow optimization only — no model weights are modified.",
        }


def propose_skill_optimization(skill_id: int, improvement_note: str, proposed_markdown: str | None = None) -> dict[str, Any]:
    """Validate and stage a governed SkillCandidateRecord update from observed eval runs."""
    with session_scope() as session:
        skill = session.get(SkillRecord, skill_id)
        if skill is None:
            raise ValueError("Skill not found")
        latest_ver = session.execute(
            select(SkillVersion).where(SkillVersion.skill_id == skill_id).order_by(SkillVersion.version.desc()).limit(1)
        ).scalar_one_or_none()
        base_md = (latest_ver.content_markdown if latest_ver else "") or ""
        if not base_md and skill.file_path and Path(skill.file_path).exists():
            base_md = Path(skill.file_path).read_text(encoding="utf-8", errors="replace")
        name = skill.name
        desc = skill.description or ""
        req_tools = (latest_ver.required_tools if latest_ver else None) or []
        req_perms = (latest_ver.required_permissions if latest_ver else None) or []

    candidate_md = memory_store.sanitize_memory_text(
        proposed_markdown
        or f"{base_md.rstrip()}\n\n### Optimization Note\n- {improvement_note.strip()}\n"
    )
    # Enforce full security & structure governance before staging candidate
    validate_skill_markdown(candidate_md)

    with session_scope() as session:
        cand = SkillCandidateRecord(
            name=name,
            description=f"{desc} [Optimized: {improvement_note.strip()[:100]}]",
            content_markdown=candidate_md,
            required_tools=req_tools,
            required_permissions=req_perms,
            source_task=f"skill_optimization:{skill_id}",
            provenance="eval_optimization_loop",
            status="pending",
        )
        session.add(cand)
        session.flush()
        return {
            "id": cand.id,
            "name": cand.name,
            "status": cand.status,
            "provenance": cand.provenance,
            "governance_validated": True,
        }
