# AEVRIT — Roadmap

> Complete qualified Gmail, Calendar and LinkedIn workflows; WhatsApp is retired and existing records remain preserved.

> Keep Calendar writes disabled and continue qualifying read-only events and local draft workflows.

> Knowledge citation preview is available; complete remaining live source and accessibility checks.

> Gmail batch and partial Inbox results have regression coverage; complete live provider and desktop qualification separately.

> Verify the shortcut restores a tray-hidden desktop window during live desktop qualification.

> Desktop icon preservation is covered by isolated tests; live desktop and connected-provider qualification remain open.

> NEXUS: replace the single-worker state guard with cross-process coordination and establish stronger identity before extending private tool dispatch; retain existing Knowledge and external-action controls.

> NEXUS remains incomplete: qualify authenticated central execution, reviewed MCP/plugin lifecycle, private-tool routing, Mission Board and Forge integration before release or VOICE work.

> NEXUS remaining operational work includes reviewed MCP connection management, plugin lifecycle, authenticated agent permissions, private tool routing, Mission Board and Forge integration, and full live qualification.

> NEXUS: complete authenticated execution boundaries, reviewed plugin isolation, MCP management, selection and agent integrations before claiming full qualification. VOICE remains deferred.

> SENTINEL desktop: implement and qualify a trustworthy native interaction and capture exclusion model, bind agent identities to context grants, then implement restricted actions and shortcut. Current session registry is disconnected and is not human authentication.

> Next SENTINEL work: integrate session-isolated expiring context and agent-scoped access; design native capture consent/exclusions and restricted actions; qualify the shortcut and remaining live workflow. Screenshot intelligence and approved Knowledge save have an isolated synthetic demonstration.

> SENTINEL: screenshot import and local OCR are available; trusted capture authorization, screen capture, protected agent context, Knowledge save, restricted actions and live end-to-end qualification remain open.

> SENTINEL is incomplete: establish trusted human consent and agent boundaries before implementing capture, local OCR, workspace and restricted actions. See [qualification report](AEVRIT_SENTINEL_QUALIFICATION_REPORT.md). The other requested modules remain deferred for this phase.

> Stabilization precedes new modules. Complete the isolated browser interaction check and review remaining limitations in [the stabilization report](AEVRIT_CODEX_STABILIZATION_REPORT.md), then assess SENTINEL, the existing NEXUS foundation and VOICE. VISION, DEVELOPER and the mobile companion remain deferred.

> Current handover sequence: preserve existing changes and address the isolated audit findings first; then assess SENTINEL, extend the existing NEXUS implementation, and scope VOICE. VISION, DEVELOPER, the mobile companion and Instagram are outside this development scope. See [handover audit](AEVRIT_CODEX_HANDOVER_AUDIT.md).

**Product:** AEVRIT — Intelligence That Evolves  
**Repository:** https://github.com/Debarghya1508/aevrit-agent  
**Last Updated:** 2026-12-18

---

## Phase Status Overview

| Phase | Name | Status | Target |
|-------|------|--------|--------|
| 1 | Privacy, Permissions & Approval Security | ✅ Complete | Week 1 |
| 2 | Hermes Agent Core & Multi-turn Chat | ✅ Complete | Week 2 |
| 3 | Smart Mail (Gmail) | ✅ Complete | Week 3 |
| 4 | Career Autopilot | ✅ Complete | Week 4 |
| 5 | Persistent Memory & Reusable Skills | ✅ Complete | Week 5 |
| 6 | Calendar & Social Integrations | ✅ Complete | Week 6 |
| 7 | Background Automation & Recovery | ✅ Complete | Week 7 |
| 8 | Product Qualification & Documentation | ✅ Complete | Week 8 |

---

## JARVIS-Hermes Extension (5-Phase Upgrade — Complete on `feat/jarvis-hermes`)

