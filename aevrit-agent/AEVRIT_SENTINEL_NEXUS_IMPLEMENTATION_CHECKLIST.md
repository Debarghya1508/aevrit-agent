# Sentinel and Nexus implementation checklist

Starting point: branch `codex/handover-audit`, commit `234d84b`; checkpoint `checkpoint/codex-sentinel-nexus-234d84b`. Existing modified and untracked files were copied to a private local backup before overlapping edits.

- Sentinel: browser-selected image, local Windows OCR, editable text, local Ollama or deterministic analysis, explicit Knowledge save and unsent chat draft. Screenshot/text state lives in the browser; saved notes and sent chats persist separately. Backend OCR and analysis are loopback API routes. In-flight results are discarded on edits, not cancelled.
- Native capture, capture exclusions, trusted independent consent, and general agent context access are not implemented. The existing context registry does not authenticate agent identity. Do not expose a general agent context API on that basis.
- Nexus: fixed catalog, local calculator/time, bundled one-shot stdio reference, and local lexical Knowledge search. Studio, fixed PRIME routine and Mission Board Knowledge step call narrow wrappers. Existing Forge compiles and simulates workflows and schedules an existing briefing; it does not run arbitrary compiled Nexus steps.
- Nexus state and metadata activity use SQLite. The application relies on loopback and in-process component selection; these are not protection from arbitrary same-user code. Other application operations bypass Nexus. The bundled reference's integrity check and subprocess are not an OS security sandbox.
- Knowledge filters restricted documents before the FTS candidate limit. Private excerpts are returned only through the existing local path, labeled untrusted, and may persist in mission checkpoints. Tool activity excludes inputs and content.
- Shared-service risk: production settings, OAuth credentials, Calendar policies, databases, Knowledge indexes and scheduled jobs must not be altered for tests. Test configuration must override live `.env` settings as well as isolate paths.
- Before this milestone, cross-process state changes could race execution. This milestone coordinates admission and disabling using short SQLite write transactions; admitted work can finish after disable.
- Remaining: safe native capture and exclusion enforcement; authenticated context grants; genuinely managed reviewed MCP lifecycle and extension isolation; useful additional adapters and real Forge execution; interactive and desktop qualification.

Follow-up: `career.opportunities` provides a bounded, local-only Studio read of saved non-demo records. It does not run discovery or ranking, and is not connected to PRIME, missions or Forge. Automated qualification uses isolated records; the browser preview could not reach its isolated local server in this environment.
