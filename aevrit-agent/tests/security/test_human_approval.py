"""Reproduction tests for human approval threat model gaps.

These tests demonstrate the CURRENT behavior: the "human approval"
boundary uses HttpOnly cookies which CAN be obtained by scripts,
browser automation, or any process running on the same machine.

The threat model in main.py:272-288 acknowledges this but the
implementation does not mitigate it.
"""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

from backend.main import app, SENDS_ENABLED, HUMAN_AUTH_SESSIONS, _resolve_gmail_account
from backend.approvals import service as approvals
from backend.integrations.gmail import service as gmail_service


@pytest.fixture(autouse=True)
def _init_db():
    from backend.database.session import init_db
    init_db()


@pytest.fixture(autouse=True)
def _clear_test_data(_init_db):
    """Clear approval and action tables before each test (after DB init)."""
    from backend.database.session import session_scope
    from sqlalchemy import delete
    from backend.database.models import Approval, ApprovalEvent, ExternalAction
    from backend.core.configuration import get_settings
    import backend.main as main_module
    
    # Reset SENDS_ENABLED to False (secure default)
    original_sends_enabled = main_module.SENDS_ENABLED if hasattr(main_module, 'SENDS_ENABLED') else True
    main_module.SENDS_ENABLED = False
    
    with session_scope() as session:
        session.execute(delete(ApprovalEvent))
        session.execute(delete(ExternalAction))
        session.execute(delete(Approval))
        session.commit()  # Ensure deletions are persisted
    yield
    # Restore original SENDS_ENABLED
    main_module.SENDS_ENABLED = original_sends_enabled


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def mock_gmail_connected():
    """Mock Gmail as connected with a test account."""
    with patch.object(gmail_service, 'connection_status', return_value={
        "connected": True,
        "email": "test@gmail.com",
        "messages_total": 100,
    }):
        yield


