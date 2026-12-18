# AEVRIT 3.3 — Final System Maturity & Qualification Report

**Repository**: `Debarghya1508/aevrit-agent`  
**Branch**: `fix/v3.3-system-maturity` → merged into `main`  
**Release Tag**: `v3.3.0` (preserving rollback tags `v3.2.2` at `cea366a`, `v3.2.1` at `bb56f64`, and `backup/main-v2.1-pre-merge` at `93e2bb8`)  
**Date**: 2026-12-18  
**Hardware**: Windows 11, Python 3.12.10, Node.js v26.15.0 / npm 11.21.3, NVIDIA GeForce RTX 3050 6GB Laptop GPU (`5,857 MiB` free VRAM, driver `591.74`), `16,072 MB` total RAM (`1,879–2,150 MB` free at audit), `120.3 GB` free on `C:\`.

---

## 1. Executive Summary

AEVRIT 3.3 resolves confirmed live-runtime defects discovered during system-maturity auditing, eliminates the remaining 2 skipped security tests with real fail-closed assertions, binds attachment/artifact hashes into execution tokens, delivers a Windows preflight diagnostic script (`scripts/preflight.ps1`), aligns package/backend/frontend versions to `3.3.0`, restarts the live loopback backend on the latest code, and documents all remaining environment/hardware limitations honestly.

All live user data (`data/aevrit.db`, `757,760` bytes, `PRAGMA integrity_check = ok`) and OAuth connections (Gmail, Google Calendar, LinkedIn) were preserved untouched. All external-action write gates (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`) remain strictly enforced.

---

## 2. Phase-by-Phase Results

| Phase | Area | Outcome & Measured Evidence |
|---|---|---|
| **1** | **Environment & Release Integrity** | Created [preflight.ps1](scripts/preflight.ps1) (**0 FAIL, 3 WARN**). Diagnosed Node.js installed at `C:\Program Files\nodejs\node.exe` (`v26.15.0`, `npm 11.21.3`) missing from default session PATH. Aligned versions to **`3.3.0`** in `pyproject.toml`, `frontend/package.json`, and `backend/main.py`. |
| **2** | **Trustworthy Human Authorization** | Added `artifact_hashes` binding to `backend/security/approval_token.py`. Replaced the 2 skipped tests in `tests/security/test_human_approval.py` with real fail-closed tests verifying zero automated send path, agent self-approval denial, payload/destination/artifact-hash tampering rejection, and concurrent single-use replay blocking. **Security suite: `60 passed, 0 skipped, 0 failed`**. |
| **3** | **Local LLM Inference** | Hardware check: RTX 3050 6GB (`5,857 MiB` free VRAM), `120.3 GB` free disk, `1,879–2,150 MB` free RAM. Ollama not installed (no silent install/download performed). Fail-closed privacy routing live verified (`refused_no_compliant_provider`, `allowed=False`). Status: **BLOCKED (user approval / RAM headroom)**. |
| **4** | **Hermes Runtime Performance** | Profiled `runtime_status(live_probe=False)`: **`0.067 ms`** cold / **`0.026 ms`** cached vs. `hermes.exe --help` subprocess startup **`3,362.59 ms`** under load. Retained `chat -q --format stream-json` for honest JSONL streaming. |
| **5** | **Multi-Agent Efficiency** | Verified `select_execution_mode()` routes simple factual and local-KB lookups to `deterministic` (`use_model=False`) and multi-domain requests to `supervisor_multi_agent` (`use_model=True`, `['career', 'research', 'comm', 'flow']`). |
| **6** | **Social & Workspace Integrations** | Live `/api/integrations` + `/api/diagnostics/summary` verified: Gmail (**Connected**, writes disabled), Google Calendar (**Connected**, `calendar_writes_enabled: false`), LinkedIn (**Connected**, `publishes_enabled: false`), WhatsApp (**Companion-only**), Instagram (**Companion-only**). |
| **7** | **RAG & Research Quality** | Preserved 108-Q, 72-Q, and 60-Q benchmarks (`95.37%` / `91.67%` / `96.67%`, `100%` unanswerable rejection, `BAAI/bge-small-en-v1.5` ONNX `384`-dim CPU). Career expired/freshness/tech-doc guards active. |
| **8** | **Desktop Packaging** | `AEVRIT Studio.lnk` (`pythonw.exe -m desktop.aevrit_desktop`) preserved as working launcher with user-data separation. Unsigned standalone `.msi`/PyInstaller packaging documented as **PARTIAL / future option** (not misrepresented as signed). |
| **9** | **CI/CD & Regression** | `.github/workflows/ci.yml` configured with isolated synthetic DB and zero live OAuth access. |
| **10** | **Long-Running Reliability** | Isolated backup/restore soak caught **DEF-08** (1-second filename collision); fixed with microsecond precision + counter. Re-verified **`5/5` unique verified backups + atomic restore in `97.9 ms`**, live DB `integrity_check = ok`. |
| **11** | **OBSIDIAN Integration & Live Server** | Caught stale pre-v3.2.2 uvicorn (`DEF-10`, returned `404`) and `JobRun.job_name` crash on live DB (`DEF-07`, returned `500`). Fixed, restarted fresh `v3.3.0` backend, verified live `GET /api/diagnostics/summary` → **`HTTP 200`**. |
| **12** | **Final Qualification** | Full backend `pytest tests/ -q` (**`168 passed, 0 failed, 0 skipped, 2 deselected in 11.76s`**), `npm run build` (`0` errors), `npm run lint` (`0` errors, `34` warnings), `scripts/preflight.ps1` (`0 FAIL, 3 WARN`). |