| Phase | Name | Status | Highlights |
|-------|------|--------|------------|
| J1 | Foundations & Multi-Model LLM Router | ✅ Complete | `AGENTS.md` safety invariants, expanded `Approval` / `RuntimeConfig` / `LLMUsageLog` / `ProfessorContact` / `PaperSource` / `JobApplicationRun`, fail-closed HMAC key, `backend/llm_router/` + routing facade |
| J2 | Approval Center Hard Gate & HUD | ✅ Complete | `assert_executable_approval()` (`PermissionError`), persisted `RuntimeConfig`, live guards (caps, cooldown, dedup, citations), atomic `Edit & Approve`, `Reject + Teach Agent`, SSE logs, split-pane `Approvals.tsx` |
| J3 | Academic Professor Outreach Agent | ✅ Complete | OpenAlex / Semantic Scholar (429 fallback) / arXiv discovery, zero fabricated emails, < 180-word anti-cliché citation-grounded drafter, `.pdf`-only attachment guard, Gmail OAuth2 & `DRY_RUN` MIME executor, `ProfessorCRM.tsx` |
| J4 | Job Hunter & Auto-Apply Agent | ✅ Complete | Greenhouse / Lever / Ashby / RSS + public Playwright discovery, Gemini fit scoring (`min_match_score=70`), Playwright executor with `DRY_RUN` screenshot preview & CAPTCHA `needs_human_handoff`, idempotent Gmail tracker, guarded screenshot endpoint |
| J5 | Hermes Integration, Follow-Up Sweep & Telegram | ✅ Complete | 3 stage-only Hermes `SKILL.md` skills, 6-tool stage-only MCP server (`mcp_servers/jarvis_tools/server.py`), `backend/hermes_core/bridge.py` feedback loop, 4 APScheduler cron jobs + reply-checked 10-day follow-up sweep (max 1 follow-up), fail-closed local long-polling Telegram bot, `AgentChat.tsx` Command Console |

---

## Phase 3 — Smart Mail (Complete)

### Scope
- User-initiated Gmail OAuth (PKCE, offline refresh)
- Inbox categorization (`recruiter`, `interview`, `deadline`, `professor`, `newsletter`, `other`)
- Deadline & follow-up extraction with source thread references
- Reply preparation + persistent Local Drafts (SQLite) + explicit Gmail draft push
- Approval Centre gating + MCP server Gmail tools (privacy-enforced)

### Acceptance Criteria (Verified)
1. Gmail OAuth connected (`rik.deb1508@gmail.com`) — status, search, pagination, unread/important filters work in Studio UI
2. Categorization badges & client-side category filters render cleanly in Smart Inbox
3. Deadlines tab surfaces extracted dates with source message references and `View thread`
4. Full-body thread view, `Prepare reply`, editable/persistent `Local Drafts` (SQLite), and `Push to Gmail Draft` implemented
5. Privacy middleware: `ALLOW_CLOUD_PROCESSING=False` → synthetic fixtures for PRIVATE tools; RESTRICTED blocked
6. `SENDS_ENABLED=False` remains enforced (no real sends)

### Technical Tasks
- [x] Gmail OAuth flow & connection status in Studio
- [x] Categorization & deadline extraction endpoints + Smart Inbox UI
- [x] LocalDraft SQLite model, CRUD endpoints, and explicit Gmail draft push
- [x] Full-body thread view + inline Reply Draft Editor
- [x] MCP server tools privacy boundary verified with synthetic canaries
- [x] Unit tests for classification, HTML unescape, thread body, deadlines, and local drafts (`tests/unit/test_gmail_service.py`)

---

## Phase 4 — Career Autopilot (Complete)

### Scope
- Opportunity discovery from Gmail alerts, user-provided JDs, synthetic fixtures, and permitted public JSON/RSS/Atom feeds (never restricted LinkedIn scraping)
- 6-component explainable ranking with feedback-adjusted weights and AI/ML/LLM/NLP/CV/Research interest matching
- Mandatory eligibility verification (explicit blockers vs `uncertainties`) over verified profile facts
- Application pipeline tracking (12-stage Kanban + detail tracker + follow-up reminders)
- Verified-facts-only (A14) resume & cover-letter generation, inline editing, versioning, `.docx`/`.md` export, and persistent Local Follow-up Drafts

