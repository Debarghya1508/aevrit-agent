# Project Progress - AEVRIT

## AEVRIT 3.0 — Cognitive Intelligence Architecture (Phases 21–30) ✅ (`v3/cognitive-intelligence`)
- **Phase 21 (Cognition)**: Hermes LLM dynamic planning (`CognitivePlan` Pydantic schema) + deterministic DAG/tool/budget validator + Mission Board mode selector.
- **Phase 22 (Nexus)**: 7-agent registry (`AEVRIT KNOWLEDGE` added) with distinct `system_instructions`, privacy-guarded model-driven specialists, and single-vs-multi benchmark.
- **Phase 23 (Cortex)**: Upgraded embeddings to `BAAI/bge-small-en-v1.5` (`384`-dim ONNX via `fastembed`, `0 MB` GPU VRAM), `embedding_model` migration, multi-signal reranking, and 5-mode RAG evaluation (`MRR=1.0`, `nDCG@3=1.0`).
- **Phase 24 (Mission)**: Integrated `.docx` resume/cover-letter generation, `LocalDraft`, `CalendarEventDraft`, and bounded replanning (`max_replans=2`) into Mission Board.
- **Phase 25 (Inference)**: Provider Capability Registry (`supports_tools`, `supports_structured_json`, `max_context_tokens`, RTX 3050 `5.0 GB` VRAM fit) & Ollama benchmarker.
- **Phase 26 (Deep Research)**: 6-mode grounded research engine with citation verification and Markdown/DOCX export.
- **Phase 27 (Forge)**: Natural-language workflow builder with synthetic dry-run, version rollback, APScheduler registration, and OBSIDIAN UI in `Flow.tsx`.
- **Phase 28 (Vault)**: Windows DPAPI (`win32crypt`) secret protection, scoped agent memory access, injection filtering, and `docs/VAULT_SECURITY_MODEL.md`.
- **Phase 29 (Desktop)**: Tray notifications, `%LOCALAPPDATA%\AEVRIT` user-data isolation, Desktop + Start Menu shortcuts, and `--uninstall`.
- **Phase 30 (Qualification)**: Full `pytest tests/ -q` → **158 passed, 2 skipped, 2 deselected**; `npm run build` + `npm run lint` → **0 errors**; `AEVRIT_V3_COGNITIVE_QUALIFICATION_REPORT.md` created.

## AEVRIT 2.0 — Phase 19: Final Qualification & Documentation ✅ (Dec 18)
- **Pre-Existing Bug Fix**: Removed duplicate shadowing `/api/connect/linkedin/post` route in `backend/main.py` (`test_publish_endpoints_blocked_by_default` now passes with `403`).
- **Full Test Suite**: `pytest tests/ -q` → **138 passed, 2 skipped, 2 deselected** (0 failures, 0 errors).
- **Frontend**: `npm run build` (`tsc -b && vite build`) and `npm run lint` → 0 errors.
- **Documentation Suite**: Created `docs/AGENT_ARCHITECTURE.md`, `docs/KNOWLEDGE_SYSTEM.md`, `docs/TASK_EXECUTION.md`, `docs/MODEL_ROUTING.md`, `docs/DESKTOP_ARCHITECTURE.md`, `docs/SECURITY.md`, `docs/PRIVACY.md`, `docs/PERFORMANCE.md`, and `AEVRIT_V2_QUALIFICATION_REPORT.md`.

## AEVRIT 2.0 — Phase 18: Native Desktop Experience ✅ (Dec 18)
- **Native Windows Desktop Shell (`desktop/aevrit_desktop.py`, `desktop/icon.py`)**: Built a lightweight Edge WebView2 (`pywebview`) + System Tray (`pystray`) desktop shell with Windows named-mutex single-instance protection (`Global\AEVRIT_Studio_SingleInstance_v2`), loopback-only FastAPI backend supervisor with crash recovery, minimize-to-tray behavior, per-user Windows login startup toggle (`HKCU\...\Run`), graceful shutdown, and custom OBSIDIAN `.ico`/`.png` icon assets.
- **Production SPA Serving (`backend/main.py`)**: Mounted `frontend/dist` at `/` from FastAPI so the desktop app runs without requiring a separate Vite dev terminal.
- **Desktop Shortcut Installer (`scripts/install_desktop_shortcut.py`)**: Generated `C:\Users\rikde\Desktop\AEVRIT Studio.lnk` for one-click launch (no credentials or DBs packaged).
- **Verification**:
  - Backend & Desktop Tests: `pytest tests/unit/test_desktop_phase18.py ... tests/security -q` → 85 passed, 2 skipped.
  - Note: Unsigned local Python/WebView2 launch (no Authenticode code-signing certificate; documented honestly).

## AEVRIT 2.0 — Phase 17: Intelligent Model Routing ✅ (Dec 18)
- **Model Routing Engine (`backend/routing/router.py`, `backend/database/models.py`)**: Added `ModelRouteLog` SQLite table, live loopback Ollama probe with RTX 3050 6GB (`5.0GB` safe budget) qualification, provider status reporting, and `route_task()` enforcing deterministic-first, local/private-first, authorized-cloud, and safe-refusal (`refused_no_compliant_provider` when private data has no qualified local model and `allow_cloud_processing=False`) policies.
- **APIs & Model Routing Workspace (`backend/main.py`, `frontend/src/pages/Models.tsx`)**: Added `/api/routing/providers`, `/api/routing/logs`, `/api/routing/evaluate` and the OBSIDIAN **Model Routing** workspace under System.
- **Verification**:
  - Backend: `pytest tests/unit/test_model_routing_phase17.py tests/unit/test_skill_optimization_phase16.py tests/unit/test_proactive_phase15.py tests/unit/test_browser_intel_phase14.py tests/unit/test_task_planner_phase13.py tests/unit/test_multi_agent_phase12.py tests/unit/test_knowledge_phase11.py tests/unit/test_agent_runs_sse.py tests/security -q` → 82 passed, 2 skipped.
  - Frontend: `npm run build` (`tsc -b && vite build`) and `npm run lint` passed (0 errors).
  - Live Browser Qualification: Verified on `http://localhost:5173/` **Model Routing** (provider probe, `refused_no_compliant_provider` at `810.06 ms`, `deterministic` at `0.01 ms`, 0 console/5xx errors).

