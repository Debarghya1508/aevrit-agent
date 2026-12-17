# AEVRIT — Progress Tracker

**Phase:** Phase 3 — Smart Mail (Qualified Checkpoint)  
**Date:** 2026-12-18  
**Status:** ✅ Phase 3 Complete & Verified (Privacy Boundary + Smart Inbox E2E UI + Local Drafts Persistence)

---

## Current State (Verified)

### Git & Runtime
- **Branch:** `main` (building on privacy commits `daaf3e6`, `4c8965d`, `62fe1f2`)
- **Hermes Runtime:** Hermes Agent v1.0.5 (2026.9.24) at `%LOCALAPPDATA%\hermes\bin\hermes.exe`
- **Default Model:** `gemini-3.5-flash-lite`
- **Real Sends:** `SENDS_ENABLED=False` enforced (no real emails sent)

---

## Phase 3 Summary — Smart Mail

### 1. Privacy Boundary Hardening (`daaf3e6` → `4c8965d` → `62fe1f2`) ✅
- **`backend/core/configuration.py`:** Default `allow_cloud_processing: bool = False` (fail-closed).
- **`backend/core/privacy.py`:** Metadata-exposing Gmail tools (`gmail_list_messages`, `gmail_search_messages`, `gmail_summarize_inbox`, `gmail_classify_messages`, `gmail_extract_deadlines`, `gmail_list_drafts`, `gmail_prepare_reply`, `gmail_get_message`, `gmail_get_thread`) classified as `PRIVATE`; `gmail_get_attachment` classified as `RESTRICTED`.
- **Fail-closed error filtering:** On failing `PRIVATE`/`RESTRICTED` tools when cloud processing is disabled, detailed Google API error strings (which embed request URLs/message IDs) are withheld (`"Tool execution failed (details withheld by privacy boundary)"`).
- **Boundary Architecture:** Privacy filtering is enforced at the model boundary (`filter_tool_result` inside MCP `call_tool()`) before any data reaches Hermes → Gemini. Local loopback Studio endpoints (`GET /api/gmail/*`) serve the authenticated human directly and are NOT cloud-exposed.
- **Canary Verification:** Synthetic canary verification confirmed private fields cannot leak through enabled Gmail MCP tool paths (`allow_cloud_processing=False` and `True`).

### 2. Local Drafts & Smart Inbox End-to-End ✅
- **Local Drafts (`backend/database/models.py`, `backend/integrations/gmail/service.py`, `backend/main.py`):**
  - Added `LocalDraft` SQLite model clearly distinct from Gmail drafts (`is_gmail_draft`, `gmail_draft_id`).
  - Added `/api/drafts/local` (`POST`, `GET`, `PATCH`, `DELETE`) and `/api/drafts/local/{id}/push-gmail`, plus `/api/gmail/classify` and `/api/gmail/prepare-reply`.
- **Serialization & UI Polish:**
  - `serialize_message()` returns ISO `date`, backend-computed `category`, and HTML-unescaped `from_addr`/`to`/`subject`/`snippet`.
  - `get_thread(thread_id, include_body=True)` returns full decoded message bodies and attachment metadata for thread view.
  - `extract_deadlines()` includes `thread_id`, `date`, `keyword`, and `message_id` reference so Studio Deadlines tab links straight to the source thread.
  - `frontend/src/pages/SmartInbox.tsx` wired with:
    - Loading/disconnected/empty/error states (no false disconnect flash).
    - Search (350 ms debounced + Enter), pagination (`Load more`), `Unread`/`Important` server filters, and client-side AEVRIT category tabs (`Recruiter`, `Interview`, `Deadline`, `Professor`, `Newsletter`, `Other`) requiring zero extra Gmail API calls.
    - `Deadlines` panel with source references and one-click `View thread`.
    - Thread view with full email body, attachments, and `Prepare reply` -> inline `Reply Draft Editor (Local Draft — never auto-sent)`.
    - `Local Drafts` panel clearly distinguishing `Local Draft (SQLite only)` from Gmail Drafts, supporting inline edit/save, delete, and explicit `Push to Gmail Draft`.
    - Clean HTTP 429 error reporting if Gmail API quota rate limits are hit.

---

## Verification Evidence (Latest Run)

| Check | Scope | Observed Result |
|-------|-------|-----------------|
| Full pytest suite | `.\.venv\Scripts\python.exe -m pytest tests/ -v -rs` | **74 passed, 4 skipped, 0 failed** (86.51 s) |
| Gmail unit & draft tests | `tests/unit/test_gmail_service.py` | **10 passed** (classification, HTML unescape, `serialize_message`, `extract_deadlines`, `get_thread(include_body=True)`, SQLite `LocalDraft` CRUD + mocked `push-gmail`) |
| Security & privacy suite | `tests/security/` | **52 passed, 2 skipped** (all 15 tests in `test_privacy_boundary.py` passed) |
| Frontend production build | `npm.cmd run build` (`tsc -b && vite build`) | **Passed** in 558 ms (2,241 modules) |
| Studio UI E2E (browser) | `http://localhost:5173/` (`Smart Inbox`) | **All checks PASSED** with 0 failed HTTP requests: listing, pagination (90 msgs), debounced search, `Unread`/`Important`/local category filters, `Deadlines` tab + `View thread`, full-body thread view, `Prepare reply`, `Save as Local Draft`, reload persistence, inline edit + reload persistence, and `Delete` |
| Backend restart persistence | Stop/start `uvicorn` on `127.0.0.1:8000` | Synthetic `LocalDraft` (`[edited]`) survived backend restart and remained visible & editable in `Smart Inbox -> Local Drafts` |

### Skipped Tests (4 total) & Reasons
1. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_no_automated_path_to_real_send` — Documented P2 limitation (`SENDS_ENABLED=False` mitigates cookie spoofing in loopback mode).
2. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_trustworthy_human_channel_required_for_send` — Requires out-of-band/WebAuthn channel (deferred P2).
3. `tests/unit/test_hermes_client.py::TestRunPrompt::test_fresh_session_returns_session_id` — Live Hermes gateway unavailable during test run (exit 1).
4. `tests/unit/test_hermes_client.py::TestRunPrompt::test_resumed_session_uses_provided_session_id` — Live Hermes gateway failed to resume session during test run (exit 1).

---

## Known Limitations & Blockers
- **Shared Hermes gateway contention:** Live `hermes` CLI gateway intermittently returns exit 1; live gateway tests skip cleanly when unavailable.
- **No real email sending:** `SENDS_ENABLED=False` remains enforced.
- **Push to Gmail Draft UI button:** Implemented and verified via mocked unit test (`test_local_draft_crud_and_mocked_push_to_gmail`), not clicked against the live `rik.deb1508@gmail.com` inbox during browser qualification to keep Gmail Drafts clean.
- **Streaming & tool trace visibility in Agent Chat:** Hermes v1.0.5 CLI does not expose token streaming.

---

## Next Phase
- **Phase 4 — Career Autopilot:** Internship/job discovery adapters, explainable ranking, verified-fact profile matching (A14 guard), shortlist & Kanban tracking, tailored resume/cover-letter drafts, and follow-up workflow.
