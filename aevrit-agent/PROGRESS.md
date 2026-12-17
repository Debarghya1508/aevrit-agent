# AEVRIT — Progress Tracker

**Phase:** Phase 7 — Background Automation & Recovery (Qualified Checkpoint)  
**Date:** 2026-12-18  
**Status:** ✅ Phase 7 Complete & Verified (Single Scheduling Authority + Durable Jobs + Crash Recovery + Missed-Job Policies + Bounded Retries + Studio Flow UI)

---

## Current State (Verified)

### Git & Runtime
- **Branch:** `main` (building on Phase 6 checkpoint `0e4c9a9`)
- **Hermes Runtime:** Hermes Agent v1.0.5 (2026.9.24) at `%LOCALAPPDATA%\hermes\bin\hermes.exe`
- **Scheduling Authority:** APScheduler via Aevrit Flow (`backend/automation/scheduler.py`). `hermes cron list` verified empty (`0` jobs) — no duplicate scheduling.
- **External Writes:** `SENDS_ENABLED=False` and `CALENDAR_WRITES_ENABLED=False` enforced

---

## Phase 7 Summary

### 1. Single Scheduling Authority & Durable Workflows (`backend/automation/scheduler.py`, `backend/database/models.py`) ✅
- **Persistent Job Schema:** Extended `ScheduledJob` (`schedule_spec`, `timezone`, `is_one_time`, `missed_policy`, `max_retries`, `last_output`) and `JobRun` (`attempt`, `trigger_type`) with idempotent `ALTER TABLE` migrations in `backend/database/session.py`.
- **Execution Guarantees:**
  - Per-job `threading.Lock` + DB active-run check prevents concurrent overlapping runs (`overlap_prevented`).
  - `recover_on_startup(run_missed=True)` transitions stale `running` `JobRun` rows to `interrupted` with restart error context and handles missed jobs per `missed_policy` (`skip`, `run_once`, `catch_up`).
  - Bounded retries (`max_retries`) apply only to transient errors (e.g. `429 rateLimitExceeded`, timeouts) and never retry permanent auth errors (`GmailNotAuthorized`).
  - Supports recurring intervals, cron expressions, one-time (`date`) jobs, pause/resume, run-now, and `cancel_job` (`POST /api/flow/jobs`, `POST /api/flow/jobs/{job_name}/cancel`).
- **Laptop Availability Limitation:** Local background jobs run only while the Windows laptop is powered on, awake, and the AEVRIT backend process is running; missed runs are handled according to each job's `missed_policy` on startup.

### 2. Qualified Deterministic Workflows & Privacy (`backend/automation/workflows.py`) ✅
- All 7 workflows (`check_important_emails`, `discover_opportunities`, `check_deadlines`, `prepare_follow_ups`, `morning_briefing`, `daily_summary`, `weekly_career_report`) run deterministically (`llm_invoked: False`) to avoid unnecessary model calls when no new data exists.
- `prepare_follow_up_drafts()` saves duplicate-checked `LocalDraft` rows (`is_gmail_draft=False`, `draft_type: "local_sqlite_draft"`) without auto-sending Gmail or auto-writing Calendar.
- `morning_briefing` and `check_deadlines` integrate `calendar_service.get_reminders()`.
- MCP `automation_request_job_execution` obeys Phase 1 fail-closed privacy (`allow_cloud_processing=False` blocks real account job execution).

### 3. Studio Automation Centre (`frontend/src/pages/Flow.tsx`) ✅
- Displays single-authority & laptop-off/asleep limitation banner, `+ Schedule Job` creation form (interval/cron/once, timezone, missed policy), Jobs table (`Schedule & TZ` defaulting to `Asia/Kolkata`, `Missed Policy`, `Next Run`, `Last Run`, `Status`, `Run now` / `Pause` / `Resume` / `Cancel job`), and `Recent Executions` with expandable JSON `Output`.

---

## Phase 6 Summary (Carried Forward)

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
| Full pytest suite | `.\.venv\Scripts\python.exe -m pytest tests/ -v -rs` | **97 passed, 4 skipped, 0 failed** (60.29 s) |
| Phase 7 recovery & workflow tests | `tests/unit/test_flow_recovery_and_workflows.py` | **6 passed** (crash recovery, `skip`/`run_once` missed policies, concurrent overlap prevention, bounded retries on `429`, one-time + cancel, all 7 workflows + `LocalDraft` dedup, MCP `automation_request_job_execution` privacy block) |
| Phase 6 unit & API tests | `tests/unit/test_calendar_and_social.py` | **4 passed** (disconnected/OAuth state, mocked events in `Asia/Kolkata`, reminders, `.ics` export, 401/403 write blocks, Social CRUD, memory unapproval sync, skill execution modes) |
| Calendar MCP privacy test | `tests/security/test_calendar_privacy.py` | **1 passed** (Calendar API never invoked & synthetic returned when `allow_cloud_processing=False`) |
| Frontend production build | `npm.cmd run build` (`tsc -b && vite build`) | **Passed** in 495 ms (2,242 modules) |
| Phase 7 Studio Flow UI E2E | `http://localhost:5173/` (`Flow` on isolated `%TEMP%\aevrit_phase7_ui` DB) | **Passed** (laptop-off banner, 7 jobs w/ `Asia/Kolkata`, simulated `interrupted` run recovered on startup, `Run now` on `daily_summary` -> `success` + JSON `Output`, `Pause`/`Resume` on `weekly_career_report`, `+ Schedule Job` `phase7_custom_test` persisted across reload) |
| Phase 6 Studio UI E2E + Restart Persistence | `http://localhost:5173/` (`Calendar`, `Connect`, `Skills` on isolated temp DB) | **All 3 UI stages PASSED** (disconnected/disabled write banners, `Asia/Kolkata` draft create/edit + 401 blocked write, WhatsApp/LinkedIn/Instagram companion drafts + status toggle, `Mode: predefined_handler` display); all 4 drafts confirmed persisted after `uvicorn` restart |

### Skipped Tests (4 total) & Reasons
1. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_no_automated_path_to_real_send` — Documented P2 limitation (`SENDS_ENABLED=False` mitigates cookie spoofing in loopback mode).
2. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_trustworthy_human_channel_required_for_send` — Requires hardware/out-of-band WebAuthn channel (deferred P2).
3. `tests/unit/test_hermes_client.py::TestRunPrompt::test_fresh_session_returns_session_id` — Live Hermes CLI gateway intermittently returned `exit 1` during full suite run (standalone CLI & learned-skill session checks passed).
4. `tests/unit/test_hermes_client.py::TestRunPrompt::test_resumed_session_uses_provided_session_id` — Skipped for the same intermittent live Hermes gateway `exit 1`.

---

## Remaining Blockers
- **Live Google Calendar OAuth consent:** User has not yet completed browser OAuth consent for `calendar.readonly`; live event reads remain gated until user authorizes, and live writes remain disabled (`CALENDAR_WRITES_ENABLED=False`).
- **Social Live APIs:** Meta Business verification / LinkedIn API restrictions keep WhatsApp, LinkedIn, and Instagram in local companion mode.
- **Local Background Execution:** Scheduled jobs cannot run while the laptop is powered off, asleep, or stopped (missed jobs follow each job's `missed_policy` on restart).

## Next Phase
- **Phase 8 — Product Qualification & Documentation:** End-to-end qualification, fresh-checkout verification, full acceptance matrix, and final documentation.