## AEVRIT 2.0 — Phase 16: Adaptive Learning & Skill Optimization ✅ (Dec 18)
- **Evaluation Model & Governance (`backend/database/models.py`, `backend/skills/manager.py`)**: Added `SkillEvalRun` SQLite table and strengthened `FORBIDDEN_SKILL_PATTERNS` to block permission expansion (`PUBLISHES_ENABLED`, `CALENDAR_WRITES_ENABLED`), arbitrary software installs, hidden shell execution, and overriding verified facts.
- **Learning & Before/After Metrics (`backend/skills/manager.py`)**: Implemented `record_skill_eval()`, `get_skill_metrics()`, `compare_skill_versions()` (measured deltas across success rate, duration, tokens, tool calls, repeated errors), and `propose_skill_optimization()` staging governance-validated `SkillCandidateRecord` proposals.
- **APIs & Skills UI (`backend/main.py`, `frontend/src/pages/SkillsLibrary.tsx`)**: Added `/api/skills/{id}/eval`, `/metrics`, `/compare`, `/optimize` endpoints and the Evaluation Metrics & Optimization modal in Skills Library.
- **Verification**:
  - Backend: `pytest tests/unit/test_skill_optimization_phase16.py tests/unit/test_proactive_phase15.py tests/unit/test_browser_intel_phase14.py tests/unit/test_task_planner_phase13.py tests/unit/test_multi_agent_phase12.py tests/unit/test_knowledge_phase11.py tests/unit/test_agent_runs_sse.py tests/security -q` → 80 passed, 2 skipped.
  - Frontend: `npm run build` (`tsc -b && vite build`) and `npm run lint` passed (0 errors).
  - Live Browser Qualification: Verified Skills -> Metrics modal on `http://localhost:5173/` (`GET /api/skills/1/metrics` → 200 OK, 0 console/5xx errors).

## AEVRIT 2.0 — Phase 15: Proactive Intelligence ✅ (Dec 18)
- **Notification & Watermark Models (`backend/database/models.py`)**: Added `NotificationRecord` (with `dedup_key`, `priority`, `deep_link`, `is_read`, `dismissed`, `snoozed_until`) and `EventWatermark` (restart-safe event cursor).
- **Proactive Engine & Daily Briefing (`backend/notifications/proactive.py`)**: Implemented `ingest_event()` with strict deduplication, `scan_proactive_signals()` (detecting failed automation jobs, approaching deadlines, and pending approvals), `mark_read()`, `snooze_notification()`, `dismiss_notification()`, and `generate_daily_briefing()` deterministic aggregation.
- **APIs & Notification Drawer (`backend/main.py`, `frontend/src/components/Layout.tsx`)**: Added `/api/notifications*` and `/api/briefing/daily` endpoints plus a live Bell badge & Notification Drawer in the Top Utility Bar with Scan, Read, Snooze, Dismiss, and deep-link navigation.
- **Verification**:
  - Backend: `pytest tests/unit/test_proactive_phase15.py tests/unit/test_browser_intel_phase14.py tests/unit/test_task_planner_phase13.py tests/unit/test_multi_agent_phase12.py tests/unit/test_knowledge_phase11.py tests/unit/test_agent_runs_sse.py tests/security -q` → 77 passed, 2 skipped.
  - Frontend: `npm run build` (`tsc -b && vite build`) and `npm run lint` passed (0 errors).
  - Live Browser Qualification: Verified Bell & Notifications Drawer on `http://localhost:5173/` (`POST /api/notifications/scan` → 200 OK, `2` real automation failure alerts rendered with `Open flow` deep-links, 0 console/5xx errors).

## AEVRIT 2.0 — Phase 14: Browser Intelligence ✅ (Dec 18)
- **Browser Models & Policies (`backend/database/models.py`, `backend/browser_intel/service.py`)**: Added `BrowserTask` and `BrowserActionLog` SQLite tables with read-only isolation, explicit user authorization guard, domain allowlist (`DEFAULT_ALLOWED_DOMAINS`), blocked social/auth/payment hosts (`BLOCKED_DOMAINS`), SSRF private/loopback IP protection, binary download blocking, CAPTCHA/anti-bot halting, script stripping, and `<UNTRUSTED_WEBPAGE_DATA>` framing.
- **Browser Intelligence APIs & UI (`backend/main.py`, `frontend/src/pages/BrowserIntel.tsx`)**: Added `/api/browser/policies` and `/api/browser/tasks` endpoints and the OBSIDIAN **Browser Intel** workspace under Operations.
- **Verification**:
  - Backend: `pytest tests/unit/test_browser_intel_phase14.py tests/unit/test_task_planner_phase13.py tests/unit/test_multi_agent_phase12.py tests/unit/test_knowledge_phase11.py tests/unit/test_agent_runs_sse.py tests/security -q` → 75 passed, 2 skipped.
  - Frontend: `npm run build` (`tsc -b && vite build`) and `npm run lint` passed (0 errors).
  - Live Browser Qualification: Verified on `http://localhost:5173/` **Browser Intel** (`completed`, 2 sources extracted from `api.github.com` and `example.com`, 2 `allowed` audit logs, 0 console/5xx errors).

## AEVRIT 2.0 — Phase 13: Autonomous Task Planning & Execution ✅ (Dec 18)
- **DAG Models (`backend/database/models.py`)**: Added `TaskPlan` and `TaskStep` SQLite tables with dependency lists (`depends_on`), execution budgets (`max_steps`, `max_runtime_seconds`, `max_tool_calls`), `checkpoint_seq`, `idempotent` flag, `failure_class`, and `deliverable_json`.
- **DAG Planner & Recovery (`backend/tasks/planner.py`)**: Implemented Kahn's algorithm cycle detection (`validate_dag`), goal decomposition (`decompose_goal`), checkpointed execution (`execute_plan`), pause/resume/cancel controls, startup recovery (`recover_interrupted_plans()`), and non-idempotent interruption guard (`approval_required` instead of blind retry).
- **Mission Board APIs & UI (`backend/main.py`, `frontend/src/pages/MissionBoard.tsx`)**: Added `/api/tasks/plans` endpoints and the OBSIDIAN **Mission Board** under Operations (keeping **Application Pipeline** separate under Productivity).
- **Verification**:
  - Backend: `pytest tests/unit/test_task_planner_phase13.py tests/unit/test_multi_agent_phase12.py tests/unit/test_knowledge_phase11.py tests/unit/test_agent_runs_sse.py tests/security -q` → 71 passed, 2 skipped.
  - Frontend: `npm run build` (`tsc -b && vite build`) and `npm run lint` passed (0 errors).
  - Live Browser Qualification: Verified on `http://localhost:5173/` **Mission Board** (`5/5 steps` succeeded, `Checkpoint seq: #5`, all deliverables persisted, Application Pipeline preserved, 0 console/5xx errors).