### Acceptance Criteria (Verified)
1. Discovers/imports opportunities with clear source provenance, cross-source deduplication, extracted skills, and missing-field labels
2. Ranking explains matching skills, missing skill gaps, reasons, blockers, and uncertainties
3. Eligibility gates on verified profile facts only (`Eligible` / `Ineligible` / `Eligibility uncertain`)
4. Tailored resume & cover letter exclude unverified imported facts (A14 guard), support editable `v2+` versioning & export
5. Follow-up preparation creates persistent `LocalDraft` in SQLite (never auto-sent); verified end-to-end through Studio UI across backend restart

### Technical Tasks
- [x] Permitted discovery adapters (`gmail`, `public_feed`, `manual`, `synthetic_fixture`) + cross-source dedup
- [x] Explainable 6-component ranking + live feedback weight adjustments
- [x] Verified profile integration (A14) + reachable `delete_fact`
- [x] Career Autopilot workspace & Kanban pipeline in Studio
- [x] Editable document versioning, `.docx`/`.md` export & Local Follow-up Drafts (`SENDS_ENABLED=False`)
- [x] Privacy boundary enforcement across `career_tools`, `document_tools`, and `productivity_tools` MCP servers (`tests/security/test_career_privacy.py`)
- [x] End-to-end unit, API, and Studio UI + restart tests (`tests/unit/test_career_autopilot.py`)

---

## Phase 5 — Persistent Memory & Reusable Skills (Complete)

### Scope
- User-controlled SQLite memory (`MemoryEntry`) across approved preferences, inferred preferences (isolated), task outcomes, and reusable procedures, alongside A14 `ProfileFact`
- Secret/OAuth-token scrubbing (`sanitize_memory_text`), relevant retrieval (`retrieve_relevant`), and JSON export
- Real Hermes v1.0.5 `SKILL.md` skills in `.hermes/skills/` (trusted via `hermes skills trust`)
- Governed skill learning (candidate extraction, human approve/reject, versioning, rollback, disable/delete) and strict permission/privacy policy validation

### Acceptance Criteria (Verified)
1. Approved career preferences persist, feed Career ranking & skill runs, and disappear from retrieval when deleted
2. 4 real Hermes `SKILL.md` skills (`internship-opportunity-assessment`, `verified-profile-resume-tailoring`, `professional-followup-drafting`, `email-triage-permitted`) execute real procedures with tracking
3. Inferred preferences stay unapproved/separate from verified profile facts until explicitly approved
4. Governed learning validates candidates, blocks secret/permission/send violations, versions updates, supports rollback, and survives backend restarts

### Technical Tasks
- [x] `MemoryEntry` schema, secret scrubber, relevant retrieval & JSON export (`backend/memory/store.py`)
- [x] Hermes-compatible `.hermes/skills/*/SKILL.md` manager, versioning, rollback & execution (`backend/skills/manager.py`)
- [x] Governed candidate proposal & human review workflow (`/api/skills/candidates*`)
- [x] Memory & Skills UI upgrades in Studio (`Memory.tsx`, `SkillsLibrary.tsx`)
- [x] Privacy, concurrency, session isolation & restart persistence tests (`test_memory_and_skills.py`, `test_memory_skills_privacy.py`)

---

## Phase 6 — Calendar & Social Integrations (Complete)

### Scope
- Minimum-scope Google Calendar OAuth (`calendar.readonly`), upcoming events (`Asia/Kolkata` default, configurable), combined interview/deadline reminders, editable event drafts, `.ics` export, and write gating (`CALENDAR_WRITES_ENABLED=False`)
- LinkedIn (OAuth profile + `w_member_social` + JD skill analysis + outreach drafts) and WhatsApp Business Cloud API (sandbox verified + multi-type webhook parsing + reply drafting). *(Instagram intentionally removed in v3.4.1.)*
- Phase 5 carry-forward: skill execution mode distinction (`predefined_handler`, `procedure_loaded`, `hermes_session_executed`) + `MemoryEntry` ↔ `UserPreference` unapproval sync

