"""Unit tests for Phase 10 real-time agent runs, SSE streaming, cancellation, and recovery."""

import json
import threading
import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.core import agent_service, hermes_client
from backend.core.hermes_client import HermesResult
from backend.database.models import AgentRun, AgentRunEvent, ChatSession
from backend.database.session import init_db, session_scope
from backend.main import app


@pytest.fixture(autouse=True)
def _cleanup_agent_runs():
    yield
    with session_scope() as db:
        db.query(AgentRunEvent).delete()
        db.query(AgentRun).delete()


def _parse_sse(text: str) -> list[dict]:
    """Parse SSE text into a list of {id, event, data} dicts."""
    events: list[dict] = []
    for block in text.strip().split("\n\n"):
        if not block.strip():
            continue
        ev: dict = {}
        for line in block.splitlines():
            if line.startswith("id: "):
                ev["id"] = int(line[4:].strip())
            elif line.startswith("event: "):
                ev["event"] = line[7:].strip()
            elif line.startswith("data: "):
                ev["data"] = json.loads(line[6:].strip())
        if ev:
            events.append(ev)
    return events


def test_agent_run_sse_stream_and_replay(monkeypatch):
    """Creating a run streams real events via SSE and supports ?after_seq=N replay."""
    init_db()

    def fake_stream(
        prompt: str,
        model: str = "gemini-3.5-flash-lite",
        timeout_seconds: int = 180,
        cwd=None,
        hermes_session_id=None,
        on_event=None,
        cancel_event=None,
    ) -> HermesResult:
        if on_event:
            on_event("tool_started", {"name": "search_docs", "id": "t1", "status": "started"})
            on_event("tool_completed", {"name": "search_docs", "id": "t1", "status": "completed"})
            on_event("response_delta", {"delta": "Hello "})
            on_event("response_delta", {"delta": "AEVRIT"})
        return HermesResult(
            ok=True,
            output="Hello AEVRIT",
            duration_ms=420,
            session_id="hermes-test-sess-1",
            tool_calls=[{"name": "search_docs", "id": "t1", "status": "completed"}],
            tokens={"input": 12, "output": 5, "total": 17},
        )

    monkeypatch.setattr(hermes_client, "run_prompt_stream", fake_stream)
    from backend.core.configuration import get_settings
    monkeypatch.setattr(get_settings(), "allow_cloud_processing", True)

    with TestClient(app) as client:
        sess_res = client.post("/api/agent/sessions", json={"title": "Phase 10 Test"})
        assert sess_res.status_code == 200
        session_id = sess_res.json()["id"]

        run_res = client.post(
            f"/api/agent/sessions/{session_id}/runs",
            json={"message": "Say hello", "mode": "hermes"},
        )
        assert run_res.status_code == 200
        run_id = run_res.json()["id"]

        # Wait briefly for background worker thread to finish
        for _ in range(40):
            detail = client.get(f"/api/agent/runs/{run_id}")
            assert detail.status_code == 200
            if detail.json()["status"] == "completed":
                break
            time.sleep(0.05)

        detail_json = client.get(f"/api/agent/runs/{run_id}").json()
        assert detail_json["status"] == "completed"
        assert detail_json["hermes_session_id"] == "hermes-test-sess-1"
        assert detail_json["tokens"] == {"input": 12, "output": 5, "total": 17}
        assert len(detail_json["events"]) >= 5

        # Full SSE stream
        sse_full = client.get(f"/api/agent/runs/{run_id}/stream?after_seq=0")
        assert sse_full.status_code == 200
        parsed_full = _parse_sse(sse_full.text)
        event_names = [e["event"] for e in parsed_full]
        assert "run_started" in event_names
        assert "tool_started" in event_names
        assert "tool_completed" in event_names
        assert "response_delta" in event_names
        assert "run_completed" in event_names

        # Replay after seq=2 should omit seq 1 and 2
        sse_replay = client.get(f"/api/agent/runs/{run_id}/stream?after_seq=2")
        assert sse_replay.status_code == 200
        parsed_replay = _parse_sse(sse_replay.text)
        assert all(e["id"] > 2 for e in parsed_replay)
        assert len(parsed_replay) == len(parsed_full) - 2


def test_agent_run_cancellation(monkeypatch):
    """Cancelling an active run marks it cancelled with external_action_occurred=False."""
    init_db()
    started_gate = threading.Event()

    def slow_stream(
        prompt: str,
        model: str = "gemini-3.5-flash-lite",
        timeout_seconds: int = 180,
        cwd=None,
        hermes_session_id=None,
        on_event=None,
        cancel_event=None,
    ) -> HermesResult:
        started_gate.set()
        while cancel_event and not cancel_event.is_set():
            time.sleep(0.02)
        return HermesResult(
            ok=False,
            output="",
            error="Run cancelled by user",
            duration_ms=100,
            cancelled=True,
        )

    monkeypatch.setattr(hermes_client, "run_prompt_stream", slow_stream)
    from backend.core.configuration import get_settings
    monkeypatch.setattr(get_settings(), "allow_cloud_processing", True)

    with TestClient(app) as client:
        sess_res = client.post("/api/agent/sessions", json={"title": "Cancel Test"})
        session_id = sess_res.json()["id"]

        run_res = client.post(
            f"/api/agent/sessions/{session_id}/runs",
            json={"message": "Long running task", "mode": "hermes"},
        )
        assert run_res.status_code == 200
        run_id = run_res.json()["id"]

        assert started_gate.wait(timeout=3.0)

        cancel_res = client.post(f"/api/agent/runs/{run_id}/cancel")
        assert cancel_res.status_code == 200

        for _ in range(40):
            detail = client.get(f"/api/agent/runs/{run_id}").json()
            if detail["status"] == "cancelled":
                break
            time.sleep(0.05)

        final_detail = client.get(f"/api/agent/runs/{run_id}").json()
        assert final_detail["status"] == "cancelled"
        assert final_detail["external_action_occurred"] is False


def test_recover_interrupted_runs():
    """Startup recovery marks stale running/queued runs as interrupted."""
    init_db()
    with session_scope() as db:
        sess = ChatSession(id="sess-recovery-test", title="Recovery Test")
        db.add(sess)
        db.flush()
        stale_running = AgentRun(
            id="run-stale-running",
            session_id=sess.id,
            user_message="run 1",
            status="running",
            model="gemini-3.5-flash-lite",
            started_at=datetime.now(timezone.utc),
        )
        stale_queued = AgentRun(
            id="run-stale-queued",
            session_id=sess.id,
            user_message="run 2",
            status="queued",
            model="gemini-3.5-flash-lite",
        )
        completed = AgentRun(
            id="run-already-done",
            session_id=sess.id,
            user_message="run 3",
            status="completed",
            model="gemini-3.5-flash-lite",
        )
        db.add_all([stale_running, stale_queued, completed])
        db.flush()
        running_id = stale_running.id
        queued_id = stale_queued.id
        completed_id = completed.id

    recovered_count = agent_service.recover_interrupted_runs()
    assert recovered_count >= 2

    with session_scope() as db:
        r1 = db.get(AgentRun, running_id)
        r2 = db.get(AgentRun, queued_id)
        r3 = db.get(AgentRun, completed_id)
        assert r1 is not None and r1.status == "interrupted"
        assert r2 is not None and r2.status == "interrupted"
        assert r3 is not None and r3.status == "completed"
