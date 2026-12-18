# AEVRIT 3.2 — Self-Healing RAG Evaluation (`docs/RAG_EVALUATION.md`)

## Architecture (`backend/knowledge/rag.py`)
1. Query intent analysis (`factual`, `procedural`, `multi_hop`, `comparative`).
2. Hybrid retrieval (`hybrid_search` combining FTS5 BM25 + `BAAI/bge-small-en-v1.5` 384-dim ONNX + RRF + reranking).
3. Retrieval relevance evaluation combining `vector_sim` and content-term `term_coverage` (not nearest-neighbor alone).
4. Bounded 1-step corrective retrieval & query reformulation (`or_mode=True` / sub-queries).
5. Contradiction detection across opposing polarity terms.
6. Claim-level `[Source N]` citation verification & abstention (`insufficient_evidence=True`, `abstained=True`).

## Calibration Methodology
- Thresholds (`sim >= 0.70`, or `sim >= 0.62` with `term_coverage >= 0.30`, or exact `AND` FTS5 match) were calibrated exclusively on an independent 12-query development set (`dev_cal.py`: answerable `0.8212–0.9193`, same-domain unanswerable `<= 0.6886`). Neither the 108-query regression benchmark nor the 72-query holdout set was used for threshold tuning.

## Results: 108-Query Regression Benchmark (`scripts/eval_rag_100plus.py`)
| Metric | AEVRIT 3.1 Baseline | AEVRIT 3.2 Self-Healing |
|---|---:|---:|
| Answerable Fact Accuracy | `97.78%` | `93.33%` |
| Answerable Citation Accuracy | `100.00%` | `96.67%` |
| Unanswerable Rejection Rate | `22.22%` | **`100.00%`** |
| **Overall Answer Correctness** | `85.19%` | **`94.44%`** |

## Results: Fresh 72-Query Unseen Holdout (`scripts/eval_rag_holdout_v32.py`)
- **Corpus**: `12` unseen documents (FlashAttention-2, Raft, gRPC, eBPF XDP, ROS 2 DDS, CRISPR-Cas9, Rust, Kafka ISR, SPIFFE/SPIRE, Speculative Decoding, DuckDB, OAuth 2.1 PKCE).
- **Unanswerable Rejection Rate**: **`100.00%`** (`12/12`)
- **Answerable Citation Accuracy**: **`91.67%`** (`55/60`)
- **Answerable Fact Accuracy**: **`86.67%`** (`52/60`)
- **Overall Correctness**: **`88.89%`** (`64/72`)
- **Latency**: `P50 = 11.52 ms`, `P95 = 25.30 ms`
