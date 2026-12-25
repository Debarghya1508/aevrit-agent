# AEVRIT Codex handover audit

## Baseline and scope

Initial HEAD: `8c1d95c548ab4fed9c45feb5e9f2a9d1570a32d2` on `main`, matching locally recorded `origin/main`; no remote fetch was performed. Latest release tag: `v3.5.0` (`eb2c89d`), followed by commits described as v3.5.1 operational fixes. Python and frontend package metadata and one diagnostics response still declare 3.5.0. The v3.5.1 label is therefore not consistently reflected in product metadata.

Created checkpoint branch `checkpoint/codex-handover-8c1d95c` and development branch `codex/handover-audit`. The checkpoint preserves committed history only: pre-existing uncommitted and ignored files remain in place and require separate preservation. Existing branches also include `backup/main-v2.1-pre-merge`, `checkpoint/pre-obsidian`, `checkpoint/pre-v2`, `fix/v3.3-system-maturity`, `hardening/v3.2.2`, and `v3/cognitive-intelligence`.

## Architecture and existing functionality

The project under `aevrit-agent/` is a FastAPI modular monolith (`backend/main.py` and domain packages) with React/TypeScript/Vite OBSIDIAN Studio, SQLAlchemy/SQLite, a Windows desktop launcher, and MCP servers connected to an external Hermes installation. SQLite uses additive initialization/migrations. Source and tests establish implementation of these areas; prior live reports are historical evidence, not proof of current connectivity:

| Capability | Source evidence |
| --- | --- |
| Hermes and Ollama | `backend/core/`, `backend/routing/` |
| Gmail, Calendar, LinkedIn, WhatsApp | `backend/integrations/`, API routes, Studio Mail and Connect |
| Cognitive planning, specialists, Mission Board | `backend/cognition/`, `agents/`, `tasks/`, Studio Mission Board |
| Knowledge, RAG, persistent memory, governed skills | `backend/knowledge/`, `memory/`, `skills/`, corresponding Studio pages |
| Background automation, Workflow Forge, Deep Research, Unified Communication | `backend/automation/`, `forge/`, `research/`, `comm/`, Studio pages |
| Desktop, approval, privacy and security | `desktop/`, launcher scripts, `backend/approvals/`, `security/`, `vault/` |

NEXUS already identifies a seven-specialist agent registry with tool, memory and budget policies; that does not establish a complete general plugin ecosystem. Searches found no dedicated SENTINEL or VOICE implementation. Define their requirements and compare existing monitoring and integration capabilities before building. VISION, DEVELOPER and the mobile companion remain deferred. Instagram is removed from active integration scope; historical documents and defensive references remain and must not cause its restoration.

`docs/ARCHITECTURE.md`, `docs/CAPABILITY_MATRIX.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/SECURITY_QUALIFICATION.md`, README, roadmaps, progress and recent qualification reports were reviewed against source and history. Earlier documents contain outdated page counts, Instagram references and integration statuses. The v3.5.1 report claims prior live WhatsApp, provider and workflow qualification; no such live checks were repeated here. Security qualification explicitly notes same-machine session approval is not an out-of-band human factor.

## Pre-existing uncommitted changes

- `backend/career/applications.py`: synthetic internship search and changed response serialization.
- `scripts/oauth_callback_listener.py`: changed listener threading and interface.
- Untracked `desktop/assets/aevrit.ico`, `desktop/assets/aevrit.png`, `linkedin_callback_server.py`.

These changes were not reset, staged or committed by this audit. The committed internship route calls a function present in the uncommitted career file, so clean HEAD alone does not represent the current working tree.

## Baseline verification

- Isolated `pytest tests -q -p no:cacheprovider`: **181 passed, 2 failed, 2 deselected, 25 warnings**. A temporary source copy without `.env`, production data or secrets was used; `tests/conftest.py` redirects database, tokens, documents, skills and Hermes home. Live Hermes tests are deselected by existing configuration.
- `test_startup_registry_toggle_and_restore` failed because Windows registry access was denied. `test_shortcut_install_and_backend_readiness` attempted to write a real desktop shortcut and failed under sandbox restrictions. These are environment/isolation failures, not proof the desktop application is broken. Do not rerun unrestricted against real startup settings or the user's shortcut.
- `npm run build -- --outDir <temporary directory>` passed without replacing production `dist`. `npm run lint` passed with existing React/hook warnings. Build success does not verify UI interactions.
- Current live UI, provider connections, real inference, webhooks, desktop startup and external actions were not exercised. Automated tests use isolated or mocked paths; their results must not be represented as current live evidence.

## Confirmed defects and risks

1. The uncommitted internship discovery function returns hard-coded sample employers and URLs; `POST /api/career/internships/discover` describes Google discovery and provides no synthetic marker. `location` and `remote_only` do not filter those examples. This can present fabricated opportunities as real. Preserve user changes while designing a narrow fix and regression coverage.
2. `create_or_update` retains a stored follow-up when the argument is omitted, but the uncommitted response expression invokes `follow_up_at.isoformat()` when only the stored value is present, raising `AttributeError`. Cover with an isolated regression before fixing.
3. Desktop tests access actual HKCU startup settings and a fixed desktop shortcut. The sandbox blocked operations here; tests need synthetic OS fixtures before unrestricted execution.
4. In the modified OAuth listener, a callback does not set the worker's local `done` event, so the blocking listener can wait until timeout despite receiving the callback. Reproduce using a synthetic loopback callback and review shutdown, resource cleanup and interface compatibility.
5. Version and historical documentation drift can mislead future qualification; this alone is not proof of a runtime failure.

## Proposed sequence and regression risks

1. Preserve and review existing user changes. Add isolated regression coverage for career and OAuth findings and isolate desktop test effects. Verify affected paths, the safe regression suite, frontend build and UI using a synthetic backend.
2. Scope SENTINEL against existing notifications, Flow, approvals, privacy and audit mechanisms; implement only identified gaps.
3. Extend NEXUS from the existing specialist registry with explicit plugin trust boundaries, tool permissions, versioning and approval enforcement.
4. Scope VOICE around explicit microphone consent, local-first processing and visible state; use synthetic audio fixtures and do not introduce unauthorized cloud transmission.
5. For every phase run targeted and integration tests, safe regressions, build and actual UI checks; document limitations and distinguish mocks from live evidence. Update progress, roadmap and architecture and commit selected verified files on the development branch. Never merge unqualified work to main.

Changes to shared API contracts, scheduler startup, OAuth callbacks, privacy routing, SQLite migrations, approval gates or OBSIDIAN styling have broad regression risk. Existing reports include historical measurements and live states that may no longer apply.

## Data preservation

Never delete, reset or replace production databases, credentials, Hermes sessions, indexes, generated files, conversation history, schedules, learned skills or preferences. Use isolated databases and source copies without `.env` or secrets, synthetic fixtures, isolated OS resources and temporary build output. Review staged files explicitly; do not indiscriminately stage user work. Keep external sends, posts, calendar writes and public exposure behind existing approval and security controls. Before a real migration use a verified private backup and backward-compatible plan.
