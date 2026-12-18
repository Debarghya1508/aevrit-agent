# AEVRIT 2.1 — Real-World System Qualification

**Checkpoint**: `c498f3e` + qualification fixes  
**Date**: 2026-12-18  
**Environment**: Windows 11, Python 3.12, Node.js, NVIDIA RTX 3050 6GB GPU  

## 1. Honest Verdict
AEVRIT 2.0 is a **verified, local-first, security-hardened personal intelligence prototype** with real Gmail OAuth, real Hermes `--format stream-json` SSE execution, fast SQLite FTS5 + hashed-vector retrieval, durable DAG checkpointing, and strict human-approval gating (`SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, `CALENDAR_WRITES_ENABLED=False`).

It is **NOT yet an unrestricted autonomous production agent**:
- **Multi-Agent & DAG Planning** currently use **deterministic Python dispatch & template DAG decomposition** (`decompose_goal`, `_execute_step_work`), not free-form LLM planning or autonomous external `.docx`/calendar writes.
- **128-dim KB Vectors** are **deterministic hashed subword/word projections** (`zlib.crc32`), not transformer semantic embeddings (`synonym_hits = 0` on `"remote work flexibility"` vs `"telecommuting arrangement"`).
- **Local LLM Routing** is **unverified live on hardware** because Ollama is not installed on this machine (router truthfully reports `offline` and enforces safe refusal).
- **Desktop Packaging** is a **Python + Edge WebView2 desktop launcher** (`AEVRIT Studio.lnk`), not a standalone code-signed MSI/NSIS installer.

## 2. End-to-End Autonomous Mission (Live UI)
Executed in **Mission Board** (`http://localhost:5173/`):
> `"Find relevant AI/ML and research internships, compare them against my verified profile, shortlist suitable opportunities, prepare tailored application documents, and create follow-up reminders."`

- **Observed Execution**: Plan `bfcd91e68a1041d59df0bbc827d85d1d` completed `5/5 steps` (`checkpoint_seq: 5`, `0` console errors, `0` 5xx errors).
- **Defect Found & Fixed**: During initial live UI execution, `prepare_followup_draft` queried `Opportunity.order_by(id.desc())` (picking promotional emails `"Jia from Unstop"` / `"Internshala"`) instead of the top-ranked AI/ML roles (`Nous Research`, `Neo Tech AI`, `IBM`) from Step 3, and `synthesize_plan` did not include `rank_opportunities` output. Both were fixed in `backend/tasks/planner.py`.
- **Remaining Gap**: `decompose_goal()` does not yet automatically generate `.docx` resume/cover-letter files or `CalendarEventDraft` reminders inside the Mission Board DAG; those remain separate explicit actions in **Career Intelligence** and **Calendar**.

## 3. Summary of Verification
- **Full Test Suite**: `pytest tests/ -q` → `138 passed, 2 skipped, 2 deselected` (see `docs/CAPABILITY_MATRIX.md` for why the 2 security tests in `test_human_approval.py` remain intentionally skipped).
- **KB Scale Benchmarks (50 / 500 / 1,000 docs)**: `P@5 = 1.0` on topical/lexical queries, `P95 = 7.19 ms` (50) → `84.66 ms` (500) → `118.09 ms` (1,000). See `docs/BENCHMARK_RESULTS.md`.
- **Failure Injection**: Corrupt PDF, missing Hermes exe, 10-thread SQLite WAL contention, non-idempotent restart recovery, and browser SSRF all handled cleanly with zero DB corruption and zero duplicate external actions.
