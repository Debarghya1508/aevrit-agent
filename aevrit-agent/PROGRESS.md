# AEVRIT — Progress Tracker

**Phase:** Phase 4 — Career Autopilot (Qualified Checkpoint)  
**Date:** 2026-12-18  
**Status:** ✅ Phase 4 Complete & Verified (Discovery, Eligibility, Ranking + Feedback, Verified-Facts Docs, Local Follow-Up Drafts, Privacy & Studio UI)

---

## Current State (Verified)

### Git & Runtime
- **Branch:** `main` (building on Phase 3 checkpoint `3557223`)
- **Hermes Runtime:** Hermes Agent v1.0.5 (2026.9.24) at `%LOCALAPPDATA%\hermes\bin\hermes.exe`
- **Default Model:** `gemini-3.5-flash-lite`
- **Real Sends:** `SENDS_ENABLED=False` enforced (no automatic applications or sends)

---

## Phase 4 Summary — Career Autopilot

### 1. Career, Document & Productivity Privacy Boundary Hardening ✅
- **`backend/core/privacy.py`:**
  - Unknown tools now **fail closed** as `DataSensitivity.PRIVATE` (previously defaulted to `PUBLIC`).
  - Added `TOOL_SENSITIVITY` classifications + `SyntheticFixtures` for `career_*`, `documents_*` (`RESTRICTED` for profile/resume/cover-letter, `PRIVATE` for version metadata), and `productivity_*`.
  - Added shared `execute_with_privacy(tool_name, fn, kwargs)` helper enforcing filtering before execution when `allow_cloud_processing=False`.
- **MCP Servers (`mcp_servers/career_tools/server.py`, `document_tools/server.py`, `productivity_tools/server.py`):**
  - Routed all tool execution through `execute_with_privacy` and added `call_tool()` wrappers + lazy `_build_server()` handler initialization.
  - Fixed broken handlers (`career_get_opportunity`, `career_shortlist_opportunity` default `status="shortlisted"`, `career_list_opportunities` filtering, `cover_letter_generator.generate_cover_letter`, `resume_generator.list_versions`).
- **Tests (`tests/security/test_career_privacy.py`):** 3/3 passed — verified real opportunity titles, SSNs, and profile PII (`CANARY-PERSON-NAME`, `canary.private@test.local`) never leave any Career, Document, Productivity, or unknown MCP tool when `allow_cloud_processing=False`.

### 2. Core Fixes, Permitted Public Feeds, Dedup, Eligibility & Ranking ✅
- **Profile & Configuration:** Fixed unreachable `delete_fact()` in `backend/career/profile.py` and added configurable `documents_dir` in `backend/core/configuration.py` + `tests/conftest.py` isolation.
- **Discovery (`backend/career/discovery.py`):** Added permitted public JSON/RSS/Atom feed discovery (`discover_from_public_feeds()`, rejecting restricted `linkedin.com` URLs), automatic skill/URL extraction on ingestion, full serialization (`required_skills`, `eligibility`, `eligibility_confirmed`, `location`, `remote`, `application_status`), `get_opportunity()`, and cross-source deduplication (exact `dedup_key` + `is_same_opportunity()` title/company/URL check).
- **Eligibility & Ranking (`backend/career/eligibility.py`, `backend/career/ranking.py`):**
  - Unified `build_ranking_profile()` using verified `education`, `skill`, `preference`, `experience`, and `project` facts plus AI/ML/LLM/agentic AI/NLP/CV/data-science/research interests.
  - Explicit `eligible` (`True` / `False` / `None` uncertain), `eligibility_reasons`, `eligibility_blockers`, `uncertainties`, and `missing_fields` surfaced per listing.
- **Feedback Weight Loop (`backend/main.py`):**
  - Fixed `career_feedback()` SQLite nested-write lock by committing `FeedbackEvent`/`OpportunityScore` before `_apply_weight_adjustments()`.
  - Fixed missing `OpportunityScore` bootstrap (computes live score when none cached), fixed negative feedback sign bug in `_compute_weight_adjustment()`, and fixed `DEFAULT_WEIGHTS` `NameError` in `POST /api/career/ranking/weights/reset`.

### 3. Document Versioning, Editing & Follow-Up Local Drafts ✅
- **`backend/documents/resume_generator.py` & `cover_letter_generator.py`:**
  - Verified-facts-only generation (A14 guard raises error without verified facts; unverified `resume_import` skills excluded).
  - Added `list_versions()`, `get_document()`, `save_edited_version()` (creates a new version `v2+` preserving provenance), and `.docx` + `.md` export (`GET /api/documents/{id}/download`).
- **Follow-up Local Drafts (`POST /api/career/opportunities/{id}/followup-draft`):** Generates truthful follow-up text from verified facts + opportunity fields and saves directly into `LocalDraft` SQLite (`is_gmail_draft=False`), completely separate from Gmail drafts and never auto-sent.

