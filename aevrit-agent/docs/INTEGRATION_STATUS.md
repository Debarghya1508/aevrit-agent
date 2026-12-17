# AEVRIT — Integration Status

**Last verified:** 2026-12-17 (local time ~04:30 IST)
**Deadline:** Saturday night, December 19, 2026 — ✅ on track

## Module status

| Module | Status | Evidence |
|---|---|---|
| Aevrit Core (Hermes runtime) | ✅ LIVE | Hermes v1.0.5 at `C:\Users\rikde\AppData\Local\hermes`; provider `gemini` / `gemini-3.5-flash-lite`; `--cli` headless mode verified |
| Aevrit Mail (Gmail) | ✅ LIVE | OAuth as `rik.deb1508@gmail.com`; 20,930 messages; token ACL-hardened (`icacls` per-user only); 13 MCP tools registered in Hermes (`aevrit-gmail`) |
| Aevrit Career | ✅ LIVE | Gmail discovery with deterministic dedup; explainable ranking (6-component weights); application pipeline + kanban; manual add API |
| Document generation | ✅ LIVE | Tailored resume (.docx) + cover letter from **verified facts only**; A14 downgrade guard proven (inferred overwrite rejected) |
| Aevrit Studio (frontend) | ✅ BUILT | React 19 + TypeScript + Vite + Tailwind 4; 7 pages; production build passes (`npm run build` clean); proxies to loopback :8000 |
| Aevrit Flow (scheduler) | ✅ LIVE | APScheduler, 7 default jobs registered + durable `JobRun` history; manual run + toggle endpoints working |
| Aevrit Vault (approvals) | ✅ PROVEN | Full lifecycle E2E: request → unapproved-execute BLOCKED → approve → execute (real Gmail send `1a28130a281b8c4b`) → replay BLOCKED |
| Aevrit Connect (WhatsApp/LinkedIn/Instagram) | ✅ COMPANION | Clearly-labeled companion mode in Studio; no ToS-violating automation |
| Aevrit Memory (profile facts) | ✅ LIVE | Memory Explorer page; resume import → unverified → user confirms; verified profile drives ranking + documents |
| Aevrit Insight | ✅ LIVE | Deterministic daily/weekly summaries via Flow workflows; ActivityLog persisted |

## API surface (33 routes, loopback-only :8000)

- `/api/health`, `/api/integrations`
- `/api/gmail/*` — auth start/status/revoke, messages, summary, deadlines, drafts
- `/api/approvals*` — request, list, decide, execute (idempotent, hash-bound)
- `/api/career/*` — discover, opportunities (ranked), applications, kanban, followups
- `/api/profile/*` — facts CRUD, verified profile, resume import
- `/api/documents/*` — resume, cover-letter, list
- `/api/flow/*` — jobs, runs, toggle, run-now

## Security invariants verified

1. **Approval gate**: model/Studio can only *request* approval; only a human decision path approves; execution requires status=approved + matching payload hash; one-time execution enforced (replay → 409).
2. **Payload-hash binding**: canonical JSON sha256; `None` fields normalized so optional keys can't split hashes.
3. **A14 no-fabrication**: document generators read `verified_profile()` only; an inferred overwrite of a verified fact is rejected (`rejected_unverified_overwrite: true`).
4. **A12 dedup**: canonical URL dominates; else normalized company+title+ISO-week. Re-adding the same listing returned `duplicate: true`.
5. **A13 unknown eligibility**: never silently confirmed; surfaces as a ranking concern ("Eligibility not confirmed from listing").
6. **Loopback-only**: backend binds 127.0.0.1; CORS pinned to the Studio origin; token file per-user ACL.

## Known limitations (honest disclosure)

- **Gmail refresh token lifetime**: app is in Google *Testing* mode → tokens for restricted scopes expire after 7 days (Google policy). Re-auth flow is built (`/api/gmail/auth/start`); AEVRIT detects `invalid_grant` and prompts.
- **`hermes mcp test` probe timeout** — RESOLVED: root cause was cwd-dependence (`python -m mcp_servers...` needs repo root). Fixed by adding `cwd:` to the Hermes MCP server config. **Agent E2E now proven**: Hermes `--cli` session called `gmail_connection_status` and reported "Connected as rik.deb1508@gmail.com. Total messages: 20,931".
- **WhatsApp/LinkedIn/Instagram**: companion-only by design (platform ToS + E2E encryption). Documented in Studio's Connect page.
- **Antigravity sandbox note**: `AGY_ACCOUNT` sandboxing is for plugin CLIs; AEVRIT itself needs no marketplace accounts.

## Reproduce / demo

```powershell
# Backend (loopback :8000)
cd C:\Users\rikde\Desktop\AEVRIT Agent\aevrit-agent
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# Studio (loopback :5173, proxies /api -> :8000)
cd frontend
$env:Path = "C:\Program Files\nodejs;$env:Path"
npm run dev
```
