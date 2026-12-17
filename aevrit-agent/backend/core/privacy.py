"""Privacy middleware — intercepts tool results and enforces data sensitivity controls.

This module classifies tool calls by data sensitivity and blocks/redacts
private data from reaching cloud providers when `allow_cloud_processing=False`.
"""
from enum import Enum
from typing import Any
from dataclasses import dataclass

from backend.core.configuration import get_settings


class DataSensitivity(Enum):
    """Sensitivity classification for tool results."""
    PUBLIC = "public"           # Metadata, counts, classifications, no PII
    PRIVATE = "private"         # Email bodies, message content, personal text
    RESTRICTED = "restricted"   # Attachments, binary content, resume PDFs


# Tool sensitivity classification
# NOTE: List/search tools can expose sender, subject, snippet — treat as private
TOOL_SENSITIVITY = {
    "gmail_connection_status": DataSensitivity.PUBLIC,      # Just connected/disconnected
    "gmail_list_messages": DataSensitivity.PRIVATE,        # Metadata with sender/subject/snippet
    "gmail_search_messages": DataSensitivity.PRIVATE,      # Metadata with sender/subject/snippet
    "gmail_get_message": DataSensitivity.PRIVATE,          # Full body
    "gmail_get_thread": DataSensitivity.PRIVATE,           # Full bodies
    "gmail_get_attachment": DataSensitivity.RESTRICTED,    # Binary content
    "gmail_summarize_inbox": DataSensitivity.PRIVATE,      # Classifications + snippets
    "gmail_classify_messages": DataSensitivity.PRIVATE,    # Classifications + snippets
    "gmail_extract_deadlines": DataSensitivity.PRIVATE,    # Extracts from private content
    "gmail_create_draft": DataSensitivity.PUBLIC,          # Creates draft, no read
    "gmail_list_drafts": DataSensitivity.PRIVATE,          # May expose sender/subject
    "gmail_prepare_reply": DataSensitivity.PRIVATE,        # Reads original message
    "gmail_request_send_approval": DataSensitivity.PUBLIC,   # Request only
}


@dataclass
class SyntheticFixtures:
    """Synthetic data for development when cloud processing is disabled."""
    
    @staticmethod
    def gmail_message(message_id: str = "msg_synthetic") -> dict[str, Any]:
        return {
            "id": message_id,
            "thread_id": "thread_synthetic",
            "from": "hr@example.com",
            "to": "user@gmail.com",
            "subject": "Synthetic: Job Opportunity",
            "snippet": "We are excited to offer you...",
            "date": "2026-12-17T10:00:00+00:00",
            "labels": ["INBOX"],
            "body": "[SYNTHETIC BODY - Cloud processing disabled]",
            "attachments": [],
        }
    
    @staticmethod
    def gmail_threads(thread_id: str = "thread_synthetic") -> list[dict[str, Any]]:
        """Synthetic thread response."""
        return [{
            "id": "msg_synthetic_1",
            "thread_id": thread_id,
            "from": "hr@example.com",
            "to": "user@gmail.com",
            "subject": "Synthetic: Job Opportunity",
            "snippet": "We are excited...",
            "internal_date": "2026-12-17T10:00:00+00:00",
            "labels": ["INBOX"],
            "has_attachments": False,
        }]
    
    @staticmethod
    def gmail_messages_list() -> dict[str, Any]:
        """Synthetic message list response (metadata)."""
        return {
            "messages": [
                {"id": "msg_1", "thread_id": "thread_1", "snippet": "[SYNTHETIC] Interview follow-up"},
                {"id": "msg_2", "thread_id": "thread_2", "snippet": "[SYNTHETIC] Job application received"},
            ],
            "nextPageToken": None,
            "resultSizeEstimate": 2,
        }
    
    @staticmethod
    def gmail_search_results(query: str = "internship") -> dict[str, Any]:
        """Synthetic search results response."""
        return {
            "messages": [
                {"id": "msg_1", "thread_id": "thread_1", "snippet": f"[SYNTHETIC] Result for '{query}'"},
            ],
            "resultSizeEstimate": 1,
        }
    
    @staticmethod
    def gmail_inbox_summary() -> dict[str, Any]:
        """Synthetic inbox summary response."""
        return {
            "categories": {"INBOX": 10, "CATEGORY_PERSONAL": 2, "CATEGORY_UPDATES": 1},
            "total_messages": 13,
            "unread_count": 3,
            "important_count": 5,
        }
    
    @staticmethod
    def gmail_classification() -> dict[str, Any]:
        """Synthetic classification response."""
        return {
            "classified": [
                {"id": "msg_1", "category": "intern_opportunity", "confidence": 0.95},
            ],
            "categories_seen": ["intern_opportunity", "newsletter", "transaction"],
        }
    
    @staticmethod
    def gmail_deadlines() -> dict[str, Any]:
        """Synthetic deadline extraction response."""
        return {
            "deadlines": [],
            "note": "[SYNTHETIC: Cloud processing disabled]",
        }
    
    @staticmethod
    def gmail_drafts_list() -> dict[str, Any]:
        """Synthetic draft list response."""
        return {
            "drafts": [],
            "note": "[SYNTHETIC: Cloud processing disabled]",
        }
    
    @staticmethod
    def gmail_attachment() -> dict[str, Any]:
        return {
            "data": "[SYNTHETIC ATTACHMENT - Cloud processing disabled]",
            "size": 0,
            "filename": "synthetic_attachment.pdf",
            "mimeType": "application/pdf",
        }
    
    @staticmethod
    def gmail_prepare_reply() -> dict[str, Any]:
        return {
            "original_message_id": "msg_synthetic",
            "thread_id": "thread_synthetic",
            "to": "hr@example.com",
            "suggested_subject": "Re: Synthetic: Job Opportunity",
            "suggested_body": "\n\n---\n[SYNTHETIC REPLY - Cloud processing disabled]",
        }


