# AEVRIT 3.3.3 — Final Hybrid Intelligence Validation Report

**Repository**: `Debarghya1508/aevrit-agent`  
**Version**: `v3.3.3` (`main`, preserving rollback tags `v3.3.2`, `v3.3.1`, `v3.3.0`, `v3.2.2`, `v3.2.1`, and `backup/main-v2.1-pre-merge`)  
**Date**: 2026-12-18  
**Hardware**: Windows 11, Python 3.12.10, Node.js v26.15.0 / npm 11.21.3, RTX 3050 6GB (`1.09 GiB` VRAM used by `qwen2.5:1.5b` Q4_K_M), 16 GB RAM

---

## 1. Multi-Turn Context & Session Isolation (Resolved)
- **Root Cause of v3.3.2 `multi_turn` Failure**: The v3.3.2 standalone eval script omitted a system prompt when calling `qwen2.5:1.5b`. Live testing through AEVRIT's real API (`POST /api/agent/sessions/{id}/runs`) with SQLite history and system prompt succeeded **100%**:
  - `Session 1 turn 1`: `"Remember this secret codename: FALCON-92. Just reply OK."` → `'OK'`
  - `Session 1 turn 2`: `"What secret codename did I tell you earlier?"` → **`'FALCON-92.'`** (`RECALL_OK = True`)
  - `Session 2 isolation`: `"What secret codename did I tell you earlier?"` → **`"I'm sorry, but you haven't told me a secret codename earlier."`** (`ISOLATED = True`)
- **Hardening Added**: Added `trim_history_to_budget(messages, max_chars=8000)` in `backend/core/ollama_client.py` and wired it into `agent_service.start_run()` (`limit=12`, bounded char budget for `num_ctx=4096`). Covered by `test_trim_history_to_budget`.

---

## 2. Privacy Precedence Across Hybrid Routing (Critical Defect Fixed)
- **Confirmed Defect**: Default configuration has **`allow_cloud_processing = False`**, yet `ollama_client.choose_chat_engine()` previously routed tool-keyword prompts (`gmail`, `resume`, `calendar`, etc.) to `("hermes", None)` (cloud Gemini) in `auto` mode.
- **Fix**: Updated `choose_chat_engine()` so **privacy strictly takes precedence over tool capability and latency**:
  - When `allow_cloud=False` and Ollama is available → routes locally to `("ollama", model)`.
  - When `allow_cloud=False` and Ollama is unavailable → returns `("blocked_privacy", None)` and records a clear privacy-policy refusal without touching cloud providers.
- **Regression Coverage**: Verified with canary assertions (`CANARY-99`) in `tests/unit/test_ollama_client.py`.

---

## 3. Expanded 52-Task Live Evaluation (`qwen2.5:1.5b` on RTX 3050 6GB)

| Category | Score | Accuracy | Avg Latency |
|---|---:|---:|---:|
| `summarization` | **7/7** | **100.0%** | `474.0 ms` |
| `extraction` | **7/7** | **100.0%** | `335.6 ms` |
| `structured_json` | **7/7** | **100.0%** | `378.4 ms` |
| `planning` | **6/6** | **100.0%** | `904.2 ms` |
| `multi_turn` | **5/5** | **100.0%** | `408.4 ms` |
| `classification` | **6/7** | **85.7%** | `304.7 ms` |
| `grounded_rag` | **5/7** | **71.4%** | `408.6 ms` |
| `tool_selection` | **4/6** | **66.7%** | `351.0 ms` |
| **OVERALL** | **47/52** | **90.4%** | **`~445 ms`** |

*Routing implication*: `qwen2.5:1.5b` excels at summarization, extraction, JSON, basic planning, and multi-turn chat (`100%` each, `305–904 ms`). Complex MCP tool selection (`66.7%`) and strict RAG verification (`71.4%`) remain guarded by Hermes (when cloud authorized) and CORTEX evidence checks.

---

## 4. User-Dependent Setup Guide
Documented step-by-step instructions in [docs/USER_SETUP_GUIDE.md](docs/USER_SETUP_GUIDE.md) for:
1. Trusted out-of-band human authorization (WebAuthn / Windows Hello / TOTP).
2. WhatsApp Business Cloud API (Meta Business Portfolio + webhook tunnel).
3. Instagram Graph API (Business/Creator account + Meta App Review).

---

## 5. Final Operational Qualification
- **Versions Aligned**: `pyproject.toml`, `frontend/package.json`, and `backend/main.py` diagnostics all report **`3.3.3`**.
- **Backend Regression Suite (`pytest tests/ -q`)**: **`172 passed, 0 failed, 0 skipped, 2 deselected, 24 warnings in 14.55s`**.
- **Frontend Build & Lint**: `tsc -b && vite build` **`0 errors`**, `oxlint` **`0 errors, 34 warnings`**.
- **Security Gates**: `SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False` remain strictly enforced (`tests/security/`: `60/60` passed).
- **Remaining Unresolved Blockers (External/User-Dependent)**: WebAuthn/TOTP enrollment, Meta Business accounts/App Review for WhatsApp & Instagram writes, and Authenticode code-signing certificate for a signed `.msi` installer.
