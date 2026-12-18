# AEVRIT 3.0 — Vault Security & Threat Model (Phase 28)

## 1. What IS Protected
- **OAuth Tokens & Local Secrets**: Protected via OS-backed Windows DPAPI (`CryptProtectData` / `CryptUnprotectData` bound to the active Windows user account) and per-user `icacls` ACLs.
- **Secret Scrubbing**: `sanitize_memory_text()` strips OAuth tokens, API keys, bearer headers, and SSNs before persistence in SQLite `MemoryEntry` or `KnowledgeChunk`.
- **Scoped Agent Memory**: `scoped_memory_retrieve(agent_id, ...)` enforces each agent's `memory_access_policy` (`read_none`, `approved_prefs_only`, `read_task_outcomes`, `read_approved_and_verified`).
- **Cloud Egress Boundary**: `allow_cloud_processing=False` blocks private/restricted RAG synthesis and private model routing (`refused_no_compliant_provider`).
- **Untrusted Input Framing**: Documents, emails, webpages, and learned skills are treated strictly as passive data (`<UNTRUSTED_*_DATA>`) and stripped of prompt-injection patterns.

## 2. What IS NOT Protected (Honest Boundaries)
- **Local SQLite Database File (`data/aevrit.db`)**: Relies on Windows OS user-profile directory ACLs and loopback-only (`127.0.0.1`) service binding rather than SQLCipher full-database encryption. A process running as the same unlocked Windows user can read `data/aevrit.db`.
- **Unauthenticated Localhost Human Login**: `POST /api/human/login` remains a localhost-only prototype session; therefore `SENDS_ENABLED=False`, `PUBLISHES_ENABLED=False`, and `CALENDAR_WRITES_ENABLED=False` remain disabled by default.