## AEVRIT 2.0 — Phase 12: Multi-Agent Intelligence ✅ (Dec 18)
- **Logical Agent Registry (`backend/agents/registry.py`)**: Defined 6 logical agents (`AEVRIT PRIME`, `AEVRIT CAREER`, `AEVRIT COMM`, `AEVRIT RESEARCH`, `AEVRIT FLOW`, `AEVRIT WATCH`) sharing the Hermes/backend runtime with explicit responsibilities, `permitted_tools`, `model_policy`, `context_limit_chars`, `memory_access_policy`, `task_budget`, `timeout_seconds`, and `output_schema`.
- **Supervisor-Worker Coordinator (`backend/agents/coordinator.py`)**: Implemented `run_mission()` with deterministic specialist selection, bounded parallel execution (`ThreadPoolExecutor`), `MAX_DELEGATION_DEPTH = 1` & `MAX_WORKERS_PER_MISSION = 4` anti-loop guards, strict `is_tool_permitted()` checks, conflict resolution notes, and durable `MultiAgentMission` + `AgentDelegation` records.
- **Multi-Agent APIs & OBSIDIAN Workspace (`backend/main.py`, `frontend/src/pages/Agents.tsx`)**: Added `/api/agents`, `/api/agents/missions`, `/api/agents/missions/{id}` and the **Agents** workspace under Intelligence displaying the agent registry, benchmark mission launcher, and recorded delegation outputs.
- **Verification**:
  - Backend: `pytest tests/unit/test_multi_agent_phase12.py tests/unit/test_knowledge_phase11.py tests/unit/test_agent_runs_sse.py tests/security -q` → 67 passed, 2 skipped.
  - Frontend: `npm run build` (`tsc -b && vite build`) and `npm run lint` passed (0 errors).
  - Live Browser Qualification: Verified on `http://localhost:5173/` **Agents** workspace with the Career + Research + Comm benchmark mission (`28 ms`, all 3 specialists `completed` with real ranked opportunities, grounded memory hits, and approval-gated local drafts, 0 console/5xx errors).

## AEVRIT 2.0 — Phase 11: Personal Knowledge Base & Advanced Memory ✅ (Dec 18)
- **Local Document Ingestion (`backend/knowledge/ingest.py`)**: Incremental SHA-256 + mtime indexing for `.pdf` (`pypdf`), `.docx` (`python-docx`), `.txt`, `.md`, `.csv`, and source code across explicitly authorized folders (`KnowledgeSource`, `KnowledgeDocument`, `KnowledgeChunk`), with exclusion and deletion propagation to chunks and derived `MemoryEntry` rows.
- **Hybrid Retrieval (`backend/knowledge/retriever.py`, `embeddings.py`)**: SQLite FTS5 (`knowledge_chunks_fts`, porter unicode61) BM25 lexical search + 128-dim L2-normalized local subword/word vector cosine similarity (0 MB GPU VRAM, sub-10ms query latency) fused via Reciprocal Rank Fusion (RRF) with metadata filters.
- **Grounded RAG (`backend/knowledge/rag.py`)**: Critic-based evidence sufficiency check with 1 bounded retry, bounded context budget, `<UNTRUSTED_DOCUMENT_DATA>` framing, verifiable `[Source N]` citations, and privacy-boundary enforcement (`allow_cloud_processing=False` blocks cloud synthesis on private/restricted evidence).
- **Advanced Memory (`backend/memory/store.py`)**: Added `working`, `episodic`, `semantic`, `procedural` categories, `confidence`, `sensitivity`, `last_accessed_at`, `expires_at` (TTL), `source_doc_id`, contradiction detection (preventing inferred preferences from overriding verified `ProfileFact` or `approved_preference`), `consolidate_memories()`, and `forget_by_source()`.
- **Knowledge Workspace & Memory UI (`frontend/src/pages/Knowledge.tsx`, `Memory.tsx`)**: Added OBSIDIAN Knowledge workspace under Intelligence (`/knowledge` nav + Command Palette) with folder authorization, indexed document inspection, chunk preview, and grounded RAG query + citations.
- **Verification**:
  - Backend: `pytest tests/unit/test_knowledge_phase11.py tests/unit/test_agent_runs_sse.py tests/security -q` → 65 passed, 2 skipped.
  - Frontend: `npm run build` (`tsc -b && vite build`) and `npm run lint` passed (0 errors).
  - Live Browser Qualification: Verified folder authorization (`docs/`, 6 docs, 53 chunks), chunk preview, grounded RAG query (`5.26 ms`, 5 citations), folder deletion cleanup, and 0 console/5xx errors.

## AEVRIT 2.0 — Phase 10: Real-Time Agent Execution ✅ (Dec 18)
- **Durable Run State & Event Log**: Added `AgentRun` and `AgentRunEvent` SQLite tables in `backend/database/models.py` with startup recovery (`recover_interrupted_runs()`) marking stale `running`/`queued` runs as `interrupted`.
- **Hermes Stream-JSON Runner**: Implemented `run_prompt_stream()` in `backend/core/hermes_client.py` using `hermes.exe chat -q ... --format stream-json` with cooperative `threading.Event` cancellation and Python-side timeout enforcement (removed unsupported `--run-budget` gateway CLI flag).
- **SSE Run Endpoints**: Added `POST /api/agent/sessions/{id}/runs`, `GET /api/agent/sessions/{id}/runs`, `GET /api/agent/runs/{run_id}`, `POST /api/agent/runs/{run_id}/cancel`, and `GET /api/agent/runs/{run_id}/stream?after_seq=N` in `backend/main.py`.
- **Frontend & Intelligence Core**: Updated `frontend/src/pages/AgentChat.tsx` to stream runs over `EventSource`, support reconnection replay, display `Live Event Stream` + telemetry (`Run Status`, `Last Duration`, `Tokens`, `Hermes ID`) in Context Inspector, and drive `IntelligenceCore` states (`processing`, `tool_execution`, `awaiting_approval`, `completed`, `error`, `standby`).
- **Verification**:
  - Frontend: `npm run build` (`tsc -b && vite build`) and `npm run lint` passed (0 errors).
  - Backend unit & security tests: `pytest tests/unit/test_agent_runs_sse.py tests/unit/test_hermes_client.py tests/security -q` -> 70 passed, 2 skipped (3 new Phase 10 SSE/cancellation/recovery tests mocked `run_prompt_stream`).
  - Live Browser Qualification: Verified on `http://localhost:5173/` Agent Workspace with real Hermes stream-json execution (`PHASE10_OK`, `16.9s`, `13641` tokens, `local-f96e`, `run_started`/`response_delta`/`run_completed` events, 0 console/5xx errors).

## Current Status: Submission Complete ✅ (Dec 17 — ahead of Dec 19 deadline)

Repo: https://github.com/Debarghya1508/aevrit-agent (public, `main`, 6 commits)

