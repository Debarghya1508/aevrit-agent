# Project Progress - AEVRIT

## Current Status: Phase 3 - Full Integration ✅ (deadline Dec 19 on track)

### Completed Milestones
- [x] **Phase 0 — Environment**: Windows 11, 16GB RAM, RTX 3050, Python 3.12, Node v26.15, Git, Hermes Agent v1.0.5 (stable e84079c39520) installed and qualified
- [x] **Model provider**: Google AI Studio (Gemini) validated; `gemini-3.5-flash-lite` default in Hermes; direct API verified
- [x] **Repository**: `aevrit-agent/` with backend/, mcp_servers/, frontend/, templates/, tests/, docs/, scripts/
- [x] **Phase 1 — Gmail OAuth**: genuine Google Cloud project (client 940385331008), desktop flow, consent completed as `rik.deb1508@gmail.com`, token stored with per-user `icacls` ACLs, auto-refresh
- [x] **Gmail MCP**: 13 tools via `mcp_servers/gmail_tools/server.py` (official `mcp` SDK, Windows-safe stdio); registered in Hermes as `aevrit-gmail` (all 13 enabled)
- [x] **Phase 2 — Career intelligence**: Gmail discovery (2 query families, 30d window), deterministic dedup (canonical URL → normalized co+title+ISO-week), explainable 6-component ranking, eligibility guard (unknown stays unknown), application pipeline + kanban, due follow-ups
- [x] **Documents**: tailored resume (.docx via python-docx) + cover letter from **verified facts only**; keyword extraction deterministic; provenance recorded per section; version history in DB
- [x] **Profile/Memory**: fact store with provenance; resume import → unverified; A14 downgrade guard proven (inferred overwrite of verified fact rejected); Memory Explorer UI
- [x] **Aevrit Flow**: APScheduler + durable JobRun history; 7 default automations registered (email check 30m, discovery 3h, briefings 08:00/12:00/18:00/21:00, weekly Sun 10:00); toggle + run-now APIs
- [x] **Approval Centre (Vault)**: hash-bound, one-time, human-only approval; **E2E proven** — unapproved execute blocked, approved execute sent real Gmail message (`1a28130a281b8c4b`), replay blocked
- [x] **Aevrit Studio**: React 19 + TS + Vite + Tailwind 4 + Lucide; 7 pages (Overview, Mail, Career, Approvals-in-Mail, Memory Explorer, Flow, Connect); clean production build
- [x] **Backend API**: 33 FastAPI routes on loopback :8000; CORS pinned to Studio origin
- [x] **Companion integrations**: WhatsApp/LinkedIn/Instagram clearly labeled companion-mode in Studio Connect page (ToS-respecting)

### Bug fixes this session
- Windows asyncio stdio incompatibility → rewrote MCP server on official `mcp` SDK (`MCPServer.add_tool` with signature-derived schemas)
- SQLite naive vs aware datetime comparison in approvals (`_aware()` helper)
- Payload-hash mismatch when optional `thread_id` present → `None` values normalized out of canonical hash
- `python-docx` import name (`docx`, not `python_docx`); missing `datetime` import in resume generator

### Verification evidence
- Gmail: 20,930 messages reachable; inbox classifier detected 2 recruiter emails in top 20
- Discovery pipeline: added manual opportunity → ranked [0.43] with reasons/concerns; re-add → `duplicate: true`
- Resume: generated `resume_opp1_v*.docx` from 4 verified skills + name/email
- Approval lifecycle: 4-step E2E pass (see `aevrit-agent/INTEGRATION_STATUS.md`)

### Remaining (before Dec 19)
1. Git initial commit + GitHub push (`aevrit-agent`)
2. Hermes end-to-end agent demo run (`--cli` with gmail tools)
3. docs/ARCHITECTURE.md + ACCEPTANCE_CRITERIA.md final pass
4. Optional: Ollama local model check (RTX 3050 6GB — likely limited to small models)

### Next Steps
1. Commit everything with descriptive messages
2. Run one full Hermes-powered demo (Gmail status → summarize → draft → approval request)
3. Final acceptance review against the internship spec
