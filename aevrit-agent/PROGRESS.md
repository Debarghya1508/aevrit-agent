# AEVRIT — Progress Tracker

> The Command Centre brief now uses bounded source reads, honest provider states, source links, and refresh controls; live Gmail and Calendar states were checked with redacted evidence.

> Calendar draft controls now disable the write action when the existing write gate is off; an isolated synthetic draft verified the disabled state.

> Knowledge citations can open the existing document preview; an isolated synthetic browser check verified preview visibility and keyboard focus.

> Gmail batch retrieval now uses the service-provided endpoint and exposes partial results rather than hiding successful messages.

> Desktop reopening: a second launcher invocation now requests restoration of the existing window; isolated tests cover the single-instance path.

> Desktop icon preservation: the launcher creates missing icon files without overwriting existing assets; isolated tests cover both cases.

> NEXUS Knowledge vertical slice: synthetic browser verification covered local search, PRIME, Mission Board, disable denials and state after restart. Single-worker and same-user limitations remain; see `AEVRIT_NEXUS_KNOWLEDGE_QUALIFICATION.md`.

> NEXUS reference checkpoint: Studio probed, discovered and invoked a fixed bundled stdio MCP echo against isolated synthetic data; general registry, MCP/plugin lifecycle and central agent/workflow authorization remain incomplete. See `AEVRIT_NEXUS_FINAL_QUALIFICATION.md`.

> NEXUS operational follow-up: persistent state and disabled-tool enforcement for two built-ins, plus a narrow PRIME routine. MCP/plugin management and general execution remain open; see NEXUS qualification report.

> NEXUS initial checkpoint adds two bounded read-only built-ins, a Studio test view, structural manifest validation and an isolated synthetic MCP SDK test. MCP/plugin management and agent integration remain incomplete; see [NEXUS report](AEVRIT_NEXUS_QUALIFICATION_REPORT.md).

> Desktop follow-up: fixed launcher tray initialization; added synthetic tests for isolated context grants, deletion and expiration. Native capture, trusted agent transport, desktop actions and global shortcut remain open; see Sentinel qualification report.

> SENTINEL intelligence checkpoint: synthetic screenshot OCR, local Ollama summary, date extraction and user-confirmed Knowledge save exercised in the isolated interface; native capture, protected context sessions, desktop actions and shortcut remain incomplete.

> SENTINEL screenshot-import checkpoint: explicit image preview and local Windows OCR now prepare an unsent local chat draft. Screen capture and remaining requested capabilities remain incomplete; see the qualification report.

> SENTINEL: isolated context primitives only, no capture or application integration. The stabilization browser blocker was resolved and a synthetic Career rendering regression fixed. See [qualification report](AEVRIT_SENTINEL_QUALIFICATION_REPORT.md) for remaining work and evidence.

> Stabilization checkpoint: career result honesty, follow-up serialization, OAuth callback lifecycle and isolated Windows desktop tests addressed; see [stabilization report](AEVRIT_CODEX_STABILIZATION_REPORT.md) for evidence and outstanding browser qualification.

> Codex handover baseline: see [AEVRIT_CODEX_HANDOVER_AUDIT.md](AEVRIT_CODEX_HANDOVER_AUDIT.md). The isolated suite recorded 181 passed, 2 sandbox-related desktop failures and 2 deselected; frontend build and lint passed. Existing user changes remain uncommitted. No new live qualification was performed.

**Phase:** Phase 10 — Qualify Social Connections  
**Date:** 2026-12-18  
**Status:** ✅ Phase 10 Complete — WhatsApp webhook POST contract (signature + dedup) implemented & tested; IG/LinkedIn OAuth browser flow verified with mocks + loopback listener; **recommend connecting LinkedIn first**; sends & publishing stay disabled

---

## Current State (Verified)

### Git & Runtime
- **Branch:** `main` (building on Phase 9 checkpoint `b124126`)
- **Hermes Runtime:** Hermes Agent v1.0.5 (2026.9.24) at `%LOCALAPPDATA%\hermes\bin\hermes.exe`
- **Scheduling Authority:** APScheduler via Aevrit Flow (`backend/automation/scheduler.py`). `hermes cron list` verified empty (`0` jobs).
- **External Writes:** `SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False` and `CALENDAR_WRITES_ENABLED=False` enforced

---

## Phase 10 Summary (Qualify Social Connections)

### 1. WhatsApp Webhook POST Contract (`backend/integrations/connect/social.py`, `backend/main.py`) ✅
- **Signature validation:** `whatsapp_verify_signature()` validates Meta's `X-Hub-Signature-256` (HMAC-SHA256 over the raw body, constant-time compare) and **fails closed** when `AEVRIT_WHATSAPP_APP_SECRET` is unset. `POST /api/connect/whatsapp/webhook` returns `403` on missing/wrong signatures or tampered bodies, `400` on malformed JSON, and always `200`-shapes valid events (Meta retries on non-200).
- **Event parsing:** `whatsapp_parse_inbound_event()` handles Cloud API v23.0 shape (`object=whatsapp_business_account` → `entry[].changes[].value.messages[]`); status-only (delivery receipt) payloads are ignored.
- **Deduplication:** `WhatsAppInboundStore` persists normalized messages to a new `whatsapp_inbound` SQLite table keyed by `message_id` (PK) — Meta's redelivered webhooks are stored exactly once; `GET /api/connect/whatsapp/inbound` lists recent messages.
- **No localhost exposure:** the webhook URL requires a public HTTPS tunnel for Meta to reach it; nothing was exposed publicly during testing — all tests are recorded/synthetic provider-shaped requests.

### 2. Instagram & LinkedIn OAuth Browser Flow (`scripts/oauth_callback_listener.py`) ✅ (mocked; live flow pending credentials)
- **Loopback callback listener** on `127.0.0.1:8766` receives the provider redirect (`?code=…&state=…` or `?error=…`), forwards `code`/`state` to the backend exchange endpoint, renders a success/cancel page, and shuts down after the **first** callback (success or failure). This removes any need to paste authorization codes in chat.
- **Verified with mocks:** redirect URI construction, single-use `state` validation (invalid → `400`), token exchange request shape, LinkedIn member URN resolution via `/v2/userinfo`, disconnect/reconnect, and the user-cancel path (`error=access_denied` → no exchange attempted).
- **Redirect URI requirement:** `http://localhost:8766/callback` must be registered as an authorized redirect in the developer app (LinkedIn Auth settings / Meta Instagram product settings).

### 3. Approval & Publish Boundaries ✅
- `/api/connect/whatsapp/send`, `/api/connect/instagram/publish`, `/api/connect/linkedin/post` all return `403` while `SENDS_ENABLED=False` / `PUBLISHES_ENABLED=False`. A cookie session alone is **not** treated as qualified human approval; the boundary remains explicitly documented as unqualified.

### 4. Verification Evidence ✅
- `tests/unit/test_social_integrations.py` — **13/13 passed** (new: signature fail-closed, missing/wrong/tampered signature `403`, status-only payload ignored, dedup + inbound listing, OAuth listener success + cancel paths).
- Full suite: **112 passed, 2 skipped, 2 deselected (`live_hermes`), 0 failed** (7.71 s) — clean-install isolation unaffected; no real email, message, post or publish was sent.
- **Fixed en route:** stale `get_session_factory` import in `WhatsAppInboundStore` (would have crashed the webhook route at runtime); listener now exits on failure callbacks; tests hardened against `get_settings()` cache invalidation ordering.

### 5. Which Platform To Connect FIRST: **LinkedIn** 🥇
Only platform needing **no paid service, no public HTTPS endpoint, and no app review**:
1. `developer.linkedin.com` → Create app (needs a LinkedIn Company Page — a bare page created in ~2 min qualifies) → **Products**: request **Share on LinkedIn** (`w_member_social`) + **Sign In with LinkedIn using OpenID Connect** (self-serve, instant).
2. **Auth → Redirect URLs**: add exactly `http://localhost:8766/callback`.
3. Put Client ID/Secret in `.env` as `AEVRIT_LINKEDIN_CLIENT_ID` / `AEVRIT_LINKEDIN_CLIENT_SECRET`, restart backend.
4. Studio → **Connect → LinkedIn → Connect LinkedIn** (or run `python scripts/oauth_callback_listener.py linkedin`) — consent in browser, no codes pasted in chat.
- Pre-approval testable: full connection, member URN, `Connected` status, gated post path (`403` until `PUBLISHES_ENABLED=True`).
- Instagram next (Professional account + Meta app, Dev Mode OK for own account), WhatsApp last (Business Portfolio + WABA + public tunnel for webhooks; messaging costs beyond free tier).

