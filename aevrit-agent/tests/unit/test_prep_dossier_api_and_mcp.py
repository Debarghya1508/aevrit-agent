"""API & MCP unit tests for Phase 6D Prep Dossiers."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend import main
from backend.core.configuration import get_settings
from backend.database.models import (
    Application,
    Approval,
    ApprovalEvent,
    CalendarEventDraft,
    Document,
    ExternalAction,
    JobApplicationRun,
    Opportunity,
    OpportunityScore,
    PaperSource,
    PrepDossier,
    ProfessorContact,
    RuntimeConfig,
    UsedApprovalNonce,
)
from backend.database.session import init_db, session_scope
from mcp_servers.jarvis_tools import server as mcp_server


@pytest.fixture(autouse=True)
def _clean_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    init_db()
    dossiers_dir = tmp_path / "dossiers"
    dossiers_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(main.SETTINGS, "dossiers_dir", dossiers_dir)
    monkeypatch.setattr(get_settings(), "dossiers_dir", dossiers_dir)
    with session_scope() as session:
        session.execute(delete(PrepDossier))
        session.execute(delete(CalendarEventDraft))
        session.execute(delete(JobApplicationRun))
        session.execute(delete(Document))
        session.execute(delete(OpportunityScore))
        session.execute(delete(UsedApprovalNonce))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval))
        session.execute(delete(PaperSource))
        session.execute(delete(ProfessorContact))
        session.execute(delete(Application))
        session.execute(delete(Opportunity))
        session.execute(delete(RuntimeConfig))
    yield


def test_prep_dossier_api_crud_ordering_and_archive():
    client = TestClient(main.app)
    with session_scope() as session:
        d1 = PrepDossier(dossier_type="lab_meeting", title="Older", summary="s1", status="ready")
        d2 = PrepDossier(dossier_type="job_interview", title="Newer", summary="s2", status="ready")
        session.add_all([d1, d2])
        session.flush()
        d1_id, d2_id = d1.id, d2.id

    # Ordering: newest first (created_at DESC, id DESC)
    resp = client.get("/api/prep-dossiers")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] == 2
    assert [d["id"] for d in data["dossiers"]] == [d2_id, d1_id]

    # Single fetch
    one = client.get(f"/api/prep-dossiers/{d1_id}")
    assert one.status_code == 200
    assert one.json()["dossier"]["title"] == "Older"

    # PATCH archive toggle
    patched = client.patch(f"/api/prep-dossiers/{d1_id}", json={"status": "archived"})
    assert patched.status_code == 200
    assert patched.json()["dossier"]["status"] == "archived"

    bad_patch = client.patch(f"/api/prep-dossiers/{d1_id}", json={"status": "deleted"})
    assert bad_patch.status_code == 400

    # Manual stage-calendar endpoint
    cal = client.post(f"/api/prep-dossiers/{d2_id}/stage-calendar")
    assert cal.status_code == 200
    assert cal.json()["staged_count"] == 1


def test_dossier_artifact_download_blocks_path_traversal():
    client = TestClient(main.app)
    md = main.SETTINGS.dossiers_dir / "safe_dossier_abc12345.md"
    md.write_text("# Safe Dossier\n", encoding="utf-8")

    ok = client.get("/api/artifacts/dossiers/safe_dossier_abc12345.md")
    assert ok.status_code == 200
    assert "Safe Dossier" in ok.text

    for bad in ("..%2Fsecret.md", "sub/file.md", "evil.txt", ".hidden.md"):
        res = client.get(f"/api/artifacts/dossiers/{bad}")
        assert res.status_code in (400, 403, 404)


def test_runtime_config_auto_prep_dossier_toggle():
    main.app.dependency_overrides[main._require_human_session] = lambda: {"account_email": "user@example.test"}
    try:
        client = TestClient(main.app)
        r1 = client.patch("/api/config/runtime", json={"auto_prep_dossier": False})
        assert r1.status_code == 200
        assert r1.json()["auto_prep_dossier"] is False

        r2 = client.get("/api/config/runtime")
        assert r2.status_code == 200
        assert r2.json()["auto_prep_dossier"] is False
    finally:
        main.app.dependency_overrides.pop(main._require_human_session, None)


def test_mcp_prep_dossier_tools_are_stage_only():
    with session_scope() as session:
        session.add(PrepDossier(dossier_type="job_interview", title="MCP Check", summary="s", status="ready"))
    listed = mcp_server.call_tool("jarvis_list_prep_dossiers", {"dossier_type": "job_interview"})
    assert listed["ok"] is True
    assert listed["count"] == 1
    assert listed["dossiers"][0]["title"] == "MCP Check"

    with pytest.raises(PermissionError, match="stage-only"):
        mcp_server.call_tool("jarvis_approve_calendar_event", {"id": 1})
