"""Phase 6 unit + API tests: Google Calendar, Social companions, memory sync & skill modes."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.career import discovery as career_discovery, profile as career_profile
from backend.core import hermes_client
from backend.database.models import (
    Application,
    CalendarEventDraft,
    ConnectCalendar,
    ConnectDraft,
    ConnectHistory,
    MemoryEntry,
    Opportunity,
    ProfileFact,
    SkillRecord,
    SkillVersion,
    UserPreference,
)
from backend.database.session import init_db, session_scope
from backend.integrations.calendar import auth as calendar_auth, service as calendar_service
from backend.integrations.gmail import service as gmail_service
from backend.main import app
from backend.memory import store as memory_store
from backend.skills import manager as skills_manager


@pytest.fixture(autouse=True)
def _clean_db():
    init_db()
    with session_scope() as s:
        s.query(CalendarEventDraft).delete()
        s.query(ConnectCalendar).delete()
        s.query(ConnectHistory).delete()
        s.query(ConnectDraft).delete()
        s.query(Application).delete()
        s.query(Opportunity).delete()
        s.query(ProfileFact).delete()
        s.query(MemoryEntry).delete()
        s.query(UserPreference).delete()
        s.query(SkillVersion).delete()
        s.query(SkillRecord).delete()
    yield


def test_calendar_disconnected_errors_and_oauth_state():
    client = TestClient(app)
    st = client.get("/api/calendar/auth/status").json()
    assert st["connected"] is False
    assert st["writes_enabled"] is False
    assert st["default_timezone"] == "Asia/Kolkata"

    assert client.get("/api/calendar/events").status_code == 401
    bad_cb = client.post("/api/calendar/auth/callback", json={"code": "x", "state": "bad_state"})
    assert bad_cb.status_code == 400


def test_calendar_mocked_events_timezone_reminders_drafts_and_blocked_write(monkeypatch):
    client = TestClient(app)

    # Seed Career opportunity with deadline for reminders + suggest
    dl = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%d")
    opp = career_discovery.add_manual_opportunity(
        title="Synthetic LLM Intern",
        company="SynthLab",
        deadline=datetime.now(timezone.utc) + timedelta(days=3),
        source="synthetic_fixture",
    )
    opp_id = opp["opportunity_id"]

    # Reminders work even while Calendar is disconnected
    rem = client.get("/api/calendar/reminders?days=14&timezone=Asia/Kolkata").json()
    assert rem["timezone"] == "Asia/Kolkata"
    assert any("Synthetic LLM Intern" in r["title"] for r in rem["reminders"])

    # Mock connected Calendar credentials + API
    class _FakeCreds:
        scopes = [calendar_auth.CALENDAR_READONLY_SCOPE]
        token = "fake-tok"
        refresh_token = None
        expired = False

    class _FakeEvents:
        def list(self, **kwargs):
            assert kwargs["timeZone"] == "Asia/Kolkata"
            return type("Exec", (), {
                "execute": lambda self: {
                    "items": [{
                        "id": "ev1",
                        "summary": "Technical Interview with SynthLab",
                        "start": {"dateTime": "2026-12-20T15:00:00+05:30", "timeZone": "Asia/Kolkata"},
                        "end": {"dateTime": "2026-12-20T15:45:00+05:30", "timeZone": "Asia/Kolkata"},
                    }]
                }
            })()

    class _FakeCals:
        def get(self, calendarId="primary"):
            return type("Exec", (), {
                "execute": lambda self: {"id": "synth@example.com", "summary": "Primary", "timeZone": "Asia/Kolkata"}
            })()

    class _FakeSvc:
        def calendars(self): return _FakeCals()
        def events(self): return _FakeEvents()

    monkeypatch.setattr(calendar_auth, "get_credentials", lambda: _FakeCreds())
    monkeypatch.setattr(calendar_service, "_service", lambda: _FakeSvc())

    st = client.get("/api/calendar/auth/status").json()
    assert st["connected"] is True
    assert st["can_write_events"] is False

    ev = client.get("/api/calendar/events?days=14&timezone=Asia/Kolkata").json()
    assert len(ev["events"]) == 1
    assert ev["events"][0]["is_interview"] is True

    # Suggest event draft from opportunity, edit, export .ics
    sug = client.post("/api/calendar/drafts/suggest", json={
        "source_type": "opportunity", "source_id": str(opp_id), "timezone": "Asia/Kolkata"
    })
    assert sug.status_code == 200
    did = sug.json()["id"]
    upd = client.patch(f"/api/calendar/drafts/{did}", json={"title": "Edited Interview Prep", "start_time": "14:00"})
    assert upd.status_code == 200 and upd.json()["title"] == "Edited Interview Prep"

    ics = client.get(f"/api/calendar/drafts/{did}/ics")
    assert ics.status_code == 200
    assert "BEGIN:VCALENDAR" in ics.text and "TZID=Asia/Kolkata" in ics.text

    # Unauthorized write blocked (401 without human session, 403 even with human session)
    assert client.post(f"/api/calendar/drafts/{did}/approve-create").status_code == 401
    monkeypatch.setattr(gmail_service, "connection_status", lambda: {"connected": True, "email": "synth@example.com"})
    assert client.post("/api/human/session/init").status_code == 200
    assert client.post(f"/api/calendar/drafts/{did}/approve-create").status_code == 403

    assert client.delete(f"/api/calendar/drafts/{did}").json()["deleted"] is True


def test_social_companions_and_truthful_integration_states():
    client = TestClient(app)
    integ = client.get("/api/integrations").json()
    for plat in ("whatsapp", "linkedin", "instagram"):
        assert integ[plat]["connected"] is False
        assert integ[plat]["status"] == "companion_only"

    # WhatsApp draft CRUD
    wa_id = "wa-test-1"
    assert client.post("/api/connect/whatsapp/drafts", json={
        "id": wa_id, "contact": "Recruiter", "body": "Synthetic reply", "tone": "professional", "created": "2026-12-18"
    }).status_code == 200
    assert len(client.get("/api/connect/whatsapp/drafts").json()["drafts"]) == 1
    assert client.delete(f"/api/connect/whatsapp/drafts/{wa_id}").json()["deleted"] is True

    # LinkedIn JD analysis against verified facts + history
    career_profile.upsert_fact("basic", "name", "Ada Synth", verified=True)
    career_profile.upsert_fact("skill", "pytorch", "PyTorch", verified=True)
    an = client.post("/api/connect/linkedin/analyze", json={
        "title": "ML Intern", "company": "SynthCo", "description": "Python and PyTorch required."
    }).json()
    assert "PyTorch" in an["matching_skills"]
    assert "Python" in an["missing_skills"]
    assert "Ada Synth" in an["outreach_draft"]

    li = client.post("/api/connect/linkedin/history", json={
        "jobTitle": "ML Intern", "company": "SynthCo", "draft": an["outreach_draft"], "created": "2026-12-18"
    }).json()
    assert client.delete(f"/api/connect/linkedin/history/{li['id']}").json()["deleted"] is True

    # Instagram calendar CRUD
    ig = client.post("/api/connect/instagram/calendar", json={
        "date": "2026-12-25", "caption": "Synthetic post", "hashtags": ["#ai"], "status": "scheduled"
    }).json()
    assert client.patch(f"/api/connect/instagram/calendar/{ig['id']}", json={"status": "posted_manually"}).json()["updated"] is True
    assert client.delete(f"/api/connect/instagram/calendar/{ig['id']}").json()["deleted"] is True


def test_memory_unapproval_sync_and_skill_execution_modes(monkeypatch):
    # 1. Unapproving or demoting MemoryEntry removes mirrored UserPreference
    saved = memory_store.upsert_memory("approved_preference", "career_pref_locations", "Remote", provenance="user")
    with session_scope() as s:
        assert s.query(UserPreference).filter_by(key="career_pref_locations").one_or_none() is not None
    memory_store.update_memory(saved["id"], approved=False)
    with session_scope() as s:
        assert s.query(UserPreference).filter_by(key="career_pref_locations").one_or_none() is None

    # 2. Skill execution mode distinction + Hermes failure reporting
    cand = skills_manager.propose_skill_candidate(
        name="generic-learned-check",
        description="Check generic skill execution modes",
        source_task="test",
        procedure_steps=["Step 1", "Step 2"],
    )
    sid = skills_manager.review_candidate(cand["id"], "approve")["skill"]["id"]

    client = TestClient(app)
    r_load = client.post(f"/api/skills/{sid}/execute", json={"use_hermes": False}).json()
    assert r_load["execution_mode"] == "procedure_loaded"

    monkeypatch.setattr(
        hermes_client,
        "run_prompt",
        lambda *a, **kw: hermes_client.HermesResult(ok=False, error="gateway_offline"),
    )
    r_fail = client.post(f"/api/skills/{sid}/execute", json={"use_hermes": True})
    assert r_fail.status_code == 503
    assert "blocked/failed" in r_fail.json()["detail"]