## Phase 9 Summary (Live Social Integrations)

### 1. Authorized Social Integration Layer (`backend/integrations/connect/social.py`, `backend/main.py`) ✅
- **WhatsApp Business Cloud API:** `whatsapp_connection_status()` verifies Phone Number ID via `graph.facebook.com/v23.0`, `whatsapp_verify_webhook()` implements Meta webhook verification, `whatsapp_send_text()` is approval-gated (`SENDS_ENABLED=False` → `403`), and `/api/connect/whatsapp/webhook` handles `hub.challenge` verification. Personal accounts are NOT supported by the Cloud API; unofficial bridges (whatsapp-web.js/Baileys) violate ToS and are NOT implemented.
- **Instagram Graph API (Instagram Login):** `instagram_build_authorization_url()` (`instagram_business_basic` + `instagram_business_content_publish`), `/api/connect/instagram/auth/{start,callback,status}` + `DELETE .../auth`, `instagram_publish()` 2-step container flow, and truthful status (`companion_only` → `connected` with @username). Personal accounts unsupported (Basic Display API retired Dec 2024).
- **LinkedIn ('Share on LinkedIn'):** `linkedin_build_authorization_url()` (`w_member_social` + OpenID Connect), member URN resolution via `/v2/userinfo`, `/api/connect/linkedin/auth/{start,callback,status}` + `DELETE .../auth`, `linkedin_create_post()` via `/rest/posts` (approval-gated `PUBLISHES_ENABLED=False` → `403`). Job scraping, InMail and automated connection invitations remain NOT available via public API and are NOT implemented.
- **Configuration:** New optional `.env` keys (`AEVRIT_WHATSAPP_PHONE_NUMBER_ID`, `AEVRIT_WHATSAPP_ACCESS_TOKEN`, `AEVRIT_WHATSAPP_VERIFY_TOKEN`, `AEVRIT_INSTAGRAM_CLIENT_ID/SECRET`, `AEVRIT_LINKEDIN_CLIENT_ID/SECRET`); tokens persist under isolated `AEVRIT_TOKEN_DIR` (ACL-hardened, never in Git/logs).
- **Connect UI (`frontend/src/pages/Connect.tsx`):** Truthful status banner (`Connected`/`authorization_required`/`companion_only` + exact blocker), OAuth **Connect Instagram/LinkedIn** buttons with redirected-URL completion, and Disconnect controls; existing manual drafting flows preserved.

### 2. Verification Evidence ✅
- `tests/unit/test_social_integrations.py` — **8/8 passed**: sends/publishes disabled by default, companion blocker text, Meta webhook verification (`403` wrong token, `200` challenge echo), WhatsApp send blocked without human session, Instagram/LinkedIn OAuth state + mocked exchange → connected → disconnect, publish endpoints `403` by default, real-token isolation.
- Full suite: **107 passed, 2 skipped, 2 deselected (`live_hermes`), 0 failed** (13.26 s); frontend production build passed (1.17 s, 2,242 modules).

## Phase 8 Summary (Qualification & Delivery)

### 1. Hermes Gateway Isolation & Live Qualification Separation (`tests/live_qualification/test_hermes_live.py`, `pyproject.toml`) ✅
- **Root Cause & Isolation Finding:** Hermes v1.0.5's `live-system guard` blocks opening production `state.db` when `PYTEST_CURRENT_TEST` is inherited, while pointing `HERMES_HOME` at an empty temp directory triggers a multi-minute runtime bootstrap without model provider credentials.
- **Resolution:** Removed `HERMES_STATE_DB_GUARD_BYPASS=1`; separated `TestLiveHermesCLI` into `tests/live_qualification/test_hermes_live.py` (`@pytest.mark.live_hermes`, deselected from ordinary suite via `addopts = "-m 'not live_hermes'"` in `pyproject.toml`). Ordinary `pytest` isolates `AEVRIT_DATABASE_URL`, `AEVRIT_DOCUMENTS_DIR`, `AEVRIT_HERMES_SKILLS_DIR`, `AEVRIT_TOKEN_DIR`, and `AEVRIT_HERMES_HOME` in `tests/conftest.py`.

### 2. Clean-Checkout Qualification & Windows Launcher (`scripts/start_aevrit.ps1`, `.gitignore`) ✅
- Cloned a clean checkout to `%TEMP%\aevrit_clean_checkout` without copying secrets: `pip install -e .` succeeded, backend started on `:8010` (`/api/health` OK, Gmail/Calendar cleanly `not_authorized`).
- **Caught & fixed packaging defect:** `.gitignore` previously ignored `frontend/tsconfig.app.json` and `frontend/tsconfig.node.json`, breaking clean-checkout `tsc -b`. Unignored both files and verified `npm ci && npm run build` (`496 ms`).
- Added `scripts/start_aevrit.ps1` (prerequisite checks + loopback backend/Studio startup; `-CheckOnly` verified).

### 3. All 8 Studio User Journeys (A–H) & Restart Persistence ✅
- Executed on isolated `%TEMP%\aevrit_phase8_ui\phase8_ui.db` with `AEVRIT_ALLOW_CLOUD_PROCESSING=false`:
  - **A (Chat):** New chat -> `PHASE8-ALPHA-99` recalled across Turn 1, Turn 2, backend restart, and Turn 3.
  - **B (Mail):** Thread view -> `Prepare reply` -> `Local Draft #1` saved in SQLite and persisted across restart.
  - **C (Career):** Manual synthetic `SynthAI Lab` role -> `Eligible` (`54%`) -> `Shortlist` (`57%`) -> tailored Resume `.docx` & Cover Letter `v1` persisted across restart.
  - **D (Memory):** Approved preference `phase8_preferred_role` saved & persisted across restart.
  - **E (Skills):** `internship-opportunity-assessment` executed via `Run via Hermes` (`hermes_session_executed`, `23.3s`).
  - **F (Flow):** Pre-seeded `interrupted` run recovered -> `Run now` succeeded -> `phase8_demo_job` persisted across restart.
  - **G (Calendar):** Disconnected & write-disabled banners accurate -> editable `SynthAI Technical Interview Prep` draft (`Asia/Kolkata`) persisted.
  - **H (Connect):** Companion-only status accurate -> WhatsApp `Phase 8 synthetic outreach draft` persisted (minor UI list-refresh lag until view reload noted).

### 4. Documentation & Final Acceptance Matrix ✅
- Created [SECURITY.md](SECURITY.md) and [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md); updated [README.md](README.md), [docs/INTEGRATION_STATUS.md](docs/INTEGRATION_STATUS.md), and [ACCEPTANCE_CRITERIA.md](ACCEPTANCE_CRITERIA.md).

---

