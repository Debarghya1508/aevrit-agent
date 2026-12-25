"""Bounded local Career adapter; no account or external service is used."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.career import discovery
from backend.database.models import ActivityLog
from backend.database.session import init_db, session_scope
from backend.nexus import catalog
from backend.main import app


def test_saved_opportunities_are_bounded_untrusted_and_not_logged(monkeypatch):
    init_db()
    monkeypatch.setattr(discovery, "list_opportunities", lambda limit: [
        {"id": 1, "title": "PRIVATE_CAREER_CANARY", "company": "Example", "source": "manual",
         "description": "PRIVATE_DESCRIPTION_CANARY", "application_notes": "PRIVATE_NOTES_CANARY"},
        {"id": 2, "title": "Demo", "source": "synthetic_fixture"},
    ])
    try:
        catalog.set_enabled("career.opportunities", True)
        result = catalog.execute_builtin("career.opportunities", {"limit": 2})["output"]
        assert len(result["opportunities"]) == 1
        assert result["opportunities"][0]["title"] == "PRIVATE_CAREER_CANARY"
        assert "untrusted" in result["source_notice"]
        assert "PRIVATE_DESCRIPTION_CANARY" not in json.dumps(result)
        assert "PRIVATE_NOTES_CANARY" not in json.dumps(result)
        with session_scope() as session:
            logs = session.execute(select(ActivityLog).where(ActivityLog.module == "nexus")).scalars().all()
            assert "PRIVATE_CAREER_CANARY" not in json.dumps([log.detail for log in logs])
        with pytest.raises(ValueError):
            catalog.execute_builtin("career.opportunities", {"limit": 11})
        catalog.set_enabled("career.opportunities", False)
        with pytest.raises(PermissionError):
            catalog.execute_builtin("career.opportunities", {"limit": 2})
    finally:
        catalog.set_enabled("career.opportunities", True)


def test_studio_reads_existing_isolated_career_record():
    init_db()
    created = discovery.add_manual_opportunity(title="Synthetic qualification role", company="Example fixture", source="manual")
    catalog.set_enabled("career.opportunities", True)
    with TestClient(app) as client:
        response = client.post("/api/nexus/tools/career.opportunities/test", json={"arguments": {"limit": 10}})
    assert response.status_code == 200
    assert any(row["id"] == created["opportunity_id"] for row in response.json()["output"]["opportunities"])
