# AEVRIT — Autonomous Evolving Verifiable Reasoning and Intelligence Technology

**Intelligence That Evolves.** — *Remember. Reason. Act. Evolve.*

AEVRIT is a production-oriented, personalized, locally running, self-improving autonomous AI assistant powered by the official [Nous Research Hermes Agent](https://github.com/NousResearch/hermes-agent).

## Quick start

```powershell
# 1. Python environment (Python 3.12)
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -e .

# 2. Configure environment
Copy-Item .env.example .env
# Edit .env — point GMAIL_CLIENT_SECRET_FILE at your OAuth client JSON

# 3. Authorize Gmail (one-time, Google Testing mode re-auth anytime)
.\.venv\Scripts\python.exe scripts\gmail_authorize.py

# 4. Run backend (loopback only)
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# 5. Run Studio (separate terminal)
cd frontend; npm install; npm run dev   # http://localhost:5173
```

End-to-end agent demo through Hermes:

```powershell
& "$env:LOCALAPPDATA\hermes\bin\hermes.exe" --cli -m gemini-3.5-flash-lite -z "Check Gmail status, summarize inbox, draft a test email, request approval"
```

## Modules

| Module | Responsibility |
|---|---|
| Aevrit Core | Central Hermes-powered agent runtime |
| Aevrit Studio | Personal AI dashboard (React 19 + TS + Vite + Tailwind 4) |
| Aevrit Memory | Persistent personal knowledge (SQLite) |
| Aevrit Cortex | Learning and reusable skills |
| Aevrit Career | Career intelligence and opportunity discovery |
| Aevrit Mail | Intelligent email management (Gmail, highest priority) |
| Aevrit Flow | Automation and scheduling (7 workflows, durable history) |
| Aevrit Connect | Social and communication companion workflows |
| Aevrit Vault | Credentials and privacy controls |
| Aevrit Insight | Analytics and productivity intelligence |

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q   # 56 passed, 5 skipped
cd frontend; npm run build                      # clean production build
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Integration Status](docs/INTEGRATION_STATUS.md)
- [Acceptance Criteria](ACCEPTANCE_CRITERIA.md)

## Security notes

- Backend binds loopback (`127.0.0.1`) only; CORS pinned to the Studio origin.
- All external sends/posts are approval-gated: the agent can only **request approval and create Gmail drafts**; **real sends are disabled by default** (`SENDS_ENABLED=False`). Human sends from Gmail UI.
- **Privacy enforced at tool boundary**: `backend/core/privacy.py` middleware classifies MCP tools by sensitivity; when `AEVRIT_ALLOW_CLOUD_PROCESSING=False`, private Gmail content (bodies, attachments) is blocked from reaching cloud providers and replaced with synthetic fixtures.
- Documents are generated from verified profile facts only (A14 no-fabrication guard).
- Secrets live in `.env` / `secrets/` (gitignored); OAuth token file is ACL-hardened.
- **Human approval boundary**: cookie-based session is spoofable by local scripts; `SENDS_ENABLED=False` provides defense-in-depth. No automated sending path exists.

## License

MIT License — see LICENSE file for details.

## Upstream attribution

Built on [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous Research. AEVRIT does not fork or modify Hermes core; it extends the agent via MCP servers, skills and configuration.
