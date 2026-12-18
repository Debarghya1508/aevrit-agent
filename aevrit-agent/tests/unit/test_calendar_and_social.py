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

    from backend.core.configuration import get_settings
    monkeypatch.setattr(get_settings(), "allow_cloud_processing", True)
    monkeypatch.setattr(
        hermes_client,
        "run_prompt",
        lambda *a, **kw: hermes_client.HermesResult(ok=False, error="gateway_offline"),
    )
    r_fail = client.post(f"/api/skills/{sid}/execute", json={"use_hermes": True})
    assert r_fail.status_code == 503
    assert "blocked/failed" in r_fail.json()["detail"]


async def test_calendar_oauth_state_pkce_refresh_and_reconnect(monkeypatch):
    import json
    from pathlib import Path
    from backend.main import SENDS_ENABLED
    from mcp_servers.productivity_tools import server as prod_mcp

    assert calendar_service.CALENDAR_WRITES_ENABLED is False
    assert SENDS_ENABLED is False

    client = TestClient(app)

    # 1. Invalid / unknown state rejected cleanly
    bad_cb = client.post("/api/calendar/auth/callback", json={"code": "fake-code", "state": "invalid-state"})
    assert bad_cb.status_code == 400
    assert "Invalid or expired Calendar OAuth state" in bad_cb.json()["detail"]

    # 2. Mock client secret + Flow for start -> callback (PKCE state preserved & single-use)
    monkeypatch.setattr(
        calendar_auth,
        "load_client_secret",
        lambda: {
            "client_id": "synth-client-id",
            "client_secret": "synth-client-secret",
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        },
    )

    class _FakeFlow:
        def __init__(self, state_val: str):
            self.state = state_val
            self.redirect_uri = None
            self.code_verifier = "synth-pkce-verifier"
            self.credentials = type(
                "Creds",
                (),
                {
                    "token": "synth-access-1",
                    "refresh_token": "synth-refresh-1",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "client_id": "synth-client-id",
                    "client_secret": "synth-client-secret",
                    "scopes": [calendar_auth.CALENDAR_READONLY_SCOPE],
                },
            )()

        def authorization_url(self, **kwargs):
            return f"https://accounts.google.com/o/oauth2/auth?state={self.state}", self.state

        def fetch_token(self, code: str):
            assert code == "synth-auth-code"

    monkeypatch.setattr(calendar_auth.Flow, "from_client_config", lambda *a, **kw: _FakeFlow(kw.get("state") or "synth-state-1"))

    started = client.post("/api/calendar/auth/start", json={"include_write_scope": False})
    assert started.status_code == 200
    state_val = started.json()["state"]
    assert state_val in calendar_auth._PENDING_FLOWS

    cb_ok = client.post("/api/calendar/auth/callback", json={"code": "synth-auth-code", "state": state_val})
    assert cb_ok.status_code == 200
    assert cb_ok.json()["has_refresh_token"] is True
    assert calendar_auth.token_path().exists()

    # Replaying consumed state fails
    replay = client.post("/api/calendar/auth/callback", json={"code": "synth-auth-code", "state": state_val})
    assert replay.status_code == 400

    # 3. Token refresh behaviour: expired token with refresh_token refreshes & persists
    tok_file = calendar_auth.token_path()
    data = json.loads(tok_file.read_text(encoding="utf-8"))
    data["token"] = ""
    tok_file.write_text(json.dumps(data), encoding="utf-8")

    refreshed = {"called": False}

    def _fake_refresh(self, request):
        refreshed["called"] = True
        self.token = "synth-refreshed-access-2"

    monkeypatch.setattr(calendar_auth.Credentials, "refresh", _fake_refresh)
    creds = calendar_auth.get_credentials()
    assert refreshed["called"] is True
    assert creds is not None and creds.token == "synth-refreshed-access-2"
    assert json.loads(tok_file.read_text(encoding="utf-8"))["token"] == "synth-refreshed-access-2"

    # Expired token WITHOUT refresh_token returns None (disconnected)
    data["token"] = ""
    data["refresh_token"] = None
    tok_file.write_text(json.dumps(data), encoding="utf-8")
    assert calendar_auth.get_credentials() is None

    # 4. Disconnect & Reconnect behaviour (writes still disabled)
    disc = client.delete("/api/calendar/auth")
    assert disc.status_code == 200
    assert not tok_file.exists()
    assert client.get("/api/calendar/auth/status").json()["connected"] is False

    started2 = client.post("/api/calendar/auth/start", json={"include_write_scope": False}).json()
    cb2 = client.post("/api/calendar/auth/callback", json={"code": "synth-auth-code", "state": started2["state"]})
    assert cb2.status_code == 200
    assert tok_file.exists()
    assert calendar_service.CALENDAR_WRITES_ENABLED is False
    blocked_mcp = await prod_mcp.call_tool("calendar_create_event", {"title": "Should Block", "event_date": "2026-12-25", "start_time": "10:00"})
    assert blocked_mcp.get("ok") is False or blocked_mcp.get("blocked") is True
    # Clean up test token so subsequent tests start disconnected
    client.delete("/api/calendar/auth")


async def test_synthetic_demo_cannot_access_real_tokens_even_when_regular_instance_connected():
    from pathlib import Path
    from backend.core.configuration import BASE_DIR, get_settings
    from backend.integrations.gmail import tools as gmail_tools
    from mcp_servers.productivity_tools import server as prod_mcp

    # Confirm test token_dir is isolated away from production secrets/tokens
    prod_token_dir = BASE_DIR / "secrets" / "tokens"
    assert Path(get_settings().token_dir).resolve() != prod_token_dir.resolve()

    # Even if regular instance tokens exist on disk, isolated synthetic demo reports disconnected
    if (prod_token_dir / "calendar_token.json").exists():
        assert not calendar_auth.token_path().exists()
    assert gmail_service.connection_status()["connected"] is False
    assert calendar_service.connection_status()["connected"] is False

    # And with cloud processing disabled & isolated token_dir, MCP tools never access real tokens
    g_res = await gmail_tools.call_tool("gmail_list_messages", {"max_results": 3})
    assert g_res["ok"] is False and g_res["error"] == "gmail_not_authorized"
    c_res = await prod_mcp.call_tool("calendar_list_events", {"days": 7})
    assert c_res.get("ok") is True and "SYNTHETIC" in str(c_res["result"])
