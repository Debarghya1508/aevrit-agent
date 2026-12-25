# AEVRIT — Architecture

> The deterministic brief bounds concurrent source reads and does not expose Approval Centre records through agent chat.

> Calendar draft controls reflect the existing server-provided write gate and remain disabled when it is unavailable or off.

> Knowledge citations open the existing local document preview and move focus to it.

> Gmail batch retrieval uses its discovery-provided endpoint and labels partially retrieved message lists.

> A duplicate desktop launch asks Windows to restore the existing AEVRIT window instead of silently exiting.

> The desktop launcher preserves existing icon files and creates only missing assets.

> NEXUS Knowledge search has a local lexical Studio/PRIME/Mission slice; single-worker and same-user trust limits are documented in [qualification](../AEVRIT_NEXUS_KNOWLEDGE_QUALIFICATION.md).

> NEXUS includes a fixed bundled MCP reference echo with one-shot stdio access. General tool/plugin orchestration remains incomplete; see [NEXUS qualification](../AEVRIT_NEXUS_FINAL_QUALIFICATION.md).

> NEXUS now persists enable/disable state for its two public built-ins and offers a narrow PRIME calculator/time routine. It is not a general authenticated tool execution boundary.

> NEXUS initial catalog and its limitations are described in [NEXUS architecture](NEXUS_ARCHITECTURE.md). It is not yet a unified agent execution gateway.

> Desktop integration checkpoint: tray initialization ordering was corrected; Sentinel's tested context registry remains disconnected from agent and UI transports. Native capture and desktop actions remain unqualified.

> SENTINEL foundation is disconnected and unqualified for live use; see [SENTINEL architecture](SENTINEL_ARCHITECTURE.md) and [desktop permissions](DESKTOP_PERMISSIONS.md).

> Stabilization note: the separate internship-search endpoint reports unavailable until a genuine provider exists. Existing Gmail, public-feed and manual discovery remain separate. Explicit `synthetic_fixture` records remain inspectable by source but are excluded from ordinary discovery, ranking and automatic follow-up drafts. The loopback OAuth listener terminates on the first callback or timeout. Package metadata and default runtime version identify the existing v3.5.1 operational checkpoint; see the Codex stabilization report for verification limits.

**Remember. Reason. Act. Evolve.**

## System overview

AEVRIT is a modular monolith: one Python process (FastAPI) hosts all backend modules, the official Hermes Agent provides the autonomous reasoning runtime, and a React SPA (Aevrit Studio) provides the human control surface. All communication stays on loopback.

```mermaid
flowchart LR
    subgraph User["Human (loopback only)"]
        S["Aevrit Studio\nReact 19 + Vite"]
    end
    subgraph Backend["FastAPI monolith (127.0.0.1:8000)"]
        API["API layer (33 routes)"]
        APP["Approvals service"]
        MAIL["Aevrit Mail"]
        CAR["Aevrit Career"]
        DOC["Documents"]
        FLOW["Aevrit Flow"]
        MEM["Aevrit Memory"]
    end
    subgraph Runtime["Agent runtime"]
        H["Hermes Agent"]
        MCP["aevrit-gmail MCP server\n(13 tools)"]
    end
    DB[("SQLite\n+ SQLAlchemy")]
    G["Gmail API\n(OAuth 2.0)"]

    S -->|HTTP + SSE| API
    H --> MCP
    MCP --> MAIL
    API --> APP
    API --> CAR
    API --> DOC
    API --> FLOW
    API --> MEM
    MAIL --> G
    CAR --> G
    APP --> DB
    FLOW --> DB
    MEM --> DB
```

## Modules

| Module | Location | Responsibility |
|---|---|---|
| Aevrit Core | `backend/core/` | Hermes client, agent service, configuration (pydantic-settings, env-driven) |
| Aevrit Mail | `backend/integrations/gmail/` | OAuth 2.0 (PKCE, offline), classification, deadline extraction, 13 MCP tools |
| Aevrit Career | `backend/career/` | Discovery, 6-component explainable ranking, eligibility, verified profile, kanban + follow-ups |
| Aevrit Studio | `frontend/` | React 19 + TypeScript + Vite + Tailwind 4; 7 pages; SSE live updates |
| Aevrit Memory | `backend/memory/` | Persistent personal knowledge in SQLite |
| Aevrit Cortex | skills + profile | Reusable skills and verified-facts profile (A14 guard) |
| Aevrit Flow | `backend/automation/` | APScheduler + 7 deterministic workflows + durable `JobRun` history |
| Aevrit Connect | `backend/integrations/` | LinkedIn profile connection and local companion drafts |
| Aevrit Vault | secrets/ + ACL | OS-protected credential storage; loopback-only binding |
| Aevrit Insight | Studio Overview | Productivity analytics from JobRun and mail stats |

## Key invariants