### Completed Milestones
- [x] **Phase 0 — Environment**: Windows 11, 16GB RAM, RTX 3050, Python 3.12, Node v26.15, Git, Hermes Agent v1.0.5 (stable e84079c39520) installed and qualified
- [x] **Model provider**: Google AI Studio (Gemini) validated; `gemini-3.5-flash-lite` default in Hermes; direct API verified
- [x] **Repository**: `aevrit-agent/` with backend/, mcp_servers/, frontend/, templates/, tests/, docs/, scripts/
- [x] **Phase 1 — Gmail OAuth**: genuine Google Cloud project (client 940385331008), desktop flow with PKCE, consent completed as `user@gmail.com`, token stored with per-user `icacls` ACLs, auto-refresh
- [x] **Gmail MCP**: 13 tools via `mcp_servers/gmail_tools/server.py` (official `mcp` SDK, Windows-safe stdio); registered in Hermes as `aevrit-gmail` with `cwd:` fix
- [x] **Phase 2 — Career intelligence**: Gmail discovery (2 query families, 30d window), deterministic dedup, explainable 6-component ranking, eligibility guard, application pipeline + kanban, due follow-ups
- [x] **Documents**: tailored resume (.docx) + cover letter from **verified facts only**; provenance recorded; version history in DB
- [x] **Profile/Memory**: fact store with provenance; A14 downgrade guard proven; Memory Explorer UI
- [x] **Aevrit Flow**: APScheduler + durable JobRun history; 7 automations; toggle + run-now APIs
- [x] **Approval Centre (Vault)**: hash-bound, one-time, human-only approval; **E2E proven** — unapproved blocked → approved → real send (`1a28130a281b8c4b`) → replay blocked
- [x] **Aevrit Studio**: React 19 + TS + Vite + Tailwind 4 + Lucide; 7 pages; clean production build
- [x] **Backend API**: 33 FastAPI routes on loopback :8000; CORS pinned to Studio origin
- [x] **Companion integrations**: WhatsApp/LinkedIn/Instagram clearly labeled companion-mode (ToS-respecting)
- [x] **Testing**: 22/22 passing; test/production DB isolation enforced via `tests/conftest.py`

### Final acceptance review (Hermes E2E, Dec 17)
Ran: `hermes --cli -m gemini-3.5-flash-lite -z "Check Gmail status, summarize inbox, draft a test email, request approval"`
- Gmail connection status ✅ (20,931 messages, 19,135 threads, scopes readonly+send)
- Inbox summary ✅ (10 listed, category counts, recruiter detection)
- Approval request ✅ (pending `bb53442eb8f74835a76d68f3839dc943` via model tool)
- Draft creation ❌ → **fixed**: added `gmail.compose` scope to config; takes effect on next `scripts/gmail_authorize.py` re-auth (Google Testing mode re-auth is a one-step documented flow)

### Final hardening (this checkpoint)
- **Test isolation fix**: tests previously wrote to the production DB (module-level engine from settings). `tests/conftest.py` now re-points the engine to a throwaway SQLite file before backend import; verified production DB LastWriteTime unchanged during test runs
- **Production data cleanup**: purged 80 leaked `source=test` approval rows; 4 legitimate records remain (E2E demo trail + Hermes acceptance request)
- **Docs**: `ACCEPTANCE_CRITERIA.md` (criterion→evidence map), `docs/ARCHITECTURE.md` (mermaid diagram, invariants), README rewritten with correct quick-start, MIT LICENSE with Hermes attribution
- **Cleanup**: 4 debug scripts removed; `scripts/gmail_authorize.py` retained
- **GitHub**: pushed to https://github.com/Debarghya1508/aevrit-agent; 78 tracked files audited — no secrets/tokens/DBs

### Known limitations (documented, by design)
- Google Testing mode: refresh token expires after 7 days → re-run `scripts/gmail_authorize.py`
- `gmail.compose` scope requires one re-auth to activate draft tools
- WhatsApp/LinkedIn/Instagram are companion-mode only (platform ToS + E2E encryption)
- Ollama local model: optional, skipped (RTX 3050 6GB limits to small models)

### Submission checklist
- [x] Code + docs pushed to GitHub
- [x] All tests passing (22/22)
- [x] Studio production build clean
- [x] Hermes E2E acceptance run with live Gmail tools
- [x] Approval-gate invariant proven E2E
- [x] A14 no-fabrication guard proven
- [ ] (User, 2 min) Re-auth Gmail to activate `gmail.compose` for drafts: `.\.venv\Scripts\python.exe scripts\gmail_authorize.py`
- [ ] (User) Record demo video using the README reproduction commands

---

## AEVRIT Studio — Futuristic UI Redesign (Dec 18)

### Design System & Shared Components
- **`frontend/src/index.css`**: Deep graphite/midnight palette (`#070a10` canvas, `#0b1019` shell, `#101622` surface), restrained electric cyan (`#38bdf8`) & indigo (`#818cf8`) accents, `tabular-nums`, `font-mono-tech`, `:focus-visible` rings, and `prefers-reduced-motion` support.
- **`frontend/src/components/ui.tsx`** *(new)*: Reusable `AevritMark`, `PageHeader`, `Panel`, `PanelHeader`, `StatusBadge`, `Button`, `inputClass`, `Banner`, `EmptyState`, `LoadingState`, and accessible `ConfirmDialog` (Escape + backdrop close).
- **`frontend/src/components/Layout.tsx`**: Grouped navigation (`Command`, `Communications`, `Career & Schedule`, `Intelligence`, `System`), responsive mobile drawer (`<1024px`), and sidebar footer with runtime version, Gmail status, and `Reload Studio` button.

### Pages Redesigned (All 13 Routes)
- **Overview (`Overview.tsx`)**: Command Centre with on-demand Hermes runtime verification (`GET /api/agent/runtime`), attention strip (Approvals, Gmail/Deadlines, Ranked Opportunities, Flow), Inbox Briefing, Upcoming Deadlines, Approval Queue, Top Career Matches, and Recent Agent Sessions.
- **Agent Chat (`AgentChat.tsx`)**: Responsive sessions drawer, starter prompts, multi-line input (`Enter` to send, `Shift+Enter` for newline), honest synchronous turn indicator, and `ConfirmDialog` for session deletion.
- **Smart Inbox (`SmartInbox.tsx`)**: Search, category/scope filters, thread view with attachments, local reply preparation, and SQLite-vs-Gmail Drafts distinction.
- **Aevrit Mail (`Mail.tsx`)** & **Approval Centre (`Approvals.tsx` *(new)*)**: Separated dedicated `Approvals` route from `Mail`, with human-presence authentication gate, complete action payload inspection, and decision audit history.
- **Career Hub (`Career.tsx`)** & **Pipeline (`CareerKanban.tsx`)**: Clear `Discover → Evaluate → Shortlist → Prepare → Track` workflow, transparent ranking weights, verified-facts document tailoring/versioning, and 12-stage Kanban board with Escape-closable detail modal.
- **Calendar (`Calendar.tsx`)** & **Flow (`Flow.tsx`)**: Read-only Calendar status, `CALENDAR_WRITES_ENABLED=False` indicator, event drafts + `.ics` export, APScheduler jobs table, and execution history.
- **Memory (`Memory.tsx`)** & **Skills (`SkillsLibrary.tsx`)**: Verified profile facts vs. approved/inferred memory, `SKILL.md` registry with predefined handler vs. Hermes CLI execution clarity, version rollback, and governed skill candidates.
- **Connect (`Connect.tsx`)** & **Settings (`Settings.tsx`)**: Unified 5-integration status strip (`Gmail`, `Calendar`, `WhatsApp`, `LinkedIn`, `Instagram`), OAuth/companion workflows, real preferences, ranking weight reset, and verified profile/memory JSON exports (removed non-functional placeholder buttons).

