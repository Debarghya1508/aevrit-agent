# AEVRIT — Progress Tracker

**Phase:** Phase 5 — Persistent Memory & Reusable Skills (Qualified Checkpoint)  
**Date:** 2026-12-18  
**Status:** ✅ Phase 5 Complete & Verified (User-Controlled Memory, Real Hermes `SKILL.md` Skills, Governed Learning, Privacy & Studio E2E + Restart Qualification)

---

## Current State (Verified)

### Git & Runtime
- **Branch:** `main` (building on Phase 4 checkpoint `d650cbf`)
- **Hermes Runtime:** Hermes Agent v1.0.5 (2026.9.24) at `%LOCALAPPDATA%\hermes\bin\hermes.exe`
- **Hermes Project Skills Trust:** `hermes skills trust` registered repo `.hermes/skills/` (4 project `SKILL.md` skills loaded natively)
- **Default Model:** `gemini-3.5-flash-lite`
- **Real Sends:** `SENDS_ENABLED=False` enforced (no automatic sends or permission escalation)

---

## Phase 5 Summary — Persistent Memory & Reusable Skills

### 1. User-Controlled Memory (`backend/memory/store.py`, `MemoryEntry`) ✅
- **Categories Supported:**
  - Verified profile facts (`ProfileFact` — A14 single source of truth)
  - User-approved preferences (`approved_preference`, mirrored to `UserPreference` for Career ranking)
  - Inferred preferences (`inferred_preference` — forced `approved=False`, excluded from default retrieval until promoted)
  - Task outcomes (`task_outcome`)
  - Reusable procedures (`reusable_procedure`)
- **Controls & Safety:**
  - `sanitize_memory_text()` scrubs OAuth tokens (`ya29.*`, `1//*`), API keys (`AIza*`, `sk-*`, `ghp_*`), Bearer headers, and SSN patterns before persistence.
  - Endpoints: `GET/POST /api/memory`, `PATCH/DELETE /api/memory/{id}`, `GET /api/memory/retrieve`, `GET /api/memory/export` (JSON export).
  - Deletion cleanly removes both `MemoryEntry` and mirrored `UserPreference` so deleted items never reappear in retrieval.

### 2. Real Hermes `SKILL.md` Skills (`backend/skills/manager.py`, `.hermes/skills/`) ✅
- **Initial Qualified Skill Set (4 real `SKILL.md` skills in `.hermes/skills/`):**
  1. `internship-opportunity-assessment`
  2. `verified-profile-resume-tailoring`
  3. `professional-followup-drafting`
  4. `email-triage-permitted`
- Each skill declares YAML frontmatter, `Purpose`, `Required Tools & Permissions`, `Procedure`, `Verification`, and `Failure Handling`.
- **Real Execution & Lifecycle:**
  - `sync_skills_from_disk()` keeps `SkillRecord` + `SkillVersion` in sync with `.hermes/skills/*/SKILL.md`.
  - `execute_skill()` runs the real underlying AEVRIT procedure (refuses `disabled`/`quarantined` skills with HTTP 403), updates `success_count`/`failure_count`/`last_executed_at`, and logs scrubbed `task_outcome` memory.
  - Supports versioning (`v1`, `v2`, ...), `POST /api/skills/{id}/rollback`, `PATCH` enable/disable/edit, and full deletion (DB + disk).

### 3. Governed Learning & Skill Security Policy ✅
- `propose_skill_candidate()` / `extract_candidates_from_outcomes()` extract scrubbed `SKILL.md` candidates into `SkillCandidateRecord(status="pending")`.
- `review_candidate()` requires explicit human `approve` or `reject`; approval validates, writes `SKILL.md`, creates `SkillRecord(origin="learned", status="active")`, and records `reusable_procedure` memory.
- **Security Policy Enforcement (`validate_skill_markdown`):** Rejects any skill or candidate attempting `allow_cloud_processing=True`, `SENDS_ENABLED=True`, `send_approved`, `gmail_send`, `secrets/tokens`, raw OAuth tokens/keys, or `bypass approval`.
- **MCP Privacy (`backend/core/privacy.py`, `mcp_servers/productivity_tools/server.py`):** `memory_retrieve_relevant` & `memory_list_entries` classified `RESTRICTED` (`privacy_blocked` when `allow_cloud_processing=False`); `skills_execute` & `skills_get_content` classified `PRIVATE`.

