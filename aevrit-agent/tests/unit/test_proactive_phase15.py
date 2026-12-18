"""Unit tests for Phase 15: Proactive event deduplication, watermarks, snooze/dismiss, and daily briefing."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.database.models import Opportunity
from backend.database.session import init_db, session_scope
from backend.main import app
from backend.notifications import proactive


def test_event_deduplication_and_watermark():
    """Duplicate events never create duplicate alerts; watermarks persist across calls."""
    init_db()
    first = proactive.ingest_event(
        event_type="recruiter_response",
        title="Recruiter replied: AI Intern",
        body="Interview scheduling request from VectorLabs.",
        dedup_key="gmail_msg:recruiter_123",
        cursor_source="gmail_history",
        cursor_value="99182",
    )
    assert first["created"] is True
    assert first["deduplicated"] is False

    second = proactive.ingest_event(
        event_type="recruiter_response",
        title="Recruiter replied: AI Intern",
        body="Interview scheduling request from VectorLabs.",
        dedup_key="gmail_msg:recruiter_123",
        cursor_source="gmail_history",
        cursor_value="99182",
    )
    assert second["created"] is False
    assert second["deduplicated"] is True
    assert proactive.get_watermark("gmail_history") == "99182"


def test_notification_lifecycle_and_briefing_api():
    """Read, snooze, dismiss, and daily briefing endpoints work cleanly."""
    init_db()
    with TestClient(app) as client:
        ev = client.post(
            "/api/notifications/events",
            json={
                "event_type": "deadline_approaching",
                "title": "Deadline in 48h",
                "body": "AI Fellowship application due soon.",
                "dedup_key": "deadline:fellowship_2027",
            },
        )
        assert ev.status_code == 200
        nid = ev.json()["notification"]["id"]

        lst = client.get("/api/notifications")
        assert lst.status_code == 200
        assert any(n["id"] == nid for n in lst.json()["notifications"])

        rd = client.post(f"/api/notifications/{nid}/read")
        assert rd.status_code == 200
        assert rd.json()["is_read"] is True

        snz = client.post(f"/api/notifications/{nid}/snooze", json={"minutes": 30})
        assert snz.status_code == 200
        lst_after_snooze = client.get("/api/notifications")
        assert all(n["id"] != nid for n in lst_after_snooze.json()["notifications"])

        dsm = client.post(f"/api/notifications/{nid}/dismiss")
        assert dsm.status_code == 200
        assert dsm.json()["dismissed"] is True

        brief = client.get("/api/briefing/daily")
        assert brief.status_code == 200
        assert brief.json()["synthesized_by"] == "deterministic_aggregator"
        assert "recommended_actions" in brief.json()


def test_scan_proactive_signals_with_datetime_deadline():
    """scan_proactive_signals handles datetime Opportunity.deadline without TypeError."""
    init_db()
    with session_scope() as session:
        session.add(
            Opportunity(
                dedup_key="proactive_dl_test",
                source="synthetic",
                title="ML Intern",
                company="ScanLabs",
                deadline=datetime.now(timezone.utc) + timedelta(days=2),
            )
        )
    with TestClient(app) as client:
        res = client.post("/api/notifications/scan")
        assert res.status_code == 200
        assert res.json()["created"] >= 1