### Build, Tests & Browser Validation
- **Production Build**: `npm run build` (`tsc -b && vite build`) — **0 errors**, built in `490ms`.
- **Linter**: `npm run lint` (`oxlint`) — **0 errors**, 24 warnings.
- **Backend Unit & Security Baseline**: `110 passed, 2 skipped, 1 pre-existing failure` (`tests/unit/test_social_integrations.py::test_publish_endpoints_blocked_by_default`, from prior backend state).
- **Browser & Viewport Checks**: Verified all 13 pages at `1280×800` desktop and key views (`Overview`, `Agent Chat`, `Career Hub`, `Settings`, `Menu` drawer) at `390×844` mobile with **0 console/page errors**, **0 HTTP 5xx errors**, and **0 horizontal page overflow**.
- **Git State**: Base commit `25a5170` on `main` (uncommitted working-tree changes preserved alongside UI redesign; ready for checkpoint commit when authorized).

---

## AEVRIT Studio — Next Generation (AEVRIT OBSIDIAN, Dec 18)

- **Design System & Docs**: Created `docs/DESIGN_SYSTEM.md`, `docs/UI_ARCHITECTURE.md`, `docs/UI_QUALIFICATION.md`, and `public/favicon.svg`. Self-hosted `Space Grotesk`, `Inter`, and `JetBrains Mono` via `@fontsource`.
- **Reversible Git Checkpoint**: Created branch `checkpoint/pre-obsidian` at `25a5170` and saved uncommitted diff backup before Stage 2.
- **Intelligence Core (`IntelligenceCore.tsx`)**: Precision-engineered HTML5 2D Canvas geometric instrument with polyhedral nucleus, counter-rotating segmented orbital rings, 60 calibration ticks, and 7 real backend-driven states (`standby`, `processing`, `tool_execution`, `awaiting_approval`, `completed`, `error`, `offline`) + Low-Power / `prefers-reduced-motion` static fallback.
- **Operating Environment & Command Palette (`Layout.tsx`, `CommandPalette.tsx`, `uiStore.tsx`)**: Collapsible left rail (expanded/icon-only), `Ctrl+K` Global Command Palette, Focus Mode, Density toggle (`STD`/`CMP`), Low-Power Core toggle, and live bottom system strip.
- **Flagship & Workspace Rollout**: Rebuilt Command Centre (`Overview.tsx`), 3-region Agent Workspace with Context Inspector & Markdown code copy (`AgentChat.tsx`), Memory Knowledge Graph (`Memory.tsx`), and Flow Chronological Execution Timeline (`Flow.tsx`), alongside all 13 active routes.
- **Qualification**: `npm run build` (`459ms`, `0` errors), `npm run lint` (`0` errors), `pytest tests/unit tests/security -q` (`110 passed, 2 skipped, 1 pre-existing failure` in `test_publish_endpoints_blocked_by_default`), and browser qualification across 7 viewports (`1920×1080` down to `390×844`) with `0` console errors and `0` horizontal overflow.


---

## AEVRIT 3.1 — Live Intelligence Qualification (Dec 18, `v3/cognitive-intelligence`)
- **Multi-Agent Collaboration (`AEVRIT NEXUS`)**: Live Hermes-backed `benchmark_single_vs_multi(..., use_model=True)` verified `knowledge` (`27,038 ms`), `research` (`26,946 ms`), `flow` (`6 ms`), and `AEVRIT PRIME` supervisor synthesis (`11,941 ms`) vs. single-agent baseline (`26,035.41 ms`, `domain_coverage_gain=2`). Fixed `Opportunity.deadline` `datetime` JSON serialization bug in `backend/agents/coordinator.py`.
- **Mission Board & Bounded Replanning**: Live UI Mission Board run (`dbf5539a91d245b1a161a29e183a07f5`) with `Dynamic LLM (Hermes)` succeeded (`6/6` steps, `6/20` tool calls, `resume_opp1_v1797577505.docx` verified `36,692` bytes). Controlled failure recovery + `max_replans=2` cap verified.
- **Live Deep Research**: Executed 3 real public URL research tasks (`arxiv.org`, `fastapi.tiangolo.com`/`react.dev`, `pypi.org`/`github.com`) with `transport=None`, verified citations, Markdown, and `.docx` exports (`~37 KB` each).
- **Local Inference Qualification**: Resource check found RTX 3050 6GB (`5,839 MiB` free VRAM), `128.4 GB` free disk, `1,266 MB` free physical RAM, and Ollama not installed (live tok/s **Blocked**). Privacy guardrail `refused_no_compliant_provider` verified live.
- **Expanded 108-Query RAG Evaluation (`scripts/eval_rag_100plus.py`)**: `hybrid` achieved `MRR=0.9611`, `nDCG@3=0.9539`, `Top-1 Citation=0.9222` (`9.98 ms` P50) vs. `lexical` (`MRR=0.1556`) and `hashed` (`MRR=0.7107`). Grounded RAG achieved `0.9778` fact accuracy and `1.0000` citation accuracy on answerable queries, while uncovering a `0.2222` unanswerable rejection rate limitation.
- **Regression & Build**: `pytest tests/ -q` (`158 passed, 2 skipped, 2 deselected`), `npm run build` + `npm run lint` (`0 errors`). Report: `AEVRIT_V3_LIVE_QUALIFICATION_REPORT.md`.


---

