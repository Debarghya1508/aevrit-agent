# AEVRIT 2.1 — Benchmark & Failure Injection Results

Measured on Windows 11, Python 3.12, SQLite WAL, isolated temporary database (`qualify_benchmarks.py`).

## 1. Knowledge Base Scale Benchmarks (50 / 500 / 1,000 Documents)
| Dataset Size | Index Time | ms / doc | Incremental Skip (0 changes) | Precision@5 (20 queries) | P50 Latency | P95 Latency | Update & Delete Sync |
|---|---:|---:|---:|---:|---:|---:|---|
| **50 docs** | `1,160.42 ms` | `23.21 ms` | `80.21 ms` (`50` skipped) | `1.0000` | `5.17 ms` | `7.19 ms` | Pass (`updated=True`, `deleted=True`) |
| **500 docs** | `10,804.68 ms` | `21.61 ms` | `802.10 ms` (`500` skipped) | `1.0000` | `29.39 ms` | `84.66 ms` | Pass (`updated=True`, `deleted=True`) |
| **1,000 docs** | `17,240.01 ms` | `17.24 ms` | `1,747.80 ms` (`1000` skipped) | `1.0000` | `68.84 ms` | `118.09 ms` | Pass (`updated=True`, `deleted=True`) |

### Semantic vs. Lexical Evaluation
- Query `"telecommuting arrangement"` against doc containing `"telecommuting arrangement"`: `1` hit.
- Query `"remote work flexibility"` against doc containing `"telecommuting arrangement"`: `0` hits.
- **Conclusion**: The 128-dim vectors (`backend/knowledge/embeddings.py`) are deterministic hashed subword/word projections, not semantic transformer embeddings.

## 2. Failure Injection Results
| Scenario | Observed Result |
|---|---|
| **Corrupted `.pdf` + unsupported `.exe`** | `indexed: 1` (`valid.txt`), `errors: 1`, `db_intact: True` |
| **Missing Hermes executable** | `HermesResult(ok=False, error="Hermes executable not found")` |
| **10-thread concurrent SQLite WAL writes** | `0` lock/contention errors across 20 concurrent writes |
| **Backend restart during non-idempotent DAG step** | `recover_interrupted_plans()` → `resume_plan()` → `status="approval_required"` (no blind retry) |
| **Browser SSRF (`http://127.0.0.1:8000/api/health`)** | `status="blocked"` (`Blocked private/loopback host '127.0.0.1' (SSRF protection)`) |
