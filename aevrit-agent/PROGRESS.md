# AEVRIT — Progress Tracker

**Phase:** Phase 6 — Calendar & Social Integrations (Qualified Checkpoint)  
**Date:** 2026-12-18  
**Status:** ✅ Phase 6 Complete & Verified (Phase 5 Carry-Forward + Google Calendar Read/Drafts/.ics + Social Companion Workflows + Privacy & Studio E2E)

---

## Current State (Verified)

### Git & Runtime
- **Branch:** `main` (building on Phase 5 checkpoint `aac9859`)
- **Hermes Runtime:** Hermes Agent v1.0.5 (2026.9.24) at `%LOCALAPPDATA%\hermes\bin\hermes.exe`
- **External Writes:** `SENDS_ENABLED=False` and `CALENDAR_WRITES_ENABLED=False` enforced

---

## Phase 6 Summary

### 1. Phase 5 Carry-Forward Qualification ✅
- **Execution Mode Distinction (`backend/skills/manager.py`, `SkillsLibrary.tsx`):**
  - `execute_skill()` explicitly distinguishes `predefined_handler`, `procedure_loaded`, and `hermes_session_executed` (`use_hermes=True`).
  - Blocked/failed Hermes execution returns HTTP 503 (`Hermes skill execution blocked/failed`) instead of labeling a file load as execution.
  - Live Hermes CLI verification on a reviewed learned `SKILL.md` (`synth-ai-screening`) returned `MODE_DEFAULT: procedure_loaded` and `MODE_HERMES: hermes_session_executed` (`SID: local-fc2c435a71a35d3f5a1775125ccbd6980ba2b6bc1521172b25315feee1a0104f`, `OUT: 'ELIGIBLE'`).
- **Memory Synchronization (`backend/memory/store.py`):**
  - `update_memory()` removes the mirrored `UserPreference` row whenever an `approved_preference` is unapproved (`approved=False`) or demoted to `inferred_preference`.

### 2. Google Calendar Integration (`backend/integrations/calendar/`, `Calendar.tsx`) ✅
- **Minimum-Scope Separate OAuth (`auth.py`):** Reuses Desktop client config with separate token storage (`secrets/tokens/calendar_token.json`) and minimum default scope `https://www.googleapis.com/auth/calendar.readonly` (`GET /api/calendar/auth/status`, `POST /api/calendar/auth/start`, `POST /api/calendar/auth/callback`, `DELETE /api/calendar/auth`).
- **Events, Reminders & Editable Drafts (`service.py`, `CalendarEventDraft`):**
  - `GET /api/calendar/events` (default `Asia/Kolkata`, configurable timezone).
  - `GET /api/calendar/reminders` combines Career deadlines/follow-ups with Calendar interview events (works even when Calendar is disconnected).
  - `POST /api/calendar/drafts/suggest` suggests drafts from a Career opportunity or Gmail message; `GET/POST/PATCH/DELETE /api/calendar/drafts` + `GET /api/calendar/drafts/{id}/ics` export standard `.ics` files.
  - `POST /api/calendar/drafts/{id}/approve-create` remains blocked (`401` without human session; `403 CALENDAR_WRITES_ENABLED=False` with session).
- **MCP Privacy (`backend/core/privacy.py`, `mcp_servers/productivity_tools/server.py`):** `calendar_list_events`, `calendar_get_reminders`, `calendar_suggest_event`, `calendar_list_drafts` classified `PRIVATE` (return synthetic fixtures when `allow_cloud_processing=False`); `calendar_create_event` classified `RESTRICTED`.

### 3. Social Companion Workflows (`Connect.tsx`, `backend/main.py`) ✅
- **Truthful Integration State (`GET /api/integrations`):** WhatsApp, LinkedIn, and Instagram report `connected: false`, `status: "companion_only"` with explicit platform/API blockers displayed in the UI.
- **WhatsApp:** User-pasted message input + tone selector + editable local reply draft + SQLite CRUD (`DELETE /api/connect/whatsapp/drafts/{id}`).
- **LinkedIn:** User-pasted JD analysis against verified profile facts (`POST /api/connect/linkedin/analyze`) + editable outreach drafts + persistent history (`DELETE /api/connect/linkedin/history/{id}`). Never scrapes LinkedIn.
- **Instagram:** Editable caption & hashtags + inline date picker + persistent Content Calendar (`PATCH/DELETE /api/connect/instagram/calendar/{id}`).

