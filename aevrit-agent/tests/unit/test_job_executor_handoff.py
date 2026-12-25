"""Mocked unit tests for Job Hunter Playwright executor, handoff, daily cap & screenshot guard."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend.agents.job_hunter import executor as job_executor
from backend.agents.job_hunter.profile_loader import ResumeUploadError
from backend.approvals import service as approval_service
from backend.approvals.guards import GuardViolationError
from backend.core.configuration import get_settings
from backend.core.runtime_config import update_runtime_config
from backend.database.models import Application, Approval, ApprovalEvent, Document, ExternalAction, JobApplicationRun, Opportunity, OpportunityScore
from backend.database.session import init_db, session_scope


@pytest.fixture(autouse=True)
def _clean_db():
    init_db()
    with session_scope() as session:
        session.execute(delete(JobApplicationRun))
        session.execute(delete(OpportunityScore))
        session.execute(delete(Application))
        session.execute(delete(Document))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval).where(Approval.agent_type == "job_apply"))
        session.execute(delete(Opportunity))
    update_runtime_config({"dry_run": True, "daily_job_app_cap": 15})
    yield


def _create_approved_job(url: str, resume_pdf_path: str | None = None) -> tuple[str, int]:
    with session_scope() as session:
        opp = Opportunity(
            dedup_key=f"exec-test:{url}",
            company="AcmeAI",
            title="AI Intern",
            application_url=url,
            source="greenhouse",
        )
        session.add(opp)
        session.flush()
        opp_id = opp.id

    payload = {
        "opportunity_id": opp_id,
        "application_url": url,
        "ats_type": "greenhouse",
        "form_fields": {"full_name": "Jane Doe", "email": "jane@example.com"},
        "resume_pdf_path": resume_pdf_path,
    }
    created = approval_service.request_approval(
        action_type="job_apply",
        payload=payload,
        account_email="jane@example.com",
        recipient=url,
        agent_type="job_apply",
    )
    approval_service.decide(created["id"], "approve", actor="jane@example.com")
    return created["id"], opp_id


def test_detect_handoff_wall():
    assert job_executor.detect_handoff_wall("<div class='g-recaptcha'></div>") == "captcha"
    assert job_executor.detect_handoff_wall("Please verify you are human - turnstile") == "captcha"
    assert job_executor.detect_handoff_wall("Checking your browser - Cloudflare") == "cloudflare_challenge"
    assert job_executor.detect_handoff_wall("Enter the OTP sent to your phone") == "otp_verification"
    assert job_executor.detect_handoff_wall("Please sign in to apply") == "login_wall"
    assert job_executor.detect_handoff_wall("<form><input name='email'></form>") is None


def test_executor_dry_run_never_clicks_submit(tmp_path):
    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4 ok")
    approval_id, _ = _create_approved_job("https://boards.greenhouse.io/acme/jobs/501", str(pdf))

    mock_pw_result = {
        "status": "completed",
        "dry_run": True,
        "target_url": "https://boards.greenhouse.io/acme/jobs/501",
        "screenshot_paths": ["job_test_dry_run.png"],
        "filled_fields": ["full_name", "email", "resume_pdf"],
        "submit_clicked": False,
    }
    with patch.object(job_executor, "_run_playwright_apply", new=AsyncMock(return_value=mock_pw_result)):
        res = job_executor.execute_job_apply_approval(approval_id, actor="jane@example.com")

    assert res["executed"] is True
    assert res["dry_run"] is True
    assert res["result"]["submit_clicked"] is False
    assert res["result"]["screenshot_paths"] == ["job_test_dry_run.png"]

    with session_scope() as session:
        run = session.query(JobApplicationRun).filter_by(approval_id=approval_id).one()
        assert run.dry_run is True
        assert run.status == "completed"


def test_executor_captcha_transitions_to_needs_human_handoff(tmp_path):
    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4 ok")
    approval_id, _ = _create_approved_job("https://boards.greenhouse.io/acme/jobs/502", str(pdf))

    mock_pw_result = {
        "status": "needs_human_handoff",
        "handoff_reason": "captcha",
        "target_url": "https://boards.greenhouse.io/acme/jobs/502",
        "screenshot_paths": ["job_captcha_handoff.png"],
        "filled_fields": [],
        "submit_clicked": False,
    }
    with patch.object(job_executor, "_run_playwright_apply", new=AsyncMock(return_value=mock_pw_result)):
        res = job_executor.execute_job_apply_approval(approval_id, actor="jane@example.com")

    assert res["executed"] is False
    assert res["needs_human_handoff"] is True
    updated = approval_service.get_approval(approval_id)
    assert updated["status"] == "needs_human_handoff"
    assert updated["execution_result"]["handoff_reason"] == "captcha"


def test_executor_rejects_tex_resume():
    approval_id, _ = _create_approved_job("https://boards.greenhouse.io/acme/jobs/503", "data/master_resume.tex")
    with pytest.raises(ResumeUploadError):
        job_executor.execute_job_apply_approval(approval_id, actor="jane@example.com")


def test_executor_enforces_daily_job_cap(tmp_path):
    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4 ok")
    update_runtime_config({"dry_run": True, "daily_job_app_cap": 1})

    # First approved job fills today's cap
    _create_approved_job("https://boards.greenhouse.io/acme/jobs/cap-1", str(pdf))
    # Second approved job exceeds cap of 1/day
    second_id, _ = _create_approved_job("https://boards.greenhouse.io/acme/jobs/cap-2", str(pdf))

    with pytest.raises(GuardViolationError) as exc_info:
        job_executor.execute_job_apply_approval(second_id, actor="jane@example.com")
    assert exc_info.value.code == "daily_job_app_cap"


def test_screenshot_endpoint_blocks_path_traversal():
    from backend.main import app

    screenshots_dir = get_settings().screenshots_dir
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    test_png = screenshots_dir / "unit_test_preview.png"
    test_png.write_bytes(b"\x89PNG\r\n\x1a\n")
    try:
        client = TestClient(app)
        assert client.get("/api/artifacts/screenshots/..%2F..%2F.env").status_code in (400, 403, 404)
        assert client.get("/api/artifacts/screenshots/..%5C..%5C.env").status_code in (400, 403, 404)
        assert client.get("/api/artifacts/screenshots/secret.txt").status_code == 403
        ok = client.get("/api/artifacts/screenshots/unit_test_preview.png")
        assert ok.status_code == 200
        assert ok.headers["content-type"].startswith("image/png")
    finally:
        if test_png.exists():
            test_png.unlink()
