# NEXUS tool permissions — initial catalog

> Later update: the explicitly registered bundled `mcp.reference.echo` is also available as a public read-only tool. See `NEXUS_MCP_GUIDE.md` and `NEXUS_SECURITY_MODEL.md`; prior two-tool-only descriptions below are historical.

Each built-in's persisted enabled state is checked at dispatch. Disabling denies execution through both the test endpoint and the narrow PRIME routine; denial is logged without arguments. The lock applies within one process and does not guarantee coordination across multiple workers. No client-provided agent identity is trusted.

The only NEXUS testable catalog entries are `builtin.calculator` and `builtin.datetime`: both are fixed, public, read-only handlers with no filesystem, credential, network or external-write capability. Inputs are validated; calculator syntax, complexity and numeric size are bounded. The calculator does not use Python `eval`. Tool IDs outside the allowlist are rejected. Activity records include only ID, status and elapsed time, not input or output.

This narrow test API is not an authenticated agent execution gateway. It accepts no agent identity and does not authorize sensitive data, user files, MCP commands, workflows, or external actions. Existing agent, privacy, skill and approval controls continue on their existing paths; catalog declarations do not supersede them. Timeouts, output limits and resource controls for arbitrary future tools are not implemented. Same-machine clients can access existing loopback APIs under the application's documented trust model.
