# AEVRIT 3.2 — Deep Research Quality (`docs/RESEARCH_QUALITY.md`)

## Enhancements (`backend/research/engine.py`)
- **Source Authority Classification**: Distinguishes `primary_paper` (`arxiv.org/abs/`, `doi.org/`), `official_documentation`, `verified_local`, and `secondary_or_repo`.
- **Career Opportunity vs. Tech Docs Guard**: Classifies `fastapi.tiangolo.com`, `react.dev`, `pypi.org`, etc. as `technology_documentation` rather than `opportunity_candidate`, explicitly flagging when no real internship listings were found.
- **Publication Date & Deduplication**: Extracts `YYYY-MM` / `YYYY` dates (e.g. `2020-05` for `arxiv.org/abs/2005.11401`) and deduplicates by SHA-256 content signature.
- **Epistemic Separation & Entailment**: Reports separate `Verified Facts`, `Reasoned Conclusions`, `Uncertain Claims`, and `Missing Information & Knowledge Gaps`, with claim-level `[Source N]` entailment verification.

## Live Verification Evidence
- `mode="career"` with `https://fastapi.tiangolo.com/`: Classified as `authority="official_documentation"`, `career_classification="technology_documentation"`, and emitted gap `"No genuine internship/job opportunity listings found; retrieved sources are documentation or general references."`
- `mode="academic"` with `https://arxiv.org/abs/2005.11401`: Classified as `authority="primary_paper"`, `publication_date="2020-05"`, `references_verified=True`.
- `pytest tests/unit/test_deep_research_phase26.py -v` -> **`2 passed`**.
