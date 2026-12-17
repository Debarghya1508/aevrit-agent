# Project Progress - AEVRIT

## Current Status: Submission Complete ✅ (Dec 17 — ahead of Dec 19 deadline)

Repo: https://github.com/Debarghya1508/aevrit-agent (public, `main`, 6 commits)

### Completed Milestones
- [x] **Phase 0 — Environment**: Windows 11, 16GB RAM, RTX 3050, Python 3.12, Node v26.15, Git, Hermes Agent v1.0.5 (stable e84079c39520) installed and qualified
- [x] **Model provider**: Google AI Studio (Gemini) validated; `gemini-3.5-flash-lite` default in Hermes; direct API verified
- [x] **Repository**: `aevrit-agent/` with backend/, mcp_servers/, frontend/, templates/, tests/, docs/, scripts/
- [x] **Phase 1 — Gmail OAuth**: genuine Google Cloud project (client 940385331008), desktop flow with PKCE, consent completed as `rik.deb1508@gmail.com`, token stored with per-user `icacls` ACLs, auto-refresh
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
