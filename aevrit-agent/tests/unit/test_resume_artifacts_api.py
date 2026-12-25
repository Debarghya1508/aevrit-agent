"""API & integration tests for Phase 6A resume artifacts, tailor-preview, and RuntimeConfig."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from backend import main as main_mod
from backend.approvals import service as approval_service
from backend.core.runtime_config import get_runtime_config, update_runtime_config
from backend.database.session import init_db


@pytest.fixture()
def client(monkeypatch, tmp_path):
    init_db()
    monkeypatch.setattr(main_mod.SETTINGS, "resumes_tailored_dir", tmp_path)
    return TestClient(main_mod.app)


def test_runtime_config_persists_auto_tailor_resume():
    init_db()
    orig = get_runtime_config().get("auto_tailor_resume", True)
    try:
        updated = update_runtime_config({"auto_tailor_resume": False})
        assert updated["auto_tailor_resume"] is False
        assert get_runtime_config()["auto_tailor_resume"] is False

        updated2 = update_runtime_config({"auto_tailor_resume": True})
        assert updated2["auto_tailor_resume"] is True
    finally:
        update_runtime_config({"auto_tailor_resume": bool(orig)})


def test_artifact_resume_pdf_endpoint_and_path_traversal_guards(client, tmp_path):
    pdf_file = tmp_path / "deepmind_ml_deadbeef.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 sample tailored resume")
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("not a pdf", encoding="utf-8")

    ok_resp = client.get("/api/artifacts/resumes/deepmind_ml_deadbeef.pdf")
    assert ok_resp.status_code == 200
    assert ok_resp.headers["content-type"].startswith("application/pdf")
    assert ok_resp.content.startswith(b"%PDF-1.4")

    # Non-PDF rejected
    assert client.get("/api/artifacts/resumes/notes.txt").status_code == 403
    # Traversal & dotfiles rejected
    assert client.get("/api/artifacts/resumes/..%2Fsecret.pdf").status_code in (400, 403, 404)
    assert client.get("/api/artifacts/resumes/.hidden.pdf").status_code == 400
    assert client.get("/api/artifacts/resumes/missing.pdf").status_code == 404


def test_toggle_tailored_vs_base_pdf_recomputes_payload_hash():
    init_db()
    tailored_path = "C:/tmp/tailored_1page.pdf"
    base_path = "C:/tmp/MY_RESUME.pdf"
    ap = approval_service.request_approval(
        action_type="job_apply",
        agent_type="job_apply",
        recipient="https://example.com/jobs/phase6a-toggle",
        source="test_phase6a",
        payload={
            "to": "https://example.com/jobs/phase6a-toggle",
            "subject": "Application: ML Intern",
            "body": "Cover letter",
            "resume_pdf_path": tailored_path,
            "resume_tailoring": {
                "status": "compiled_1page",
                "compiler_used": "tectonic",
                "page_count": 1,
                "pdf_path": tailored_path,
                "base_pdf_path": base_path,
                "using_tailored_pdf": True,
            },
        },
        enforce_guards=False,
    )
    orig_hash = ap["payload_hash"]

    # Toggle to base master PDF -> hash MUST change and approval remains pending
    next_payload = dict(ap["payload"])
    next_payload["resume_pdf_path"] = base_path
    next_payload["resume_tailoring"] = dict(ap["payload"]["resume_tailoring"], using_tailored_pdf=False)
    updated = approval_service.edit_approval_payload(ap["id"], next_payload)
    assert updated["payload_hash"] != orig_hash
    assert updated["payload"]["resume_pdf_path"] == base_path
    assert updated["payload"]["resume_tailoring"]["using_tailored_pdf"] is False


def test_tailor_preview_endpoint_pending_and_conflict(client, monkeypatch):
    # Override human session dependency cleanly for TestClient
    main_mod.app.dependency_overrides[main_mod._require_human_session] = lambda: {
        "valid": True,
        "account_email": "local-dry-run@localhost",
    }
    try:
        ap = approval_service.request_approval(
            action_type="job_apply",
            agent_type="job_apply",
            recipient="https://example.com/jobs/phase6a-preview",
            source="test_phase6a",
            payload={
                "company": "Acme",
                "title": "ML Intern",
                "body": "Cover letter text",
                "resume_pdf_path": "data/MY_RESUME.pdf",
            },
            enforce_guards=False,
        )
        fake_tailor = AsyncMock(
            return_value={
                "status": "compiled_1page",
                "compiler_used": "tectonic",
                "page_count": 1,
                "pdf_filename": "acme_ml_12345678.pdf",
                "pdf_path": "data/resumes/tailored/acme_ml_12345678.pdf",
                "pdf_sha256": "a" * 64,
                "base_pdf_path": "data/MY_RESUME.pdf",
                "using_tailored_pdf": True,
                "section_diffs": [{"section": "summary", "before": "Old", "after": "New"}],
                "keywords_highlighted": ["PyTorch"],
            }
        )
        with patch("backend.documents.latex_compiler.tailor_resume_for_target", fake_tailor):
            resp = client.post("/api/resumes/tailor-preview", json={"approval_id": ap["id"]})
        assert resp.status_code == 200
        body = resp.json()
        assert body["resume_tailoring"]["status"] == "compiled_1page"
        assert body["approval"]["payload_hash"] != ap["payload_hash"]
        assert body["approval"]["payload"]["resume_pdf_path"] == "data/resumes/tailored/acme_ml_12345678.pdf"

        # Reject approval -> re-tailor must return HTTP 409
        approval_service.decide(ap["id"], decision="reject", actor="human:test")
        conflict = client.post("/api/resumes/tailor-preview", json={"approval_id": ap["id"]})
        assert conflict.status_code == 409
    finally:
        main_mod.app.dependency_overrides.pop(main_mod._require_human_session, None)