### Acceptance Criteria (Verified)
1. Google Calendar status, timezone handling, reminders, editable drafts, `.ics` export, and blocked write enforcement (`401`/`403`) verified
2. Social companions display truthful `companion_only` / `disconnected` state with documented API blockers and persist drafts in SQLite
3. Calendar MCP tools enforce fail-closed privacy (`allow_cloud_processing=False`)
4. Reviewed learned `SKILL.md` executed through a live Hermes session (`hermes_session_executed`)

### Technical Tasks
- [x] Google Calendar auth, service, `CalendarEventDraft`, `.ics` export & Studio `Calendar.tsx`
- [x] Calendar MCP privacy classification & tests (`test_calendar_privacy.py`)
- [x] Social companion backend & UI upgrades (`Connect.tsx`)
- [x] Phase 5 carry-forward fixes (`update_memory` sync + `execute_skill` modes)
- [x] Unit, API & Studio UI tests (`test_calendar_and_social.py`)

---

## Phase 7 — Background Automation & Recovery (Next)

## Phase 7 — Background Automation & Recovery (Complete)

### Scope
- Single scheduling authority: APScheduler via Aevrit Flow (`hermes cron` verified empty with 0 jobs)
- Persistent recurring, cron, and one-time (`date`) jobs with configurable timezone (`Asia/Kolkata` default) and `missed_policy` (`skip`, `run_once`, `catch_up`)
- Non-overlapping execution (`threading.Lock` + DB active-run check), crash recovery (`running` → `interrupted`), bounded retries on transient failures, and job cancellation
- 7 deterministic workflows (`llm_invoked: False`) producing duplicate-checked `LocalDraft` rows (`is_gmail_draft=False`) and enforcing MCP privacy (`SENDS_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`)
- Explicit documentation that local background jobs do not run while the laptop is powered off, asleep, or stopped

### Acceptance Criteria (Verified)
1. `hermes cron list` confirmed empty; APScheduler is the sole authority
2. `tests/unit/test_flow_recovery_and_workflows.py` passes all 6 recovery, missed-policy, overlap, retry, cancellation, workflow, and MCP privacy tests
3. Studio `Flow` UI verified in browser on isolated DB: laptop-off banner, 7 jobs (`Asia/Kolkata`), startup `interrupted` recovery, `Run now` + JSON output, `Pause`/`Resume`, and `+ Schedule Job` reload persistence
4. Full pytest suite: 97 passed, 4 skipped, 0 failed; frontend production build passed in 495 ms

---

## Phase 8 — Product Qualification & Documentation (Complete)

### Scope & Observed Evidence
- **Clean-checkout install qualification:** Verified fresh clone, `pip install -e .`, `npm ci && npm run build` (after unignoring `tsconfig.app.json` and `tsconfig.node.json`), and secret-free `:8010` startup. Added `scripts/start_aevrit.ps1`.
- **Hermes reliability:** Fixed `live-system guard` false positive under `pytest` (`HERMES_STATE_DB_GUARD_BYPASS=1` in `TestRunPrompt`); **99 passed, 2 skipped, 0 failed** in 74.37 s.
- **Studio Journeys A–H:** All 8 synthetic journeys and backend-restart persistence verified in browser on isolated DB.
- **Documentation:** Added `SECURITY.md` and `docs/DEMO_SCRIPT.md`; updated `README.md`, `docs/INTEGRATION_STATUS.md`, `ACCEPTANCE_CRITERIA.md`, `PROGRESS.md`, and `ROADMAP.md`.
- **Verdict:** **B. Ready for a controlled demo with documented limitations.**

---

## Technical Debt & Known Issues