### 4. Studio Career UI (`Career.tsx`, `CareerKanban.tsx`, `OpportunityDetail.tsx`) ✅
- Upgraded `frontend/src/pages/Career.tsx` with `+ Add / Paste JD` (distinguishing `manual` vs `synthetic_fixture`), `Scan Public Feeds`, `Discover from Gmail`, `Weights` viewer/reset, source/status filters, explicit `Eligible`/`Ineligible`/`Eligibility uncertain` badges, `Matching Skills` vs `Skill Gaps, Blockers & Uncertainties`, `Shortlist`/`Reject`/`+Boost`/`-Downrank` actions, editable Document Preview + `Save as New Version` + `.docx`/`.md` downloads + Saved Versions list, Application Tracker (`status`, `follow_up_at`, `notes`), and `Prepare Follow-up Local Draft`.
- Fixed `CareerKanban.tsx` `moveToColumn()` (`app.opportunity.id` instead of `app.id`) and `OpportunityDetail.tsx` initial load + `/followup-draft` endpoint.

---

## Verification Evidence (Latest Run)

| Check | Scope | Observed Result |
|-------|-------|-----------------|
| Full pytest suite | `.\.venv\Scripts\python.exe -m pytest tests/ -v -rs` | **80 passed, 4 skipped, 0 failed** (48.69 s) |
| Career & Doc privacy tests | `tests/security/test_career_privacy.py` | **3 passed** (fail-closed unknown tool + Career/Document/Productivity MCP redaction/blocking) |
| Career Autopilot tests | `tests/unit/test_career_autopilot.py` | **3 passed** (public feed + LinkedIn block + cross-source dedup, eligibility/ranking/uncertainties, A14 guard + v2 edit + feedback weight shift + follow-up `LocalDraft`) |
| Frontend production build | `npm.cmd run build` (`tsc -b && vite build`) | **Passed** in 546 ms (2,241 modules) |
| Studio UI E2E (isolated temp DB, synthetic data) | `http://localhost:5173/` (`Memory` -> `Career` -> `Smart Inbox -> Local Drafts` -> `Career Pipeline`) | **All 5 stages PASSED** with 0 console/HTTP errors: A14 unverified vs verified separation, synthetic eligible vs PhD-ineligible ranking (`71%` vs `36%`), `Shortlist` weight shift (`73%`), resume `.docx` + cover letter + edited `resume v2`, tracker + follow-up `LocalDraft`, Kanban `Shortlisted (1)` |
| Backend restart persistence | Restart `uvicorn` against same isolated SQLite DB | **All 3 UI persistence checks PASSED** after `page.reload()`: `shortlisted` (`73%`), `resume v2` (`[SYNTHETIC EDITED v2]`), tracker (`2027-02-01` / `SYNTHETIC TEST TRACKER`), `Local Draft (SQLite only)`, and Kanban `Shortlisted (1)` |

### Skipped Tests (4 total) & Reasons
1. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_no_automated_path_to_real_send` — Documented P2 limitation (`SENDS_ENABLED=False` mitigates cookie spoofing in loopback mode).
2. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_trustworthy_human_channel_required_for_send` — Requires out-of-band/WebAuthn channel (deferred P2).
3. `tests/unit/test_hermes_client.py::TestRunPrompt::test_fresh_session_returns_session_id` — Live Hermes gateway unavailable during test run (exit 1).
4. `tests/unit/test_hermes_client.py::TestRunPrompt::test_resumed_session_uses_provided_session_id` — Live Hermes gateway failed to resume session during test run (exit 1).

---

## Known Limitations & Blockers
- **Real sending & auto-submit disabled:** `SENDS_ENABLED=False` remains enforced; follow-ups save as local SQLite drafts requiring manual human review.
- **Public feed discovery in UI:** Tested live via mocked unit test (`test_discovery_dedup_across_sources_and_public_feeds`), while live outbound `boards-api.greenhouse.io` calls depend on internet access and board availability.
- **Plain URL lines in resume heuristic importer (`import_resume_text`):** Unlabeled `https://...` lines require `http://`/`https://` prefix matching; observed `link: 0` when pasted without `https://` directly recognized alongside `Skills:` in heuristic mode — structured link/fact entry via `Add verified fact` handles all links reliably.
- **Shared Hermes gateway contention:** Live Hermes CLI gateway intermittently returns exit 1; live session tests skip cleanly when unavailable.

---

## Next Phase
- **Phase 5 — Persistent Memory & Reusable Skills:** Searchable memory, user editing/export, versioned `SKILL.md` procedures for email triage, discovery, assessment, tailoring, follow-ups, and daily briefings, verified across full restart.
