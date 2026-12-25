# AEVRIT — Autonomous Evolving Verifiable Reasoning and Intelligence Technology

> NEXUS has an initial built-in catalog and an optional fixed one-shot MCP reference server; general orchestration is not yet qualified. See [NEXUS qualification](AEVRIT_NEXUS_FINAL_QUALIFICATION.md).

**Intelligence That Evolves.** — *Remember. Reason. Act. Evolve.*

AEVRIT is a local-first personal AI assistant prototype powered by the official [Nous Research Hermes Agent](https://github.com/NousResearch/hermes-agent) (`v1.0.5`), FastAPI, SQLite, and React (`AEVRIT Studio`).

## Prerequisites (Windows 11)

- **Python 3.12** (if `py` is not on `PATH`, use `%LOCALAPPDATA%\Programs\Python\Python312\python.exe`)
- **Node.js & npm** (e.g. `C:\Program Files\nodejs`)
- **Hermes Agent CLI** installed at `%LOCALAPPDATA%\hermes\bin\hermes.exe`
- Optional for Google integrations: Google Cloud OAuth Desktop client JSON (`secrets/client_secret.json`)

## Quick Start (Windows)

```powershell
# 1. Create Python 3.12 virtual environment and install backend
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
.\.venv\Scripts\pip.exe install -e .

# 2. Configure environment
Copy-Item .env.example .env
# Edit .env with your local/cloud model settings and OAuth client path if applicable

# 3. Install frontend dependencies & verify build
$env:Path = "C:\Program Files\nodejs;" + $env:Path
cd frontend; npm install; npm run build; cd ..

# 4. Register AEVRIT MCP servers in Hermes (optional for Hermes CLI tool calls)
.\.venv\Scripts\python.exe scripts\register_mcp_servers.py

# 5. Launch AEVRIT (checks prerequisites, starts loopback :8000 and Studio :5173)
powershell -ExecutionPolicy Bypass -File .\scripts\start_aevrit.ps1
```

To check prerequisites without starting servers:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_aevrit.ps1 -CheckOnly
```

## OAuth & Model Configuration

- **Gmail OAuth:** Run `.\.venv\Scripts\python.exe scripts\gmail_authorize.py` or connect via Studio (`Smart Inbox` / `Aevrit Mail`). Note that apps in Google *Testing* mode expire refresh tokens after 7 days.
- **Google Calendar OAuth:** Uses minimum scope `https://www.googleapis.com/auth/calendar.readonly`. Connect via Studio **Calendar** (`Connect Google Calendar`) after placing your OAuth client secret in `secrets/`. Live Calendar writes remain disabled (`CALENDAR_WRITES_ENABLED=False`).
- **Model & Privacy Policy:** Set `AEVRIT_ALLOW_CLOUD_PROCESSING=false` (recommended for private data) to block private email, profile, memory, calendar, and document payloads from reaching cloud models. Do not submit private data to unpaid Gemini tiers.

## Modules

| Module | Responsibility |
|---|---|
| Aevrit Core | Hermes v1.0.5 multi-turn CLI adapter + MCP servers |
| Aevrit Studio | React 19 + TypeScript + Vite + Tailwind 4 dashboard |
| Aevrit Memory | Categorized personal memory (`profile_fact`, `approved_preference`, `inferred_preference`, `task_outcome`, `procedure`) |
| Aevrit Cortex | Versioned `SKILL.md` library + governed learning candidates |
| Aevrit Career | Permitted discovery, explainable ranking, eligibility checks, verified-fact `.docx` tailoring |
| Aevrit Mail | Gmail OAuth, categorization, deadline extraction, local SQLite drafts & explicit Gmail drafts |
| Aevrit Flow | APScheduler single scheduling authority, 7 deterministic workflows, crash recovery, missed-job policies |
| Aevrit Calendar | `calendar.readonly` events, Career+Calendar reminders, editable event drafts & `.ics` export |
| Aevrit Connect | Gmail and Google Calendar connections, plus LinkedIn profile and local draft workflows when authorized; external writes require qualified approval |

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v -rs
cd frontend; npm.cmd run build
```

## Troubleshooting

- **`py` not recognized / `python` opens Microsoft Store:** Use `& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv`.
- **`hermes` exits with `live-system guard` during `pytest`:** Hermes v1.0.5 blocks opening production `state.db` when `PYTEST_CURRENT_TEST` is inherited, while an empty isolated `HERMES_HOME` triggers a runtime bootstrap without model auth. Live CLI tests are separated into `tests/live_qualification/test_hermes_live.py` (`@pytest.mark.live_hermes`) and excluded from the ordinary isolated suite (`-m 'not live_hermes'`).
- **Background jobs did not run overnight:** Local APScheduler jobs cannot run while your Windows laptop is powered off, asleep, or stopped. Missed runs are handled per each job's `missed_policy` (`skip`, `run_once`, `catch_up`) on backend startup.

## Documentation

- [Security & Privacy](SECURITY.md)
- [Integration Status](docs/INTEGRATION_STATUS.md)
- [Acceptance Matrix](ACCEPTANCE_CRITERIA.md)
- [5-Minute Demo Script](docs/DEMO_SCRIPT.md)
- [Progress Tracker](PROGRESS.md) & [Roadmap](ROADMAP.md)
- [Architecture](docs/ARCHITECTURE.md)

## Upstream Attribution & License

MIT License — see [LICENSE](LICENSE). Built on [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous Research without modifying Hermes core.


## AEVRIT 2.0 — Autonomous Personal Intelligence System

AEVRIT 2.0 extends the core assistant with:
- **Real-Time Agent Execution (Phase 10)**: SSE streaming (`hermes --format stream-json`), cancellation, reconnect replay, and startup recovery.
- **Personal Knowledge Base & Advanced Memory (Phase 11)**: Local incremental indexing (`.pdf`, `.docx`, `.md`, `.txt`, `.csv`, code), SQLite FTS5 + 128-dim vector hybrid RAG with citations, and `working`/`episodic`/`semantic`/`procedural` memory.
- **Multi-Agent Intelligence (Phase 12)**: 6 logical specialist agents (`PRIME`, `CAREER`, `COMM`, `RESEARCH`, `FLOW`, `WATCH`) with bounded parallel delegation and tool-permission guards.
- **Autonomous Task Planning (Phase 13)**: DAG planner with cycle detection, execution budgets, persistent checkpoints, and non-idempotent restart guards (**Mission Board**).
- **Browser Intelligence (Phase 14)**: Authorized read-only research with SSRF protection, domain allowlists, CAPTCHA halting, and audit logs.
- **Proactive Intelligence (Phase 15)**: Deduplicated notifications, restart watermarks, deterministic daily briefing, and Top-Bar Notification Drawer.
- **Adaptive Learning & Skill Optimization (Phase 16)**: Governed skill evaluation metrics and before/after version comparison.
- **Intelligent Model Routing (Phase 17)**: Deterministic-first, privacy-first, RTX 3050 6GB qualification, and safe refusal.
- **Native Desktop Experience (Phase 18)**: Single-instance Edge WebView2 + System Tray app (`.\.venv\Scripts\python.exe -m desktop.aevrit_desktop`) and Desktop shortcut installer (`scripts\install_desktop_shortcut.py`).

See [AEVRIT_V2_QUALIFICATION_REPORT.md](AEVRIT_V2_QUALIFICATION_REPORT.md) and `docs/` for architecture, security, privacy, and performance details.
