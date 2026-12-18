"""Explainable opportunity ranking with configurable weights (A11).

Initial engineering defaults (sum to 1.0):
  skill_alignment 0.30 | interest_alignment 0.25 | eligibility 0.20 |
  experience_relevance 0.10 | location 0.10 | deadline_urgency 0.05
"""
import re
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select

DEFAULT_WEIGHTS = {
    "skill_alignment": 0.30,
    "interest_alignment": 0.25,
    "eligibility": 0.20,
    "experience_relevance": 0.10,
    "location": 0.10,
    "deadline_urgency": 0.05,
}

DEFAULT_INTERESTS = [
    "artificial intelligence", "machine learning", "deep learning", "natural language processing",
    "nlp", "large language models", "retrieval-augmented generation", "rag", "agentic ai",
    "ai agents", "computer vision", "data science", "research", "applied ai", "llm", "llms",
]


def build_ranking_profile(facts: dict[str, dict[str, str]] | None = None) -> dict[str, Any]:
    """Build structured ranking + eligibility profile from verified facts only."""
    if facts is None:
        from backend.career import profile as career_profile
        facts = career_profile.verified_profile()

    edu_facts = facts.get("education", {})
    edu_text = " ".join(edu_facts.values())
    degree = edu_facts.get("degree") or edu_text
    grad_year = edu_facts.get("graduation_year")
    if not grad_year:
        m = re.search(r"\b(20[2-9]\d)\b", edu_text)
        if m:
            grad_year = m.group(1)

    prefs = facts.get("preference", {})
    extra_interests: list[str] = []
    pref_locations: list[str] = []
    for k, v in prefs.items():
        kl = k.lower()
        if "location" in kl:
            pref_locations.extend(p.strip() for p in v.split(",") if p.strip())
        elif "interest" in kl:
            extra_interests.extend(i.strip() for i in v.split(",") if i.strip())
        else:
            pref_locations.append(v)

    return {
        "skills": list(facts.get("skill", {}).values()) or list(facts.get("skill", {}).keys()),
        "interests": list(dict.fromkeys([*DEFAULT_INTERESTS, *extra_interests])),
        "preferred_locations": pref_locations,
        "experience_keywords": list(facts.get("experience", {}).keys()) + list(facts.get("project", {}).keys()),
        "education": {
            "degree": degree,
            "graduation_year": grad_year,
            "final_year": str(edu_facts.get("final_year", "")).lower() in {"true", "1", "yes"},
        },
    }


def get_effective_weights() -> dict[str, float]:
    """Get effective weights including learned overrides from UserPreference."""
    from backend.database.session import session_scope
    from backend.database.models import UserPreference
    effective = dict(DEFAULT_WEIGHTS)
    with session_scope() as session:
        for key in list(effective.keys()):
            pref = session.execute(
                select(UserPreference).where(UserPreference.key == f"ranking_weight_{key}")
            ).scalar_one_or_none()
            if pref and pref.approved:
                effective[key] = float(pref.value)
    return effective


def _norm(tokens: list[str]) -> set[str]:
    out = set()
    for t in tokens:
        t = t.lower().strip()
        if t:
            out.add(t)
    return out


