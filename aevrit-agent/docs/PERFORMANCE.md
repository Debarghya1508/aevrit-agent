# AEVRIT 2.0 — Performance Measurements

Measured on target Windows 11 laptop (NVIDIA RTX 3050 6GB GPU, Python 3.12, SQLite WAL).

## Measured Benchmarks (Dec 18, 2026)
- **Database Initialization (`init_db`)**: `70.89 ms` (creates/verifies all tables + FTS5 virtual table).
- **Local KB Indexing (`docs/`, 6 Markdown files, 53 chunks)**: `146.91 ms` (SHA-256 + chunking + 128-dim local embeddings + FTS5 insert).
- **Hybrid FTS5 + Vector Retrieval (`hybrid_search`)**: `7.39 ms` (benchmark script) / `5.26 ms` (live browser RAG query on `docs/`).
- **Model Router Deterministic Evaluation**: `0.01 ms`.
- **Model Router Safe Refusal (including 0.6s Ollama loopback probe timeout)**: `810.06 ms` (live browser).
- **Multi-Agent Benchmark Mission (Career + Research + Comm parallel)**: `28 ms` total wall time (live browser).
- **Backend Idle RSS Memory**: `63.22 MB` (`python.exe` uvicorn worker observed via `Get-Process`).
- **GPU VRAM Overhead (KB Embeddings & OBSIDIAN Core)**: `0 MB` extra VRAM (128-dim hashed subword vectors run on CPU; `IntelligenceCore` supports low-power static mode and `prefers-reduced-motion`).
