# AEVRIT — Acceptance Criteria Evidence

**Intelligence That Evolves.**

This document maps each acceptance criterion to concrete evidence in the repository. Every claim is verifiable by running the referenced command.

## 1. Local execution

| Criterion | Evidence |
|---|---|
| Runs locally, zero hosting cost | Backend on `127.0.0.1:8000` (loopback only), frontend Vite dev server on `:5173`. No cloud deployment. |
| Restart recovery | Backend lifespan (`backend/main.py`) starts Aevrit Flow scheduler; durable `JobRun` history in SQLite survives restarts. |
| Missed-task handling | Aevrit Flow (`backend/automation/scheduler.py`) records each run with status; missed windows visible in Studio Flow page. |
| Privacy-first persistence | SQLite DB + tokens under `data/` and `secrets/` (gitignored). Token file ACL-hardened to current user. |

## 2. Gmail integration (highest priority)

| Criterion | Evidence |
|---|---|
| Genuine Google Cloud project + OAuth | Client ID `940385331008-...googleusercontent.com`, OAuth desktop flow with PKCE (`S256`), `access_type=offline`, `prompt=consent`. |
| Authorized account | `rik.deb1508@gmail.com` — 20,931 messages, 19,135 threads, scopes `readonly, send`. |
| Retrieve, analyze, draft, send | 13 MCP tools in `mcp_servers/gmail_tools/server.py`; classification and deadline extraction in `backend/integrations/gmail/service.py`. |
| MCP server registered in Hermes | `aevrit-gmail` entry in Hermes config with `cwd` pinned to repo root. Verified: `hermes --cli` calls `gmail_connection_status` successfully. |
| Re-authorization path | `scripts/gmail_authorize.py` (documented 7-day Google Testing mode token expiry). |

## 3. Approval-gated external actions

| Criterion | Evidence |
|---|---|
| Model/Studio can only *request* | `backend/approvals/service.py` — `request_approval()` creates pending record; nothing sends until human approves. |
| Human decides | Approval Centre in Studio; Hermes demo produced pending request `bb53442eb8f74835a76d68f3839dc943`. |
| One-time execution | E2E verified: unapproved send blocked → approved → real send `1a28130a281b8c4b` → replay blocked. |
| Hash-bound payload | `payload_hash()` drops `None` values; stale pendings expired before dedup. |

## 4. Career intelligence

| Criterion | Evidence |
|---|---|
| Discovery | `backend/career/discovery.py` — Gmail-based discovery queries + manual add + dedup against existing applications. |
| Shortlisting | `backend/career/ranking.py` — 6-component explainable ranking (deadline, freshness, fit, sender type, keyword, confidence), reasons stored per opportunity. |
| Applications | `backend/career/applications.py` — kanban stages + follow-up tracking. |

## 5. No-fabrication document generation (A14)

| Criterion | Evidence |
|---|---|
| Verified facts only | `backend/career/profile.py` — `verified_profile()` is the single source for documents. |
| Guard proven | Inferred overwrite of a verified fact is rejected (unit-tested); resume/cover letter generated only from verified profile. |
| .docx output | `backend/documents/resume_generator.py`, `backend/documents/cover_letter_generator.py` (python-docx). |

## 6. Aevrit Flow (automation)

| Criterion | Evidence |
|---|---|
| 7 automations | `backend/automation/workflows.py` — inbox briefing, deadline reminders, opportunity discovery, follow-up prep, WhatsApp companion digest, memory consolidation, profile refresh. |
| Durable history | `backend/automation/scheduler.py` — APScheduler + `JobRun` rows per execution. |
| Restart recovery | Scheduler starts in FastAPI lifespan; history persists in SQLite. |

## 7. Aevrit Studio (dashboard)

| Criterion | Evidence |
|---|---|
| 7 pages | Overview, Mail, Career, Flow, Memory, Connect + Approval Centre. |
| Clean production build | `npm run build` passes with zero errors (React 19 + TS + Vite + Tailwind 4). |
| Gmail status badge | Live connection status in sidebar (`frontend/src/components/Layout.tsx`). |
| Real-time updates | Server-Sent Events from backend. |

## 8. Companion integrations (WhatsApp / LinkedIn / Instagram)

| Criterion | Evidence |
|---|---|
| Companion mode only | Platform ToS + E2E encryption prevent live automation; AEVRIT provides reply drafting, digest and content scheduling helpers. Clearly labelled Companion in Studio Connect page. |
| No fake live claims | `INTEGRATION_STATUS.md` explicitly separates live (Gmail) from companion (social). |

## 9. Testing

| Criterion | Evidence |
|---|---|
| 22/22 passing | `pytest tests -q` → `22 passed in 1.75s`. |
| Coverage areas | Approval lifecycle (10), Gmail auth (3), Gmail service classification/deadlines (6), security replay-block, A14 downgrade guard. |

## 10. External tools exploration

| Criterion | Evidence |
|---|---|
| Instinct / Wabi / browser automation / Playwright / MCP | Research findings and integration decisions documented in `INTEGRATION_STATUS.md`. Core functionality does not depend on undocumented or unavailable third-party capabilities. |

## 11. Hermes attribution

| Criterion | Evidence |
|---|---|
| Official Hermes Agent reused, not forked | Upstream: https://github.com/NousResearch/hermes-agent. Extension via MCP + skills only; no core modifications. |
| License notices preserved | See LICENSE and Upstream Attribution in README. |

## Reproduction commands

```powershell
# Tests
.\.venv\Scripts\python.exe -m pytest tests -q

# Backend
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# Frontend
cd frontend; npm run build

# Hermes end-to-end demo
& "$env:LOCALAPPDATA\hermes\bin\hermes.exe" --cli -m gemini-3.5-flash-lite -z "Check Gmail status, summarize inbox, draft a test email, request approval"
```