## AEVRIT 3.2 — Cognitive Reliability (Dec 18, `v3/cognitive-intelligence`)
- **Phase A — Self-Healing RAG (`backend/knowledge/rag.py`, `scripts/eval_rag_holdout_v32.py`)**: Calibrated multi-signal relevance evaluation (`vector_sim` + `term_coverage` + FTS5) on a separate dev set, bounded 1-step reformulation, contradiction detection, claim-level citation verification, and abstention. 108-query regression improved unanswerable rejection from `22.22%` to `100.00%` and overall correctness from `85.19%` to `94.44%`. Fresh 72-query unseen holdout achieved `100.00%` unanswerable rejection, `91.67%` citation accuracy, `86.67%` fact accuracy, `88.89%` overall correctness (`P50=11.52 ms`, `P95=25.30 ms`).
- **Phase B — Goal Completion Verification (`backend/tasks/planner.py`, `models.py`, `session.py`)**: Added `GoalContract`, `verify_goal_completion`, `mission_generate_report`, automatic bounded repair, and `partially_completed` guard. Verified full 7-deliverable career mission and incomplete-plan guard.
- **Phase C — Adaptive Agent Orchestration (`backend/agents/coordinator.py`)**: Added 5-mode `select_execution_mode`, shared evidence cache (`cache_hits` deduplication), token cost tracking, and `benchmark_adaptive_modes`.
- **Phase D — Deep Research Quality (`backend/research/engine.py`)**: Added source authority classification, career tech-docs vs. opportunity guard, publication date extraction, deduplication, and epistemic report sections.
- **Phase E & F — Qualification, Docs & Regression**: `pytest tests/ -q` (`158 passed, 2 skipped, 2 deselected in 11.69s`), `npm run build` + `npm run lint` (`0 errors`). Created `AEVRIT_V3_2_RELIABILITY_REPORT.md` and `docs/{RAG_EVALUATION,GOAL_COMPLETION,AGENT_ORCHESTRATION,RESEARCH_QUALITY}.md`.


---

## AEVRIT 3.2.1 — Selective Intelligence & Final Stabilization (Dec 18, `v3/cognitive-intelligence`)
- **RAG Abstention Reduction**: Added `_ACRONYM_EXPANSIONS` + top-1 margin separation in `backend/knowledge/rag.py`. Results: 108-Q regression `95.37%` overall (`100%` unanswerable rejection); 72-Q holdout `91.67%` overall (`100%` rejection); new 60-Q final eval (`scripts/eval_rag_final_v321.py`) **`96.67%` overall (`96.00%` fact, `98.00%` citation, `100.00%` rejection, `P50=9.85 ms`)**.
- **Live GoalContract & Content Verification**: Verified live UI `partially_completed` guard (`d74147eb634a4ea99689ac0e5ab18128`) and full 12-step career mission (`a5e91b6b2db3465cbe7536199d71fed6`, `succeeded`, all 7 deliverables content-verified).
- **Regression & Release**: Added `tests/unit/test_reliability_v321.py` (`4 passed`). Full `pytest tests/ -q`: **`162 passed, 2 skipped, 2 deselected in 15.26s`**. Frontend build & lint: **`0 errors`**. Report: `AEVRIT_V3_2_1_FINAL_QUALIFICATION.md`.


---

## AEVRIT 3.2.1 — Complete Application Integration & Release (`main`, tag `v3.2.1`, Dec 18)
- **Branch Integration**: Backed up stable AEVRIT 2.1 `main` (`93e2bb8`) to `backup/main-v2.1-pre-merge`, merged `v3/cognitive-intelligence` cleanly into `main`.
- **UI Gap Closure**: Wired `GoalContract` & `CompletionVerifier` (`MissionBoard.tsx`), `Benchmark Single vs Multi` (`Agents.tsx`), `Deep Research Engine` + MD/DOCX export (`BrowserIntel.tsx`), `Provider Capability Registry` & `Probe Local Ollama` (`Models.tsx`), and `Self-Healing RAG` + `AEVRIT VAULT` audit (`Knowledge.tsx`).
- **Desktop & Data Preservation**: Verified `AEVRIT Studio.lnk` (`pythonw.exe -m desktop.aevrit_desktop`), `frontend/dist/index.html`, and live `data/aevrit.db` + OAuth tokens (Gmail, Google Calendar, LinkedIn).
- **Final Verification**: `pytest tests/ -q` on `main` -> `162 passed, 2 skipped, 2 deselected`; `npm run build` + `npm run lint` -> `0 errors`; full 12-workspace browser qualification at `http://127.0.0.1:8000/` (`0` JS console errors, `0` HTTP 5xx errors). Matrix: `AEVRIT_FINAL_INTEGRATION_MATRIX.md`.

---