1. **Approval gate (draft-only workflow)**: the model or Studio can only *request* an external action. A human reviews the full payload in the Approval Centre; the agent creates Gmail drafts — **real sends are disabled by default** (`SENDS_ENABLED=False`). Draft creation is one-time and hash-bound; replay is rejected. No automated sending path exists.
2. **Privacy middleware at tool boundary**: `backend/core/privacy.py` intercepts MCP tool results before they reach Hermes. Tools classified by sensitivity (`PUBLIC`/`PRIVATE`/`RESTRICTED`); when `AEVRIT_ALLOW_CLOUD_PROCESSING=False` (default), private/restricted data is blocked or replaced with synthetic fixtures. Cloud provider never receives private Gmail content.
3. **A14 no-fabrication**: resume/cover-letter generation reads only `verified_profile()`. Attempting to overwrite a verified fact with inferred data is rejected and unit-tested.
4. **Loopback-only**: backend binds `127.0.0.1`; CORS pinned to the Studio origin; no cloud processing without explicit consent.
5. **Companion mode for social**: LinkedIn helpers draft and prepare; they do not publish autonomously. WhatsApp and Instagram are retired.

## Hermes integration model

- Hermes is used **as installed** (upstream binary), never forked.
- AEVRIT extends it through an MCP server (`mcp_servers/gmail_tools/server.py`) built on the official `mcp` Python SDK. Raw asyncio stdio was abandoned due to a Windows asyncio stdio incompatibility; the SDK's `MCPServer.add_tool` path is used instead.
- The Hermes config entry `aevrit-gmail` pins `cwd` to the repo root so `python -m mcp_servers...` resolves imports.
- Cron/scheduling uses Aevrit Flow (APScheduler inside the FastAPI lifespan) with durable history, complementing Hermes' own scheduling.

## Data model (SQLite)

Core tables: gmail tokens, approvals (with payload hash + one-time consume), opportunities, applications (kanban), follow-ups, verified profile facts, JobRun history, memory items. All timestamps stored UTC; a `_aware()` helper treats legacy naive rows as UTC.

## Security posture

- Secrets in `secrets/` and `.env` (gitignored); never logged.
- OAuth refresh token file ACL-hardened to the current user.
- External sends, drafts and posts always pass the Approval Centre.
- Google Testing mode: refresh tokens expire after 7 days; `scripts/gmail_authorize.py` re-authorizes in one step.

### OBSIDIAN desktop document versioning
The Windows launcher derives a cache-busting query parameter from the qualified frontend index SHA-256 digest. The WebView loads a unique document address after a bundle change while remaining on the same loopback origin and preserving settings and session storage.

### Internship deadline drafting
The scheduler registers the restored local deadline-draft workflow. A persistent opportunity marker prevents repeat creation after draft deletion. The workflow creates editable local drafts and does not write Google Calendar events.

### Calendar event approval
Calendar creation requests snapshot the draft for Approval Centre review. Execution requires an approved, account-bound record, checks the unchanged draft and current Calendar account, and uses a stable event identifier. The local browser session is not independent human authentication against same-user code.

### Nexus permitted Knowledge retrieval
The Nexus Knowledge dispatcher requests only public and private documents in lexical retrieval. Sensitivity filtering occurs before the FTS candidate cap, and the dispatcher continues to filter its output and record metadata only. Other retrieval callers retain their existing defaults.
# Sentinel and Nexus coordination follow-up

WhatsApp is retired from active routes, the brief, communication overview and Connect workspace. Its historical database tables, drafts and credential files are retained. A disabled or shared send flag cannot reactivate its retired HTTP routes.

Sentinel browser state expires ten minutes after an image or text first enters an otherwise empty workspace; local analysis results are invalidated when the source changes. Explicitly saved Knowledge and sent chat messages have independent persistence. The browser session is not authenticated proof of human presence.

Nexus fixed-tool admission and state changes use short SQLite `BEGIN IMMEDIATE` transactions on the shared database. A disable blocks later admissions, but does not cancel previously admitted work. Separate databases, code with the same user's privileges, and existing paths outside Nexus are not governed by this mechanism.

Nexus Studio can also read a bounded selection of existing Career opportunity fields using the local Career service. This omits notes and descriptions, filters demo-labelled records, and makes no discovery, write or model request. It inherits the same loopback trust assumptions as the existing Studio Knowledge route.

Forge can compile `search knowledge for …` into a saved, single-step manual workflow. The run endpoint accepts a workflow ID, validates its stored specification, and invokes a fixed Forge wrapper using the existing Knowledge agent permission and Nexus admission checks. The returned local excerpts are untrusted; activity omits queries and results. This is not authenticated agent identity, not a general workflow executor and not scheduled. Nexus Knowledge workflows are rejected by the existing scheduler bridge, which otherwise maps Forge scheduling to a daily briefing.

The Approval Centre deduplicates pending requests within an account and claims the specific approval ID on the API execution path. Provider exceptions after execution begins are recorded as `outcome_unknown` and matching API retries are blocked. WhatsApp and LinkedIn write routes remain unavailable until the Approval Centre paths are qualified; a cookie or same-user process is not an independent proof of human presence. Running processes must be restarted before these source changes take effect.


