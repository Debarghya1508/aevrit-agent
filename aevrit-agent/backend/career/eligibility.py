"""Eligibility evaluation (A13) — only confirmed requirements gate; unknown stays unknown."""
import re
from typing import Any

GRAD_YEAR_RE = re.compile(r"\b(20[2-9]\d)\b")


def evaluate(opportunity: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    """Return {eligible: True|False|None, reasons, blockers, uncertainties, confirmed}.

    eligible=None means UNKNOWN/UNCERTAIN — never presented as confirmed eligibility.
    """
    reasons: list[str] = []
    blockers: list[str] = []
    uncertainties: list[str] = []

    text = " ".join(
        str(opportunity.get(k) or "")
        for k in ("eligibility", "description", "title")
    ).lower()

    confirmed = bool(opportunity.get("eligibility_confirmed"))
    edu_profile = profile.get("education") or {}

    # 1. Education requirement (only when explicitly stated)
    edu_required = None
    if re.search(r"\bb\.?\s?tech\b|\bbachelor|\bundergraduate\b", text):
        edu_required = "btech"
    elif re.search(r"\bm\.?\s?tech\b|\bmaster'?s?\b", text):
        edu_required = "mtech"

    user_edu = str(edu_profile.get("degree", "")).lower()
    user_has_btech = any(tok in user_edu.replace(".", "") for tok in ("btech", "bachelor", "undergraduate", "be "))
    user_has_mtech = any(tok in user_edu.replace(".", "") for tok in ("mtech", "master", "ms "))

    if edu_required == "btech":
        if user_has_btech or user_has_mtech:
            reasons.append("Education requirement (Bachelor's/B.Tech) matches verified profile")
        else:
            uncertainties.append("Requires Bachelor's/B.Tech; profile degree not verified")
    elif edu_required == "mtech":
        if user_has_mtech:
            reasons.append("Education requirement (Master's/M.Tech) matches verified profile")
        elif user_has_btech:
            blockers.append("Requires Master's/M.Tech degree (verified profile lists Bachelor's)")
        else:
            uncertainties.append("Requires Master's/M.Tech; verify degree eligibility before applying")

    # 2. Graduation-year window (only when stated in opportunity)
    years = [int(y) for y in GRAD_YEAR_RE.findall(text)]
    user_year = edu_profile.get("graduation_year")
    if years and user_year:
        try:
            uy = int(user_year)
            lo, hi = min(years), max(years)
            if lo - 1 <= uy <= hi + 1:
                reasons.append(f"Graduation year {uy} fits stated batch window {lo}-{hi}")
            else:
                blockers.append(f"Graduation year {uy} outside stated batch window {lo}-{hi}")
        except (TypeError, ValueError):
            uncertainties.append("Could not compare graduation year with stated window")
    elif years:
        uncertainties.append(f"Stated batch/year {min(years)}-{max(years)}; profile graduation year not verified")

    # 3. Explicit hard blockers
    if re.search(r"\bphd\s+(?:candidates?|students?|scholars?|only)\b", text) and not (
        "phd" in user_edu or "doctor" in user_edu
    ):
        blockers.append("Restricted to PhD candidates")
    if re.search(r"\b[5-9]\+?\s*(?:years?|yrs)\s+(?:of\s+)?experience\b", text):
        blockers.append("Requires 5+ years senior experience")
    if re.search(r"(?:only\s+)?(?:final\s+year|final-year)\s+(?:students?)", text) and not edu_profile.get("final_year"):
        if user_year:
            uncertainties.append("Mentions final-year students; confirm eligibility against your semester")
        else:
            blockers.append("Restricted to final-year students (final_year not verified in profile)")

    if not opportunity.get("eligibility") and not edu_required and not years and not blockers:
        uncertainties.append("Eligibility criteria not explicitly stated in listing")

    if blockers:
        eligible: bool | None = False
    elif confirmed or (reasons and not uncertainties):
        eligible = True
    else:
        eligible = None

    return {
        "eligible": eligible,
        "reasons": reasons,
        "blockers": blockers,
        "uncertainties": uncertainties,
        "confirmed": bool(eligible is True),
    }