---

## Integration Status Matrix (Live vs Mocked/Companion)

| Integration | Status | Scope / Mode | Notes / Blockers |
|-------------|--------|--------------|------------------|
| **Gmail** | Live Connected (Read/Draft) | `gmail.readonly`, `gmail.compose` | `SENDS_ENABLED=False` |
| **Google Calendar** | Ready (Disconnected by default) | `calendar.readonly` | `CALENDAR_WRITES_ENABLED=False`; tested via mocked Google Calendar API + live `.ics` & reminders |
| **LinkedIn** | Companion Only | Local SQLite drafts | Restricted scraping/automation prohibited |
| **WhatsApp** | Companion Only | Local SQLite drafts | Live Cloud API requires Meta Business verification |
| **Instagram** | Companion Only | Local SQLite calendar | Live Graph API requires Business/Creator account + Meta review |

---

## Verification Evidence (Latest Run)

| Check | Scope | Observed Result |
|-------|-------|-----------------|
| Full pytest suite | `.\.venv\Scripts\python.exe -m pytest tests/ -v -rs` | **91 passed, 4 skipped, 0 failed** (49.06 s) |
| Phase 6 unit & API tests | `tests/unit/test_calendar_and_social.py` | **4 passed** (disconnected/OAuth state, mocked events in `Asia/Kolkata`, reminders, `.ics` export, 401/403 write blocks, Social CRUD, memory unapproval sync, skill execution modes) |
| Calendar MCP privacy test | `tests/security/test_calendar_privacy.py` | **1 passed** (Calendar API never invoked & synthetic returned when `allow_cloud_processing=False`) |
| Live Hermes learned skill check | `skills_manager.execute_skill(..., use_hermes=True)` | **Passed** (`hermes_session_executed`, `OUT: 'ELIGIBLE'`) |
| Frontend production build | `npm.cmd run build` (`tsc -b && vite build`) | **Passed** in 561 ms (2,242 modules) |
| Studio UI E2E + Restart Persistence | `http://localhost:5173/` (`Calendar`, `Connect`, `Skills` on isolated temp DB) | **All 3 UI stages PASSED** (disconnected/disabled write banners, `Asia/Kolkata` draft create/edit + 401 blocked write, WhatsApp/LinkedIn/Instagram companion drafts + status toggle, `Mode: predefined_handler` display); all 4 drafts confirmed persisted after `uvicorn` restart |

### Skipped Tests (4 total) & Reasons
1. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_no_automated_path_to_real_send` — Documented P2 limitation (`SENDS_ENABLED=False` mitigates cookie spoofing in loopback mode).
2. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_trustworthy_human_channel_required_for_send` — Requires hardware/out-of-band WebAuthn channel (deferred P2).
3. `tests/unit/test_hermes_client.py::TestRunPrompt::test_fresh_session_returns_session_id` — Live Hermes CLI gateway intermittently returned `exit 1` during full suite run (standalone CLI & learned-skill session checks passed).
4. `tests/unit/test_hermes_client.py::TestRunPrompt::test_resumed_session_uses_provided_session_id` — Skipped for the same intermittent live Hermes gateway `exit 1`.

---

## Remaining Blockers
- **Live Google Calendar OAuth consent:** User has not yet completed browser OAuth consent for `calendar.readonly`; live event reads remain gated until user authorizes, and live writes remain disabled (`CALENDAR_WRITES_ENABLED=False`).
- **Social Live APIs:** Meta Business verification / LinkedIn API restrictions keep WhatsApp, LinkedIn, and Instagram in local companion mode.

## Next Phase
- **Phase 7 — Background Automation & Recovery:** Single scheduling authority, timezone-aware jobs, duplicate/overlap prevention, restart recovery, missed-job policies, and bounded retries.
