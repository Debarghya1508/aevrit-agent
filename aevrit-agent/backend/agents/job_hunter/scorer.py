"""Gemini fit scorer & tailorer for Job Hunter (`backend/agents/job_hunter/scorer.py`).

- Routes through `LLMRouter` (`gemini` primary, `openai`/`hermes_ollama` fallback).
- Injects `job_apply` feedback rules from `backend/memory/store.py` (Reject + Teach Agent loop).
- Outputs structured JSON: `match_score` (0-100), `matched_skills`, `missing_gaps`, `rationale`,
  `tailored_resume_bullets`, `cover_letter`, and `form_fields`.
- Skips staging roles below `min_match_score` (default 70), validates `.pdf` upload safety
  (never raw `.tex`), enforces `check_duplicate_job_url`, and stages an independent `Approval`
  with `agent_type="job_apply"`.
"""
from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select

from backend.agents.job_hunter.profile_loader import (
    extract_resume_text,
    get_job_hunter_config,
    load_user_profile,
    resolve_resume_pdf_path,
    validate_resume_pdf_upload,
)
from backend.approvals import service as approval_service
from backend.approvals.guards import GuardViolationError, check_duplicate_job_url, normalize_url
from backend.database.models import Opportunity, OpportunityScore
from backend.database.session import session_scope
from backend.llm_router.router import LLMRouter
from backend.memory import store as memory_store


def load_job_apply_feedback_rules(limit: int = 8) -> list[str]:
    """Load `job_apply`-tagged preference/feedback entries via the Hermes Core Bridge."""
    from backend.hermes_core.bridge import get_agent_feedback_rules

    return get_agent_feedback_rules("job_apply", limit=limit)


