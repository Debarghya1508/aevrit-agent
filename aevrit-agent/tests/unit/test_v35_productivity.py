"""AEVRIT 3.5 Autonomous Productivity Intelligence tests."""
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.comm import intelligence as comm_intel
from backend.core import ollama_client
from backend.database.session import init_db
from backend.main import app


def test_comm_classification_all_priority_buckets():
    assert comm_intel.classify_message("URGENT: final notice")["category"] == "urgent"
    assert comm_intel.classify_message("Summer 2027 AI Internship Interview")["category"] == "internship_career"
    assert comm_intel.classify_message("CS thesis syllabus update")["category"] == "academic"
    assert comm_intel.classify_message("Coffee chat referral via LinkedIn")["category"] == "networking"
    assert comm_intel.classify_message("50% off sale newsletter unsubscribe")["category"] == "promotional"
    assert comm_intel.classify_message("Security verification OTP")["category"] == "important"
    assert comm_intel.classify_message("Hello friend")["category"] == "general"


def test_smart_reply_never_auto_sends_and_handles_fallback():
    with patch.object(ollama_client, "select_fast_model", return_value=None):
        r = comm_intel.generate_smart_reply(
            sender="Recruiter <r@example.org>",
            subject="AI Intern Interview",
            incoming_text="Are you available Tuesday?",
            tone="professional",
        )
        assert r["sent"] is False
        assert r["requires_human_approval"] is True
        assert r["engine"] == "deterministic_template"
        assert "AI Intern Interview" in r["draft"]


def test_v35_comm_and_evening_briefing_endpoints():
    from backend.database.models import EmailCache
    from backend.database.session import session_scope

    init_db()
    with session_scope() as session:
        session.add(EmailCache(
            gmail_id="v35_seed_1",
            from_addr="recruiter@example.org",
            subject="AI Internship Interview",
            summary="Interview scheduled for next week.",
        ))

    with TestClient(app) as client:
        r_ov = client.get("/api/comm/overview")
        assert r_ov.status_code == 200
        assert r_ov.json()["platforms"]["gmail_count"] >= 1
        assert "important_items" in r_ov.json()

        r_cls = client.post("/api/comm/classify", json={"subject": "ML Intern Offer"})
        assert r_cls.status_code == 200
        assert r_cls.json()["category"] == "internship_career"

        r_ev = client.get("/api/briefing/evening")
        assert r_ev.status_code == 200
        assert r_ev.json()["period"] == "evening"

        # Verify Instagram remains removed
        assert client.get("/api/connect/instagram/auth/status").status_code == 404
