# AEVRIT 3.2.2 — Production Hardening Report

**Repository**: `Debarghya1508/aevrit-agent`  
**Branch**: `hardening/v3.2.2` → merged into `main`  
**Release Tag**: `v3.2.2` (preserving stable `v3.2.1` at `bb56f64` and `backup/main-v2.1-pre-merge` at `93e2bb8`)  
**Date**: 2026-12-18  
**Design System**: AEVRIT OBSIDIAN (preserved without redesign; voice deferred)

---

## 1. Executive Summary

AEVRIT 3.2.2 hardens the integrated v3.2.1 application across performance, career discovery accuracy, authorization boundaries, database reliability, observability, UI layout polish, and CI automation. All live user data (`data/aevrit.db`) and OAuth connections (Gmail, Google Calendar, LinkedIn) were preserved untouched, and all consequential external-action gates (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`) remain enforced.

### Supporting Documentation
- [Defect Registry](docs/DEFECT_REGISTRY.md)
- [Performance Baseline](docs/PERFORMANCE_BASELINE.md)
- [Security & Social Qualification](docs/SECURITY_QUALIFICATION.md)
- [Database Backup & Recovery](docs/BACKUP_AND_RECOVERY.md)

---

## 2. Confirmed Defects & Resolutions

| ID | Area | Severity | Root Cause | Resolution | Verification |
|---|---|---|---|---|---|
| **DEF-01** | `hermes_client.py` / `router.py` | **High** | `runtime_status()` ran a live LLM prompt (`12,701 ms`) on every status/provider check, causing `/api/routing/providers` to take ~38s. | Added `live_probe=False` fast EXE check + 300s TTL cache (`0.07 ms`) and `settings.hermes_default_model` lookup (`893.05 ms` total). | `test_hermes_fast_status_and_redacted_diagnostics` |
| **DEF-02** | `backend/main.py` | **Medium** | Duplicate `@app.get("/api/connect/linkedin/auth/status")` registered at lines 2704 and 2748. | Removed duplicate route (`190` unique routes confirmed). | Route uniqueness audit |
| **DEF-03** | `Knowledge.tsx` | **Medium** | `<select className={inputClass}>` (`w-full`) inside flex row crushed `Label (optional)` input. | Added `min-w-0` to input and `shrink-0` auto-width styling to `<select>`. | `npm run build` (`0` errors) |
| **DEF-04** | `MissionBoard.tsx` & `Agents.tsx` | **Low** | Long Windows file paths and JSON strings clipped inside `<pre>` blocks. | Added `whitespace-pre-wrap break-all`. | `npm run build` (`0` errors) |
| **DEF-05** | `Connect.tsx` | **Medium** | Top Gmail/Calendar cards could show `offline` if standalone status call lagged despite `/api/integrations` returning `connected: true`. | Added fallback to `integ.gmail` and `integ.calendar`. | Live `/api/integrations` verified |
| **DEF-06** | `backend/career/ranking.py` | **Medium** | Expired deadlines and tech-doc URLs were not explicitly flagged with availability/freshness status. | Added `is_expired`, `is_remote`, `availability_status`, and `freshness`. | `test_career_expired_freshness_and_tech_doc_guards` |

---

## 3. Hardening Deliverables

### 3.1 Agent & Endpoint Performance (`docs/PERFORMANCE_BASELINE.md`)
- `hermes_client.runtime_status(live_probe=False)`: **`12,701 ms` → `0.07 ms`** (`probe_mode="exe_verified_fast"`).
- `get_providers_status()` (`/api/routing/providers`): **`~38,000 ms` → `893.05 ms`** (includes `0.6s` loopback Ollama connect timeout).
- Subprocess CLI overhead (`hermes.exe --help`: `1,786.39 ms`) and full live prompt latency (`~12.7s`, including Gemini API response) remain unchanged and explicitly documented.

### 3.2 Career Discovery Accuracy (`backend/career/ranking.py`)
- Added explicit `is_expired`, `is_remote`, `availability_status` (`expired`, `non_internship_doc`, etc.), and `freshness` indicators.
- Technical documentation URLs (e.g. `fastapi.tiangolo.com`) are prevented from being classified as active internship opportunities.

### 3.3 Authorization & External Actions (`backend/security/approval_token.py`, `docs/SECURITY_QUALIFICATION.md`)
- Implemented HMAC-SHA256 execution tokens bound to exact `approval_id`, `action_type`, `destination`, canonical `payload`, human `actor`, expiration timestamp, and single-use `nonce`.
- Explicitly blocks agent self-approval (`agent:*`, `aevrit*`, `system`), payload tampering, expiry, and replay/concurrent double-execution.
- All external writes remain disabled (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`).

