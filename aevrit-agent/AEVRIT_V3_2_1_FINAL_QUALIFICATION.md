# AEVRIT 3.2.1 — Final Stabilization & Qualification Report

**Repository**: `Debarghya1508/aevrit-agent`  
**Branch**: `v3/cognitive-intelligence` (preserving stable AEVRIT 2.1 `main` at `93e2bb8`)  
**Date**: 2026-12-18  
**Hardware**: Windows 11, Python 3.12, Node.js, NVIDIA GeForce RTX 3050 6GB Laptop GPU (`5,839 MiB` free VRAM), `16,072 MB` total RAM (`1,266 MB` free at audit), `128.4 GB` free on `C:\`.

## 1. Self-Healing RAG — Abstention Reduction & Multi-Set Evaluation
Upgraded `backend/knowledge/rag.py` with `_ACRONYM_EXPANSIONS` (`_expand_technical_query`), bounded corrective retrieval, and context-dependent top-1 separation margin (`top_margin >= 0.05` for short ambiguous queries `1–4` content terms), calibrated without tuning on the test sets.

| Evaluation Dataset | Queries | Unanswerable Rejection | Answerable Fact Acc. | Answerable Citation Acc. | Overall Correctness | Latency (P50 / P95) |
|---|---:|---:|---:|---:|---:|---:|
| **108-Q Regression** (`scripts/eval_rag_100plus.py`) | `108` | **`100.00%`** (`18/18`) | `94.44%` (`85/90`) | `97.78%` (`88/90`) | **`95.37%`** (`103/108`) | `9.85 ms` / `11.16 ms` |
| **72-Q Fresh Holdout** (`scripts/eval_rag_holdout_v32.py`) | `72` | **`100.00%`** (`12/12`) | `90.00%` (`54/60`) | `95.00%` (`57/60`) | `91.67%` (`66/72`) | `10.29 ms` / `21.19 ms` |
| **60-Q Final Independent Eval** (`scripts/eval_rag_final_v321.py`) | `60` | **`100.00%`** (`10/10`) | **`96.00%`** (`48/50`) | **`98.00%`** (`49/50`) | **`96.67%`** (`58/60`) | `9.85 ms` / `19.39 ms` |

## 2. Live GoalContract & Content-Level Artifact Verification
1. **Live UI Mission Board (`Dynamic LLM (Hermes)`, `max_steps=6`) — Plan `d74147eb634a4ea99689ac0e5ab18128`**:
   - GoalVerifier detected 4 missing deliverables (`final_mission_report`, `resume_docx`, `cover_letter_docx`, `calendar_event_draft`), triggered bounded repair (`replan_count=1/2`), generated `mission_report_d74147eb63.md` and `local_follow_up_drafts` (`draft_id: 2, 3`), hit the `6/6` step budget, and **correctly marked the mission `partially_completed`** rather than `succeeded`.
2. **Complete Career Mission (`max_steps=12`) — Plan `a5e91b6b2db3465cbe7536199d71fed6`**:
   - Status: **`succeeded`** (`9` steps, `verification.verified=True`, `missing_deliverables=[]`).
   - **Content Verified**:
     - `resume_opp1_v1797579107.docx`: `4` paragraphs grounded in verified profile (`Machine Learning, Python, FastAPI, React`).
     - `cover_letter_opp1_v1_1797579107.docx`: Addressed to `Nous Research` for `AI Research Intern - Summer 2027` using verified skills.
     - `local_follow_up_drafts`: `draft_id: 4` (`local_draft_saved`).
     - `calendar_event_draft`: `draft_id: 1` (`Follow-up: AI Research Intern - Summer 2027 @ Nous Research`, `2026-12-21`).
     - `mission_report_a5e91b6b2d.md`: Valid Markdown report on disk.
     - `career_rank_opportunities`: `evaluated_count=5`, `score.total=0.595` with explicit `uncertainties`.

## 3. Adaptive Agent Orchestration Benchmark (Live)
Objective: *"Evaluate 4-bit quantization using local KB and check automation readiness"* (isolated synthetic DB + `allow_cloud_processing=True`):
| Mode | Status | Duration (ms) | Agents | Model Calls | Tools | Est. Tokens |
|---|---|---:|---|---:|---:|---:|
| `deterministic` | `completed` | **`29.32`** | `knowledge` | `0` | `1` | `66` |
| `single_agent` | `completed` | `54,085.52` | `knowledge` | `0` *(45s timeout fallback)* | `1` | `78` |
| `supervisor_multi_agent` | `completed` | `85,127.91` | `knowledge, research, flow` | `1` (`PRIME`) | `4` | `191` |

## 4. Deep Research Source Relevance (Live Public Sources)
- **Academic (`academic`)**: `arxiv.org/abs/2005.11401` (`primary_paper`, `2020-05`, `rel=0.7833`) + `arxiv.org/abs/2004.04906` (`primary_paper`, `2020-04`, `rel=0.7833`), `gaps=[]`, `references_verified=True`.
- **Technical (`comparative`)**: `fastapi.tiangolo.com` (`official_documentation`, `technology_documentation`, `rel=0.575`) + `react.dev` (`official_documentation`, `technology_documentation`, `rel=0.700`), `gaps=[]`, `references_verified=True`.
- **Career (`career`)**: `https://github.com/SimplifyJobs/Summer2025-Internships` (`career_classification="opportunity_candidate"`, `rel=0.5056`), `gaps=[]`, `references_verified=True`.

## 5. Regression Coverage & Build Verification
- **Why 3.2 stayed at 158 tests**: AEVRIT 3.2 validated via standalone evaluation scripts (`eval_rag_holdout_v32.py`) rather than adding new `pytest` test functions.
- **New AEVRIT 3.2.1 Tests**: Added `tests/unit/test_reliability_v321.py` (`4` new tests covering RAG acronym expansion/abstention, GoalContract/Verifier, Adaptive Orchestration/cache, and Deep Research authority/career-doc guard).
- **Full `pytest tests/ -q`**: **`162 passed, 2 skipped, 2 deselected, 22 warnings in 15.26s`** (`0` failures).
- **Frontend `npm run build` + `npm run lint`**: **`0 errors`** (`34` existing warnings).

## 6. Known Limitations
1. **Local Quantized LLM Hardware Benchmark**: Ollama is not installed and only `1,266 MB` physical RAM was available at audit; live local tok/s on RTX 3050 6GB remains **Blocked**. Fail-closed privacy (`refused_no_compliant_provider`) is verified.
2. **Hermes Specialist Latency**: `45s` per-specialist timeout can be exceeded under concurrent subprocess load (observed in `single_agent` fallback during live benchmark).
3. **2 Intentionally Skipped Security Tests**: `tests/security/test_human_approval.py` remains skipped while `SENDS_ENABLED=False`.