### Local Voice interaction

Agent Workspace captures bounded audio only after explicit user initiation, passes in-memory WAV to local Windows System.Speech recognition, and places the resulting text in the editable agent input. Optional speech synthesis also uses Windows System.Speech and returns an in-memory WAV. Agent requests follow the existing selected model routing; voice itself does not establish identity or authorize external actions. See AEVRIT_CORE_VOICE_QUALIFICATION.md for the qualified scope and limitations.

### Local recognition accuracy

When the separately installed local Faster Whisper small.en model and isolated runtime are present, voice transcription runs in a bounded local subprocess with in-memory audio; otherwise it uses the existing Windows recognizer. The subprocess uses local model files and does not download models during transcription. See AEVRIT_VOICE_ACCURACY_REPORT.md.

### Voice Studio presentation

Agent Workspace can expand a status-aware voice panel around the existing push-to-talk controls. The display derives its state from the actual recording, transcription, playback and agent-processing states; it does not enable background listening.

### Spoken replies and Voice status

Voice Studio can optionally speak new agent responses through the local Windows synthesizer. The status endpoint reports the configured recognition engine without claiming that it has been exercised. Silence detection avoids handing near-zero PCM to the recognizer; calendar/schedule requests use the existing read-only brief when they match a narrow set of phrases. See AEVRIT_VOICE_ASSISTANT_QUALIFICATION.md.

### Voice automation candidate

The current candidate can submit transcribed speech and speak replies by default, and maps exact phrases to existing workspace navigation. It also contains an end-of-speech pause detector; this final variant awaits live qualification. Voice input is not authentication or external-action approval.

### Voice automation release

The default voice interaction can end an utterance after silence, submit the result through the existing agent path, and play replies. Exact spoken workspace shortcuts use a fixed mapping. The user can disable each automatic behavior. No voice identity or wake-word boundary is implied.

Voice conversation is explicitly started in the client and releases microphone capture before speech playback. It resumes after playback while active, and stops when the view is hidden. This is not a human identity or external-action approval boundary.
Exact stop phrases are handled locally after transcription; the optional Hey AEVRIT prefix is parsed only while the microphone is already active and is not a wake-word detector.

Desktop browser assistance uses a limited pywebview bridge, accepts only LinkedIn or bounded Google search, and expires after five minutes. Search terms go to Google. Stop blocks future dispatch; an already handed-off browser request cannot be recalled. The bridge is not a human identity boundary and cannot defend against arbitrary code running with the same user privileges.

The native assistance allowlist also contains Windows Calculator and Notepad, launched as fixed executables without a shell; arbitrary programs and arguments are rejected. Wake-phrase experimentation is not installed.

Explicit Agent Workspace Knowledge search requests route to the PRIME Nexus local lexical dispatcher before model selection. Results are bounded untrusted excerpts with document references, stored in the existing chat history; no document text is included in Nexus activity metadata.

Explicit recent internship email requests use Gmail's bounded metadata search before general briefing or model routing; source subjects and senders are untrusted, and only validated Gmail thread links are rendered.

- Desktop assistance now offers a user-selected Windows file or folder chooser, with cancellation, session expiry, restricted file types and metadata-only activity. Native picker and cancellation were checked with synthetic items in an isolated desktop; spoken selection has automated coverage but awaits a real microphone check. Wake phrase work is deferred.


- Voice Studio now presents a larger live-state core with direct conversation controls. Microphone device disconnection stops capture and reports the problem. OpenUltron-style unrestricted Pilot and voice identity remain unimplemented; wake phrase remains deferred.


- Desktop assistance can summarize a user-selected UTF-8 text or Markdown file (up to 20 KB) with loopback Ollama; summaries are temporary, and activity records contain no file text. This is a scoped action, not general desktop Pilot. The same-user desktop bridge is not an independent identity boundary. General observation, interaction and consequential-action review remain outstanding.


- Scoped Browser Pilot searches Bing in a separate temporary Edge profile and summarizes results with local Ollama. Arbitrary navigation and consequential browser actions remain blocked; see docs/BROWSER_PILOT_SCOPED_REPORT.md for evidence and limits.


Browser Pilot extracts bounded Bing result titles and snippets for local summarization; it reports missing snippets and displays selected evidence. It does not verify or follow result links.

The shared shell exposes the current workspace as a presentation-only data attribute for scoped visual styling. Voice styling reflects existing runtime state; no service contracts changed.

LinkedIn post requests snapshot text, audience and member identity into a local approval record. Provider execution checks the executing approval and current member; local review sessions do not prove human identity against same-user processes.

Agent missions filter explicitly demo-labelled opportunities, keep draft suggestions separate from created drafts, and report partial failures. When cloud processing is disabled, optional PRIME synthesis uses local Ollama or reports it unavailable.
