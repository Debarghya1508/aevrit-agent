# AEVRIT — Security & Privacy Architecture

**Status:** Qualified local prototype (`SENDS_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`)

## 1. Threat Model & Network Boundary

- **Loopback-only binding:** FastAPI backend binds strictly to `127.0.0.1:8000`; CORS is pinned to `http://localhost:5173`.
- **Credential & token storage:** Secrets and OAuth tokens reside in `.env` and `secrets/tokens/` (gitignored). Token files are ACL-hardened to the current Windows user.
- **No secret persistence in general memory:** `backend/memory/store.py` scrubs common token/secret patterns before storing `MemoryEntry` rows and prohibits credential/token storage in general memory.

## 2. Fail-Closed MCP & Provider Privacy Boundary

- `backend/core/privacy.py` classifies every MCP tool (`PUBLIC`, `PRIVATE`, `RESTRICTED`) and **fails closed** (`PRIVATE`) for unknown or unmapped tools.
- When `AEVRIT_ALLOW_CLOUD_PROCESSING=False` (default for privacy-first operation):
  - Private Gmail tools (list, search, message bodies, threads, metadata/snippets, attachments), Career tools, Document/Profile tools, Memory/Skills tools, Calendar tools (`calendar_list_events`, `calendar_get_reminders`, `calendar_suggest_event`, `calendar_list_drafts`), and Automation execution tools (`automation_request_job_execution`) **never invoke live private data sources** and return synthetic fixtures or blocked responses instead.
  - Cloud LLM calls never receive real personal emails, resumes, profile facts, memory entries, or calendar events unless `AEVRIT_ALLOW_CLOUD_PROCESSING=True` is explicitly configured.
  - **No silent fallback:** Local processing never silently falls back to an unauthorized cloud provider.
- **Unpaid Gemini policy:** Do not submit private personal emails, resumes, or confidential documents to unpaid Gemini tiers. Use synthetic fixtures for unpaid development testing.

## 3. External Writes, Approvals & Atomic Execution

- **Real sends & live calendar writes disabled:**
  - `SENDS_ENABLED = False` (`backend/main.py`) — agent and Studio cannot dispatch real Gmail messages. Approved email actions produce **Gmail drafts or Local SQLite drafts** only.
  - `CALENDAR_WRITES_ENABLED = False` (`backend/integrations/calendar/service.py`) — agent and Studio cannot create or modify live Google Calendar events. Users export `.ics` files or save editable local `CalendarEventDraft` rows.
- **Payload-hash & account binding:** Approvals are bound via canonical SHA-256 hash to exact account, recipient, subject, body, thread/attachments, and expiry. Any edit invalidates the prior approval.
- **Atomic execution & non-retry:** `backend/approvals/service.py` uses conditional `UPDATE ... WHERE status='approved'` rowcount checks so concurrent requests produce at most one execution. Unknown external outcomes (`outcome_unknown`) are never auto-retried.

## 4. Documented Security Limitations

1. **Human Approval Channel (Loopback Cookie Limitation):** The current human session uses an `HttpOnly`, `SameSite=strict` browser cookie. As demonstrated by `tests/security/test_human_approval.py`, a local script running under the same OS user could obtain or replay that cookie; it does not prove hardware-backed human presence. **Mitigation:** `SENDS_ENABLED=False` and `CALENDAR_WRITES_ENABLED=False` remain enforced in code so no automated path can send real emails or write live calendar events.
2. **Hermes Subprocess `live-system guard`:** Hermes v1.0.5 blocks opening production `state.db` if `PYTEST_CURRENT_TEST` is present in the environment unless `HERMES_STATE_DB_GUARD_BYPASS=1` is set explicitly for live CLI integration tests.
3. **Google OAuth Testing Mode:** Unverified Google Cloud OAuth apps in *Testing* mode issue refresh tokens that expire after 7 days (`invalid_grant`), requiring user re-authorization.
