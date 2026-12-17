# AEVRIT — Autonomous Evolving Verifiable Reasoning and Intelligence Technology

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
| Aevrit Connect | Truthful companion-mode drafting for WhatsApp, LinkedIn, and Instagram |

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