| Item | Phase | Priority |
|------|-------|----------|
| Hermes streaming output not supported | 2 | Low |
| Tool call visibility in UI | 2 | Medium |
| Frontend tests (Playwright) not yet added | 3 | Medium |
| Windows asyncio stdio compat (use MCP SDK) | 1 | Done |
| Gmail refresh token 7-day expiry (Testing mode) | 3 | Document |

---

## Commit History (Key Checkpoints)

| Commit | Date | Phase | Description |
|--------|------|-------|-------------|
| `c34278d` | — | P0 | Defect fixes: duplicate calls, auth, pagination |
| `bdc9259` | — | P0 | Approval boundary, Mail UI, Gmail pagination |
| `a264cc2` | — | P0 | SENDS_ENABLED=False fail-safe |
| `ab1efde` | 2026-12-17 | 1 | Privacy middleware, atomic execution, docs |
| `f31c0d3` | 2026-12-17 | 2 | Multi-turn chat context, session delete, Hermes v1.0.5 |
| `0e4c9a9` | 2026-12-18 | 6 | Google Calendar read/drafts/.ics, social companions, Phase 5 qualification |
| `eb0576b` | 2026-12-18 | 7 | Durable background automation, crash recovery, and Flow UI |

---

## Hardware Constraints (Verified)

- **GPU:** NVIDIA RTX 3050 6 GB
- **RAM:** 16 GB
- **OS:** Windows 11 (PowerShell 5.1)
- **Local Models:** Use GGUF/llama.cpp if needed; cloud only with explicit consent
- **Network:** Loopback-only (127.0.0.1); no inbound exposure

- Continue full populated-data workflow, accessibility and live-provider qualification for OBSIDIAN. Investigate existing failed internship Calendar automation separately.

- Verify the enabled internship Calendar-draft job in production when an authorized live run is available; investigate disabled external write controls against the user's stated preferences.

- Qualify the complete Calendar approval workflow against a user-approved real event when one is explicitly requested; keep automatic event creation gated.

- Sentinel still needs a trusted native capture and context-access boundary. Nexus still needs cross-process state coordination and stronger component identity before broader private-tool expansion.
# Sentinel and Nexus follow-up

- Qualify temporary-context expiration in a real isolated browser and deploy the verified desktop bundle with rollback.
- Design a trusted native capture and exclusion boundary before offering screen capture; do not treat a browser control or in-process flag as proof of human presence.
- Add authenticated agent context grants, reviewed MCP lifecycle, safe additional service adapters and actual Forge execution only when their trust and policy boundaries can be enforced and tested.
- Expand the new single-step manual Forge Knowledge execution only after defining durable execution, per-step policy, cancellation and scheduling semantics; the current implementation is not a general workflow runner.
- Implement and qualify an independently trusted user-approval boundary and complete Approval Centre execution for supported Gmail, Calendar and LinkedIn actions before enabling writes.


## Core Voice follow-up

Qualify a real Windows microphone-to-speaker interaction, exercise the desktop brief and source navigation, and resolve the approval overview status. Establish a trustworthy approval boundary before enabling Gmail send, Calendar writes or LinkedIn publishing.

## Voice accuracy

Verify the improved local recognizer with additional voices and phrases, then qualify speaker output. Activate the tested backend change only with a restart that respects the user's production data instructions.

## Voice Studio follow-up

Qualify the updated panel in the normal desktop after preserving any draft; assess further voice-first features only with explicit privacy controls and live evidence.

## Voice assistant follow-up

Qualify additional real voice commands and unavailable-provider behavior, longer/noisy audio, session changes, voice selection, and optional local wake-word support without weakening approval or privacy controls.

## Voice automation follow-up

Live-test pause detection before deployment, then separately qualify a local wake-word pipeline and bounded desktop actions if pursued. Preserve existing privacy and approval boundaries.

## Voice automation

Extend real-microphone tests to quiet speech, longer pauses and noisy environments; separately qualify local wake-word detection and narrow desktop actions before claiming OpenUltron parity.