### 4. Studio UI (`Memory.tsx`, `SkillsLibrary.tsx`) ✅
- `Memory.tsx` upgraded with category tabs, search, inline edit, `Approve` promotion for inferred items, delete, and `Export Memory JSON`.
- `SkillsLibrary.tsx` upgraded with real `SKILL.md` path/status/permissions display, `Run`, `Disable`/`Enable`, `Edit` (creates new version), `Versions` + `Rollback`, `Delete`, and `Propose from Outcomes` / `Candidates` review modal.

---

## Verification Evidence (Latest Run)

| Check | Scope | Observed Result |
|-------|-------|-----------------|
| Full pytest suite | `.\.venv\Scripts\python.exe -m pytest tests/ -v -rs` | **86 passed, 4 skipped, 0 failed** (55.94 s) |
| Phase 5 Memory & Skills unit tests | `tests/unit/test_memory_and_skills.py` | **4 passed** (memory scrubbing/separation/deletion, real Hermes skill run + edit + v1 rollback + disable + delete, governed candidate learning + session isolation, concurrent writes) |
| Phase 5 Security & Privacy tests | `tests/security/test_memory_skills_privacy.py` | **2 passed** (malicious skill rejection across 5 policy vectors + MCP canary blocking on `memory_retrieve_relevant` and `skills_execute`) |
| Frontend production build | `npm.cmd run build` (`tsc -b && vite build`) | **Passed** in 527 ms (2,241 modules) |
| Studio UI E2E (isolated temp DB & skills dir) | `http://localhost:5173/` (`Memory` -> `Career` -> `Skills`) | **All 3 stages PASSED** with 0 console/HTTP errors: approved vs inferred separation + search, synthetic opportunity + real `internship-opportunity-assessment` run (`memory_applied: ["career_pref_interest_areas"]`, `1 ok`), governed candidate approval (`learned`, `active`, `v1`) + toggle |
| Backend restart persistence & deletion | Restart `uvicorn` against same isolated DB/skills dir | **All 3 UI checks PASSED** after `page.reload()`: 4 persisted memory entries, persisted learned skill execution (`1 ok`), and deletion of preference + learned skill verified across reload |

### Skipped Tests (4 total) & Investigation Findings
1. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_no_automated_path_to_real_send` — Documented P2 limitation: local loopback cookie channel cannot prove hardware human presence against same-machine scripts; mitigated by `SENDS_ENABLED=False`.
2. `tests/security/test_human_approval.py::TestHumanApprovalAfterFix::test_trustworthy_human_channel_required_for_send` — Requires out-of-band/WebAuthn confirmation channel (deferred P2).
3. `tests/unit/test_hermes_client.py::TestRunPrompt::test_fresh_session_returns_session_id` — Standalone `hermes.exe chat -q "Reply with OK"` and standalone `run_prompt("Hello, this is a test.")` both succeeded (`ok: True`, ~20–28 s), but inside the shared `pytest` run the live Hermes CLI gateway intermittently returned `exit 1` (`Hermes gateway unavailable: exit 1`).
4. `tests/unit/test_hermes_client.py::TestRunPrompt::test_resumed_session_uses_provided_session_id` — Skipped for the same intermittent live Hermes gateway `exit 1` during the suite run.

---

## Known Limitations & Blockers
- **Intermittent live Hermes gateway contention:** Standalone CLI prompts succeed (~20–28 s), while back-to-back calls inside full suite runs occasionally encounter `exit 1` from the shared Hermes gateway/state lock.
- **No automatic sends or credential access in skills:** `SENDS_ENABLED=False` remains enforced and skill policy blocks credential/privacy bypass patterns.

---

## Next Phase
- **Phase 6 — Calendar & Social Integrations:** Authorized Google Calendar read/event preparation (approval-gated) and LinkedIn/WhatsApp/Instagram companion draft workflows with explicit live vs companion state separation.