---

## 3. Defects Fixed in v3.3 (`docs/DEFECT_REGISTRY.md`)

- **DEF-07 (High)**: `diagnostics_summary()` referenced nonexistent `JobRun.job_name`, returning `HTTP 500` on live DBs with failed runs. Fixed by joining `ScheduledJob.id → name` and adding seeded failed-`JobRun` regression test.
- **DEF-08 (Medium)**: `create_verified_backup()` used 1-second timestamps causing rapid backup overwrites. Fixed with microsecond precision + collision counter.
- **DEF-09 (Low)**: Version mismatch (`0.1.0` / `0.0.0` / `3.2.2`) aligned to `3.3.0`.
- **DEF-10 (High)**: Stale pre-v3.2.2 backend process on port `8000` replaced with fresh `v3.3.0` server.

---

## 4. Capability Classification

| Capability | Status |
|---|---|
| Core Backend, FastAPI (`190` unique routes) & `/api/diagnostics/summary` | **LIVE VERIFIED** |
| Security Boundary & Fail-Closed Approval Gates (`60/60` tests) | **AUTOMATICALLY TESTED** |
| Payload & Artifact-Hash Bound Execution Tokens | **AUTOMATICALLY TESTED** |
| Self-Healing RAG (`BAAI/bge-small-en-v1.5` ONNX CPU) | **LIVE VERIFIED** |
| GoalContract & Completion Verifier | **LIVE VERIFIED** |
| Adaptive Multi-Agent Orchestration | **LIVE VERIFIED** |
| SQLite Online Backup, Verify, Restore & Orphan Scan | **AUTOMATICALLY TESTED** |
| Gmail & Google Calendar (Read) | **LIVE VERIFIED** |
| LinkedIn (OAuth Profile) | **LIVE VERIFIED** |
| WhatsApp & Instagram | **PARTIAL (Companion-only)** |
| External Sends / Publishes / Calendar Writes | **BLOCKED (by design — pending WebAuthn/TOTP)** |
| Local Quantized LLM (Ollama / RTX 3050 6GB) | **BLOCKED (Ollama absent; ~2 GB free RAM)** |
| Signed Standalone `.msi` Installer | **NOT IMPLEMENTED (unsigned Python/WebView2 launcher active)** |

---

## 5. Final Release Verdict

**`v3.3.0` is qualified for daily read/research/career-prep/drafting use with fail-closed external-action protection.** It is **not** claiming autonomous external sending, signed installer distribution, or local Ollama inference until those user-authorized prerequisites are completed.
