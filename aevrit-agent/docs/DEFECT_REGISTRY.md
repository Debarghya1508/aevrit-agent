# AEVRIT 3.2.2 — Defect Registry (`docs/DEFECT_REGISTRY.md`)

| ID | Area | Severity | Root Cause | Resolution | Regression Test / Evidence |
|---|---|---|---|---|---|
| **DEF-01** | `hermes_client.py` / `router.py` | **High** | `runtime_status()` executed a live `run_prompt("Reply with exactly: OK")` (12.7s) on every status/provider check, causing `/api/routing/providers` to take ~38s and `Models.tsx` to render empty initially. | Added `live_probe=False` fast EXE check + 300s cache in `hermes_client.py` (`0.07 ms`) and `settings.hermes_default_model` lookup in `router.py` (`893.05 ms` total). | `test_hermes_fast_status_and_redacted_diagnostics` |
| **DEF-02** | `backend/main.py` | **Medium** | Duplicate `@app.get("/api/connect/linkedin/auth/status")` registered at lines 2704 and 2748. | Removed duplicate route at line 2748 (`190` unique routes). | Route uniqueness audit |
| **DEF-03** | `Knowledge.tsx` | **Medium** | `<select className={inputClass}>` (`w-full`) inside flex row crushed `Label (optional)` input to ~28px. | Added `min-w-0` to input and `shrink-0` auto-width styling to `<select>`. | `npm run build` (`0` errors) |
| **DEF-04** | `MissionBoard.tsx` & `Agents.tsx` | **Low** | Long Windows file paths and JSON strings clipped inside `<pre>` blocks. | Added `whitespace-pre-wrap break-all`. | `npm run build` (`0` errors) |
| **DEF-05** | `Connect.tsx` | **Medium** | Top Gmail/Calendar cards could show `offline` if standalone auth status call lagged/errored despite `/api/integrations` reporting `connected: true`. | Added fallback to `integ.gmail` and `integ.calendar` in `Connect.tsx`. | Live `/api/integrations` verified (`gmail: True`, `calendar: True`) |
| **DEF-06** | `backend/career/ranking.py` | **Medium** | Expired deadlines and tech-doc URLs were not explicitly flagged with availability/freshness status. | Added `is_expired`, `is_remote`, `availability_status`, and `freshness`. | `test_career_expired_freshness_and_tech_doc_guards` |
