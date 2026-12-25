"""Application tracker — persistent status pipeline (A16)."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select

from backend.database.models import Application, Opportunity, APPLICATION_STATUSES
from backend.database.session import session_scope


class JobListing(BaseModel):
    """A provider-supplied listing; demo listings must never be presented as live."""
    title: str
    company: str
    location: str
    link: str
    source: str = "google.search"
    posted_date: str | None = None
    deadline: str | None = None


def discover_internships(
    keywords: str = "software engineering internship",
    location: str | None = None,
    remote_only: bool = False,
    limit: int = 10,
) -> list[JobListing]:
    """No live provider is configured; never substitute synthetic opportunities.

    The existing Gmail/public-feed discovery flows are independent. Once a provider
    is added here, it must filter location and remote status before returning jobs.
    """
    return []


def find_internships(
    keywords: str = "software engineering internship",
    location: str | None = None,
    remote_only: bool = False,
    limit: int = 10,
) -> list[JobListing]:
    """Backward-compatible alias for internship discovery."""
    return discover_internships(keywords, location, remote_only, limit)


# ---------------------------------------------------------------------------
# Application/Opportunity tracking (A16)
# ---------------------------------------------------------------------------


def create_or_update(opportunity_id: int, status: str, notes: str | None = None,
                     follow_up_at: datetime | None = None) -> dict[str, Any]:
    if status not in APPLICATION_STATUSES:
        raise ValueError(f"Invalid status: {status}. Must be one of {APPLICATION_STATUSES}")
    with session_scope() as session:
        app = session.execute(
            select(Application).where(Application.opportunity_id == opportunity_id)
        ).scalar_one_or_none()
        if app is None:
            app = Application(opportunity_id=opportunity_id, status=status)
            session.add(app)
        app.status = status
        if notes is not None:
            app.notes = notes
        if follow_up_at is not None:
            app.follow_up_at = follow_up_at
        session.flush()
        return {"id": app.id, "opportunity_id": app.opportunity_id, "status": app.status,
                "notes": app.notes, "follow_up_at": app.follow_up_at.isoformat() if app.follow_up_at else None}


def list_applications(status: str | None = None) -> list[dict[str, Any]]:
    with session_scope() as session:
        stmt = (
            select(Application, Opportunity)
            .join(Opportunity, Application.opportunity_id == Opportunity.id)
            .order_by(Application.updated_at.desc())
        )
        if status:
            stmt = stmt.where(Application.status == status)
        out = []
        for app, opp in session.execute(stmt):
            out.append({
                "id": app.id, "status": app.status, "notes": app.notes,
                "follow_up_at": app.follow_up_at.isoformat() if app.follow_up_at else None,
                "updated_at": app.updated_at.isoformat() if app.updated_at else None,
                "opportunity": {
                    "id": opp.id, "title": opp.title, "company": opp.company,
                    "location": opp.location, "deadline": opp.deadline.isoformat() if opp.deadline else None,
                    "application_url": opp.application_url, "source": opp.source,
                },
            })
        return out


def kanban() -> dict[str, list[dict[str, Any]]]:
    board: dict[str, list[dict[str, Any]]] = {s: [] for s in APPLICATION_STATUSES}
    for item in list_applications():
        board[item["status"]].append(item)
    return board


def due_follow_ups() -> list[dict[str, Any]]:
    now = datetime.utcnow()
    out = []
    for item in list_applications():
        if item["opportunity"].get("source") == "synthetic_fixture":
            continue
        fu = item.get("follow_up_at")
        if fu:
            fu_dt = datetime.fromisoformat(fu)
            if fu_dt <= now:
                out.append(item)
    return out
