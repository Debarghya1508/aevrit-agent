"""Eligibility evaluation (A13) — only confirmed requirements gate; unknown stays unknown."""
import re
from typing import Any

GRAD_YEAR_RE = re.compile(r"(20[2-9]\d)")


def evaluate(opportunity: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    """Returns {eligible: True|False|None, reasons, blockers, confirmed}.

    eligible=None means UNKNOWN — never presented as confirmed eligibility.
    """
    reasons: list[str] = []
    blockers: list[str] = []
    text = " ".join(str(opportunity.get(k) or "") for k in
                    ("eligibility", "description", "title")).lower()

    confirmed = bool(opportunity.get("eligibility_confirmed"))

    # Education requirement (only when explicitly stated)
    edu_required = None
    if re.search(r"\bb\.?\s?tech\b|\bbachelor", text):
        edu_required = "btech"
    elif re.search(r"\bm\.?\s?tech\b|\bmaster", text):
        edu_required = "mtech"

    user_edu = str((profile.get("education") or {}).get("degree", "")).lower()
    user_has_btech = "b.tech" in user_edu or "btech" in user_edu.replace(".", "")

    if edu_required == "btech":
        if user_has_btech:
            reasons.append("Education requirement (B.Tech) matches verified profile")
        else:
            reasons.append("Requires B.Tech; profile degree not verified (eligibility unconfirmed)")
    elif edu_required == "mtech":
        reasons.append("Requires M.Tech/Master's; verify before applying")

    # Graduation-year window (only when both sides known)
    years = [int(y) for y in GRAD_YEAR_RE.findall(text)]
    user_year = (profile.get("education") or {}).get("graduation_year")
    if years and user_year:
        try:
            uy = int(user_year)
            lo, hi = min(years), max(years)
            if lo - 1 <= uy <= hi + 1:
                reasons.append(f"Graduation year {uy} within stated window {lo}-{hi}")
            else:
                blockers.append(f"Graduation year {uy} outside stated window {lo}-{hi}")
        except (TypeError, ValueError):
            pass
    elif years:
        reasons.append(f"Stated grad-year window {min(years)}-{max(years)}; profile year unverified")

    # Explicit hard blockers
    if re.search(r"phd\s+(candidates?|students?|scholars?)\s+only", text):
        blockers.append("Restricted to PhD candidates")
    if re.search(r"[5-9]\+?\s*(?:years?|yrs)\s+(?:of\s+)?experience", text):
        blockers.append("Requires senior experience beyond student profile")
    if re.search(r"(?:only\s+)?(?:final\s+year|final-year)\s+(?:students?)", text) and not profile.get(
            "education", {}).get("final_year"):
        blockers.append("Restricted to final-year students (verify your year)")

    if blockers:
        eligible: bool | None = False
    elif confirmed:
        eligible = True
    else:
        eligible = None

    return {"eligible": eligible, "reasons": reasons, "blockers": blockers,
            "confirmed": confirmed and not blockers}