## AEVRIT 3.2.2 — Production Hardening (`hardening/v3.2.2` → `main`, tag `v3.2.2`, Dec 18)
- **Defects Resolved (`docs/DEFECT_REGISTRY.md`)**: Fixed Hermes `runtime_status()` live-prompt overhead (`12,701 ms` → `0.07 ms`, `/api/routing/providers` `~38s` → `893.05 ms`), removed duplicate `/api/connect/linkedin/auth/status` route (`190` unique routes), fixed `Knowledge.tsx` flex input crushing, added `<pre>` wrapping in `MissionBoard.tsx`/`Agents.tsx`, added `Connect.tsx` fallback to `/api/integrations`, and added expired/freshness/tech-doc guards in `backend/career/ranking.py`.
- **Security & Database Hardening**: Added payload/destination/actor/expiry/nonce-bound HMAC execution tokens (`backend/security/approval_token.py`) blocking self-approval/tampering/replay, and SQLite online backup/verify/restore/orphan-scan (`backend/database/backup.py`). External writes remain disabled (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`).
- **Observability & CI**: Added `/api/diagnostics/summary`, `/api/diagnostics/backup`, Settings **System Diagnostics & Backup** panel, and `.github/workflows/ci.yml`.
- **Verification**: `pytest tests/ -q` → **`166 passed, 2 skipped, 2 deselected, 22 warnings in 18.86s`** (including 4 new tests in `tests/unit/test_hardening_v322.py`); live `data/aevrit.db` and OAuth connections preserved. Report: `AEVRIT_V3_2_2_HARDENING_REPORT.md`.

---

## AEVRIT 3.3 — Final System Maturity (`fix/v3.3-system-maturity` → `main`, tag `v3.3.0`, Dec 18)
- **Phase 1 (Environment)**: Created `scripts/preflight.ps1` (`0 FAIL, 3 WARN`), resolved Node/npm PATH diagnostics (`v26.15.0` / `npm 11.21.3`), aligned versions to `3.3.0` (`pyproject.toml`, `frontend/package.json`, `backend/main.py`).
- **Phase 2 (Security)**: Added `artifact_hashes` binding to `backend/security/approval_token.py`; replaced the 2 skipped tests in `tests/security/test_human_approval.py` with live fail-closed assertions (**`60 passed, 0 skipped, 0 failed`**).
- **Live Bugs Caught & Fixed**: `DEF-07` (`JobRun.job_name` `HTTP 500` on live DB with failed runs), `DEF-08` (rapid backup filename collision), `DEF-09` (version alignment), `DEF-10` (restarted stale port-8000 backend to fresh `v3.3.0`).
- **Verification**: Live `GET /api/diagnostics/summary` → **`HTTP 200` (`version: "3.3.0"`)**; `5/5` rapid verified backups + restore (`97.9 ms`); `npm run build` + `npm run lint` (`0 errors`, `34 warnings`); full `pytest tests/ -q` → **`168 passed, 0 failed, 0 skipped, 2 deselected in 11.76s`**. Report: `AEVRIT_V3_3_FINAL_QUALIFICATION.md`.

---

## AEVRIT 3.3.1 — Live Local Ollama GPU Inference & Fast Streaming Chat (`main`, tag `v3.3.1`, Dec 18)
- **Ollama `0.40.23` + `qwen2.5:1.5b` (RTX 3050 6GB)**: Installed and live-benchmarked (`1,348 MiB` VRAM used / `4,654 MiB` free): **`118.05 tok/s`** warm structured JSON (`253.9 ms` TTFT, `474 ms` total, `parsed_ok=True`) and **`111.28 tok/s`** live E2E Agent Chat SSE (`1,128.3 ms` TTFT, **`3,001 ms` total**, **`208` real token deltas** vs. previous `16.9 s–110.2 s` buffered Hermes CLI). Private routing now resolves to `local_ollama` (`allowed=True`).
- **Fast Local Chat Integration (`backend/core/ollama_client.py`, `agent_service.py`, `main.py`, `AgentChat.tsx`)**: Added `Auto` / `Fast Local` / `Hermes Tools` engine toggle, `GET /api/agent/engines`, real loopback token-by-token streaming with `keep_alive: "10m"`, and `mode="hermes"` test isolation in `test_agent_runs_sse.py`.
- **Secret Hygiene**: Restored `.env.example` to clean placeholders (verified LinkedIn credentials safely in gitignored `.env`).
- **Verification**: `npm run build` + `npm run lint` (`0 errors`, `34 warnings`); `pytest tests/ -q` → **`170 passed, 0 failed, 0 skipped, 2 deselected`**.

---

## AEVRIT 3.3.2 — Final Optimization & Remaining Defects (`main`, tag `v3.3.2`, Dec 18)
- **Ollama Lifecycle Optimization (`backend/core/ollama_client.py`)**: Added memory-aware `get_keep_alive()` (`"5m"` default / `"1m"` low-memory), `unload_model()`, `running_models()` (`/api/ps`), and `_INFERENCE_LOCK = Semaphore(1)` preventing GPU OOM/thrashing.
- **9-Task Intelligence Eval (`qwen2.5:1.5b` Q4_K_M, `1.09 GiB` VRAM)**: **`7/9 (77.8%)`**, warm median **`467.8 ms`**, **`114–172 tok/s`** (passed factual QA, email classify, summarization, JSON, extraction, RAG grounded, planning; failed strict multi-turn codename & bare tool name — empirically confirming Hermes routing for tool/multi-turn workflows).
- **Fail-Closed Routing & Version Alignment**: Verified Ollama-stopped private refusal, timeout lock release, and aligned `pyproject.toml`, `frontend/package.json`, and `backend/main.py` to **`3.3.2`**.
- **Verification**: `npm run build` + `npm run lint` (`0 errors`, `34 warnings`); `pytest tests/ -q` → **`171 passed, 0 failed, 0 skipped, 2 deselected`**. Report: `AEVRIT_V3_3_2_FINAL_OPTIMIZATION_REPORT.md`.

---

## AEVRIT 3.3.3 — Final Hybrid Intelligence Validation (`main`, tag `v3.3.3`, Dec 18)
- **Multi-Turn & Context Budget**: Live API verified `FALCON-92` recall + session isolation (`ISOLATED=True`); added `trim_history_to_budget(max_chars=8000)` in `ollama_client.py` / `agent_service.py`.
- **Privacy Precedence Fix**: Fixed `choose_chat_engine()` so `allow_cloud_processing=False` (default) **never** silently routes private tool-intent prompts to cloud Hermes/Gemini — routes locally to Ollama or returns `blocked_privacy`.
- **52-Task Live Local Eval (`qwen2.5:1.5b`)**: **`47/52 (90.4%)`** overall (`100%` summarization, extraction, structured JSON, planning, multi-turn; `85.7%` classification; `71.4%` grounded RAG; `66.7%` tool selection).
- **Guided Setup & Release**: Created `docs/USER_SETUP_GUIDE.md` & `AEVRIT_V3_3_3_FINAL_VALIDATION.md`; aligned versions to **`3.3.3`**; `npm run build` + `npm run lint` (`0 errors`, `34 warnings`); `pytest tests/ -q` → **`172 passed, 0 failed, 0 skipped, 2 deselected in 14.55s`**.
- **End-to-End Privacy Boundary Audit**: Audited **every** `hermes_client.run_prompt` / `run_prompt_stream` caller across the backend and closed **3 confirmed `allow_cloud_processing=False` bypasses** (`backend/core/agent_service.py:send_message`, `backend/cognition/planner.py:generate_cognitive_plan`, `backend/skills/manager.py:execute_skill`). Added `tests/security/test_e2e_privacy_audit.py` (`5` canary tests). Full `pytest tests/ -q` → **`177 passed, 0 failed, 0 skipped, 2 deselected`**.

---

## AEVRIT 3.4 — Live Communication & Social Intelligence (`main`, tag `v3.4.0`, Dec 18)
- **Unified Capability Registry & Hub** (`backend/integrations/connect/registry.py`, `GET /api/connect/capabilities`, `GET /api/connect/hub/summary`): Truthful capability taxonomy across Gmail, Calendar, LinkedIn, WhatsApp, and Instagram with zero fake counters.
- **WhatsApp Cloud API Enhancement**: Multi-type webhook parsing (`text`/`image`/`audio`/`document`/`statuses`), deduplicated conversation grouping, and `/api/connect/whatsapp/conversations*` endpoints.
- **Instagram & LinkedIn Hardening**: Added `GET /api/connect/instagram/media` (official `graph.instagram.com/v23.0/me/media`) and LinkedIn `member_urn`/`scopes`/`has_publish_scope` reporting without exposing tokens.
- **Verification**: `npm run build` + `npm run lint` (`0 errors`, `34 warnings`); `pytest tests/ -q` → **`180 passed, 0 failed, 0 skipped, 2 deselected in 13.19s`**. Report: `AEVRIT_V3_4_LIVE_INTEGRATION_REPORT.md`.

---

## AEVRIT 3.4.1 — Revised 4-Platform Integration Scope (Instagram Removed, `main`, Dec 19)
- **Removed**: Instagram UI tab/card/calendar (`Connect.tsx`), active registry entry (`registry.py`), unused API routes & Pydantic schemas (`backend/main.py`), `instagram_*` helpers (`social.py`), `instagram_client_id`/`secret` (`configuration.py`), and `"instagram"` tool keyword (`ollama_client.py`). **Zero destructive DB cleanup** (`ConnectCalendar` table preserved).
- **Live Verified (`4/4` Connected)**: Gmail (`connected / read_only`), Google Calendar (`connected / read_only`), LinkedIn (`connected / write_permission_available`), WhatsApp Business Cloud API (`sandbox`, `+1 555-654-0441`, `VERIFIED`).
- **Docs Updated**: `README.md`, `ROADMAP.md`, `PROGRESS.md`.
- **Verification**: `npm run build` + `npm run lint` (`0 errors`, `34 warnings`); `pytest tests/ -q` passing (`0 failures, 0 skipped`).

---

## AEVRIT 3.5 — Autonomous Productivity Intelligence (`main`, tag `v3.5.0`, Dec 19)
- **AEVRIT COMM (`backend/comm/intelligence.py`)**: Added 8-category prioritizer, unified Gmail+WhatsApp overview (`GET /api/comm/overview`, `POST /api/comm/classify`), and local-Ollama-powered tone-aware smart replies (`POST /api/comm/smart-reply`, `sent=False`, `requires_human_approval=True`). Fixed live `EmailCache.snippet` → `EmailCache.summary` bug.
- **AEVRIT PULSE**: Added Evening Briefing (`GET /api/briefing/evening`) complementing `GET /api/briefing/daily`.
- **Live Workflows A/B/C Verified**: Real Gmail classified (`important=4`, `internship_career=1`, `networking=2`), live `ollama:qwen2.5:1.5b` smart reply (`178` chars), `5` ranked career opportunities, Morning (`HTTP 200`) + Evening briefings (`missions_done=4`, `pending=1`, `unread_alerts=2`, `important_comm=7`).
- **Verification**: `4/4` platforms connected (`IG=404`); `npm run build` + `npm run lint` (`0 errors`, `34 warnings`); `pytest tests/ -q` → **`183 passed, 0 failed, 0 skipped, 2 deselected`**. Report: `AEVRIT_V3_5_PRODUCTIVITY_QUALIFICATION.md`.

---

## AEVRIT 3.5.1 — Live Operational Completion (`main`, Dec 19)
- **WhatsApp Webhook Bug Fixed**: `GET /api/connect/whatsapp/webhook` now accepts Meta's dotted `hub.mode` / `hub.verify_token` / `hub.challenge` query params (live verified `403` bad / `200` valid echo `'c1'`, HMAC `403`/`200`, replay dedup `saved: []`, `/api/comm/overview` sync `True`).
- **Live Ops Verified**: `7/7` Flow jobs enabled & `success`; `100` ranked career opportunities; `POST /api/notifications/scan` idempotent (`created: 0, deduplicated: 2`); Morning & Evening briefings `200 OK`; `tests/unit/test_social_integrations.py` **`12/12` passed**. Report: `AEVRIT_V3_5_1_OPERATIONAL_REPORT.md`.
- **Live Meta Webhook Qualified (`cloudflared 2026.12.2` + `scripts/whatsapp_webhook_proxy.py`)**: All non-webhook paths blocked (`404`); Meta `2a03:2880:7ff:8:::0` verified `GET` (`200 OK`); Meta `2a03:2880:10ff:5:::0` delivered signed `POST` (`200 OK`, `ABGGFlA5Fpa`); persisted, grouped in conversations, synced in `/api/comm/overview` (`whatsapp_count: 1`), classified (`general`), and Smart Reply drafted via `ollama:qwen2.5:1.5b` (`sent: False`). Temporary tunnel & proxy closed immediately after verification.

---

## JARVIS-Hermes — Phase 7: Cinematic "Obsidian Spatial OS" Frontend Overhaul (`feat/jarvis-hermes`) ✅
- **Design System & Offline Typography (`frontend/index.html`, `frontend/src/index.css`)**: Consolidated into a unified Tailwind CSS v4 **Obsidian Spatial OS** token layer (`#05070C` void canvas with radial nebula + dot-grid + noise grain, `#0B0F1A/80` & `#111726/78` glass surfaces, top-edge specular highlights, semantic `#38BDF8`/`#6366F1`/`#10B981`/`#F59E0B`/`#F43F5E` accents, `tabular-nums`, and local `@fontsource` fonts — zero external CDN calls). Removed the legacy override block.
- **Motion Kit (`frontend/src/components/motion/`)**: Installed `framer-motion` and created `SpotlightCard`, `AnimatedNumber`, `RadialScoreGauge`, `ShimmerButton`, `PageTransition`/`StaggerGrid`/`StaggerItem`, `ToastStack`/`ToastProvider`, and `JarvisOrb` (single `MediaStream` Web Audio `AnalyserNode` with clean `AudioContext`/`rAF` teardown and procedural sine fallback). Wrapped root app in `<MotionConfig reducedMotion="user">`.
- **Shell, Command Palette & Primitives (`ui.tsx`, `CommandPalette.tsx`, `Layout.tsx`)**: Scoped `layoutId` pills via `useId()` in `Tabs`, dedicated `layoutId="sidebar-nav-pill"` in the navigation rail, upgraded `CommandPalette.tsx` in-place with glass blur & Phase 6 quick actions, and added the **System Heartbeat Dock** (live `DRY_RUN`/`LIVE` shield, lightweight 25s polling with graceful `401` → clickable amber `Session Locked` chip, health pulse, Gmail, Flow, and clock).
- **Mission-Control Upgrades (Stage 2)**:
  - `Approvals.tsx`: Added visual state-machine stepper pill (`Pending → Approved → Queued → Executing → Completed / Handoff`), `RadialScoreGauge` fit scores, click-to-zoom Playwright Screenshot Lightbox modal, auto-scrolling monospace SSE log stream, and `ToastStack` feedback while preserving every safety gate (`DRY_RUN`/`LIVE`, `Edit & Approve`, `Reject & Teach`, Resume PDF toggle, `SKILL.md` Unified Diff viewer).
  - `JarvisVoiceBar.tsx`: Integrated reactive `JarvisOrb` sharing the single `MediaStream` alongside `VoiceControls.tsx` (untouched).
  - `PrepDossiers.tsx`: Added scoped `layoutId` `Tabs`, expandable Q&A accordions, interactive checkable **48h Checklist** with completion `ProgressBar`, and `ToastStack`.
  - `ResearchRadar.tsx`: Added `SpotlightCard` morning briefing hero, `RadialScoreGauge` preprint scores, and `ToastStack`.
  - `Overview.tsx`: Added `SpotlightCard` + `AnimatedNumber` KPI strip while keeping `IntelligenceCore.tsx` intact.
- **Code-Splitting (Stage 3, `frontend/src/App.tsx`)**: Converted all 23 page imports to `React.lazy` + `<Suspense>` with a non-jumping `RouteSkeleton` fallback inside `<PageTransition>`.
- **Verification**: Strictly frontend + `PROGRESS.md` edits (zero backend changes); `npm run build` (`tsc -b && vite build`) passed in **799ms** with **0 TypeScript errors and 0 Vite chunk/build warnings** (main chunk `462.44 kB`, all pages split into `6–54 kB` chunks); `npm run lint` (`oxlint`) → **0 errors** (55 pre-existing warnings); safety-control audit confirmed 100% preserved.