def _parse_json_object(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    if text.startswith("{") and text.endswith("}"):
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if m:
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(text[start : end + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    raise ValueError("LLM did not return valid JSON scoring output.")


def _build_scoring_messages(
    *,
    opp: dict[str, Any],
    profile: dict[str, Any],
    resume_text: str,
    feedback_rules: list[str],
) -> list[dict[str, str]]:
    user_info = profile.get("profile") or {}
    skills = profile.get("skills") or {}
    rules_block = ""
    if feedback_rules:
        rules_block = (
            "\n\nUser feedback rules from previous rejections (strictly follow):\n"
            + "\n".join(f"- {r}" for r in feedback_rules)
        )

    system_msg = (
        "You are JARVIS's job fit scoring and tailoring assistant. "
        "Evaluate the candidate strictly against the job description using only factual skills "
        "and experience from the provided profile/resume. Do NOT invent credentials or experience. "
        "Respond with a single JSON object containing exactly these keys:\n"
        "- match_score: number 0 to 100\n"
        "- matched_skills: list of strings\n"
        "- missing_gaps: list of strings\n"
        "- rationale: concise 2-3 sentence explanation\n"
        "- tailored_resume_bullets: list of 3-5 factual tailored bullets\n"
        "- cover_letter: concise, grounded cover letter (max 220 words)\n"
        "- form_fields: object mapping common application fields "
        "(full_name, email, phone, location, linkedin_url, github_url, portfolio_url, cover_letter)"
    )
    user_msg = (
        f"Candidate profile:\n{json.dumps(user_info, indent=2)}\n"
        f"Candidate skills:\n{json.dumps(skills, indent=2)}\n"
        f"Resume excerpt:\n{resume_text[:4500]}\n\n"
        f"Opportunity:\n"
        f"- Company: {opp.get('company') or 'Unknown'}\n"
        f"- Title: {opp.get('title')}\n"
        f"- Location: {opp.get('location') or 'Unspecified'}\n"
        f"- Source/ATS: {opp.get('source') or 'generic'}\n"
        f"- URL: {opp.get('application_url') or ''}\n"
        f"- Description:\n{(opp.get('description') or '')[:6000]}"
        + rules_block
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def _normalize_scoring_output(raw_obj: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    user_info = profile.get("profile") or {}
    try:
        score = float(raw_obj.get("match_score", 0))
    except (TypeError, ValueError):
        score = 0.0
    score = max(0.0, min(100.0, score))

    matched = [str(s) for s in (raw_obj.get("matched_skills") or []) if str(s).strip()]
    gaps = [str(s) for s in (raw_obj.get("missing_gaps") or []) if str(s).strip()]
    bullets = [str(b) for b in (raw_obj.get("tailored_resume_bullets") or []) if str(b).strip()]
    cover_letter = str(raw_obj.get("cover_letter") or "").strip()
    rationale = str(raw_obj.get("rationale") or "").strip()

    raw_fields = raw_obj.get("form_fields") if isinstance(raw_obj.get("form_fields"), dict) else {}
    form_fields = {
        "full_name": str(raw_fields.get("full_name") or user_info.get("full_name") or "").strip(),
        "email": str(raw_fields.get("email") or user_info.get("email") or "").strip(),
        "phone": str(raw_fields.get("phone") or user_info.get("phone") or "").strip(),
        "location": str(raw_fields.get("location") or user_info.get("location") or "").strip(),
        "linkedin_url": str(raw_fields.get("linkedin_url") or user_info.get("linkedin_url") or "").strip(),
        "github_url": str(raw_fields.get("github_url") or user_info.get("github_url") or "").strip(),
        "portfolio_url": str(raw_fields.get("portfolio_url") or user_info.get("portfolio_url") or "").strip(),
        "cover_letter": str(raw_fields.get("cover_letter") or cover_letter).strip(),
    }

    return {
        "match_score": round(score, 1),
        "matched_skills": matched,
        "missing_gaps": gaps,
        "rationale": rationale,
        "tailored_resume_bullets": bullets,
        "cover_letter": cover_letter,
        "form_fields": form_fields,
    }


async def score_opportunity(
    opportunity_id: int,
    *,
    router: LLMRouter | None = None,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Score a stored `Opportunity` via `LLMRouter` (`gemini` primary) and persist `OpportunityScore`."""
    prof = profile if profile is not None else load_user_profile()
    resume_text, resume_src = extract_resume_text()
    feedback_rules = load_job_apply_feedback_rules()

    with session_scope() as session:
        opp = session.get(Opportunity, opportunity_id)
        if opp is None:
            raise LookupError(f"Opportunity {opportunity_id} not found.")
        opp_dict = {
            "id": opp.id,
            "company": opp.company,
            "title": opp.title,
            "location": opp.location,
            "source": opp.source,
            "application_url": opp.application_url,
            "description": opp.description,
        }

    messages = _build_scoring_messages(
        opp=opp_dict,
        profile=prof,
        resume_text=resume_text,
        feedback_rules=feedback_rules,
    )
    llm = router or LLMRouter()
    resp = await llm.complete("job_apply", messages, temperature=0.2, max_tokens=1400)
    parsed = _parse_json_object(resp.content)
    scored = _normalize_scoring_output(parsed, prof)
    model_used = f"{resp.provider}:{resp.model}"

    # Persist OpportunityScore row
    with session_scope() as session:
        score_row = OpportunityScore(
            opportunity_id=opportunity_id,
            total=scored["match_score"],
            skill_alignment=scored["match_score"],
            interest_alignment=scored["match_score"],
            eligibility_score=100.0,
            experience_relevance=scored["match_score"],
            location_score=100.0,
            deadline_urgency=50.0,
            matching_skills=scored["matched_skills"],
            missing_skills=scored["missing_gaps"],
            reasons=[scored["rationale"]] if scored["rationale"] else [],
            concerns=scored["missing_gaps"],
            suggested_action="stage_approval" if scored["match_score"] >= 70 else "skip",
        )
        session.add(score_row)

    return {
        **scored,
        "opportunity": opp_dict,
        "model_used": model_used,
        "resume_text_source": resume_src,
        "feedback_rules_applied": len(feedback_rules),
    }


async def score_and_stage_opportunities(
    *,
    opportunity_ids: list[int] | None = None,
    min_match_score: float | None = None,
    limit: int = 10,
    account_email: str | None = None,
    resume_pdf_path: str | None = None,
    router: LLMRouter | None = None,
) -> dict[str, Any]:
    """Score opportunities, skip those below `min_match_score` (default 70), and stage Approvals."""
    prof = load_user_profile()
    cfg = get_job_hunter_config(prof)
    threshold = float(min_match_score) if min_match_score is not None else float(cfg["min_match_score"])

    # Validate resume PDF upload early (hard-rejects .tex files).
    configured_pdf = resolve_resume_pdf_path(prof, override_path=resume_pdf_path)
    resolved_pdf, pdf_warning = validate_resume_pdf_upload(configured_pdf)

    with session_scope() as session:
        if opportunity_ids:
            opps = [
                o
                for oid in opportunity_ids
                if (o := session.get(Opportunity, int(oid))) is not None
            ]
        else:
            opps = session.execute(
                select(Opportunity).order_by(Opportunity.discovered_at.desc()).limit(max(1, min(limit, 50)))
            ).scalars().all()
        target_ids = [(o.id, o.application_url or "", o.title, o.company or "") for o in opps]

    staged: list[dict[str, Any]] = []
    skipped_low_score: list[dict[str, Any]] = []
    skipped_duplicates: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    llm = router or LLMRouter()
    for oid, app_url, title, company in target_ids:
        norm_url = normalize_url(app_url)
        if not norm_url:
            skipped_duplicates.append({"opportunity_id": oid, "title": title, "reason": "missing_url"})
            continue

        try:
            check_duplicate_job_url(norm_url)
        except GuardViolationError as exc:
            skipped_duplicates.append({"opportunity_id": oid, "title": title, "reason": exc.message})
            continue

        try:
            result = await score_opportunity(oid, router=llm, profile=prof)
        except Exception as exc:
            errors.append({"opportunity_id": oid, "title": title, "error": str(exc)})
            continue

        score_val = float(result["match_score"])
        if score_val < threshold:
            skipped_low_score.append(
                {
                    "opportunity_id": oid,
                    "title": title,
                    "company": company,
                    "match_score": score_val,
                    "threshold": threshold,
                }
            )
            continue

        opp_info = result["opportunity"]

        # Dynamic 1-page LaTeX resume tailoring (gracefully falls back to base PDF).
        from backend.documents.latex_compiler import tailor_resume_for_target

        tailoring = await tailor_resume_for_target(
            target_type="job_apply",
            slug=f"{opp_info.get('company') or 'company'}_{opp_info.get('title') or oid}",
            target_context=(
                f"Company: {opp_info.get('company') or ''}\n"
                f"Role: {opp_info.get('title') or ''}\n"
                f"Matched skills: {', '.join(result['matched_skills'])}\n"
                f"Missing gaps: {', '.join(result['missing_gaps'])}\n"
                f"Description:\n{(opp_info.get('description') or '')[:3500]}"
            ),
            profile=prof,
            base_pdf_path=resolved_pdf,
            router=llm,
        )
        final_resume_pdf = (
            tailoring["pdf_path"]
            if tailoring.get("using_tailored_pdf") and tailoring.get("pdf_path")
            else resolved_pdf
        )

        payload: dict[str, Any] = {
            "opportunity_id": oid,
            "company": opp_info.get("company"),
            "title": opp_info.get("title"),
            "location": opp_info.get("location"),
            "ats_type": opp_info.get("source") or "generic",
            "application_url": norm_url,
            "subject": f"Application: {opp_info.get('title')} at {opp_info.get('company') or 'Company'}",
            "body": result["cover_letter"],
            "to": norm_url,
            "match_score": score_val,
            "matched_skills": result["matched_skills"],
            "missing_gaps": result["missing_gaps"],
            "rationale": result["rationale"],
            "tailored_resume_bullets": result["tailored_resume_bullets"],
            "cover_letter": result["cover_letter"],
            "form_fields": result["form_fields"],
            "resume_pdf_path": final_resume_pdf,
            "resume_warning": pdf_warning,
            "resume_tailoring": tailoring,
        }
        summary = (
            f"{opp_info.get('title')} @ {opp_info.get('company') or 'Company'} "
            f"(fit {score_val:.0f}/100, {opp_info.get('source') or 'generic'})"
        )
        priority = "high" if score_val >= 85 else "normal"

        approval = approval_service.request_approval(
            action_type="job_apply",
            payload=payload,
            account_email=account_email,
            recipient=norm_url,
            source="job_hunter.scorer",
            agent_type="job_apply",
            priority=priority,
            match_score=score_val,
            model_used=result["model_used"],
            summary=summary,
        )
        staged.append(
            {
                "approval_id": approval["id"],
                "opportunity_id": oid,
                "title": opp_info.get("title"),
                "company": opp_info.get("company"),
                "match_score": score_val,
                "model_used": result["model_used"],
                "application_url": norm_url,
                "resume_warning": pdf_warning,
            }
        )

    return {
        "threshold": threshold,
        "staged": staged,
        "staged_count": len(staged),
        "skipped_low_score": skipped_low_score,
        "skipped_duplicates": skipped_duplicates,
        "errors": errors,
    }
