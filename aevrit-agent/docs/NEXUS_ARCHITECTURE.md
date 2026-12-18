# NEXUS architecture — initial catalog checkpoint

The catalog now supports one explicitly registered bundled stdio MCP reference tool. Studio can probe its schema, test it and toggle its enabled state; each process exits after its operation. PRIME can select it for a narrowly specified public echo request. This is not general MCP management or a unified agent gateway. See `NEXUS_MCP_GUIDE.md` and `NEXUS_SECURITY_MODEL.md`.

The two built-ins now persist enable/disable state in the additive `nexus_tool_states` table. PRIME has a deterministic routine for narrow multiplication and current-time commands, checked against PRIME's existing allowlist and executed through the same dispatcher. The guard and state update are synchronized within a single Python process only; the API does not authenticate agent identity or provide generalized private tool execution.

The fixed registry in `backend/nexus/catalog.py` includes calculator, local/UTC time, and the optional bundled reference echo, with declared schemas and risk metadata. A narrow test endpoint validates inputs and dispatches only those public, read-only handlers. Tool test metadata (ID, status, duration) is written to the existing `ActivityLog` table without recording input or output. The Studio workspace displays these tools and their test activity.

This is **not a unified execution boundary**. Existing specialists use `backend/agents/registry.py` and `coordinator.py`; Mission Board uses `backend/tasks/planner.py`; Forge has its own allowlist in `backend/forge/builder.py`; governed skills use `backend/skills/manager.py`; MCP wrappers apply `backend/core/privacy.py` where implemented. Existing paths are unchanged. Catalog tests do not accept or authenticate agent identity and do not dispatch to those paths. Declared tool timeouts are metadata, not a general hard-timeout mechanism; bounded arithmetic avoids unbounded operators and large syntax trees.

MCP SDK 2.3.0 was available locally. A fixed synthetic stdio server was actually launched in an isolated test, initialized, discovered and called; this is an SDK interoperability test, not registered-server management or a NEXUS production connection. The `hermes --version` check with an isolated `HERMES_HOME` did not return a version and requested environment repair; no repair was performed. Project documentation historically names Hermes 1.0.5, which was not independently requalified here. MCPServer's installed `run` signature lists stdio, SSE and streamable HTTP, but no HTTP connection was tested.

## Existing source inventory

The following identifiers are taken from source definitions, not claims that every integration is presently connected:

- Gmail MCP (`backend/integrations/gmail/tools.py`, wrapped by `mcp_servers/gmail_tools`): `gmail_connection_status`, `gmail_list_messages`, `gmail_search_messages`, `gmail_get_message`, `gmail_get_thread`, `gmail_get_attachment`, `gmail_summarize_inbox`, `gmail_classify_messages`, `gmail_extract_deadlines`, `gmail_create_draft`, `gmail_list_drafts`, `gmail_prepare_reply`, `gmail_request_send_approval`.
- Career MCP (`mcp_servers/career_tools`): `career_discover_opportunities`, `career_list_opportunities`, `career_rank_opportunities`, `career_get_opportunity`, `career_shortlist_opportunity`, `career_get_application_status`, `career_get_due_followups`.
- Document MCP (`mcp_servers/document_tools`): `documents_get_verified_profile`, `documents_generate_resume`, `documents_generate_cover_letter`, `documents_list_versions`.
- Productivity MCP (`mcp_servers/productivity_tools`): `automation_list_jobs`, `automation_request_job_execution`, `productivity_generate_briefing`, `memory_get_approved_preferences`, `memory_retrieve_relevant`, `skills_list_available`, `skills_execute`, `calendar_connection_status`, `calendar_list_events`, `calendar_get_reminders`.
- Specialist registry additionally declares `agent_delegate`, `agent_list_runs`, `automation_list_runs`, `calendar_suggest_event`, `knowledge_query`, `knowledge_search`, `local_draft_create`, `mission_generate_report`, `system_health`. These are logical permissions, not evidence that a generic tool dispatcher implements all of them.
- Forge additionally allows `notifications_scan`; its other identifiers overlap those above. Mission Board's fixed execution mapping is in `backend/tasks/planner.py` and overlaps the specialist registry.

Plugin manifests receive structural Pydantic validation in `backend/nexus/manifest.py`; the nested JSON schemas are not yet validated as JSON Schema, and no installation, permission approval, isolation or execution is provided. See `NEXUS_PLUGIN_SDK.md` and `TOOL_PERMISSIONS.md` before proposing extensions.
