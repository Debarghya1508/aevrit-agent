# AEVRIT 3.2 — Adaptive Agent Orchestration (`docs/AGENT_ORCHESTRATION.md`)

## Execution Modes (`backend/agents/coordinator.py`)
`select_execution_mode(objective, allow_model, max_budget_ms)` chooses the simplest mode that satisfies the objective:
1. `deterministic`: Routine single-domain checks or tight budget (`0` model calls).
2. `single_agent`: Single specialist with model synthesis (`1` model call).
3. `sequential_specialists`: Dependent 2-agent pipeline reusing upstream shared cache.
4. `parallel_specialists`: Independent 2-agent domains in bounded `ThreadPoolExecutor`.
5. `supervisor_multi_agent`: >= 3 domains requiring `AEVRIT PRIME` synthesis & conflict resolution.

## Shared Evidence Cache & Cost Tracking
- `shared_cache` + `cache_lock` eliminate duplicate `kb_rag.grounded_query`, `memory_store.retrieve_relevant`, and `career_profile.verified_profile` calls within a mission, recording `cache_hits` and `estimated_tokens`.

## Representative Benchmark (`benchmark_adaptive_modes(..., use_model=False)`)
Objective: *"Evaluate 4-bit quantization using local KB and check automation readiness"*
| Mode | Agents | Duration (ms) | Tool Calls | Cache Hits | Est. Tokens |
|---|---|---:|---:|---:|---:|
| `deterministic` | `knowledge` | `778.76` (cold) | `1` | `0` | `66` |
| `single_agent` | `knowledge` | `23.93` | `1` | `0` | `66` |
| `sequential_specialists` | `knowledge, research, flow` | `21.41` | `4` | **`1`** | `293` |
| `parallel_specialists` | `knowledge, research, flow` | `34.39` | `4` | `0` | `293` |
| `supervisor_multi_agent` | `knowledge, research, flow` | `24.17` | `4` | `0` | `293` |