- Qualify conversation lifecycle failure and cancellation paths with automated tests; implement optional wake word and scoped desktop assistance before claiming assistant parity.
- Implement and qualify a local wake-word detector and session-scoped desktop actions with cancellation and external-action review.

- Extend desktop assistance only after qualifying broader file, app, browser and agent permissions; a local wake-word detector remains unimplemented.

- Qualify a trained or otherwise reliable local wake-word detector before exposing wake listening.

- Improve speech recognition for natural Knowledge searches and qualify voice-driven mail, Calendar, drafts, and broader scoped desktop actions.

- Qualify live voice transcription accuracy and expand supported read-only requests and draft preparation while retaining external-action approval gates.

- Desktop assistance now offers a user-selected Windows file or folder chooser, with cancellation, session expiry, restricted file types and metadata-only activity. Native picker and cancellation were checked with synthetic items in an isolated desktop; spoken selection has automated coverage but awaits a real microphone check. Wake phrase work is deferred.


- Voice Studio now presents a larger live-state core with direct conversation controls. Microphone device disconnection stops capture and reports the problem. OpenUltron-style unrestricted Pilot and voice identity remain unimplemented; wake phrase remains deferred.


- Desktop assistance can summarize a user-selected UTF-8 text or Markdown file (up to 20 KB) with loopback Ollama; summaries are temporary, and activity records contain no file text. This is a scoped action, not general desktop Pilot. The same-user desktop bridge is not an independent identity boundary. General observation, interaction and consequential-action review remain outstanding.


- Scoped Browser Pilot searches Bing in a separate temporary Edge profile and summarizes results with local Ollama. Arbitrary navigation and consequential browser actions remain blocked; see docs/BROWSER_PILOT_SCOPED_REPORT.md for evidence and limits.


- Improve Browser Pilot source verification and summary accuracy; current summaries use search snippets without visiting source pages.

- Continue connected-data and accessibility qualification of polished workspaces, including screen-reader and reduced-motion checks.

- Qualify independent human authentication and live provider interoperability before treating local review as a strong approval boundary.

- Continue agent qualification with real user-directed objectives and confirm provenance before deleting historical mission records.


## Phase 6 Advancement Series — Completed (`feat/jarvis-hermes`)

- [x] **Phase 6A:** Dynamic 1-Page LaTeX Resume Tailor (`backend/documents/latex_tailor.py`, `latex_compiler.py`), strict escaping/command blocklist, Windows `file:///` normalization, `GET /api/artifacts/resumes/{filename}`, `POST /api/resumes/tailor-preview`, and Approvals PDF diff/toggle UI.
- [x] **Phase 6B:** Daily arXiv Preprint Radar (`backend/agents/arxiv_radar/`), FTS5 local PDF RAG (`preprint_chunks_fts`), 5-bullet morning briefing, 48-hour grounded outreach bridge (`focus_paper_ids`), `daily_arxiv_preprint_radar` cron (`06:45`), and `ResearchRadar.tsx` HUD.
- [x] **Phase 6C:** Hands-Free Voice HUD (`backend/voice/stt.py`, `tts.py`, `intent_router.py`), non-bypassable execution-blocking safety regex, Telegram voice memos (`sendAudio` MP3 replies + tappable cards), and `JarvisVoiceBar.tsx`.
- [x] **Phase 6D:** Reply-Triggered Interview & Lab-Meeting Prep Dossiers (`backend/agents/prep_dossier/`), strict citation grounding on `key_papers_breakdown`, stage-only `calendar_create` prep blocks (1 block default, 2 blocks `>=36h`), fail-closed Telegram alerts, and `PrepDossiers.tsx` HUD.
- [x] **Phase 6E:** Self-Evolving `SKILL.md` Diff Loop (`backend/hermes_core/skill_evolver.py`) with Immutable Safety-Clause Guardrail & backups/rollbacks, hardened Docker Playwright Sandbox (`docker/playwright-sandbox/`, `sandbox_runner.py`), DOM prompt-injection sanitizer, 12 stage-only MCP tools, and Approvals diff viewer + Settings panel.
