# Sentinel and Nexus follow-up qualification

**Sentinel: C — incomplete. Nexus: C — incomplete.** These verdicts apply to the full requested scope, not to the already-working narrower workflows.

## Changes

Sentinel rejects zero-byte images and starts a ten-minute browser-state lifetime when either text or an image is first added. Editing continues to invalidate stale OCR or analysis results. Deletion and navigation discard temporary browser state; deliberately saved Knowledge and sent chat messages remain separately persistent. Local model routing and the screenshot-import pipeline are unchanged. The timeout is not a hard guarantee against browser suspension or an independently authenticated deletion boundary.

Nexus uses a short SQLite immediate transaction to serialize each supported tool admission against state changes in processes sharing the same database. Disable prevents admissions after its commit. Previously admitted operations may finish; no in-flight cancellation is claimed. Different databases and same-user arbitrary code are outside this guarantee. `career.opportunities` reads bounded fields from locally saved Career records, excludes synthetic/demo-labelled sources, omits application notes and descriptions, and marks results untrusted and potentially outdated. It does not discover, rank, call a model, or write to an external account. It is available through Studio only and logs metadata, not record content. The catalog timeout is descriptive, not an enforced deadline for this local service.

## Verification and limits

The initial full suite inherited the user's cloud configuration and produced privacy-test failures. Tests now override cloud permission, Calendar write policy, account credentials and Calendar scope as well as isolating the database, token, document, skills and Hermes paths. The final isolated full run passed **277 tests, with 2 live-Hermes tests deselected and 26 warnings**. Isolated targeted tests verified the adapter and separate-process disable behavior. Frontend production build, including TypeScript, and lint passed with existing warnings. The first post-adapter full run exposed an outdated fixed catalog expectation; the expectation was corrected before the final run.

The browser could not connect to the isolated preview server from the available browser environment. No new interactive screenshot/OCR/Knowledge or Nexus Studio demonstration is claimed. Earlier live screenshot/OCR/Ollama evidence remains in the existing Sentinel report and applies to that earlier build. No new latency, CPU, RAM or GPU measurements were obtained.

Native window/display/region capture, capture-time exclusion, independently trusted consent, protected agent-scoped context grants, and desktop actions are not implemented. The context registry does not authenticate caller identity. PRIME and Mission Board retain the existing narrow Knowledge path; Forge does not execute a Nexus step. The reference MCP is one-shot stdio, not a persistent connection or a third-party sandbox. General server/extension lifecycle and additional adapters remain open. No blanket governance of other app paths is claimed.

The live Calendar-write setting was observed enabled; email sending and LinkedIn publishing were observed disabled. No settings were changed and no real event, communication or post was created during this work. The initial full-suite configuration-leak finding is a test isolation issue, not proof of an external disclosure; its exact production-side effects cannot be inferred solely from test outcomes.

The original uncommitted files and untracked assets were backed up privately, and checkpoint `checkpoint/codex-sentinel-nexus-234d84b` preserves the starting commit. Production desktop assets have not been replaced and the backend has not been restarted for this milestone; the new source changes are therefore not yet qualified in the installed desktop app. The user's pre-existing work remains in the working tree.
