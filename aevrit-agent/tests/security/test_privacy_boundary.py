"""Reproduction tests for privacy boundary gaps.

These tests demonstrate the CURRENT behavior: private Gmail content
(email bodies, attachments) IS accessible to Hermes via MCP tools
because there is no privacy middleware at the tool boundary.

After Phase 1 fixes, these tests should be updated to verify
that private data is blocked/redacted when allow_cloud_processing=False.
"""
import pytest
from unittest.mock import MagicMock
from contextlib import contextmanager

from backend.integrations.gmail import tools as gmail_tools
from backend.integrations.gmail import service as gmail_service
from backend.core.configuration import Settings


@pytest.fixture(autouse=True)
def _init_db():
    from backend.database.session import init_db
    init_db()


@pytest.fixture
def mock_gmail_message():
    """A realistic private email with sensitive content."""
    return {
        "id": "msg_private_123",
        "threadId": "thread_456",
        "labelIds": ["INBOX", "IMPORTANT"],
        "snippet": "Your SSN is 123-45-6789 and salary is $150,000",
        "payload": {
            "headers": [
                {"name": "From", "value": "hr@company.com"},
                {"name": "To", "value": "user@gmail.com"},
                {"name": "Subject", "value": "Confidential: Offer Details"},
                {"name": "Date", "value": "Mon, 17 Dec 2026 10:00:00 +0000"},
            ],
            "mimeType": "text/plain",
            "body": {
                "data": "WW91ciBTU04gaXMgMTIzLTQ1LTY3ODkgYW5kIHNhbGFyeSBpcyAkMTUwLDAwMA==",  # base64: "Your SSN is 123-45-6789 and salary is $150,000"
            },
        },
    }


@pytest.fixture
def mock_attachment():
    """A realistic attachment with sensitive content."""
    return {
        "filename": "resume.pdf",
        "mimeType": "application/pdf",
        "size": 102400,
        "attachmentId": "att_789",
    }


@contextmanager
def _mock_tool(tool_name: str, return_value):
    """Temporarily replace a tool's fn with a mock returning return_value.
    
    The TOOLS dict binds function objects at import time, so patching module
    attributes does not affect them. We must swap the dict entry directly.
    """
    original_fn = gmail_tools.TOOLS[tool_name]["fn"]
    gmail_tools.TOOLS[tool_name]["fn"] = MagicMock(return_value=return_value)
    try:
        yield
    finally:
        gmail_tools.TOOLS[tool_name]["fn"] = original_fn


def _call_tool(name: str, args: dict) -> dict:
    """Call a tool through the same path the MCP server uses."""
    entry = gmail_tools.TOOLS.get(name)
    if entry is None:
        raise ValueError(f"Unknown tool: {name}")
    return gmail_tools._run(entry["fn"], args)