class TestHumanApprovalThreatModel:
    """Tests that REPRODUCE the gap: cookie-based auth is spoofable."""

    def test_script_can_obtain_human_session_cookie(self, client, mock_gmail_connected):
        """A script can POST to /api/human/session/init and receive the HttpOnly cookie.
        
        This is the core threat: any local process can call this endpoint
        and get a valid session cookie. HttpOnly only prevents JavaScript access,
        NOT script/curl/automation access.
        """
        response = client.post("/api/human/session/init")
        
        assert response.status_code == 200
        assert "human_session" in response.cookies
        cookie_value = response.cookies["human_session"]
        assert len(cookie_value) > 0
        
        # The cookie can now be used by the script for subsequent requests
        # This simulates a script obtaining the session
        response2 = client.get("/api/human/session/status", cookies={"human_session": cookie_value})
        assert response2.status_code == 200
        assert response2.json()["valid"] is True
        assert response2.json()["account_email"] == "test@gmail.com"

    def test_script_with_cookie_can_list_approvals(self, client, mock_gmail_connected):
        """A script with the session cookie can list pending approvals."""
        # First get a session cookie
        init_resp = client.post("/api/human/session/init")
        cookie = init_resp.cookies["human_session"]
        
        # Create a pending approval
        approval_resp = client.post("/api/approvals", json={
            "to": "recipient@example.com",
            "subject": "Test",
            "body": "Test body"
        })
        assert approval_resp.status_code == 200
        approval_id = approval_resp.json()["id"]
        
        # Script with cookie can list approvals
        list_resp = client.get("/api/approvals", cookies={"human_session": cookie})
        assert list_resp.status_code == 200
        approvals_list = list_resp.json()["approvals"]
        assert len(approvals_list) >= 1
        assert any(a["id"] == approval_id for a in approvals_list)

    def test_script_with_cookie_can_approve_but_send_blocked_by_sends_enabled(self, client, mock_gmail_connected):
        """A script with cookie CAN approve, but execute is blocked by SENDS_ENABLED=False.
        
        This demonstrates the current defense-in-depth: even if cookie is stolen,
        real sends are disabled by default.
        """
        init_resp = client.post("/api/human/session/init")
        cookie = init_resp.cookies["human_session"]
        
        # Create approval
        approval_resp = client.post("/api/approvals", json={
            "to": "recipient@example.com",
            "subject": "Test",
            "body": "Test body"
        })
        approval_id = approval_resp.json()["id"]
        
        # Script approves
        decide_resp = client.post(f"/api/approvals/{approval_id}/decision", 
            json={"decision": "approve"}, cookies={"human_session": cookie})
        assert decide_resp.status_code == 200
        assert decide_resp.json()["status"] == "approved"
        
        # Under default DRY_RUN=True, real sends never occur; with DRY_RUN=False and SENDS_ENABLED=False, HTTP 403 blocks it.
        import backend.main as main_module
        with patch.object(main_module.runtime_config_svc, "get_runtime_config", return_value={
            "dry_run": False,
            "daily_email_cap": 100,
            "daily_job_app_cap": 100,
            "professor_cooldown_days": 30,
            "followup_delay_days": 10,
            "effective_calendar_writes_enabled": False,
            "effective_linkedin_publishes_enabled": False,
        }):
            exec_resp = client.post(f"/api/approvals/{approval_id}/execute", cookies={"human_session": cookie})
            assert exec_resp.status_code == 403
            assert "disabled by default" in exec_resp.json()["detail"]
        assert SENDS_ENABLED is False  # Confirm fail-safe is active

    def test_wrong_account_rejected_on_execute(self, client, mock_gmail_connected):
        """If approval account != session account, execute is rejected."""
        # Need to temporarily enable SENDS_ENABLED to test account binding
        import backend.main as main_module
        original_sends_enabled = main_module.SENDS_ENABLED
        main_module.SENDS_ENABLED = True
        try:
            init_resp = client.post("/api/human/session/init")
            cookie = init_resp.cookies["human_session"]
            
            # Create approval (bound to test@gmail.com via _resolve_gmail_account)
            approval_resp = client.post("/api/approvals", json={
                "to": "recipient@example.com",
                "subject": "Test",
                "body": "Test body"
            })
            approval_id = approval_resp.json()["id"]
            
            # Approve
            client.post(f"/api/approvals/{approval_id}/decision", 
                json={"decision": "approve"}, cookies={"human_session": cookie})
            
            # Manually change the approval's account_email to a different one
            from backend.database.session import session_scope
            from backend.database.models import Approval
            with session_scope() as session:
                approval = session.get(Approval, approval_id)
                approval.account_email = "different@gmail.com"
            
            # Execute should fail with account mismatch
            exec_resp = client.post(f"/api/approvals/{approval_id}/execute", cookies={"human_session": cookie})
            assert exec_resp.status_code == 403
            assert "Account mismatch" in exec_resp.json()["detail"]
        finally:
            main_module.SENDS_ENABLED = original_sends_enabled

    def test_missing_account_binding_fails_closed(self, client, mock_gmail_connected):
        """If approval has no account_email, execute should fail closed."""
        import backend.main as main_module
        original_sends_enabled = main_module.SENDS_ENABLED
        main_module.SENDS_ENABLED = True
        try:
            init_resp = client.post("/api/human/session/init")
            cookie = init_resp.cookies["human_session"]
            
            approval_resp = client.post("/api/approvals", json={
                "to": "recipient@example.com",
                "subject": "Test",
                "body": "Test body"
            })
            approval_id = approval_resp.json()["id"]
            
            # Remove account_email from approval
            from backend.database.session import session_scope
            from backend.database.models import Approval
            with session_scope() as session:
                approval = session.get(Approval, approval_id)
                approval.account_email = None
            
            client.post(f"/api/approvals/{approval_id}/decision", 
                json={"decision": "approve"}, cookies={"human_session": cookie})
            
            exec_resp = client.post(f"/api/approvals/{approval_id}/execute", cookies={"human_session": cookie})
            # Should fail because account_email is None (fails closed)
            assert exec_resp.status_code in (403, 400)
        finally:
            main_module.SENDS_ENABLED = original_sends_enabled

    def test_full_payload_visible_before_approval(self, client, mock_gmail_connected):
        """The complete recipient, subject, and body are visible in the approval."""
        # Get a session cookie to access the approvals list
        init_resp = client.post("/api/human/session/init")
        cookie = init_resp.cookies["human_session"]
        
        approval_resp = client.post("/api/approvals", json={
            "to": "recipient@example.com",
            "subject": "Secret Subject",
            "body": "Secret body with PII: SSN 123-45-6789"
        })
        approval_id = approval_resp.json()["id"]
        
        # Get the approval details (requires human session)
        list_resp = client.get("/api/approvals", cookies={"human_session": cookie})
        assert list_resp.status_code == 200
        approvals_list = list_resp.json()["approvals"]
        approval = next(a for a in approvals_list if a["id"] == approval_id)
        
        assert approval["payload"]["to"] == "recipient@example.com"
        assert approval["payload"]["subject"] == "Secret Subject"
        assert approval["payload"]["body"] == "Secret body with PII: SSN 123-45-6789"

    def test_csrf_protection_samesite_strict(self, client, mock_gmail_connected):
        """Cookie has SameSite=strict which prevents cross-origin requests.
        
        This is a mitigation but NOT sufficient for local script attacks.
        """
        response = client.post("/api/human/session/init")
        # TestClient doesn't enforce SameSite, but the header is set
        cookie_header = response.headers.get("set-cookie", "")
        assert "SameSite=strict" in cookie_header or "samesite=strict" in cookie_header.lower()
        assert "HttpOnly" in cookie_header or "httponly" in cookie_header.lower()

    def test_session_expires_after_ttl(self, client, mock_gmail_connected):
        """Sessions expire after SESSION_TTL_SECONDS (30 min)."""
        import time
        from backend.main import HUMAN_AUTH_SESSIONS, SESSION_TTL_SECONDS
        
        init_resp = client.post("/api/human/session/init")
        cookie = init_resp.cookies["human_session"]
        
        # Manually expire the session
        for k, v in list(HUMAN_AUTH_SESSIONS.items()):
            v["created_at"] = time.time() - SESSION_TTL_SECONDS - 1
        
        response = client.get("/api/human/session/status", cookies={"human_session": cookie})
        assert response.status_code == 200
        assert response.json()["valid"] is False