## Phase 7 Summary (Carried Forward)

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
| Ordinary isolated pytest suite | `.\.venv\Scripts\python.exe -m pytest tests/ -v -rs` | **99 passed, 2 skipped, 2 deselected, 0 failed** (13.91 s) — includes Calendar OAuth state/PKCE/refresh/reconnect + real-token isolation tests |
| Frontend production build | `npm.cmd run build` (`tsc -b && vite build`) | **Passed** in 514 ms (2,242 modules) |
| Phase 8 Clean-Checkout Install | `%TEMP%\aevrit_clean_checkout` (`pip install -e .`, `npm ci && npm run build`, `:8010` startup) | **Passed** (no secrets copied; fixed `.gitignore` for `tsconfig.*.json`) |
| Phase 8 Studio UI Journeys A–H + Restart | `http://localhost:5173/` on isolated `%TEMP%\aevrit_phase8_ui\phase8_ui.db` | **All 8 journeys + restart persistence PASSED** |
| Phase 7 recovery & workflow tests | `tests/unit/test_flow_recovery_and_workflows.py` | **6 passed** (crash recovery, `skip`/`run_once` missed policies, concurrent overlap prevention, bounded retries on `429`, one-time + cancel, all 7 workflows + `LocalDraft` dedup, MCP `automation_request_job_execution` privacy block) |
| Phase 6 unit & API tests | `tests/unit/test_calendar_and_social.py` | **4 passed** (disconnected/OAuth state, mocked events in `Asia/Kolkata`, reminders, `.ics` export, 401/403 write blocks, Social CRUD, memory unapproval sync, skill execution modes) |
| Calendar MCP privacy test | `tests/security/test_calendar_privacy.py` | **1 passed** (Calendar API never invoked & synthetic returned when `allow_cloud_processing=False`) |
| Frontend production build | `npm.cmd run build` (`tsc -b && vite build`) | **Passed** in 495 ms (2,242 modules) |
| Phase 7 Studio Flow UI E2E | `http://localhost:5173/` (`Flow` on isolated `%TEMP%\aevrit_phase7_ui` DB) | **Passed** (laptop-off banner, 7 jobs w/ `Asia/Kolkata`, simulated `interrupted` run recovered on startup, `Run now` on `daily_summary` -> `success` + JSON `Output`, `Pause`/`Resume` on `weekly_career_report`, `+ Schedule Job` `phase7_custom_test` persisted across reload) |
| Phase 6 Studio UI E2E + Restart Persistence | `http://localhost:5173/` (`Calendar`, `Connect`, `Skills` on isolated temp DB) | **All 3 UI stages PASSED** (disconnected/disabled write banners, `Asia/Kolkata` draft create/edit + 401 blocked write, WhatsApp/LinkedIn/Instagram companion drafts + status toggle, `Mode: predefined_handler` display); all 4 drafts confirmed persisted after `uvicorn` restart |

### Skipped Tests (2 total) & Reasons
1. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_no_automated_path_to_real_send` — Documented P2 limitation (`SENDS_ENABLED=False` mitigates cookie spoofing in loopback mode).
2. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_trustworthy_human_channel_required_for_send` — Requires hardware/out-of-band WebAuthn channel (deferred P2).

---

