# AEVRIT 3.1 — Live Intelligence Qualification Report

**Branch**: `v3/cognitive-intelligence` (branched from stable AEVRIT 2.1 `main` at `93e2bb8`)  
**Date**: 2026-12-18  
**Hardware**: Windows 11, Python 3.12, Node.js, NVIDIA GeForce RTX 3050 6GB Laptop GPU (`6,144 MiB` total / `5,839 MiB` free VRAM, Driver `591.74`), `16,072 MB` total physical RAM (`1,266 MB` free at audit), `128.4 GB` free on `C:\`.

## 1. Executive Summary
AEVRIT 3.1 converts key Phase 21–30 capabilities from automated/mock checks into live-executed evidence on `v3/cognitive-intelligence`, while preserving AEVRIT 2.1 (`main` `93e2bb8`) and all external-action safeguards (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`).

## 2. Live Qualification Tracks

### Track 1 — Live Multi-Agent Collaboration (`AEVRIT NEXUS`)
- **Status**: **Live verified** (on isolated synthetic DB + synthetic public quantization KB, `allow_cloud_processing=True` scoped to synthetic data).
- **Objective**: *"Evaluate 4-bit quantization trade-offs on 6GB VRAM GPUs using local knowledge, and check scheduled automation readiness."*
- **Verified Behavior**:
  - Distinct `system_instructions` confirmed across all 7 registered agents (`unique_system_instructions: True`).
  - **Single-Agent Baseline** (`research` only): `26,035.41 ms`, `2` tools used (`knowledge_query`, `memory_retrieve_relevant`), `status=completed`.
  - **Multi-Agent NEXUS** (`knowledge`, `research`, `flow` in parallel + `AEVRIT PRIME` supervisor synthesis): `48,907 ms` total, `4` tools used across `3` domains (`domain_coverage_gain=2`), `status=completed`.
  - **Delegation Records**:
    - `knowledge`: `27,038 ms` (`knowledge_query`, `model_invoked=True`, `model_duration_ms=17,847`)
    - `research`: `26,946 ms` (`knowledge_query`, `memory_retrieve_relevant`, `model_invoked=True`, `model_duration_ms=17,512`)
    - `flow`: `6 ms` (`automation_list_jobs`, deterministic)
    - `AEVRIT PRIME` synthesis: `11,941 ms` via live `hermes.exe`, explicitly flagging the discrepancy between empty isolated DB `scheduled_jobs` and prior KB context.
- **Defect Found & Fixed Live**: Fixed `TypeError: Object of type datetime is not JSON serializable` in `backend/agents/coordinator.py` when `flow` serialized `Opportunity.deadline` into `AgentDelegation.output_json`.

### Track 2 — Complete Autonomous Mission (Mission Board UI + Bounded Replanning)
- **Status**: **Live UI verified** (Mission Board) + **Automatically tested** (controlled failure & bounded replanning).
- **Live UI Execution** (`http://localhost:5173/` -> Mission Board, `Dynamic LLM (Hermes)`):
  - **Plan ID**: `dbf5539a91d245b1a161a29e183a07f5` | **Status**: `succeeded` | **Steps**: `6/6` | **Tool calls**: `6/20` | **Checkpoint**: `#6`
  - **Hermes-Generated DAG Steps**: `discover_opportunities` (`CAREER` / `career_list_opportunities`) -> `retrieve_profile` (`CAREER` / `documents_get_verified_profile`) -> `rank_opportunities` (`CAREER` / `career_rank_opportunities`) -> `shortlist_opportunities` (`CAREER` / `career_shortlist_opportunity`) -> `generate_documents` (`CAREER` / `documents_generate_resume`) -> `organize_followups` (`FLOW` / `calendar_list_events`).
  - **Artifact Verified on Disk & API**: `data/documents/resume_opp1_v1797577505.docx` (`36,692` bytes, valid OpenXML `.docx`), returned by `GET /api/tasks/plans/dbf5539a91d245b1a161a29e183a07f5/artifacts`.
- **Controlled Failure & Bounded Replanning**:
  - Simulated `provider_unavailable` step failure -> `replan_plan()` recovered to `succeeded` (`replan_count=1`, revision logged). Second replan reached `replan_count=2`; third replan rejected with `ValueError: Bounded replan limit reached (2/2)`.
- **Honest Gap Observed**: In dynamic mode, Hermes chose a 6-step plan that generated the tailored resume `.docx` and checked calendar events, but did not emit `documents_generate_cover_letter`, `local_draft_create`, `knowledge_query`, or a separate final mission report artifact.

