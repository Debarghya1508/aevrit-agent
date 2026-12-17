# AEVRIT — Integration Status

**Last verified:** 2026-12-18

## Live vs Mocked vs Companion vs Disconnected Matrix

| Integration / Module | Current State | Auth / Scope | External Writes | Notes & Blockers |
|---|---|---|---|---|
| **Aevrit Core (Hermes)** | **Live** | Hermes CLI `v1.0.5` (`%LOCALAPPDATA%\hermes\bin\hermes.exe`) | N/A | Multi-turn `--resume`, `live-system guard` documented; streaming not supported |
| **Aevrit Mail (Gmail)** | **Live (Read & Draft)** | Google OAuth (`gmail.readonly`, `gmail.compose`) | **Disabled** (`SENDS_ENABLED=False`) | Testing-mode refresh tokens expire every 7 days; real sends blocked in code |
| **Google Calendar** | **Disconnected by default** (Mocked & unit-tested) | Separate OAuth (`calendar.readonly`) | **Disabled** (`CALENDAR_WRITES_ENABLED=False`) | User has not yet completed live browser OAuth consent; local `.ics` & editable drafts work offline |
| **Aevrit Career** | **Live (Local) + Permitted Feeds** | Local SQLite + Gmail/public JSON/RSS/manual | **Disabled** (no auto-apply) | Verified-fact `.docx` tailoring (A14 guard); no LinkedIn scraping |
| **Aevrit Memory & Skills** | **Live (Local SQLite + `SKILL.md`)** | Local SQLite + `%LOCALAPPDATA%\hermes` skills | **Blocked** (skills cannot grant permissions) | Supports `predefined_handler`, `procedure_loaded`, and `hermes_session_executed` |
| **Aevrit Flow (Scheduler)** | **Live (APScheduler Single Authority)** | Local SQLite (`hermes cron` = 0 jobs) | **Disabled** (local drafts only) | Jobs cannot run while laptop is powered off or asleep |
| **WhatsApp** | **Manual Companion** | None | **Blocked** | Live Cloud API requires Meta Business verification |
| **LinkedIn** | **Manual Companion** | None | **Blocked** | Automated scraping/messaging prohibited by platform ToS |
| **Instagram** | **Manual Companion** | None | **Blocked** | Live Graph API requires Business/Creator account + Meta review |

## Steps Required from User for Live Google Calendar OAuth

1. Ensure your Google Cloud OAuth Desktop client JSON (`secrets/client_secret.json`) has the **Google Calendar API** enabled in Google Cloud Console and your Google account added as a Test User.
2. Start AEVRIT (`.\scripts\start_aevrit.ps1`) and open **Calendar** in Studio (`http://localhost:5173`).
3. Click **Connect Google Calendar** (or call `POST /api/calendar/auth/start`), complete browser OAuth consent for `calendar.readonly`, and confirm the status badge updates to `Connected`.
4. Live event creation remains disabled (`CALENDAR_WRITES_ENABLED=False`); use **Export `.ics`** to import drafted events into Google Calendar manually.