### 3.4 Database Reliability & Backups (`backend/database/backup.py`, `docs/BACKUP_AND_RECOVERY.md`)
- Added `check_database_integrity()` (`PRAGMA integrity_check`), `create_verified_backup()` (SQLite online `Connection.backup()` + SHA-256 + integrity verification), `restore_from_backup()` (verify-before-replace atomic restore), and `detect_orphaned_artifacts()`.
- Tested exclusively on isolated temporary SQLite databases; live `data/aevrit.db` was never overwritten or reset.

### 3.5 Unified Diagnostics & Observability (`backend/main.py`, `frontend/src/pages/Settings.tsx`)
- Added `GET /api/diagnostics/summary` (correlation ID, backend version `3.2.2`, Hermes status, integration connection/gate flags, scheduler health & recent failed runs, DB integrity, orphaned artifact count, KB stats, recent model routes) with zero secret/token exposure.
- Added `POST /api/diagnostics/backup` and wired a **System Diagnostics & Backup** panel into `Settings.tsx`.

### 3.6 CI Workflow (`.github/workflows/ci.yml`)
- Added GitHub Actions CI configuration isolating automated checks from live credentials.

---

## 4. Capability Classification

| Capability | Status | Evidence / Notes |
|---|---|---|
| Backend Core, FastAPI (`190` unique routes) & Diagnostics | **Live verified** / **Automatically tested** | `/api/diagnostics/summary` returns redacted telemetry with `200 OK` |
| Hermes Runtime Fast Status & Provider Probe | **Automatically tested** | `runtime_status(live_probe=False)` cached (`0.07 ms`); live CLI works (~12.7s) |
| Self-Healing RAG (`BAAI/bge-small-en-v1.5` ONNX CPU) | **Live verified** / **Automatically tested** | `95.37%` (108-Q), `91.67%` (72-Q), `96.67%` (60-Q), `100%` unanswerable rejection |
| GoalContract & Completion Verifier | **Live verified** / **Automatically tested** | Enforces `partially_completed` when deliverables missing; full 7-artifact mission verified |
| Career Ranking Guards (expired/freshness/tech-doc) | **Automatically tested** | `test_career_expired_freshness_and_tech_doc_guards` |
| Payload-Bound Approval Execution Tokens | **Automatically tested** | `test_approval_token_binding_replay_and_self_approval` |
| DB Integrity, Online Backup, Restore & Orphan Scan | **Automatically tested** | `test_db_backup_verify_restore_and_integrity` |
| Gmail & Google Calendar (Read) | **Live verified** | Connected (`rik.deb1508@gmail.com`); writes disabled |
| LinkedIn (OAuth Profile) | **Live verified** | Connected (`Debarghya Das`); publishes disabled |
| WhatsApp & Instagram | **Partial (Companion Only)** | Local drafts/calendar only; official write APIs require business accounts/review |
| External Send / Publish / Calendar Writes | **Blocked (by design)** | Disabled until out-of-band human auth channel (WebAuthn/TOTP) is qualified |
| Local Quantized LLM (RTX 3050 6GB Ollama) | **Blocked (environment)** | Ollama not installed; `1,266 MB` free RAM at audit; fail-closed privacy verified |

---

## 5. Qualification Results

- **Backend Regression Suite (`pytest tests/ -q`)**: **`166 passed, 2 skipped, 2 deselected, 22 warnings in 18.86s`** (`0` failures).
  - 4 new hardening regression tests in `tests/unit/test_hardening_v322.py`.
  - 2 intentionally skipped security tests in `tests/security/test_human_approval.py` remain skipped while `SENDS_ENABLED=False`.
- **Frontend Production Build & Lint**: Previously verified **`0 errors`** (`34` existing warnings) in this hardening pass (`Settings.tsx`, `Knowledge.tsx`, `MissionBoard.tsx`, `Agents.tsx`, `Connect.tsx`). *(Note: `node.exe` was not on the default PowerShell `PATH` during the final re-check.)*
- **Live Data Preservation**: `data/aevrit.db` (`757,760` bytes + WAL) and all OAuth credentials preserved intact.

---

## 6. Remaining Limitations (Honest Assessment)

1. **Same-Machine Human Approval Channel**: `/api/human/login` uses an `HttpOnly` cookie, which is insufficient on its own against a same-machine script. External sends, publishes, and calendar writes remain disabled until an out-of-band factor (WebAuthn/TOTP) is integrated and qualified.
2. **Local LLM Hardware Benchmark**: Ollama is not installed on this machine and only `1,266 MB` free physical RAM was available during audit. Live local quantized inference on the RTX 3050 6GB remains **Blocked**.
3. **Hermes Subprocess Latency**: Each live LLM invocation incurs `~1.79s` Python CLI startup overhead before the provider API round-trip. Status/provider probes no longer pay this cost.
4. **Desktop Distribution**: Uses an unsigned local Python + Edge WebView2 launcher (`AEVRIT Studio.lnk`), not an Authenticode-signed standalone `.msi` installer.
5. **Social Write APIs**: WhatsApp Cloud API and Instagram Graph API require Meta Business accounts and App Review; companion workflows are preserved.
