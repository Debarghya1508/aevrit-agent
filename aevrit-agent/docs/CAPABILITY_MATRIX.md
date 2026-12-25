# AEVRIT 2.1 — Capability Matrix

> NEXUS update: a bundled one-shot stdio MCP echo was exercised in an isolated browser. General MCP/plugin management and authenticated central orchestration remain incomplete; see [qualification](../AEVRIT_NEXUS_FINAL_QUALIFICATION.md).

Classification definitions:
- **LIVE VERIFIED**: Observed end-to-end in live browser UI / running backend with real data.
- **AUTOMATED TEST VERIFIED**: Verified via automated `pytest` against real SQLite/FastAPI codepaths.
- **MOCK VERIFIED**: Verified using mocked subprocess/HTTP transport (`run_prompt_stream`, `MockTransport`).
- **PARTIALLY IMPLEMENTED**: Core mechanism works, but relies on deterministic templates or lacks full autonomous wiring.
- **BLOCKED**: Cannot run live due to missing external dependency/hardware runtime or intentional security gate.

| Phase | Capability | Classification | Evidence & Notes |
|---|---|---|---|
| **10** | Real-time Hermes SSE streaming & telemetry | **LIVE VERIFIED** | Verified `hermes.exe --format stream-json` in Agent Workspace (`PHASE10_OK`, `16.9s`, `13641` tokens, `local-f96e`). |
| **10** | SSE reconnection (`?after_seq=N`), cancel & startup recovery | **MOCK VERIFIED** | Verified in `test_agent_runs_sse.py` with mocked `run_prompt_stream`; startup `recover_interrupted_runs()` runs in `lifespan`. |
| **11** | Incremental local KB ingestion & FTS5+hashed-vector search | **LIVE VERIFIED** | Verified in UI (`6 docs`, `5.26 ms`) + 50/500/1000-doc scale benchmarks (`P@5=1.0`, `P95=118.09 ms`). |
| **11** | True transformer semantic similarity (synonyms) | **NOT IMPLEMENTED** | Current 128-dim vectors are `zlib.crc32` hashed projections (`synonym_hits=0`). |
| **11** | Grounded RAG privacy boundary (`allow_cloud=False`) | **AUTOMATED TEST VERIFIED** | Verified in `test_knowledge_phase11.py` (`privacy_blocked=True`). |
| **11** | Advanced memory (categories, contradiction, consolidation) | **AUTOMATED TEST VERIFIED** | Verified in `test_knowledge_phase11.py` (`conflicts_with_verified_fact`). |
| **12** | Logical agent registry & tool permission guards | **LIVE VERIFIED** | All 6 agents & permission checks verified in UI and `test_multi_agent_phase12.py`. |
| **12** | Free-form LLM multi-agent reasoning | **PARTIALLY IMPLEMENTED** | `coordinator.py` dispatches deterministic Python handlers rather than per-specialist Hermes LLM loops. |
| **13** | DAG cycle detection, checkpoints, budgets, restart recovery | **LIVE VERIFIED** | Verified in Mission Board UI (`5/5 steps`, `ckpt #5`) + `test_task_planner_phase13.py` (incl. `idempotent=False` guard). |
| **13** | Autonomous `.docx` + calendar reminder creation in DAG | **PARTIALLY IMPLEMENTED** | `.docx` generation & calendar drafts work in Career/Calendar pages, not yet auto-invoked inside `decompose_goal()`. |
| **14** | Authorized read-only Browser Intel, SSRF/CAPTCHA guards | **LIVE VERIFIED** / **MOCK VERIFIED** | Live public fetch (`api.github.com`, `example.com`) verified in UI; CAPTCHA halt verified via `MockTransport`. |
| **15** | Proactive notifications, deduplication, watermarks, UI drawer | **LIVE VERIFIED** | Live `POST /api/notifications/scan` → 200 OK (`2` alerts), dedup & watermark verified in `test_proactive_phase15.py`. |
| **16** | Skill governance, eval metrics & before/after comparison | **LIVE VERIFIED** / **AUTOMATED TEST VERIFIED** | Metrics modal verified in UI; eval deltas & governance blocks verified in `test_skill_optimization_phase16.py`. |
| **17** | Deterministic, cloud & safe-refusal model routing | **LIVE VERIFIED** | Verified in Model Routing UI (`refused_no_compliant_provider`, `deterministic`). |
| **17** | Live local Ollama RTX 3050 6GB model benchmark | **BLOCKED** | Ollama binary/models not installed on target machine; router truthfully reports `offline`. |
| **18** | Single-instance Windows WebView2 launcher, tray & shortcut | **AUTOMATED TEST VERIFIED** | Mutex, `/api/health`, SPA serving, and `AEVRIT Studio.lnk` verified; unsigned Python launcher (not standalone MSI). |
| **19** | External send/publish/calendar-write blocking | **AUTOMATED TEST VERIFIED** | `test_publish_endpoints_blocked_by_default` fixed & passing (`403`). 2 tests in `test_human_approval.py` remain intentionally `SKIPPED` while `SENDS_ENABLED=False` (Option B). |