def score_opportunity(opportunity: dict[str, Any], profile: dict[str, Any],
                      weights: dict[str, float] | None = None) -> dict[str, Any]:
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    user_skills = _norm(profile.get("skills", []))
    interests = _norm(profile.get("interests", DEFAULT_INTERESTS))
    locations_pref = _norm(profile.get("preferred_locations", []))

    text = " ".join(str(opportunity.get(k) or "") for k in
                    ("title", "description", "required_skills_text", "preferred_skills_text", "eligibility"))
    text_l = text.lower()

    req_skills = _norm(opportunity.get("required_skills") or [])
    all_text_tokens = set(re.findall(r"[a-z][a-z0-9\+\#\.]+", text_l))

    # --- Skill alignment (0..1): required skills present in profile + text overlap
    matched = sorted(user_skills & req_skills) if req_skills else sorted(
        {s for s in user_skills if s in text_l})
    missing = sorted(req_skills - user_skills) if req_skills else []
    if req_skills:
        skill_score = len(matched) / max(len(req_skills), 1)
    else:
        hits = [s for s in user_skills if s in text_l]
        skill_score = min(1.0, len(hits) / 5) if user_skills else 0.0
        matched = sorted(hits)

    # --- Interest alignment (0..1)
    interest_hits = [
        i for i in interests
        if (i in text_l if len(i) > 3 else i in all_text_tokens)
    ]
    interest_score = min(1.0, len(interest_hits) / 3)

    # --- Eligibility (0 / 0.5 unknown / 1 confirmed eligible)
    from backend.career.eligibility import evaluate
    el = evaluate(opportunity, profile)
    if el["eligible"] is True:
        eligibility_score = 1.0
    elif el["eligible"] is False:
        eligibility_score = 0.0
    else:
        eligibility_score = 0.5

    # --- Experience relevance (0..1) — keyword overlap of profile experience with text
    exp_tokens = _norm(profile.get("experience_keywords", []))
    exp_hits = [t for t in exp_tokens if t in text_l]
    experience_score = min(1.0, len(exp_hits) / 3) if exp_tokens else 0.5  # neutral when unknown

    # --- Location (0..1)
    loc = str(opportunity.get("location") or "").lower()
    remote = opportunity.get("remote")
    if remote is True or "remote" in loc:
        location_score = 1.0
    elif locations_pref:
        location_score = 1.0 if any(p in loc for p in locations_pref) else 0.3
    else:
        location_score = 0.5  # no stated preference

    # --- Deadline urgency (0..1): closer deadline -> higher urgency, scaled
    deadline = opportunity.get("deadline")
    urgency = 0.5
    days_left = None
    if deadline:
        if isinstance(deadline, str):
            try:
                deadline = datetime.fromisoformat(deadline)
            except ValueError:
                deadline = None
        if deadline:
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            days_left = (deadline - datetime.now(timezone.utc)).days
            if days_left < 0:
                urgency = 0.0
            else:
                urgency = max(0.0, min(1.0, 1.0 - days_left / 45))

    total = (
        w["skill_alignment"] * skill_score
        + w["interest_alignment"] * interest_score
        + w["eligibility"] * eligibility_score
        + w["experience_relevance"] * experience_score
        + w["location"] * location_score
        + w["deadline_urgency"] * urgency
    )

    reasons: list[str] = []
    if matched:
        reasons.append(f"Matching skills: {', '.join(matched[:8])}")
    if interest_hits:
        reasons.append(f"Aligned interests: {', '.join(interest_hits[:5])}")
    reasons.extend(el["reasons"])
    if days_left is not None and days_left >= 0:
        reasons.append(f"{days_left} day(s) until deadline")

    uncertainties: list[str] = list(el.get("uncertainties", []))
    missing_fields: list[str] = []
    for field_name, label in (
        ("location", "Location unknown"),
        ("deadline", "Deadline unknown"),
        ("application_url", "Application URL missing"),
        ("required_skills", "Required skills not explicitly listed"),
    ):
        val = opportunity.get(field_name)
        if not val or (isinstance(val, list) and len(val) == 0):
            missing_fields.append(label)

    is_expired = days_left is not None and days_left < 0
    loc_text = f"{opportunity.get('location') or ''} {opportunity.get('title') or ''} {opportunity.get('description') or ''}".lower()
    is_remote = "remote" in loc_text or "work from home" in loc_text
    app_url = str(opportunity.get("application_url") or opportunity.get("url") or "").strip()
    is_tech_doc = any(d in app_url.lower() for d in ("docs.python.org", "fastapi.tiangolo.com", "react.dev", "readthedocs")) and not any(
        k in loc_text for k in ("intern", "internship", "fellowship", "researcher")
    )
    availability_status = (
        "expired"
        if is_expired
        else ("non_internship_doc" if is_tech_doc else ("active_verified" if app_url else "unverified_availability"))
    )

    freshness = "unverified"
    posted_raw = opportunity.get("posted_at") or opportunity.get("created_at")
    if posted_raw:
        try:
            posted_dt = posted_raw if isinstance(posted_raw, datetime) else datetime.fromisoformat(str(posted_raw))
            if posted_dt.tzinfo is None:
                posted_dt = posted_dt.replace(tzinfo=timezone.utc)
            age_days = (datetime.now(timezone.utc) - posted_dt).days
            freshness = "fresh" if age_days <= 14 else ("recent" if age_days <= 45 else "stale")
        except Exception:
            freshness = "unverified"

    concerns: list[str] = []
    if is_expired:
        concerns.append("Application deadline has expired")
    if is_tech_doc:
        concerns.append("Potential non-internship/documentation link — verify actual opening")
    if missing:
        concerns.append(f"Missing skills: {', '.join(missing[:8])}")
    if el["eligible"] is None:
        concerns.append("Eligibility uncertain — verify requirements before applying")
    concerns.extend(el["blockers"])

    suggested = (
        "Expired — archive unless reopened"
        if is_expired
        else (
            "Exclude non-internship documentation"
            if is_tech_doc
            else (
                "Shortlist and prepare application"
                if total >= 0.55 and el["eligible"] is not False
                else ("Review eligibility & uncertainties" if el["eligible"] is not False else "Likely ineligible — reject or archive")
            )
        )
    )

    return {
        "total": round(total, 4),
        "eligible": el["eligible"],
        "is_expired": is_expired,
        "is_remote": is_remote,
        "availability_status": availability_status,
        "freshness": freshness,
        "eligibility_reasons": el["reasons"],
        "eligibility_blockers": el["blockers"],
        "uncertainties": uncertainties,
        "missing_fields": missing_fields,
        "components": {
            "skill_alignment": round(skill_score, 4),
            "interest_alignment": round(interest_score, 4),
            "eligibility": round(eligibility_score, 4),
            "experience_relevance": round(experience_score, 4),
            "location": round(location_score, 4),
            "deadline_urgency": round(urgency, 4),
        },
        "weights": w,
        "matching_skills": matched,
        "missing_skills": missing,
        "reasons": reasons,
        "concerns": concerns,
        "suggested_action": suggested,
    }


def rank(opportunities: list[dict[str, Any]], profile: dict[str, Any],
         weights: dict[str, float] | None = None) -> list[dict[str, Any]]:
    effective = weights or get_effective_weights()
    scored = []
    for opp in opportunities:
        s = score_opportunity(opp, profile, effective)
        scored.append({**opp, "score": s})
    scored.sort(key=lambda x: x["score"]["total"], reverse=True)
    return scored


def rank_opportunities(opportunity_ids: list[int] | None = None) -> list[dict[str, Any]]:
    from backend.career import discovery as career_discovery
    opps = career_discovery.list_opportunities(limit=500)
    if opportunity_ids:
        id_set = set(opportunity_ids)
        opps = [o for o in opps if o["id"] in id_set]
    return rank(opps, build_ranking_profile())