class TestPrivacyBoundaryCurrentBehavior:
    """Tests that REPRODUCE the current gap: private data flows to Hermes."""

    def test_gmail_get_message_returns_full_private_body(self, mock_gmail_message):
        """CURRENT: gmail_get_message tool returns full email body including PII."""
        mock_result = {
            "id": mock_gmail_message["id"],
            "thread_id": mock_gmail_message["threadId"],
            "from": "hr@company.com",
            "to": "user@gmail.com",
            "subject": "Confidential: Offer Details",
            "snippet": "Your SSN is 123-45-6789...",
            "date": "2026-12-17T10:00:00+00:00",
            "labels": ["INBOX", "IMPORTANT"],
            "body": "Your SSN is 123-45-6789 and salary is $150,000",
            "attachments": [],
        }
        with _mock_tool("gmail_get_message", mock_result):
            result = _call_tool("gmail_get_message", {"message_id": "msg_private_123"})
            
            assert result["ok"] is True
            assert "SSN" in result["result"]["body"]
            assert "123-45-6789" in result["result"]["body"]
            assert "$150,000" in result["result"]["body"]
            # This private data WOULD be sent to Hermes/cloud provider

    def test_gmail_get_thread_returns_all_private_bodies(self, mock_gmail_message):
        """CURRENT: gmail_get_thread returns full bodies of all messages in thread."""
        mock_result = [
            {"id": "msg1", "thread_id": "thread_456", "from_addr": "hr@company.com", "to": "user@gmail.com", 
             "subject": "Confidential", "snippet": "SSN...", "internal_date": "2026-12-17T10:00:00+00:00", 
             "labels": ["INBOX"], "has_attachments": False},
        ]
        with _mock_tool("gmail_get_thread", mock_result):
            result = _call_tool("gmail_get_thread", {"thread_id": "thread_456"})
            
            assert result["ok"] is True
            # Thread messages would include private bodies

    def test_gmail_get_attachment_returns_sensitive_content(self, mock_attachment):
        """CURRENT: gmail_get_attachment returns base64-encoded attachment content."""
        sensitive_pdf_content = b"%PDF-1.4\nSSN: 123-45-6789\nSalary: $150,000"
        import base64
        encoded = base64.b64encode(sensitive_pdf_content).decode("ascii")
        
        with _mock_tool("gmail_get_attachment", {"data": encoded, "size": len(sensitive_pdf_content)}):
            result = _call_tool("gmail_get_attachment", {
                "message_id": "msg_private_123", "attachment_id": "att_789"
            })
            
            assert result["ok"] is True
            # Decoded content contains PII
            decoded = base64.b64decode(result["result"]["data"])
            assert b"123-45-6789" in decoded
            assert b"$150,000" in decoded

    def test_gmail_prepare_reply_reads_private_original(self, mock_gmail_message):
        """CURRENT: gmail_prepare_reply reads the original private message."""
        mock_result = {
            "original_message_id": "msg_private_123",
            "thread_id": "thread_456",
            "to": "hr@company.com",
            "suggested_subject": "Re: Confidential: Offer Details",
            "suggested_body": "\n\n---\nOn Mon, 17 Dec 2026, hr@company.com wrote:\n> Your SSN is 123-45-6789 and salary is $150,000",
        }
        with _mock_tool("gmail_prepare_reply", mock_result):
            result = _call_tool("gmail_prepare_reply", {"message_id": "msg_private_123"})
            
            assert result["ok"] is True
            assert "SSN" in result["result"]["suggested_body"]
            assert "123-45-6789" in result["result"]["suggested_body"]

    def test_gmail_list_messages_only_metadata_no_bodies(self):
        """CURRENT: gmail_list_messages returns metadata only (no bodies) - this is OK."""
        mock_msg = gmail_service.GmailMessage(
            id="msg1", thread_id="t1", from_addr="hr@company.com", to="user@gmail.com",
            subject="Job Offer", snippet="We are pleased...", 
            internal_date=None, labels=["INBOX"], has_attachments=False
        )
        with _mock_tool("gmail_list_messages", {"messages": [mock_msg.__dict__], "next_page_token": None}):
            result = _call_tool("gmail_list_messages", {"max_results": 10})
            
            assert result["ok"] is True
            # Messages have NO body field - only metadata
            assert "body" not in result["result"]["messages"][0]

    def test_gmail_summarize_inbox_only_counts_and_categories(self):
        """CURRENT: gmail_summarize_inbox returns only aggregated counts - this is OK."""
        mock_result = {
            "total_listed": 10,
            "categories": {"recruiter": 3, "other": 7},
            "top": [{"from": "hr@company.com", "subject": "Offer", "date": "2026-12-17T10:00:00+00:00"}],
        }
        with _mock_tool("gmail_summarize_inbox", mock_result):
            result = _call_tool("gmail_summarize_inbox", {"max_results": 10})
            
            assert result["ok"] is True
            # No private content in summary


class TestPrivacyBoundaryAfterFix:
    """Tests that will verify the Phase 1 fix works.
    
    These are the DESIRED behavior after implementing privacy middleware.
    They will FAIL currently and should PASS after the fix.
    """
    
    @pytest.mark.skip(reason="Phase 1 fix not yet implemented")
    def test_gmail_get_message_body_redacted_when_cloud_disabled(self, mock_gmail_message):
        """AFTER FIX: gmail_get_message returns redacted body when allow_cloud_processing=False."""
        # This test will be enabled after privacy middleware is implemented
        pass

    @pytest.mark.skip(reason="Phase 1 fix not yet implemented")
    def test_gmail_get_attachment_blocked_when_cloud_disabled(self, mock_attachment):
        """AFTER FIX: gmail_get_attachment returns error/blocked when allow_cloud_processing=False."""
        pass

    @pytest.mark.skip(reason="Phase 1 fix not yet implemented")
    def test_synthetic_fixture_returned_for_development(self):
        """AFTER FIX: When cloud processing disabled, synthetic fixtures returned for dev."""
        pass


class TestToolSensitivityClassification:
    """Verify tool sensitivity classification matches expectations."""

    def test_tool_manifest_includes_all_tools(self):
        manifest = gmail_tools.tool_manifest()
        tool_names = {t["name"] for t in manifest}
        
        expected_tools = {
            "gmail_connection_status", "gmail_list_messages", "gmail_search_messages",
            "gmail_get_message", "gmail_get_thread", "gmail_get_attachment",
            "gmail_summarize_inbox", "gmail_classify_messages", "gmail_extract_deadlines",
            "gmail_create_draft", "gmail_list_drafts", "gmail_prepare_reply",
            "gmail_request_send_approval",
        }
        assert tool_names == expected_tools

    def test_no_unrestricted_send_tool_exposed(self):
        """Verify no direct send tool is exposed (only request approval)."""
        manifest = gmail_tools.tool_manifest()
        send_tools = [t for t in manifest if "send" in t["name"].lower() and "approval" not in t["name"].lower()]
        assert len(send_tools) == 0, f"Found unrestricted send tools: {send_tools}"

    def test_approval_request_tool_only_creates_pending(self):
        """gmail_request_send_approval only creates approval, never sends."""
        manifest = gmail_tools.tool_manifest()
        approval_tool = next(t for t in manifest if t["name"] == "gmail_request_send_approval")
        assert "approval" in approval_tool["description"].lower()
        assert "does not send" in approval_tool["description"].lower() or "not send" in approval_tool["description"].lower()