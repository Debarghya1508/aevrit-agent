"""A bounded saved Forge workflow executes the existing local Nexus path."""
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.database.models import ActivityLog
from backend.database.session import init_db, session_scope
from backend.knowledge import ingest
from backend.main import app
from backend.nexus import catalog


def test_saved_knowledge_workflow_and_disabled_tool(tmp_path):
    init_db()
    doc = tmp_path / "forge-fixture.txt"
    doc.write_text("marigoldquartz synthetic source CANARY_FORGE_PRIVATE", encoding="utf-8")
    ingest.index_file(doc, sensitivity="private", embedding_mode="hashed")
    catalog.set_enabled("knowledge.search", True)
    try:
        with TestClient(app) as client:
            saved = client.post("/api/forge/workflows", json={"prompt": "search knowledge for marigoldquartz"})
            assert saved.status_code == 200
            workflow_id = saved.json()["id"]
            response = client.post(f"/api/forge/workflows/{workflow_id}/run-nexus")
            assert response.status_code == 200
            assert "CANARY_FORGE_PRIVATE" in response.text
            assert response.json()["result"]["model_processing"] == "none"
            assert client.post(f"/api/forge/workflows/{workflow_id}/schedule").status_code != 200
            catalog.set_enabled("knowledge.search", False)
            assert client.post(f"/api/forge/workflows/{workflow_id}/run-nexus").status_code == 403
        with session_scope() as session:
            logs = session.execute(select(ActivityLog).where(ActivityLog.event == "knowledge_search")).scalars().all()
            forge_logs = [log.detail for log in logs if log.detail.get("component") == "forge"]
            assert {log["status"] for log in forge_logs} >= {"success", "denied"}
            assert "CANARY_FORGE_PRIVATE" not in str(forge_logs)
            assert "marigoldquartz" not in str(forge_logs)
    finally:
        catalog.set_enabled("knowledge.search", True)


def test_unrelated_workflow_cannot_run_as_nexus():
    init_db()
    with TestClient(app) as client:
        saved = client.post("/api/forge/workflows", json={"prompt": "prepare a briefing"}).json()
        assert client.post(f"/api/forge/workflows/{saved['id']}/run-nexus").status_code == 400
