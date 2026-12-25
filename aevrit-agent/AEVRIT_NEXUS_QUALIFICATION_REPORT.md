# AEVRIT NEXUS qualification — initial catalog, incomplete

> Later checkpoint: the bundled reference MCP tool is now supported through a one-shot local connection. See [latest qualification](AEVRIT_NEXUS_FINAL_QUALIFICATION.md); this document records earlier milestones.

## Operational follow-up checkpoint

The existing calculator and date/time tools now have SQLite-backed enable/disable state. Their fixed dispatcher checks state before execution; disabled attempts return 403 and produce a metadata-only denial record. A narrow PRIME coordinator routine recognizes multiplication and current-time requests and calls the same dispatcher under the existing PRIME allowlist; it does not accept a caller-provided agent identity. It is not an authenticated generic agent gateway. A lock coordinates tool state and execution inside one process; cross-process disable/execute races have not been qualified.

In an isolated browser/database, PRIME selected `builtin.calculator` for `Calculate 125 multiplied by 24` and returned the actual result `3000`. Disabling it changed its UI status, and the same PRIME request returned `Tool is disabled`; re-enabling succeeded. The synthetic MCP stdio SDK test remains separate from this UI workflow.

The latest isolated backend regression passed **208 tests, 2 deselected, 26 warnings**, including a separate-process check of persisted disabled state. Frontend build and lint passed; lint warnings remain. The test output directory was outside production `dist`.

MCP server management, persistent plugin management, integration of private application tools, authenticated agent identity, generic execution limits/timeouts, Mission Board and Forge integrations, and the complete requested MCP/plugin demonstration remain unimplemented. The two public built-ins are the only tools on the new dispatcher. Existing integrations remain on their prior paths. No plugin or unreviewed server execution was added.

The previously documented isolated Hermes version attempt failed because its dependency environment was not committed for that isolated home. Executable metadata did not expose a version; production Hermes state was not modified and no repair was attempted. This does not establish that production Hermes is broken or prove its MCP connectivity.

## Implemented and observed

- A fixed NEXUS catalog contains bounded calculator and local/UTC time handlers, with schemas, provider, sensitivity, side-effect and approval metadata. The Studio `Nexus Tools` page can test these two handlers and show persistent, metadata-only activity. Invalid arguments and unknown tool IDs are rejected.
- Structural plugin manifest validation rejects unknown fields and duplicate tool IDs. It never installs, registers, executes or grants access to a plugin.
- In an isolated browser/database, `(12 + 8) / 4` returned `5` and a success activity row appeared; one displayed handler duration was 0.56 ms. Sentinel navigation and its existing controls still rendered. This is a single observation, not a performance benchmark.
- A fixed synthetic local stdio MCP server was initialized, discovered and called through the installed MCP 2.3.0 SDK in an isolated automated test. This did not register a server in Hermes or provide NEXUS MCP management.
- The isolated backend suite passed **205 tests, 2 deselected, 26 warnings**. Frontend production build and lint passed using isolated build output; lint emitted warnings.

## Limitations and remaining work

This is not full NEXUS qualification. A general unified registry and dispatch boundary, authenticated agent scope, MCP connection management/reconnection/HTTP, persistent plugin management, reviewed activation and process isolation, generalized timeout enforcement, execution of existing MCP/skills/workflows through the catalog, broader intelligent selection, Mission/Forge integration and the requested end-to-end live demonstration remain unimplemented. Tool enable/disable and a narrow PRIME routine exist only for the two public built-ins. No new external writes or agent-accessible shell execution were added.

The current `hermes --version` attempt with an isolated Hermes home requested dependency-environment repair; no repair or change to Hermes state was made, so the installed Hermes version and production MCP connectivity were not independently confirmed. The existing agent and privacy boundaries are documented in `docs/NEXUS_ARCHITECTURE.md`; the catalog test endpoint is limited to public read-only built-ins and is not an authenticated agent gateway.

Discovery latency, MCP connection latency, selection accuracy, recovery and resource consumption were not benchmarked. Do not label SDK unit/integration evidence as a production MCP connection. Existing Sentinel screenshot intelligence and its known native-capture limitations remain unchanged. `checkpoint/pre-nexus-795bc7e` preserves the pre-NEXUS commit; the untracked Windows adapter, desktop assets and LinkedIn callback server were not modified.
