# AEVRIT 3.2 — Cognitive Reliability Report

**Repository**: `Debarghya1508/aevrit-agent`  
**Branch**: `v3/cognitive-intelligence` (preserving stable AEVRIT 2.1 `main` at `93e2bb8`)  
**Date**: 2026-12-18

## 1. Executive Summary
AEVRIT 3.2 (Phases A–F) improves reliability, factual abstention, goal-completion verification, adaptive agent cost control, and research source-quality classification while keeping all external-action safeguards (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`) enforced.

## 2. Before-and-After Reliability Metrics

| Capability | AEVRIT 3.1 Baseline | AEVRIT 3.2 Result | Supporting Doc |
|---|---:|---:|---|
| **RAG Unanswerable Rejection (108-Q)** | `22.22%` (`4/18`) | **`100.00%`** (`18/18`) | [RAG_EVALUATION.md](docs/RAG_EVALUATION.md) |
| **RAG Overall Correctness (108-Q)** | `85.19%` (`92/108`) | **`94.44%`** (`102/108`) | [RAG_EVALUATION.md](docs/RAG_EVALUATION.md) |
| **RAG Fresh Holdout (72-Q, Unseen)** | *(new)* | **`100.00%`** rejection / **`88.89%`** overall | [RAG_EVALUATION.md](docs/RAG_EVALUATION.md) |
| **Goal Completion Verifier** | Step-status only | **GoalContract + 7-artifact disk/DB verifier + `partially_completed` state** | [GOAL_COMPLETION.md](docs/GOAL_COMPLETION.md) |
| **Adaptive Agent Orchestration** | Fixed parallel dispatch | **5 modes + shared evidence cache (`cache_hits` dedup, token tracking)** | [AGENT_ORCHESTRATION.md](docs/AGENT_ORCHESTRATION.md) |
| **Deep Research Source Quality** | URL fetch + excerpt | **Authority, pub-date, tech-doc vs. opportunity guard, epistemic separation** | [RESEARCH_QUALITY.md](docs/RESEARCH_QUALITY.md) |
| **Local Inference (RTX 3050 6GB)** | Blocked (no Ollama) | **Blocked (Ollama absent, `1,266 MB` free RAM); fail-closed privacy verified** | §3 below |

## 3. Regression, Build & Local Inference Status
- **`pytest tests/ -q`**: **`158 passed, 2 skipped, 2 deselected, 20 warnings in 11.69s`**.
- **`npm run build` (`tsc -b && vite build`) + `npm run lint`**: **`0 errors`** (`34` existing warnings).
- **Local Inference Qualification**: Resource check confirmed RTX 3050 6GB (`5,839 MiB` free VRAM), `128.4 GB` free disk, `16,072 MB` total RAM with `1,266 MB` free RAM, and no Ollama/llama.cpp installation. `route_task(..., sensitivity="private")` enforced `refused_no_compliant_provider` (`allowed=False`).

## 4. Remaining Limitations (Honest Assessment)
1. **Fresh Holdout Answerable Fact Accuracy (`86.67%`)**: Calibrated thresholds (`sim >= 0.70` or `sim >= 0.62` + `cov >= 0.30`) rejected `100%` of unanswerables on both benchmarks, at the cost of abstaining on `8/60` unseen technical acronym queries in the fresh 72-query holdout set (`scripts/eval_rag_holdout_v32.py`).
2. **Local Quantized LLM Hardware Benchmark**: Remains **Blocked** until Ollama is installed with sufficient free system RAM (~4+ GB recommended).
3. **2 Intentionally Skipped Security Tests**: `tests/security/test_human_approval.py` remains skipped while `SENDS_ENABLED=False`.
