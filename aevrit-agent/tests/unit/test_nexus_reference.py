"""Actual one-shot connection to the fixed bundled MCP reference server."""
from fastapi.testclient import TestClient
import pytest

from backend.database.models import NexusToolState
from backend.database.session import init_db, session_scope
from backend.main import app
from backend.nexus.reference_client import _parameters


def test_reference_server_discovery_execution_and_disable():
    init_db()
    params = _parameters()
    assert 'AEVRIT_TOKEN_DIR' not in params.env
    assert 'AEVRIT_DATABASE_URL' not in params.env
    with TestClient(app) as client:
        try:
            response = client.post('/api/nexus/servers/bundled-reference/register')
            assert response.status_code == 200, response.text
            assert response.json()['connection'] == 'closed_after_probe'
            assert response.json()['tools'][0]['name'] == 'echo_public'
            echo = client.post('/api/nexus/tools/mcp.reference.echo/test', json={'arguments': {'text': 'synthetic fixture'}})
            assert echo.status_code == 200, echo.text
            assert 'synthetic fixture' in echo.json()['output']['text']
            prime = client.post('/api/nexus/prime/routine', json={'command': 'echo public synthetic prime'})
            assert prime.status_code == 200, prime.text
            assert 'synthetic prime' in prime.json()['output']['text']
            assert client.post('/api/nexus/tools/mcp.reference.echo/state', json={'enabled': False}).status_code == 200
            assert client.post('/api/nexus/tools/mcp.reference.echo/test', json={'arguments': {'text': 'blocked'}}).status_code == 403
            assert client.post('/api/nexus/prime/routine', json={'command': 'echo public blocked'}).status_code == 403
        finally:
            with session_scope() as session:
                row = session.get(NexusToolState, 'mcp.reference.echo')
                if row is not None: session.delete(row)


def test_reference_server_integrity_rejects_changed_code(monkeypatch):
    from backend.nexus import reference_client
    monkeypatch.setattr(reference_client, 'REFERENCE_SHA256', '0' * 64)
    with pytest.raises(RuntimeError, match='integrity'):
        reference_client._parameters()


def test_reference_connection_budget_rejects_concurrent_request():
    from backend.nexus import reference_client
    assert reference_client._REFERENCE_SLOT.acquire(blocking=False)
    try:
        with pytest.raises(RuntimeError, match='busy'):
            reference_client.probe()
    finally:
        reference_client._REFERENCE_SLOT.release()