def filter_tool_result(tool_name: str, result: dict[str, Any]) -> dict[str, Any]:
    """Filter/redact tool result based on privacy settings.
    
    If `allow_cloud_processing=False`:
    - PUBLIC tools: pass through unchanged
    - PRIVATE tools: return synthetic/redacted data
    - RESTRICTED tools: return error/blocked
    
    If `allow_cloud_processing=True`: pass through unchanged (original behavior).
    
    Args:
        tool_name: Name of the tool that was called
        result: The result dict from the tool (with "ok", "result", "error" keys)
        
    Returns:
        Filtered result dict
    """
    settings = get_settings()
    
    # If cloud processing is allowed, pass through unchanged
    if settings.allow_cloud_processing:
        return result
    
    sensitivity = TOOL_SENSITIVITY.get(tool_name, DataSensitivity.PUBLIC)
    
    if sensitivity == DataSensitivity.PUBLIC:
        return result  # Public data passes through (success or failure)
    
    # Fail-closed: PRIVATE/RESTRICTED tool results are replaced even on failure.
    # Error details from Gmail API calls can embed private content (bodies,
    # subjects, message IDs) — they must not reach the model unfiltered.
    if not result.get("ok", True):
        return {
            "ok": False,
            "error": result.get("error", "tool_error"),
            "detail": f"[privacy-filtered] Tool '{tool_name}' failed; detail withheld "
                      "because error output may contain private content and cloud "
                      "processing is disabled.",
        }
    
    tool_result = result.get("result")
    
    if sensitivity == DataSensitivity.PUBLIC:
        return result  # Public data passes through
    
    # Private/restricted data gets synthetic fixtures
    if sensitivity == DataSensitivity.PRIVATE:
        # Return synthetic fixture based on tool
        synthetic = _get_synthetic_for_tool(tool_name)
        return {"ok": True, "result": synthetic}
    
    if sensitivity == DataSensitivity.RESTRICTED:
        # Restricted data is blocked entirely
        return {
            "ok": False,
            "error": "privacy_blocked",
            "detail": f"Tool '{tool_name}' returns restricted data (attachments). "
                      "Enable AEVRIT_ALLOW_CLOUD_PROCESSING=true to access."
        }
    
    return result


def _get_synthetic_for_tool(tool_name: str) -> Any:
    """Generate synthetic fixture for a tool when cloud processing is disabled."""
    fixtures = SyntheticFixtures()
    
    if tool_name == "gmail_get_message":
        return fixtures.gmail_message()
    elif tool_name == "gmail_get_thread":
        return fixtures.gmail_threads()
    elif tool_name == "gmail_get_attachment":
        return fixtures.gmail_attachment()
    elif tool_name == "gmail_prepare_reply":
        return fixtures.gmail_prepare_reply()
    elif tool_name == "gmail_list_messages":
        return fixtures.gmail_messages_list()
    elif tool_name == "gmail_search_messages":
        return fixtures.gmail_search_results()
    elif tool_name == "gmail_summarize_inbox":
        return fixtures.gmail_inbox_summary()
    elif tool_name == "gmail_classify_messages":
        return fixtures.gmail_classification()
    elif tool_name == "gmail_extract_deadlines":
        return fixtures.gmail_deadlines()
    elif tool_name == "gmail_list_drafts":
        return fixtures.gmail_drafts_list()
    
    # Default synthetic response
    return {"synthetic": True, "message": f"Synthetic result for {tool_name}"}


def get_tool_sensitivity(tool_name: str) -> DataSensitivity:
    """Get the sensitivity level of a tool."""
    return TOOL_SENSITIVITY.get(tool_name, DataSensitivity.PUBLIC)