### Track 3 — Live Deep Research (Real Public HTTP Sources, Zero Mocks)
- **Status**: **Live verified** across all 3 required categories (`authorized=True`, `transport=None`):
  1. **Academic AI/ML Research** (`mode=academic`, report `70515d7ea0d04fa29f21a8fce81d404e`):
     - `3` verified sources (`2` live web: `https://arxiv.org/abs/2005.11401`, `https://arxiv.org/abs/2004.04906`), `1,709` chars Markdown, `research_70515d7ea0.docx` (`37,325` bytes, valid `.docx`).
  2. **Technology Comparison** (`mode=comparative`, report `c15be80f6f124eb199349eafe5029089`):
     - `5` verified sources (`2` live web: `https://fastapi.tiangolo.com/`, `https://react.dev/`), `1,645` chars Markdown, `research_c15be80f6f.docx` (`37,483` bytes, valid `.docx`).
  3. **Career Opportunity Research** (`mode=career`, report `d53eb93554f44247bca65b20962035e4`):
     - `3` verified sources (`2` live web: `https://pypi.org/project/fastembed/`, `https://github.com/NousResearch/hermes-agent`), `1,594` chars Markdown, `research_d53eb93554.docx` (`37,599` bytes, valid `.docx`).

### Track 4 — Local Inference Qualification (RTX 3050 6GB)
- **Status**: **Blocked (live local LLM tok/s)** / **Live verified (privacy refusal & resource check)**.
- **Resource Audit**: RTX 3050 6GB (`5,839 MiB` free VRAM), `128.4 GB` free disk, `16,072 MB` total RAM with only **`1,266 MB` (~1.24 GB) available physical RAM**; `ollama.exe` and `llama_cpp` are **not installed** (`onnxruntime` IS installed and runs `BAAI/bge-small-en-v1.5` on CPU with `0 MB` GPU VRAM).
- **Live Probe & Privacy Guardrail**:
  - `benchmark_local_model('qwen2.5:3b-instruct-q4_K_M')` returned `available=False` (`ConnectError`). No simulated tok/s values are claimed.
  - `route_task('Summarize my private resume', sensitivity='private', requires_tools=True, requires_structured_json=True)` returned `decision="refused_no_compliant_provider"`, `allowed=False` (`852.49 ms`).

### Track 5 — Expanded Held-Out RAG Evaluation (108 Queries, 18 Documents)
- **Status**: **Live measured** via `scripts/eval_rag_100plus.py` (`18` docs, `108` queries: `18` each of `paraphrase`, `synonym`, `hard_negative`, `ambiguous`, `multi_doc`, `unanswerable`).
- **Retrieval Benchmark Results (90 Answerable Queries)**:
| Mode | Recall@3 | Recall@5 | MRR | nDCG@3 | Top-1 Citation | P50 (ms) | P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `lexical` (FTS5) | `0.1556` | `0.1556` | `0.1556` | `0.1556` | `0.1556` | `1.79` | `2.70` |
| `hashed` (128-dim) | `0.7389` | `0.8167` | `0.7107` | `0.6874` | `0.6222` | `5.18` | `6.57` |
| `semantic` (BGE-small) | `0.9833` | `0.9944` | `0.9556` | `0.9498` | `0.9111` | `9.60` | `11.34` |
| `hybrid` (FTS5+BGE RRF) | `0.9833` | `0.9944` | **`0.9611`** | **`0.9539`** | **`0.9222`** | `9.98` | `12.62` |
| `hybrid_rerank` | `0.9833` | **`1.0000`** | `0.9556` | `0.9525` | `0.9111` | `10.08` | `12.17` |
- **Grounded RAG (`hybrid_rerank`, 108 Queries)**:
  - `answerable_fact_accuracy`: **`0.9778`** (`88/90`)
  - `answerable_citation_accuracy`: **`1.0000`** (`90/90`)
  - `unanswerable_rejection_rate`: **`0.2222`** (`4/18`)
  - `overall_answer_correctness`: **`0.8519`** (`92/108`)

## 3. Regression Suite & Build Status
- `pytest tests/ -q`: **`158 passed, 2 skipped, 2 deselected, 20 warnings in 12.39s`** (`0` failures).
- `npm run build` (`tsc -b && vite build`) + `npm run lint`: **`0 errors`** (`34` existing warnings).

## 4. Remaining Limitations (Documented Honestly)
1. **Local LLM Hardware Benchmark Blocked**: Ollama is not installed and only `1,266 MB` physical RAM was free at audit time; local quantized LLM inference on RTX 3050 6GB remains unbenchmarked.
2. **Unanswerable Query Rejection in RAG**: On `18` out-of-domain unanswerable queries, `grounded_query` rejected only `22.22%` (`4/18`) because `hybrid_rerank` returns nearest-neighbor semantic chunks without a minimum cosine/rerank confidence floor.
3. **Dynamic LLM Plan Completeness**: In live UI Mission Board execution, Hermes chose a 6-step plan generating the resume `.docx` and checking calendar events, omitting cover letter `.docx`, local follow-up draft, and a separate final mission report unless explicitly requested or templated.
4. **2 Intentionally Skipped Security Tests**: `tests/security/test_human_approval.py` remains intentionally skipped while `SENDS_ENABLED=False` (no out-of-band human auth channel on `/api/human/login`).
