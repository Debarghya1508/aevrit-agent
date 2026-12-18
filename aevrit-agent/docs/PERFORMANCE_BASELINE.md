# AEVRIT 3.2.2 — Performance Baseline (`docs/PERFORMANCE_BASELINE.md`)

## 1. Hermes Runtime & Provider Endpoint Latency
| Operation | Before (v3.2.1) | After (v3.2.2) | Notes |
|---|---:|---:|---|
| `hermes_client.runtime_status()` | `12,701 ms` (live LLM prompt) | **`0.07 ms`** | Fast EXE check + 300s cache (`probe_mode="exe_verified_fast"`) |
| `get_providers_status()` (`/api/routing/providers`) | `~38,000 ms` | **`893.05 ms`** | Includes 0.6s Ollama loopback connect check |
| `hermes.exe --help` CLI startup | `1,786.39 ms` | `1,786.39 ms` | Subprocess Python CLI startup overhead per live LLM call |
| Full live `hermes.exe` prompt | `12,701 ms` | `12,701 ms` | ~1.79s CLI startup + ~10.91s Gemini API response |

## 2. RAG Retrieval & End-to-End Latency (`BAAI/bge-small-en-v1.5` ONNX CPU, `0 MB` VRAM)
- **108-Q Regression**: `P50 = 9.85 ms`, `P95 = 11.16 ms` (`95.37%` overall correctness, `100.00%` unanswerable rejection)
- **72-Q Fresh Holdout**: `P50 = 10.29 ms`, `P95 = 21.19 ms` (`91.67%` overall correctness, `100.00%` unanswerable rejection)
- **60-Q Final Eval**: `P50 = 9.85 ms`, `P95 = 19.39 ms` (`96.67%` overall correctness, `96.00%` fact, `98.00%` citation, `100.00%` rejection)

## 3. Adaptive Agent Orchestration Latency
- `deterministic`: `29.32 ms` (`0` model calls, `66` est. tokens)
- `single_agent`: `54,085.52 ms` (45s specialist timeout fallback, `78` est. tokens)
- `supervisor_multi_agent`: `85,127.91 ms` (`1` PRIME model call, `4` tools, `191` est. tokens)