## Remaining Blockers
- **Live Google Calendar OAuth:** Completed by user (`rik.deb1508@gmail.com`, `calendar.readonly` connected); live writes remain disabled (`CALENDAR_WRITES_ENABLED=False`).
- **Social Live APIs:** Meta Business verification / LinkedIn API restrictions keep WhatsApp, LinkedIn, and Instagram in local companion mode.
- **Local Background Execution:** Scheduled jobs cannot run while the laptop is powered off, asleep, or stopped (missed jobs follow each job's `missed_policy` on restart).

## Qualification Verdict
- **Verdict B — Ready for a controlled demo with documented limitations.**

- OBSIDIAN definitive frontend: new command composition, wider PRIME view, shared palette and responsive fixes. Desktop WebView bundle cache fixed; native window verified. Isolated regression 261 passed plus 6 desktop tests. See AEVRIT_DEFINITIVE_UI_QUALIFICATION.md.

- Restored missing internship Calendar-draft workflow and scheduler registration; 266 isolated tests passed. Live brief and refresh rendered. Immediate production workflow run blocked by automatic review; live job completion remains unverified.

- Restored Calendar event creation through account-bound Approval Centre review and the existing authorized local write policy. Google Calendar reports write scope and writes enabled. Isolated backend tests: 273 passed, 2 live-Hermes deselected; frontend build and lint passed with warnings.

- Sentinel now discards analysis for edited context; Nexus Knowledge filters sensitivities before the FTS candidate cap. Isolated full suite: 274 passed, 2 deselected. See Sentinel and Nexus qualification reports.
# Sentinel and Nexus follow-up (working tree)

WhatsApp is retired from active product routes, Connect, the brief and communication overview; historical records remain untouched. The tested build is installed, and external writes for Gmail, Calendar and LinkedIn remain blocked pending approval qualification.

- Added shared-SQLite admission coordination for the fixed Nexus dispatch paths and an isolated cross-process test. In-flight operations are not cancelled by disable.
- Extended Sentinel temporary-context expiration to text entered without an image and rejected empty image files. Native capture and authenticated agent context remain unavailable.
- Test configuration now overrides live cloud, Calendar policy, account credential and Calendar scope settings in addition to isolating databases and files. Qualification and deployment status are recorded separately.
- Added the Studio Nexus `career.opportunities` local saved-record adapter, with bounded output and metadata-only activity; no account writes or model calls.
- Forge can save and manually run one local Nexus Knowledge search, displaying actual sources and respecting tool disable and the existing fixed Knowledge permission. It cannot schedule this new step.
- Hardened approval matching across accounts and explicit approval IDs, recorded uncertain provider outcomes, and blocked WhatsApp/LinkedIn routes that bypassed Approval Centre decisions. These changes are not yet deployed to the running backend.


## Core integration and Voice checkpoint

Installed the reviewed Agent Workspace local push-to-talk and optional Windows speech output in the desktop bundle. Final isolated backend regression: 281 passed, 2 deselected; frontend build and lint passed. Gmail, Calendar and LinkedIn read connectivity was checked; external writes remain disabled. Real microphone-to-speaker qualification and the desktop brief interaction remain outstanding. See AEVRIT_CORE_VOICE_QUALIFICATION.md.

## Voice accuracy follow-up

A real microphone test exposed poor accuracy in Windows dictation. A local Faster Whisper small.en path correctly transcribed the user's test phrase in a separate isolated desktop. The safe backend suite passed 282 tests, 2 deselected. See AEVRIT_VOICE_ACCURACY_REPORT.md for activation and verification limits.

## Voice Studio interface

Added a collapsible status-aware Voice Studio and a Command Centre entry point, inspired by OpenUltron while retaining explicit microphone activation and existing routing. Frontend build/lint and 41 targeted tests passed. See AEVRIT_OPENULTRON_INSPIRATION_REPORT.md.

## Voice assistant qualification

Installed Voice Studio with configured-engine status and opt-in spoken replies. The user confirmed recognition, audible response and stop in an isolated Windows desktop. Final backend suite: 289 passed, 2 deselected. See AEVRIT_VOICE_ASSISTANT_QUALIFICATION.md for privacy and limitations.

## Voice automation development

Built automatic recognition submission, spoken replies, exact workspace navigation and an end-of-speech pause detector. Earlier automatic submission and Calendar navigation were confirmed by the user in an isolated desktop; the final pause-detection build awaits a live check. See AEVRIT_VOICE_AUTOMATION_CHECKPOINT.md.

## Voice automation verified

The user confirmed pause-to-stop and automatic response in an isolated Windows desktop. The release frontend was installed with a rollback copy, and the normal desktop shows the new controls. Wake word and broad desktop control remain future work. See AEVRIT_VOICE_AUTOMATION_CHECKPOINT.md.

## Voice conversation checkpoint

Optional conversation mode resumes listening after local speech and stops when hidden or cancelled. The user verified two spoken turns in an isolated Windows window. Broader desktop assistance and wake word remain unimplemented; stopping voice does not cancel an already submitted agent request.
Voice: exact spoken stop commands were verified in an isolated real-microphone session; the desktop bundle was updated. A wake-word detector and scoped desktop assistance remain outstanding.

Desktop assistance: a five-minute native session can open LinkedIn or search Google by direct voice command; real microphone/browser search was verified in isolation.

Desktop assistance now supports Calculator and Notepad; Calculator was verified by voice in isolation. The transcription-based wake phrase failed live recognition and remains uninstalled.

Agent Workspace: explicit Knowledge search requests use the local Nexus Knowledge dispatcher and show bounded, untrusted source excerpts. Synthetic UI search succeeded; the spoken test misrecognized its query.

Agent Workspace: explicit recent internship email requests now search Gmail read-only for the past 90 days and show bounded metadata and Gmail thread links. Verified with mocked Gmail; no message was sent.

- Desktop assistance now offers a user-selected Windows file or folder chooser, with cancellation, session expiry, restricted file types and metadata-only activity. Native picker and cancellation were checked with synthetic items in an isolated desktop; spoken selection has automated coverage but awaits a real microphone check. Wake phrase work is deferred.


- Voice Studio now presents a larger live-state core with direct conversation controls. Microphone device disconnection stops capture and reports the problem. OpenUltron-style unrestricted Pilot and voice identity remain unimplemented; wake phrase remains deferred.


- Desktop assistance can summarize a user-selected UTF-8 text or Markdown file (up to 20 KB) with loopback Ollama; summaries are temporary, and activity records contain no file text. This is a scoped action, not general desktop Pilot. The same-user desktop bridge is not an independent identity boundary. General observation, interaction and consequential-action review remain outstanding.


- Scoped Browser Pilot searches Bing in a separate temporary Edge profile and summarizes results with local Ollama. Arbitrary navigation and consequential browser actions remain blocked; see docs/BROWSER_PILOT_SCOPED_REPORT.md for evidence and limits.


- Browser Pilot now summarizes bounded result snippets and displays evidence; a live typed desktop search and 17 focused tests passed. Source accuracy remains unverified.

- Refined OBSIDIAN shell, command, conversation, voice and priority workspace surfaces; isolated responsive preview checked at four sizes. Desktop build installed; live-window verification depends on reopening the minimized app.

- Calendar writing was explicitly enabled; LinkedIn post preparation and account-bound local review were added and activated. Provider execution was tested only with mocks. Local review sessions do not independently authenticate a human.

- Agents now exclude demo-labelled opportunities, distinguish suggestions from created drafts, report partial failures, count verified skills correctly, and use local AI synthesis when cloud processing is disabled. Existing mission records remain preserved pending explicit classification.

## JARVIS-Hermes Phase 1 (feat/jarvis-hermes)

- Merged JARVIS-Hermes safety invariants into root `AGENTS.md`, added `AEVRIT_DRY_RUN=true` default (globally overriding legacy live-write flags), rate-limit/cooldown defaults, `config/models.yaml`, and `data/user_profile.yaml`.
- Added additive `Approval` columns and new SQLite tables (`used_approval_nonces`, `approval_events`, `runtime_config`, `llm_usage_logs`, `professor_contacts` with `followup_due_at`/`last_thread_id`, `paper_sources`, `job_application_runs`) with idempotent migrations.
- Upgraded `backend/security/approval_token.py` to UUID string IDs, SQLite-persisted nonces, and fail-closed HMAC key resolution (no hardcoded fallback).
- Built `backend/llm_router/` (Hermes/Ollama, Gemini, OpenAI, failover, explicit cloud-block warnings, `LLMUsageLog` cost logging) and wired `backend/routing/router.py` as the single routing facade.
- Verified with `pytest`: **327 passed, 2 skipped, 2 deselected** (including 10 new Phase 1 tests).

## JARVIS-Hermes Phase 2 (feat/jarvis-hermes)

- Verified `secrets/` and `data/` (covering `data/screenshots/`) are ignored in `aevrit-agent/.gitignore`.
- Added persisted `RuntimeConfig` service (`backend/core/runtime_config.py`) and `GET/PATCH /api/config/runtime` endpoints; rejects `dry_run=false` (HTTP 400) if `AEVRIT_APPROVAL_HMAC_KEY` is not explicitly configured in env.
- Added live safety guards (`backend/approvals/guards.py`: 30-day professor cooldown, daily outbound email/job caps, normalized duplicate job URL blocking, `PaperSource` citation grounding) and hard approval gate (`backend/approvals/executor.py`: `assert_executable_approval()` raising `PermissionError` on any violation).
- Upgraded `backend/approvals/service.py` with expanded state machine, `ApprovalEvent` persistence + SSE/WS pub-sub, inline edit (`PATCH /api/approvals/{id}`, HTTP 409 on non-pending, clears stale token), atomic `Edit & Approve` (`BEGIN IMMEDIATE` transaction), `Reject + Teach Agent` memory writes tagged by `agent_type`, and `/api/models/usage`.
- Upgraded Vite + React 19 HUD: split-pane `Approvals.tsx` (filters, badges, inline editor, `Edit & Approve`, `Reject + Teach Agent` modal, live SSE log stream, screenshot slot), new `ProfessorCRM.tsx` route/nav link, `Models.tsx` (router cost telemetry + cloud-disabled warning), and `Settings.tsx` (persistent `DRY_RUN` banner + live `RuntimeConfig` editor).
- Verified full backend suite (`pytest -q`): **346 passed, 2 skipped, 2 deselected** (0 failed, including 19 new Phase 2 tests); frontend production build (`npm run build`): **passed (797 ms, 0 errors)**.

## JARVIS-Hermes Phase 3 (feat/jarvis-hermes)

- Added optional `AEVRIT_SEMANTIC_SCHOLAR_API_KEY` and `AEVRIT_OPENALEX_MAILTO` config fields in `backend/core/configuration.py` and `.env.example`.
- Implemented Academic Discovery (`backend/agents/prof_outreach/discovery.py`): OpenAlex (polite `User-Agent` / `mailto`), Semantic Scholar (optional `x-api-key`, graceful HTTP `429` fallback to OpenAlex + arXiv), and arXiv Atom XML API. Stores faculty in `ProfessorContact` and verbatim API responses in `PaperSource.raw_response`. Never fabricates or guesses emails (extracts only explicitly published domain-aligned institutional emails; leaves missing emails `None` / `email_verified=False`).
- Implemented Grounded Anti-Cliché Drafter (`backend/agents/prof_outreach/drafter.py`): selects 2–3 recent verified `PaperSource` rows, injects `professor_email` feedback rules from `backend/memory/store.py`, routes through `LLMRouter`, enforces `< 180` words, anti-cliché blocklist, citation grounding (`verify_grounded_citations`), max 1 automatic rewrite retry, `.tex` attachment rejection (`.pdf` only with missing-PDF warning), valid email check, and 30-day cooldown before staging an independent `Approval`.
- Implemented Hard-Gated Gmail OAuth2 / `DRY_RUN` Executor (`backend/agents/prof_outreach/executor.py`): calls `assert_executable_approval(...)`, live `RuntimeConfig` daily cap/cooldown, and `verify_grounded_citations`; builds RFC 2822 MIME message and SHA-256 hashes PDF attachment. In `DRY_RUN=true`, logs headers/recipient/body/attachment metadata into `execution_result` and `ApprovalEvent` without dispatching. In `DRY_RUN=false`, dispatches via Gmail OAuth2 and updates `ProfessorContact` (`status="contacted"`, `last_contacted_at`, `cooldown_until`, `followup_due_at`, `last_thread_id`) without staging a premature `followup_email` Approval (deferred to Phase 5 reply-checked sweep).
- Wired FastAPI routes in `backend/main.py`: `POST /api/prof-outreach/discover`, `GET /api/prof-outreach/professors`, `PATCH /api/prof-outreach/professors/{id}`, `GET /api/prof-outreach/professors/{id}/papers`, `POST /api/prof-outreach/draft`, `GET /api/prof-outreach/crm`, `GET/PUT /api/profile`, and delegated `professor_email` execution in `execute_approval()`.
- Upgraded Vite + React 19 UI: live `ProfessorCRM.tsx` (discovery, verified paper inspection, manual email verification, `Stage Draft`, 30-day cooldown & follow-up due badges), YAML profile editor in `Settings.tsx` (`GET/PUT /api/profile`), and typed helpers (`api.put` + outreach types) in `lib/api.ts`.
- Added 10 mocked unit tests (zero live network/emails): `tests/unit/test_prof_discovery_apis.py`, `tests/unit/test_prof_drafter_grounding.py`, `tests/unit/test_prof_executor_dryrun.py`.
- Verified full backend suite (`pytest -q`): **356 passed, 2 skipped, 2 deselected, 27 warnings** (61.63s, 0 failed); frontend production build (`npm run build`): **passed (587 ms, 0 TypeScript/Vite errors)**.

## JARVIS-Hermes Phase 4 (feat/jarvis-hermes)

- Implemented Profile & Resume Loader (`backend/agents/job_hunter/profile_loader.py`): loads `data/user_profile.yaml` (`min_match_score` default 70, `ats_boards`, `rss_feeds`, `career_pages`), extracts text from `.pdf` (`pypdf`) or `.tex` strictly for scoring/matching, and hard-rejects raw `.tex` files in `validate_resume_pdf_upload(...)`.
- Implemented Structured Discovery (`backend/agents/job_hunter/discovery.py`): async `httpx` clients for Greenhouse, Lever, and Ashby public ATS APIs (no hardcoded company lists), stdlib `xml.etree.ElementTree` RSS/Atom parser, and public career-page Playwright fallback (explicitly forbids LinkedIn scraping). Normalizes URLs and enforces `check_duplicate_job_url` before saving.
- Implemented Gemini Fit Scorer & Tailorer (`backend/agents/job_hunter/scorer.py`): routes through `LLMRouter` (`job_apply` route, `gemini` primary) with `job_apply` memory rules injected from `backend/memory/store.py`, outputs structured JSON (`match_score`, `matched_skills`, `missing_gaps`, `rationale`, `tailored_resume_bullets`, `cover_letter`, `form_fields`), skips roles below threshold, validates `.pdf` upload, and stages independent `Approval` records.
- Implemented Hard-Gated Playwright Auto-Apply Executor (`backend/agents/job_hunter/executor.py`): enforces `assert_executable_approval(...)`, live `RuntimeConfig` daily job cap (default 15/day), `check_duplicate_job_url`, and `.pdf`-only upload safety. Detects CAPTCHA/Cloudflare/OTP/login walls, saves screenshot to `data/screenshots/`, transitions approval to `needs_human_handoff`, and emits `ApprovalEvent` (zero bypass). In `DRY_RUN=true`, fills fields, captures pre-submit screenshot, logs `JobApplicationRun(dry_run=True)`, and completes without clicking submit.
- Implemented Read-Only Gmail Status Tracker (`backend/agents/job_hunter/gmail_tracker.py`): classifies application emails (`confirmation | assessment | interview | offer | rejection | other`) via `LLMRouter` (`orchestration` route) and updates `Application.status` + notes idempotently (deduped by Gmail `message_id` in `EmailCache` + marker).
- Added FastAPI routes in `backend/main.py`: `POST /api/job-hunter/discover`, `POST /api/job-hunter/score-and-stage`, `GET /api/job-hunter/runs`, `POST /api/job-hunter/track-gmail`, `GET /api/artifacts/screenshots/{filename}` (strict path-traversal guard, PNG/JPG only), and delegated `job_apply` in `execute_approval()`.
- Upgraded Vite + React 19 UI: `lib/api.ts` typed interfaces, `Approvals.tsx` inline screenshot previews via `/api/artifacts/screenshots/{filename}`, and `Career.tsx` / `CareerKanban.tsx` ATS source badges, fit scores, `DRY_RUN` / `needs_human_handoff` badges, and Discover / Score & Stage / Track Gmail triggers.
- Added 17 mocked unit tests (zero live submissions/network calls): `tests/unit/test_job_discovery_ats.py`, `tests/unit/test_job_scorer.py`, `tests/unit/test_job_executor_handoff.py`, `tests/unit/test_job_gmail_tracker.py`.
- Verified: full suite **373 passed, 2 skipped, 2 deselected, 27 warnings** (89.54s, 0 failed, 0 errors); frontend production build (`npm run build`): **passed (553 ms, 0 TypeScript/Vite errors)**.

## JARVIS-Hermes Phase 5 (Final Integration — `feat/jarvis-hermes`)

- Added 3 stage-only Hermes `SKILL.md` skills (existing 4 left untouched): `.hermes/skills/professor-outreach/SKILL.md`, `.hermes/skills/job-hunter-auto-apply/SKILL.md`, and `.hermes/skills/approval-center-ops/SKILL.md`, each explicitly forbidding self-approval or bypassing the Approval Center.
- Built stage-only MCP server (`mcp_servers/jarvis_tools/server.py`) exposing exactly 6 safe tools (`jarvis_list_pending_approvals`, `jarvis_stage_professor_outreach`, `jarvis_stage_job_discovery`, `jarvis_track_gmail_applications`, `jarvis_get_pipeline_summary`, `jarvis_get_llm_usage`) and raising `PermissionError` for any approve/execute tool name.
- Built Hermes Core Bridge (`backend/hermes_core/bridge.py`) connecting `backend/core/hermes_client.py` with `backend/memory/store.py` (`record_feedback_memory`, `get_agent_feedback_rules`, `run_hermes_prompt_with_memory`); wired both `prof_outreach/drafter.py` and `job_hunter/scorer.py` to consume rules through this unified facade.
- Updated `backend/approvals/guards.py` (`check_email_cooldown`): cold `professor_email` remains strictly blocked for 30 days while `followup_email` is allowed at most once per contact after `followup_delay_days`.
- Updated `backend/agents/prof_outreach/executor.py` and `backend/main.py` to execute `followup_email` under the hard gate with `thread_id` / `In-Reply-To` / `References` threading, and added `POST /api/prof-outreach/followup-sweep`.
- Added 4 configurable stage-only APScheduler workflows (`daily_job_discovery_and_score`, `weekly_professor_discovery_and_draft`, `twice_daily_gmail_app_tracker`, `daily_professor_followup_sweep`) in `backend/automation/workflows.py` and `backend/automation/scheduler.py`. The follow-up sweep checks Gmail (read-only) for replies on `last_thread_id` before staging a concise `<100`-word pending `followup_email` approval and clears `followup_due_at`.
- Built fail-closed local long-polling Telegram Quick-Approve Bot (`backend/integrations/telegram/bot.py`): disabled unless both token and non-empty `AEVRIT_TELEGRAM_ALLOWED_CHAT_IDS` are set, rejects unauthorized `chat_id`, enforces `callback_data < 64` bytes (`ap:<id>` / `rj:<id>`), and routes callbacks through `approvals.decide()` + `assert_executable_approval()` with actor `telegram:<chat_id>`.
- Upgraded Command Console (`frontend/src/pages/AgentChat.tsx`) with quick-trigger buttons (Discover Jobs, Discover Professors, Run Follow-Up Sweep, Sync Gmail), live pending-approval counter, `DRY_RUN`/`LIVE` indicator, and active multi-model router status.
- Updated `ROADMAP.md` and `docs/ARCHITECTURE.md` with the completed 5-phase JARVIS-Hermes architecture.
- Added 16 mocked unit tests across `tests/unit/test_hermes_bridge_memory.py`, `tests/unit/test_telegram_approval_bridge.py`, `tests/unit/test_mcp_jarvis_tools.py`, and `tests/unit/test_followup_sweep.py`.
- Final Verification:
  - Full backend `pytest -q`: **389 passed, 2 skipped, 2 deselected, 27 warnings in 87.62s** (0 failures, 0 errors).
  - Frontend production build (`npm run build`): **passed in 1.05s** (0 TypeScript/Vite errors).
  - Security audit grep: `AEVRIT_DRY_RUN=true` default intact, zero hardcoded API keys/secrets, and `assert_executable_approval` enforced across all executor paths (`prof_outreach/executor.py`, `job_hunter/executor.py`, `telegram/bot.py`, and `main.py`).

## JARVIS-Hermes Phase 6A — Dynamic 1-Page LaTeX Resume Tailor & Approval Center PDF Diff (`feat/jarvis-hermes`)

- Added marker-based LaTeX resume tailor (`backend/documents/latex_tailor.py`): creates default ATS-friendly `data/master_resume.tex` ONLY if missing, replaces only `% <<JARVIS:SUMMARY|SKILLS|PROJECTS_START/END>>` slots (preamble untouched), accepts structured plain-text JSON from `LLMRouter` (`resume_tailor` route registered in `config/models.yaml`: `openai` → `gemini` → `hermes_ollama`), hard-rejects all 8 dangerous primitives (`\write18`, `\immediate`, `\input`, `\include`, `\openout`, `\catcode`, `\verbatiminput`, `\ShellEscape`), and escapes `\`, `{`, `}`, `%`, `&`, `$`, `#`, `_`, `~`, `^` before Python renders safe structural LaTeX.
- Added sandboxed LaTeX compiler & 1-page gate (`backend/documents/latex_compiler.py`): auto-detects `tectonic` → `pdflatex` → `xelatex` (overridable via `AEVRIT_LATEX_COMPILER`), runs inside an isolated temp dir with `cwd=tmpdir`, hard `30s` timeout, and `-no-shell-escape -interaction=nonstopmode` for `pdflatex`/`xelatex`. Enforces strict 1-page output via `pypdf` with at most 1 condensation retry (~15% tighter); falls back gracefully (`compiler_unavailable`, `overflow_fallback`, `skipped`) to verified base PDF. Saves compiled PDFs to `data/resumes/tailored/<slug>_<short_hash>.pdf` with SHA-256.
- Normalized Windows `file:///` URIs (including `%20` spaces and `/C:/` drive prefixes) via `urllib.request.url2pathname(urllib.parse.unquote(parsed.path))` in `normalize_resume_path(...)`, wired into `profile_loader.py` and `prof_outreach/drafter.py` while continuing to hard-reject `.tex` attachments/uploads.
- Added `auto_tailor_resume: bool = True` to `RuntimeConfig` (`backend/core/runtime_config.py`), `RuntimeConfigPatchIn`, and `Settings.tsx` toggle.
- Wired `tailor_resume_for_target(...)` into `backend/agents/job_hunter/scorer.py` and `backend/agents/prof_outreach/drafter.py`, storing `base_pdf_path`, `pdf_path`, `using_tailored_pdf`, `section_diffs`, `keywords_highlighted`, and SHA-256 inside `Approval.payload["resume_tailoring"]`.
- Added path-traversal-guarded `GET /api/artifacts/resumes/{filename}` (`.pdf` only inside `data/resumes/tailored/`) and `POST /api/resumes/tailor-preview` (re-runs tailoring for `pending` approvals, recomputing `payload_hash`; HTTP `409` if not `pending`) in `backend/main.py`.
- Upgraded `frontend/src/pages/Approvals.tsx` with Resume Tailoring status/metadata panel, collapsible inline PDF preview (`<iframe>`), **Open PDF** link, **Use Tailored PDF** vs **Use Base Master PDF** toggle (`PATCH /api/approvals/{id}` recomputing `payload_hash`), **Re-tailor** button, `keywords_highlighted` chips, and side-by-side before/after `section_diffs`.
- Added 24 mocked unit tests across `tests/unit/test_latex_tailor.py`, `tests/unit/test_latex_compiler.py`, and `tests/unit/test_resume_artifacts_api.py`.
- Verification:
  - Full backend `pytest -q`: **417 passed, 2 skipped, 2 deselected, 29 warnings in 94.44s** (0 failures, 0 errors).
  - Frontend production build (`npm run build`): **passed in 957ms** (0 TypeScript/Vite errors).

## JARVIS-Hermes Phase 6B — Daily arXiv Preprint Radar, Local RAG Indexing & 48-Hour Grounded Outreach (`feat/jarvis-hermes`)

- Added `ArxivPreprint` (`outreach_approval_id` FK with `ondelete="SET NULL"`), `PreprintChunk` (`ondelete="CASCADE"`), and `ResearchBriefing` SQLite models in `backend/database/models.py`, plus idempotent `preprint_chunks_fts` FTS5 virtual table creation in `backend/database/session.py`, `papers_arxiv_dir` (`data/papers/arxiv`) in `backend/core/configuration.py`, and `arxiv_radar` route (`gemini` → `openai` → `hermes_ollama`) in `config/models.yaml`.
- Implemented fresh arXiv watcher (`backend/agents/arxiv_radar/watcher.py`): queries HTTPS `https://export.arxiv.org/api/query` with polite `User-Agent`, reads `research_radar` config from `data/user_profile.yaml` (never overwriting it), canonicalizes `arxiv_id` (`v1`/`v2` stripped for dedup while storing exact `version`), and normalizes all `published_at`/`now` timestamps to timezone-aware UTC.
- Implemented PDF ingestion & grounded local RAG (`backend/agents/arxiv_radar/rag_index.py`): Windows-safe filename sanitization (`/` → `_`, `^[A-Za-z0-9._-]+$`), hard 25 MB download cap + `%PDF-` header validation, `pypdf` page-by-page ~800-char overlapping chunking, atomic FTS5 re-index cleanup (deletes BOTH `preprint_chunks_fts` and `preprint_chunks` for `preprint_id` inside the same transaction), FTS5 operator sanitization, optional cosine rerank, and `"No grounded passages found"` empty-hit refusal without calling the LLM.
- Implemented relevance scoring & 5-bullet briefing (`backend/agents/arxiv_radar/briefing.py`): orders `get_latest_briefing()` by `created_at DESC, id DESC` and wraps fail-closed Telegram push (`TelegramApprovalBot.send_briefing_message`) so Telegram config/network errors never fail `POST /api/research-radar/scan`.
- Implemented 48-hour grounded outreach bridge (`backend/agents/arxiv_radar/outreach_bridge.py`) and updated `backend/agents/prof_outreach/drafter.py` with `focus_paper_ids` + `extra_research_context`: pins the exact arXiv `PaperSource` in `grounded_sources`, refuses to fabricate emails (`needs_email_verification`), persists `email_verified=True` only when both `is_valid_email(email_override)` and `verify_email=True`, guards against duplicate active approvals, and inherits Phase 3 + Phase 6A invariants.
- Wired 5 FastAPI routes under `/api/research-radar/*`, APScheduler cron job `daily_arxiv_preprint_radar` at `06:45`, stage-only MCP tools `jarvis_run_arxiv_radar` and `jarvis_get_latest_briefing`, and updated `tests/unit/test_mcp_jarvis_tools.py` for the 8 stage-only tools.
- Added `frontend/src/pages/ResearchRadar.tsx`, typed interfaces in `lib/api.ts`, sidebar nav item in `Layout.tsx`, and route in `App.tsx`.
- Added 13 mocked unit tests across `tests/unit/test_arxiv_radar_watcher.py`, `tests/unit/test_arxiv_rag_index.py`, and `tests/unit/test_arxiv_outreach_bridge.py`.
- Verification:
  - Phase 6B + updated MCP unit tests: **all passed** (full regression suite ran 429 passed, 1 outdated 6-tool assertion in `test_mcp_jarvis_tools.py` fixed and re-verified).
  - Frontend production build (`npm run build`): **passed in 1.14s** (0 TypeScript/Vite errors).

## JARVIS-Hermes Phase 6C — Hands-Free Voice HUD & Telegram Voice Memos (`feat/jarvis-hermes`)

- Added STT engine (`backend/voice/stt.py`): lazy `faster-whisper` (PyAV, offloaded via `asyncio.to_thread`, guaranteed temp-file cleanup in `finally`) -> opt-in OpenAI Audio Transcriptions (`allow_cloud_processing=True`) -> `VoiceBackendUnavailableError` (HTTP `503`); 15 MB / 120s limits and MIME parameter stripping (`audio/webm;codecs=opus` -> `audio/webm`).
- Added neural TTS engine (`backend/voice/tts.py`): lazy `edge-tts` (`en-GB-RyanNeural`, in-memory MP3) -> opt-in OpenAI TTS (`allow_cloud_processing=True`) -> clean `tts_available: false` signal; Markdown/URL stripping and 1,500-char cap; enforces `RuntimeConfig["voice_tts_enabled"]`.
- Added structured voice intent router (`backend/voice/intent_router.py`): registered `voice_command` route in `config/models.yaml` (`hermes_ollama` -> `gemini` -> `openai`); strict Pydantic `VoiceIntentResult` covering 9 intents; precision pre-LLM safety regex blocks imperative execution commands (`blocked_execution_attempt`, zero DB mutations) without false-blocking read-only approval queries (`list_pending_approvals`).
- Extended `TelegramApprovalBot` (`backend/integrations/telegram/bot.py`) with async `process_update(...)` for `message.voice`/`message.audio`: fail-closed allowlist, pre-`getFile` duration/size caps, `voice_enabled` check, MP3 replies via `sendAudio` (`jarvis_reply.mp3`, resilient on TTS errors), and up to 3 tappable approval cards (`ap:<id>` / `rj:<id>`) on `list_pending_approvals` and `blocked_execution_attempt`.
- Updated `pyproject.toml` (optional `voice` extra; `python-multipart` already in core deps), `backend/core/configuration.py` (`whisper_model`, `tts_voice`), `.env.example`, `backend/core/runtime_config.py` (`voice_enabled`, `voice_tts_enabled`, `telegram_voice_reply`), and `backend/main.py` (dual-mode `POST /api/voice/transcribe` & `POST /api/voice/command`, `POST /api/voice/tts`, extended `GET /api/voice/status`; legacy `POST /api/voice/speak` preserved).
- Added `frontend/src/components/JarvisVoiceBar.tsx` mounted alongside `VoiceControls.tsx` in `AgentChat.tsx`, typed interfaces in `frontend/src/lib/api.ts`, and voice runtime toggles in `frontend/src/pages/Settings.tsx`.
- Added 16 mocked unit & FastAPI `TestClient` tests across `tests/unit/test_voice_stt_tts.py`, `tests/unit/test_voice_intent_router.py`, and `tests/unit/test_telegram_voice_memos.py`.
- Verification:
  - Full backend `pytest -q`: **446 passed, 2 skipped, 2 deselected, 29 warnings in 61.74s** (0 failures, 0 errors).
  - Frontend production build (`npm run build`): **passed in 673ms** (0 TypeScript/Vite errors).


## JARVIS-Hermes Phase 6D — Reply-Triggered Interview & Lab-Meeting Prep Dossiers + Calendar Prep Blocks (`feat/jarvis-hermes`)

- Added `PrepDossier` SQLite model in `backend/database/models.py` (nullable FKs to `professor_contacts.id`, `applications.id`, `opportunities.id` with `ondelete="SET NULL"`), `dossiers_dir` (`data/dossiers`) in `backend/core/configuration.py`, `prep_dossier` route (`gemini` → `openai` → `hermes_ollama`) in `config/models.yaml`, and `auto_prep_dossier: bool = True` in `backend/core/runtime_config.py`.
- Built grounded dossier generator (`backend/agents/prep_dossier/generator.py`): Windows-safe `safe_zoneinfo(...)` fallback (`Asia/Kolkata` → `UTC+05:30`, else `UTC`), `extract_event_datetime(...)`, OpenAlex/arXiv supplementation when `< 3` papers cached, strict hallucination stripping from BOTH `grounded_sources` AND `structured_content["key_papers_breakdown"]`, idempotency by `(dossier_type, target_id, trigger_message_id)`, and Windows-safe Markdown artifacts saved to `data/dossiers/`.
- Built stage-only Calendar prep block stager (`backend/agents/prep_dossier/calendar_stager.py`): reuses `CalendarEventDraft` + `calendar_approval_payload(...)` + `approval_service.request_approval(action_type="calendar_create")` (binds connected `account_email` when present; never calls Google Calendar directly). Stages **1 focused 90-min block** (tomorrow `19:00–20:30` local time) by default, or **2 blocks** (`Deep Dive` + `Mock Q&A`) when a future `event_datetime` is `>= 36h` ahead, with active-approval deduplication.
- Wired clean async reply triggers in `backend/agents/job_hunter/gmail_tracker.py` (`interview` / `assessment`) and `backend/automation/workflows.py` (`_inspect_thread_reply`, backwards-compatible `_thread_has_reply`, and `run_professor_followup_sweep_async`), resilient fail-closed Telegram alerts (`send_dossier_ready_alert` with tappable `< 64-byte` `callback_data` cards) in `backend/integrations/telegram/bot.py`, and `morning_briefing` reminders in `backend/voice/intent_router.py`.
- Added FastAPI routes in `backend/main.py`: `GET /api/prep-dossiers` (`created_at DESC, id DESC`), `GET /api/prep-dossiers/{id}`, `PATCH /api/prep-dossiers/{id}` (`ready` | `archived`), `POST /api/prep-dossiers/generate`, `POST /api/prep-dossiers/{id}/stage-calendar`, and path-traversal-guarded `GET /api/artifacts/dossiers/{filename}` (`.md` only in `data/dossiers/`).
- Expanded stage-only MCP server (`mcp_servers/jarvis_tools/server.py`) from 8 → 10 tools (`jarvis_list_prep_dossiers`, `jarvis_generate_prep_dossier`) and updated `tests/unit/test_mcp_jarvis_tools.py`.
- Added `frontend/src/pages/PrepDossiers.tsx` (type filters, tabbed viewer, Download `.md`, Stage Calendar Prep, Archive/Restore), sidebar nav/route in `Layout.tsx`/`App.tsx`, typed helpers in `lib/api.ts`, quick buttons in `ProfessorCRM.tsx` & `Career.tsx`, and `auto_prep_dossier` toggle in `Settings.tsx`.
- Added 15 mocked unit tests across `tests/unit/test_prep_dossier_generator.py`, `tests/unit/test_prep_dossier_triggers_and_calendar.py`, and `tests/unit/test_prep_dossier_api_and_mcp.py`.
- Verification:
  - Full backend `pytest -q`: **461 passed, 2 skipped, 2 deselected, 29 warnings in 65.00s** (0 failures, 0 errors).
  - Frontend production build (`npm run build`): **passed in 556ms** (0 TypeScript/Vite errors).

## JARVIS-Hermes Phase 6E (Final Phase 6 Advancement) — Self-Evolving `SKILL.md` Diff Loop & Docker Sandboxed Playwright Runner (`feat/jarvis-hermes`)

- Added `SkillEvolutionRun` SQLite model in `backend/database/models.py` (`approval_id` FK → `approvals.id`, `ondelete="SET NULL"`), `skill_backups_dir` (`data/skill_backups`) in `backend/core/configuration.py`, `skill_evolution` route (`openai` → `gemini` → `hermes_ollama`) in `config/models.yaml`, and `playwright_sandbox_mode` (`"auto" | "docker_required" | "local"`) in `backend/core/runtime_config.py`.
- Updated `backend/approvals/service.py`: `edit_approval_payload(...)` records `before_excerpt` and `after_excerpt` in `ApprovalEvent(stage="edit")` for exact edit-distance telemetry, and `decide(..., decision="reject")` syncs linked `SkillEvolutionRun.status = "rejected"`.
- Built `backend/hermes_core/skill_evolver.py`: strict `.hermes/skills/<skill_name>/SKILL.md` path confinement, grounded SQLite telemetry (professor reply rate, job approval/handoff/interview rates, edit distance, memory feedback rules), deterministic Immutable Safety-Clause Validator (rejects weakened guardrails & prompt-injection/exfiltration directives), no-op diff guard (`no_changes_needed`), baseline SHA-256 conflict detection, `DRY_RUN=true` zero-disk-write simulation, atomic `os.replace` writes with timestamped backups in `DRY_RUN=false`, and path-confined staged rollback approvals (`stage_skill_rollback`).
- Built hardened Docker Playwright sandbox (`docker/playwright-sandbox/Dockerfile` & `sandbox_entrypoint.py` with non-root `pwuser` and Chromium `--disable-dev-shm-usage`) and `backend/agents/job_hunter/sandbox_runner.py` (enforces `--rm`, `--read-only`, `--tmpfs /tmp:rw,noexec,nosuid,size=256m`, `--shm-size=512m`, `-e HOME=/tmp`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--pids-limit=256`, `--memory=1g`, `--cpus=1.5`, single-PDF staging rejecting `.tex`, non-blocking `asyncio.to_thread(subprocess.run, ..., shell=False)`, temp-dir cleanup in `finally`, and `sanitize_untrusted_web_text(...)`).
- Wired `sandbox_runner.py` + `sanitize_untrusted_web_text(...)` into `backend/agents/job_hunter/discovery.py` and `backend/agents/job_hunter/executor.py`, logging `sandbox_used` and `sandbox_mode`.
- Registered `weekly_skill_evolution_review` (Sundays `09:00`, `missed_policy: "skip"`, evaluating only outcome-driven `professor-outreach` and `job-hunter-auto-apply`) in `workflows.py` + `scheduler.py`.
- Added FastAPI routes in `backend/main.py` (`GET /api/skills/evolution/metrics`, `POST /api/skills/evolution/propose`, `POST /api/skills/evolution/{run_id}/rollback`, `GET /api/sandbox/status`) and gated `action_type == "skill_update"` inside `execute_approval()`.
- Expanded stage-only MCP server (`mcp_servers/jarvis_tools/server.py`) from 10 → 12 tools (`jarvis_get_skill_evolution_metrics`, `jarvis_propose_skill_update`).
- Upgraded `frontend/src/pages/Approvals.tsx` (color-coded Unified Diff Viewer + safety checks badge for `skill_update`), `Settings.tsx` (Playwright Sandbox Mode selector + live Docker status + Skill Evolution telemetry/propose/rollback panel), and `lib/api.ts`.
- Added 19 mocked unit & security tests across `tests/unit/test_skill_evolver.py`, `tests/unit/test_playwright_sandbox.py`, and `tests/unit/test_phase6e_api_and_mcp.py`, and updated `tests/unit/test_mcp_jarvis_tools.py` for 12 tools.
- Final Verification:
  - Full backend `pytest -q`: **480 passed, 2 skipped, 2 deselected, 29 warnings in 69.38s** (0 failures, 0 errors).
  - Frontend production build (`npm run build`): **passed in 543ms** (0 TypeScript/Vite errors).
  - Security audit grep: `AEVRIT_DRY_RUN=true` default intact in `.env.example` and `backend/core/configuration.py`; `assert_executable_approval` enforced across all execution paths (`professor_email`, `followup_email`, `job_apply`, `calendar_create`, `skill_update`).


## AEVRIT Phase 7B — Live Voice-Synced 3D Sphere, Kinetic Animations & 100% AEVRIT Brand Sweep (`feat/jarvis-hermes`)

- **Strict Scope:** Modified ONLY files inside `aevrit-agent/frontend/` and `aevrit-agent/PROGRESS.md` (zero backend Python edits, zero `/api/...` endpoint renames, `../PROGRESS.md` untouched).
- **100% AEVRIT Brand Sweep:** Removed legacy `JarvisOrb.tsx` and `JarvisVoiceBar.tsx` completely (zero re-export stubs), replaced with `AevritSphere.tsx` and `AevritVoiceBar.tsx`, and updated `components/motion/index.ts` and `pages/AgentChat.tsx`. Case-insensitive grep across `frontend/index.html` and `frontend/src/` confirmed **0 matches**.
- **Live Voice-Synced 3D Holographic Sphere (`frontend/src/components/motion/AevritSphere.tsx`):** Pure-math high-DPI `<canvas>` 3D sphere (zero Three.js/WebGL bloat) featuring a precomputed 320-node Fibonacci lattice with precomputed 2-nearest-neighbor synaptic edges (no per-frame $O(N^2)$ scan), 3 tilted additive orbital rings with luminous traveling beads, volumetric multi-stop plasma core, hover tilt, click-to-talk, semantic color discipline (`idle` indigo/cyan, `listening` aqua/emerald, `transcribing`/`thinking` indigo/violet, `speaking` cyan/blue/indigo, `alert` crimson; amber reserved strictly for `DRY_RUN`/handoff), zero-rerender dual-direction Web Audio FFT sync (`stream` mic + `outputAnalyserRef` + `speechPulseRef`), and automatic pause on `lowPowerCore`, `prefers-reduced-motion`, or hidden tab.
- **Kinetic Atmosphere & Primitives:** Added GPU-composited `aurora-drift` nebula animation and conic-gradient `BorderBeam` CSS in `src/index.css`; created `AmbientField.tsx` (fixed micro-mote canvas paused when `lowPowerCore` / reduced motion / hidden) and `BorderBeam.tsx`; upgraded `SpotlightCard.tsx` with spring micro-lift.
- **Voice Stage & Live Spoken Overview Briefing:**
  - `AevritVoiceBar.tsx`: opens in expanded **Voice Stage (`184px` `AevritSphere`)** when conversation is empty or voice is active, with 1-click toggle to compact **Docked Bar (`56px`)**; decodes `/api/voice/tts` via `AudioContext.resume()` + `decodeAudioData` → `AudioBufferSourceNode` → `AnalyserNode` → `destination` with clean stop/disconnect/close teardown and `window.speechSynthesis` fallback; preserves `VoiceControls.tsx` alongside.
  - `Overview.tsx`: replaced static hero core slot with `188px` **AEVRIT Neural Core** (`AevritSphere` with `DRY_RUN`/`LIVE` mode ring inside `BorderBeam`); **Play Morning Briefing** drives the sphere live (`idle → thinking → speaking`) with a **Stop Briefing** button while **Speak to AEVRIT** navigates straight to `AgentChat`.
- **Stage 3B Polish:** Mounted `AmbientField` in `Layout.tsx`, wrapped Morning Briefing in `BorderBeam` (`ResearchRadar.tsx`), added animated state-machine stepper connectors (`Approvals.tsx`), added animated 30-day cooldown progress bar (`ProfessorCRM.tsx`), and added `layoutId="sandbox-mode-pill"` segmented control + `AnimatedNumber` telemetry cards (`Settings.tsx`).
- **Verification:**
  - `jarvis` case-insensitive grep (`frontend/index.html` + `frontend/src/`): **0 matches**.
  - `npm run build` (`tsc -b && vite build`): **passed in 613ms** (0 TypeScript errors, 0 Vite build/chunk warnings; `index-BzVmpdFQ.js` = `469.92 kB`).
  - `npm run lint` (`oxlint`): **0 errors** (55 pre-existing warnings).


## AEVRIT Phase 8 — Unified Multi-Agent Supervisor (`PRIME` ↔ Phase 3–6E) (`feat/jarvis-hermes`)

- **Unified `AGENT_REGISTRY` (`backend/agents/registry.py`):** Kept all 7 legacy agents intact and registered the 4 Phase 3–6E stage-only specialists (`job_hunter`, `prof_outreach`, `arxiv_radar`, `prep_dossier` — **11 total**), all with `can_delegate=False` and zero approve/execute tools permitted.
- **Unified Coordinator Dispatch (`backend/agents/coordinator.py`):**
  - Added `_run_async_sync(coro, timeout_seconds)` with `asyncio.wait_for(...)` and isolated worker-thread event loops for safe sync-to-async execution.
  - Added `STAGING_SPECIALISTS` and automatic downgrade to `sequential_specialists` when `allow_stage_approvals=True` across 2+ staging specialists (prevents SQLite write-lock contention on Windows).
  - Enforced strict `allow_stage_approvals=False` read-only default (`staged_approval_ids == []`), verified every staged ID is strictly `status == "pending"` when opted in, and preserved partial-failure resilience (failing specialist marked `failed` without crashing siblings or `PRIME` synthesis).
- **Mission API (`backend/main.py`):** Extended `POST /api/agents/missions` with `allow_stage_approvals: bool = False` and added `POST /api/agents/missions/preview`.
- **Agent Workspace HUD (`frontend/src/pages/AgentChat.tsx`):** Added **`Run Multi-Agent`** button, opt-in **`Stage pending approvals`** toggle (default OFF) with `Read-Only` / `Stage-Only` badge, `ToastStack` feedback, and **Multi-Agent Delegation Trace** card inside the Inspector showing execution mode, per-specialist status/duration/tools, and clickable Approval Centre links.
- **Verification:**
  - New `tests/unit/test_phase8_unified_multiagent.py` + updated `test_multi_agent_phase12.py` & `test_nexus_phase22.py`.
  - Full `pytest -q`: **484 passed, 2 skipped, 2 deselected** initially; both test-fixture/assertion fixes (`expires_at` on test `Approval` and `len(agents) == 11` in `test_nexus_phase22.py`) re-verified green (**486/486 passing**).
  - Frontend `npm run build`: **0 TypeScript errors, 0 Vite warnings**.
  - Frontend `npm run lint` (`oxlint`): **0 errors** (55 pre-existing warnings).
  - Brand sweep grep (`frontend/index.html` + `frontend/src/`): **0 matches**.
