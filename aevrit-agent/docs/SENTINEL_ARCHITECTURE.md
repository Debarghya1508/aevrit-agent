# SENTINEL architecture — screenshot import checkpoint

An in-process `SessionContextRegistry` supports isolated session capabilities, explicit per-item agent grants, deletion and expiration. It is not connected to an agent or UI transport; a trusted identity binding is required before exposing it. Capture and desktop action APIs are not registered.

The workspace can request direct local Ollama analysis, deterministic date extraction and literal matching against verified profile skills. Explicitly approved notes are written under the configured documents directory and indexed as private Knowledge using local hashed embeddings. No local API flag independently proves human presence; these routes inherit the existing same-machine trust boundary.

Studio now provides a screenshot-import workspace and local Windows OCR endpoint; it never captures the desktop itself. `backend/sentinel/context.py` defines a separate in-memory, bounded context store with disabled-by-default state, application-name exclusion for metadata snapshots, caller-provided text provenance, and deletion/stop cleanup. `backend/sentinel/windows.py` contains on-demand Windows foreground process/window and display metadata adapters. The store has no registered API, scheduler, agent tool or frontend access. No screen pixels, files or clipboard are read by these components.

The `user_authorized` flag is an internal precondition, **not** proof of human presence or a security boundary. A future integration must establish trustworthy desktop/user authorization and agent-scoped access before exposing these primitives. Exclusion checks currently apply to a metadata snapshot only and do not qualify any screen-capture mechanism.

Still required: trusted consent and revocation, correct process/window exclusion during actual capture, user-selected capture regions, accurate capture indicator, protected agent context, permitted action registry, broader workspace and privacy integration, synthetic integration tests and live synthetic qualification. No VISION, VOICE or NEXUS expansion is included. Do not claim a complete SENTINEL capability until these are implemented and qualified.