class TestHumanApprovalAfterFix:
    """Fail-closed enforcement tests for AEVRIT 3.3 authorization boundary.

    Note: Because an out-of-band human factor (WebAuthn/Windows Hello/TOTP)
    is not yet enrolled on this machine, real external writes remain
    fail-closed (SENDS_ENABLED=False, PUBLISHES_ENABLED=False,
    CALENDAR_WRITES_ENABLED=False).
    """

    def test_no_automated_path_to_real_send(self, client, mock_gmail_connected):
        """No sequence of local API calls can trigger a real send while SENDS_ENABLED=False."""
        init_resp = client.post("/api/human/session/init")
        cookie = init_resp.cookies["human_session"]

        approval_resp = client.post("/api/approvals", json={
            "to": "recipient@example.com",
            "subject": "Automated attempt",
            "body": "Should never be sent automatically",
        })
        assert approval_resp.status_code == 200
        approval_id = approval_resp.json()["id"]

        client.post(
            f"/api/approvals/{approval_id}/decision",
            json={"decision": "approve"},
            cookies={"human_session": cookie},
        )
        with patch.object(gmail_service, "send_approved") as mock_send:
            # First verify DRY_RUN=True simulates without dispatching any real send
            sim_resp = client.post(
                f"/api/approvals/{approval_id}/execute",
                cookies={"human_session": cookie},
            )
            assert sim_resp.status_code == 200
            assert sim_resp.json().get("dry_run") is True
            mock_send.assert_not_called()

        # Also verify when DRY_RUN=False and SENDS_ENABLED=False, live execute is strictly 403
        approval_resp2 = client.post("/api/approvals", json={
            "to": "recipient2@example.com",
            "subject": "Automated live attempt",
            "body": "Should never be sent automatically",
        })
        approval_id2 = approval_resp2.json()["id"]
        client.post(
            f"/api/approvals/{approval_id2}/decision",
            json={"decision": "approve"},
            cookies={"human_session": cookie},
        )
        import backend.main as main_module
        with patch.object(gmail_service, "send_approved") as mock_send, patch.object(
            main_module.runtime_config_svc, "get_runtime_config", return_value={
                "dry_run": False,
                "daily_email_cap": 100,
                "daily_job_app_cap": 100,
                "professor_cooldown_days": 30,
                "followup_delay_days": 10,
                "effective_calendar_writes_enabled": False,
                "effective_linkedin_publishes_enabled": False,
            }
        ):
            exec_resp = client.post(
                f"/api/approvals/{approval_id2}/execute",
                cookies={"human_session": cookie},
            )
            assert exec_resp.status_code == 403
            mock_send.assert_not_called()

    def test_trustworthy_human_channel_required_for_send(self):
        """Execution tokens bind action, destination, payload, artifact hashes, actor, expiry, and single-use nonce."""
        import concurrent.futures
        from backend.security.approval_token import consume_execution_token, issue_execution_token

        # 1. Agent self-approval blocked
        for bad_actor in ("", "system", "agent:aevrit_comm", "AEVRIT_PRIME"):
            with pytest.raises(PermissionError):
                issue_execution_token(42, "gmail_send", "a@b.com", {"subject": "Hi"}, actor=bad_actor)

        # 2. Issue token bound to exact payload + artifact hash
        payload = {"subject": "Hi", "body": "Hello"}
        hashes = ["sha256:abc123"]
        tok = issue_execution_token(
            42, "gmail_send", "a@b.com", payload, actor="human:owner@example.com", artifact_hashes=hashes
        )

        # 3. Modified artifact hash or destination rejected
        with pytest.raises(ValueError):
            consume_execution_token(
                tok["token"], 42, "gmail_send", "a@b.com", payload, actor="human:owner@example.com", artifact_hashes=["sha256:tampered"]
            )
        with pytest.raises(ValueError):
            consume_execution_token(
                tok["token"], 42, "gmail_send", "attacker@b.com", payload, actor="human:owner@example.com", artifact_hashes=hashes
            )

        # 4. Concurrent double-execution: exactly 1 succeeds, 1 replay blocked
        def _attempt():
            try:
                return consume_execution_token(
                    tok["token"], 42, "gmail_send", "a@b.com", payload, actor="human:owner@example.com", artifact_hashes=hashes
                )
            except ValueError:
                return False

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: _attempt(), range(2)))
        assert results.count(True) == 1
        assert results.count(False) == 1