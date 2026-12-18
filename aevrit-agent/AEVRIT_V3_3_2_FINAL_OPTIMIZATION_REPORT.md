# AEVRIT 3.3.2 — Final Optimization & Qualification Report

**Repository**: `Debarghya1508/aevrit-agent`  
**Version**: `v3.3.2` (`main`, preserving rollback tags `v3.3.1`, `v3.3.0`, `v3.2.2`, `v3.2.1`, and `backup/main-v2.1-pre-merge`)  
**Date**: 2026-12-18  
**Hardware**: Windows 11, Python 3.12.10, Node.js v26.15.0 / npm 11.21.3, NVIDIA GeForce RTX 3050 6GB Laptop GPU, 16 GB RAM  
**Local Runtime**: Ollama `0.40.23` + **`qwen2.5:1.5b` (`Q4_K_M`, 100% GPU offloaded: `1.09 GiB` VRAM, `context_length: 4096`)**

---

## 1. Local Model Lifecycle Optimization (`backend/core/ollama_client.py`)
- **Cold Load Investigation**: First-time cold model load into VRAM took `~116 s` under tight system RAM; subsequent reload from OS page cache took **`4.80 s`**.
- **Lifecycle Controls Added**:
  - `get_keep_alive(low_memory_mode)` (`"5m"` default / `"1m"` low-memory mode) — avoids permanent VRAM occupation.
  - `unload_model(model)` (`keep_alive=0`) for explicit VRAM/RAM release.
  - `running_models()` (`GET /api/ps`) for live VRAM telemetry.
  - `_INFERENCE_LOCK = threading.Semaphore(1)` — bounds concurrent local GPU inferences to prevent OOM/thrashing and guarantees release in `finally` on timeout/error.

---

## 2. Live 9-Task Intelligence Qualification (`qwen2.5:1.5b` on RTX 3050 6GB)

| Task | Result | Latency | Throughput | Notes |
|---|---|---:|---:|---|
| `factual_qa` | **PASS** | `4,802.7 ms` | `53.8 tok/s` | Includes reload from warm page cache |
| `email_classify` | **PASS** | **`269.1 ms`** | **`171.9 tok/s`** | Exact class `Career` |
| `summarization` | **PASS** | `549.9 ms` | `114.3 tok/s` | Concise, accurate summary |
| `structured_json` | **PASS** | `467.8 ms` | `120.0 tok/s` | Valid JSON (`remote: true`) |
| `info_extraction` | **PASS** | `341.4 ms` | `122.4 tok/s` | Exact date `March 15, 2027` |
| `rag_grounded` | **PASS** | `509.2 ms` | `118.6 tok/s` | Faithfully grounded in context |
| `task_planning` | **PASS** | `704.6 ms` | `117.2 tok/s` | Valid 3-step JSON array |
| `multi_turn` | **FAIL** | `425.8 ms` | `120.0 tok/s` | Forgot codename across turns — route deep multi-turn memory to Hermes |
| `tool_selection` | **FAIL** | `418.4 ms` | `119.4 tok/s` | Verbose prose instead of bare tool name — validates keeping MCP tools on Hermes |

**Overall Task Score**: **`7/9 (77.8%)`** | **Warm Median Latency**: **`467.8 ms`** | **Warm Throughput**: **`114–172 tok/s`**

---

## 3. Hybrid Routing & Fail-Closed Privacy Qualification
Verified live with automated assertions:
- **Ollama stopped + private task**: `refused_no_compliant_provider`, **`allowed=False`** (zero silent cloud leakage).
- **Ollama online + private simple task**: `local_ollama` (`qwen2.5:1.5b`), **`allowed=True`**.
- **Local stream timeout**: Returns clean `HermesResult(ok=False)` and releases `_INFERENCE_LOCK`.
- **Chat engine routing (`Auto` mode)**: Everyday chat → fast local `qwen2.5:1.5b` (`3.0 s` for 209 tokens, `208` live SSE deltas); Gmail/Calendar/Career/MCP tool prompts → Hermes CLI.

---

## 4. Integration, Security & Version Status
- **Versions Aligned**: `pyproject.toml`, `frontend/package.json`, and `backend/main.py` diagnostics all report **`3.3.2`**.
- **Security**: `SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False` remain strictly enforced. `tests/security/`: **`60 passed, 0 skipped, 0 failed`**.
- **Integrations**: Gmail (**Connected**, read-only), Google Calendar (**Connected**, read-only), LinkedIn (**Connected**, profile only), WhatsApp (**Companion-only**), Instagram (**Companion-only**).
- **Frontend Build & Lint**: `tsc -b && vite build` **`0 errors`**, `oxlint` **`0 errors, 34 warnings`**.
- **Backend Regression Suite (`pytest tests/ -q`)**: **`171 passed, 0 failed, 0 skipped, 2 deselected`**.

---

## 5. Remaining User-Dependent Blockers
1. **Out-of-Band Human Auth (WebAuthn / Windows Hello / TOTP)**: Not yet enrolled; external write gates remain disabled by design.
2. **WhatsApp & Instagram Official Write APIs**: Require Meta Business accounts & App Review; companion workflows preserved.
3. **Authenticode-Signed `.msi` Installer**: Requires a code-signing certificate; unsigned `AEVRIT Studio.lnk` launcher remains active and verified.
