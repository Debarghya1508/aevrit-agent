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
| Aevrit Connect | `backend/integrations/` | Companion-mode helpers for WhatsApp/LinkedIn/Instagram |
| Aevrit Vault | secrets/ + ACL | OS-protected credential storage; loopback-only binding |
| Aevrit Insight | Studio Overview | Productivity analytics from JobRun and mail stats |

## Key invariants

1. **Approval gate (draft-only workflow)**: the model or Studio can only *request* an external action. A human reviews the full payload in the Approval Centre; the agent creates Gmail drafts — **real sends are disabled by default** (`SENDS_ENABLED=False`). Draft creation is one-time and hash-bound; replay is rejected. No automated sending path exists.
2. **Privacy middleware at tool boundary**: `backend/core/privacy.py` intercepts MCP tool results before they reach Hermes. Tools classified by sensitivity (`PUBLIC`/`PRIVATE`/`RESTRICTED`); when `AEVRIT_ALLOW_CLOUD_PROCESSING=False` (default), private/restricted data is blocked or replaced with synthetic fixtures. Cloud provider never receives private Gmail content.
3. **A14 no-fabrication**: resume/cover-letter generation reads only `verified_profile()`. Attempting to overwrite a verified fact with inferred data is rejected and unit-tested.
4. **Loopback-only**: backend binds `127.0.0.1`; CORS pinned to the Studio origin; no cloud processing without explicit consent.
5. **Companion mode for social**: WhatsApp/LinkedIn/Instagram helpers draft and prepare; they never post autonomously (platform ToS + E2E encryption).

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

The shared shell exposes the current workspace as a presentation-only data attribute for scoped visual styling. Voice styling reflects existing runtime state; no service contracts changed.
