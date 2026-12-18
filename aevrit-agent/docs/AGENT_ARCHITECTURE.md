# AEVRIT 2.0 — Agent Architecture

## 1. Real-Time Execution Runtime (Phase 10)
- **Hermes Integration (`backend/core/hermes_client.py`)**: Executes `hermes.exe chat -q <prompt> --format stream-json` with `--resume <hermes_session_id>` for multi-turn continuity and cooperative `threading.Event` cancellation.
- **Durable Run Persistence (`AgentRun`, `AgentRunEvent`)**: Every agent turn creates a persistent `AgentRun` record and ordered `AgentRunEvent` rows (`run_started`, `response_delta`, `tool_started`, `tool_completed`, `run_completed`, `run_failed`, `run_cancelled`).
- **SSE Streaming & Recovery (`backend/main.py`, `backend/core/agent_service.py`)**: `GET /api/agent/runs/{run_id}/stream?after_seq=N` replays missed events on reconnect. On startup, `recover_interrupted_runs()` marks stale `running`/`queued` runs as `interrupted`.

## 2. Logical Multi-Agent Intelligence (Phase 12)
Six logical specialist identities share the Hermes/backend runtime (`backend/agents/registry.py`):
- **AEVRIT PRIME (`prime`)**: Supervisor & Orchestrator (`can_delegate=True`).
- **AEVRIT CAREER (`career`)**: Opportunity evaluation, ranking, and verified document metadata.
- **AEVRIT COMM (`comm`)**: Inbox status & approval-gated local draft preparation.
- **AEVRIT RESEARCH (`research`)**: Hybrid KB + verified memory retrieval.
- **AEVRIT FLOW (`flow`)**: Scheduled jobs & upcoming deadline coordination.
- **AEVRIT WATCH (`watch`)**: Operational health & failed run detection.

## 3. Coordination & Anti-Loop Guards (`backend/agents/coordinator.py`)
- `MAX_DELEGATION_DEPTH = 1` (specialists cannot delegate recursively).
- `MAX_WORKERS_PER_MISSION = 4` (bounded parallel execution via `ThreadPoolExecutor`).
- `is_tool_permitted(agent_id, tool_name)` enforces per-agent tool boundaries before execution.
- All delegations are persisted in `MultiAgentMission` and `AgentDelegation` tables.
