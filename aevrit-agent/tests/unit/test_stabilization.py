"""Synthetic regression coverage for the stabilization checkpoint."""
import json
import socket
import threading
import time
import urllib.request

from fastapi.testclient import TestClient

from backend.career import applications, discovery, ranking
from backend.database.session import init_db
from backend.main import app
from scripts import oauth_callback_listener as listener


def test_internship_search_is_truthfully_unavailable():
    assert applications.discover_internships("software", "Seattle", True) == []
    assert applications.find_internships("data science", "Remote", False) == []
    with TestClient(app) as client:
        data = client.post("/api/career/internships/discover", json={
            "keywords": "software", "location": "Seattle", "remote_only": True}).json()
    assert data == {"jobs": [], "count": 0, "available": False,
                    "reason": "no_live_internship_search_provider"}


def test_application_followup_persists_and_serializes():
    init_db()
    record = discovery.add_manual_opportunity(title="Synthetic fixture role", company="Fixture",
                                              url="https://example.test/stabilization")
    oid = record["opportunity_id"]
    assert oid is not None
    with TestClient(app) as client:
        payload = {"opportunity_id": oid, "status": "applied", "follow_up_at": "2027-02-01T09:00:00"}
        assert client.post("/api/career/applications", json=payload).json()["follow_up_at"] == payload["follow_up_at"]
        update = {"opportunity_id": oid, "status": "applied", "notes": "updated"}
        assert client.post("/api/career/applications", json=update).json()["follow_up_at"] == payload["follow_up_at"]
        update["follow_up_at"] = "2027-03-01T10:00:00"
        assert client.post("/api/career/applications", json=update).json()["follow_up_at"] == update["follow_up_at"]
        assert next(x for x in client.get("/api/career/applications").json()["applications"]
                    if x["opportunity"]["id"] == oid)["follow_up_at"] == update["follow_up_at"]
        # Existing API semantics treat explicit null like omission; clearing is not supported.
        update["follow_up_at"] = None
        assert client.post("/api/career/applications", json=update).json()["follow_up_at"] == "2027-03-01T10:00:00"


def test_demo_excluded_from_normal_discovery_ranking_and_followups():
    init_db()
    record = discovery.add_manual_opportunity(title="Synthetic demo intern", company="Fixture",
        url="https://example.test/synthetic-stabilization", source="synthetic_fixture")
    oid = record["opportunity_id"]
    from datetime import datetime
    applications.create_or_update(oid, "applied", follow_up_at=datetime(2020, 1, 1))
    assert oid not in [item["id"] for item in discovery.list_opportunities()]
    assert oid in [item["id"] for item in discovery.list_opportunities(source="synthetic_fixture")]
    assert oid not in [item["id"] for item in ranking.rank_opportunities([oid])]
    assert oid not in [item["opportunity"]["id"] for item in applications.due_follow_ups()]
    with TestClient(app) as client:
        demo = next(x for x in client.get("/api/career/opportunities?source=synthetic_fixture").json()["opportunities"] if x["id"] == oid)
        assert demo["source"] == "synthetic_fixture" and "score" not in demo


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _rebind(port):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))


def test_oauth_success_and_error_cleanup(monkeypatch):
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return json.dumps({"ok": True}).encode()
    original = urllib.request.urlopen
    monkeypatch.setattr(listener.urllib.request, "urlopen", lambda *args, **kwargs: Response())
    for query, expected in [("code=synthetic&state=synthetic", True), ("error=access_denied", False)]:
        port = _free_port()
        result = {}
        worker = listener._start_listener_thread("linkedin", port=port, timeout_seconds=3, result_holder=result)
        with original(f"http://127.0.0.1:{port}/callback?{query}", timeout=2) as response:
            assert response.status == 200
        worker.join(2)
        assert not worker.is_alive()
        assert result["completed"] is expected
        if not expected: assert result["error"] == "access_denied"
        _rebind(port)


def test_oauth_timeout_and_explicit_stop():
    port = _free_port()
    start = time.monotonic()
    assert listener.start_oauth_listener("linkedin", port=port, timeout_seconds=0.2)["error"] == "timeout"
    assert time.monotonic() - start < 2
    _rebind(port)
    port = _free_port()
    worker = listener._start_listener_thread("linkedin", port=port, timeout_seconds=3)
    listener.stop_listener()
    assert not worker.is_alive()
    _rebind(port)


def test_oauth_blocking_api_returns_after_callback(monkeypatch):
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return b'{"ok": true}'
    original = urllib.request.urlopen
    monkeypatch.setattr(listener.urllib.request, "urlopen", lambda *args, **kwargs: Response())
    port = _free_port()
    result = {}
    worker = threading.Thread(target=lambda: result.update(
        listener.run_oauth_listener("linkedin", port=port, timeout_seconds=4)))
    worker.start()
    deadline = time.monotonic() + 2
    while True:
        try:
            with original(f"http://127.0.0.1:{port}/callback?code=test&state=test", timeout=1):
                break
        except OSError:
            if time.monotonic() >= deadline: raise
            time.sleep(0.02)
    worker.join(2)
    assert not worker.is_alive()
    assert result == {"completed": True, "error": None, "exchange": {"ok": True}}
    _rebind(port)


def test_oauth_exchange_error_releases_port(monkeypatch):
    original = urllib.request.urlopen
    def fail(*args, **kwargs):
        raise OSError("synthetic exchange error")
    monkeypatch.setattr(listener.urllib.request, "urlopen", fail)
    port = _free_port()
    result = {}
    worker = listener._start_listener_thread("linkedin", port=port, timeout_seconds=3, result_holder=result)
    with original(f"http://127.0.0.1:{port}/callback?code=test&state=test", timeout=2):
        pass
    worker.join(2)
    assert not worker.is_alive()
    assert result == {"completed": False, "error": "synthetic exchange error"}
    _rebind(port)
