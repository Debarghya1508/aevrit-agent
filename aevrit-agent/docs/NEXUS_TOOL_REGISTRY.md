# NEXUS tool registry status

The fixed catalog contains `builtin.calculator`, `builtin.datetime`, and, after explicit reference-server registration, `mcp.reference.echo`. Tool enablement is persisted, but definitions are bundled code, not a general persistent registry. The reference tool uses a fresh local stdio process per call. Existing application and MCP tools remain on their original paths; see `NEXUS_ARCHITECTURE.md` for the source inventory.

Tools cannot currently be dynamically registered, updated or removed. Adding a fixed tool requires implementation, input/output validation, permission and privacy review, tests and an explicit catalog change. Do not treat the public test endpoint as authenticated agent access.
