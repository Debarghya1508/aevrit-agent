# AEVRIT 2.0 — Intelligent Model Routing

## 1. Routing Policy (`backend/routing/router.py`)
Every routing decision is evaluated and persisted in `ModelRouteLog`:
1. **Deterministic First**: Tasks with `complexity="deterministic"` route to `deterministic_code` (`model="none"`), avoiding unnecessary LLM calls.
2. **Local / Private Routing**: Tasks with `sensitivity in ("private", "restricted")` route strictly to a qualified local Ollama model (`127.0.0.1:11434`) when available.
3. **Safe Refusal**: If `sensitivity in ("private", "restricted")`, no qualified local model is running, and `allow_cloud_processing=False`, the router returns `allowed=False` (`decision="refused_no_compliant_provider"`) — never silently falling back to cloud.
4. **Authorized Cloud Routing**: Public tasks or explicitly cloud-authorized tasks route to the configured Hermes provider (`gemini-3.5-flash-lite`).

## 2. Hardware Qualification (RTX 3050 6GB)
- `probe_local_ollama()` checks `http://127.0.0.1:11434/api/tags` with a `0.6s` timeout.
- Local models are qualified against a `5.0 GB` safe VRAM budget (`RTX_3050_VRAM_GB = 6.0`, reserving ~1 GB for OS and Studio UI). Models exceeding `5.0 GB` are flagged `exceeds_vram_budget`.
