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
    # Gmail MCP tools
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
    # Career MCP tools
    "career_discover_opportunities": DataSensitivity.PRIVATE,   # Scans Gmail + persists snippets
    "career_list_opportunities": DataSensitivity.PRIVATE,       # Listings may originate from Gmail
    "career_rank_opportunities": DataSensitivity.PRIVATE,       # Uses personal profile + email listings
    "career_get_opportunity": DataSensitivity.PRIVATE,          # Full opportunity + description
    "career_shortlist_opportunity": DataSensitivity.PRIVATE,    # Application state + notes
    "career_get_application_status": DataSensitivity.PRIVATE,   # Application notes + follow-ups
    "career_get_due_followups": DataSensitivity.PRIVATE,        # Personal due follow-ups
    # Document MCP tools
    "documents_get_verified_profile": DataSensitivity.RESTRICTED,  # PII: name, email, phone, education
    "documents_generate_resume": DataSensitivity.RESTRICTED,       # Personal tailored resume + provenance
    "documents_generate_cover_letter": DataSensitivity.RESTRICTED, # Personal tailored cover letter
    "documents_list_versions": DataSensitivity.PRIVATE,            # Personal document version metadata
    # Productivity, Memory, Skill & Calendar MCP tools
    "automation_list_jobs": DataSensitivity.PUBLIC,                # Job config names/schedules
    "automation_request_job_execution": DataSensitivity.PRIVATE,   # May run Gmail/briefing workflows
    "productivity_generate_briefing": DataSensitivity.PRIVATE,     # Aggregates Gmail/career summaries
    "memory_get_approved_preferences": DataSensitivity.RESTRICTED, # Exposes verified_profile() PII
    "memory_retrieve_relevant": DataSensitivity.RESTRICTED,        # Exposes personal facts, preferences, outcomes
    "memory_list_entries": DataSensitivity.RESTRICTED,             # Exposes stored user memory entries
    "skills_list_available": DataSensitivity.PUBLIC,               # Skill metadata/counts (no private bodies)
    "skills_get_content": DataSensitivity.PRIVATE,                 # Skill markdown body
    "skills_execute": DataSensitivity.PRIVATE,                     # Runs local workflow & returns outcomes
    "calendar_connection_status": DataSensitivity.PUBLIC,          # Just connected/disconnected
    "calendar_list_events": DataSensitivity.PRIVATE,               # Exposes personal calendar events
    "calendar_get_reminders": DataSensitivity.PRIVATE,             # Exposes interview/deadline reminders
    "calendar_suggest_event": DataSensitivity.PRIVATE,             # Reads email/opportunity context
    "calendar_list_drafts": DataSensitivity.PRIVATE,               # Exposes local event draft notes
    "calendar_create_event": DataSensitivity.RESTRICTED,           # External write attempt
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

    @staticmethod
    def career_opportunity_list() -> list[dict[str, Any]]:
        return [{
            "id": 0,
            "title": "[SYNTHETIC] AI/ML Research Intern",
            "company": "Synthetic Research Lab",
            "description": "[SYNTHETIC FIXTURE - Cloud processing disabled]",
            "location": "Remote",
            "source": "synthetic_fixture",
            "eligible": None,
        }]

    @staticmethod
    def career_opportunity_detail() -> dict[str, Any]:
        return {
            "id": 0,
            "title": "[SYNTHETIC] AI/ML Research Intern",
            "company": "Synthetic Research Lab",
            "description": "[SYNTHETIC FIXTURE - Cloud processing disabled]",
            "source": "synthetic_fixture",
        }

    @staticmethod
    def calendar_events() -> dict[str, Any]:
        return {
            "timezone": "Asia/Kolkata",
            "days": 14,
            "events": [{
                "id": "ev_synthetic",
                "summary": "[SYNTHETIC] Mock Technical Screening",
                "start": "2026-12-20T10:00:00+05:30",
                "end": "2026-12-20T10:45:00+05:30",
                "timezone": "Asia/Kolkata",
                "is_interview": True,
            }],
        }

    @staticmethod
    def calendar_reminders() -> dict[str, Any]:
        return {
            "timezone": "Asia/Kolkata",
            "calendar_connected": False,
            "reminders": [{
                "kind": "application_deadline",
                "title": "[SYNTHETIC] Sample Deadline",
                "when": "2026-12-22T18:00:00+05:30",
                "timezone": "Asia/Kolkata",
                "source": "synthetic_fixture",
            }],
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
    
    # Unknown tools fail CLOSED (PRIVATE) rather than exposing unvetted data.
    sensitivity = TOOL_SENSITIVITY.get(tool_name, DataSensitivity.PRIVATE)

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

    if sensitivity == DataSensitivity.PRIVATE:
        synthetic = _get_synthetic_for_tool(tool_name)
        return {"ok": True, "result": synthetic}

    if sensitivity == DataSensitivity.RESTRICTED:
        return {
            "ok": False,
            "error": "privacy_blocked",
            "detail": f"Tool '{tool_name}' returns restricted personal data. "
                      "Enable AEVRIT_ALLOW_CLOUD_PROCESSING=true to access.",
        }

    return result


def _get_synthetic_for_tool(tool_name: str) -> Any:
    """Generate synthetic fixture for a tool when cloud processing is disabled."""
    fixtures = SyntheticFixtures()

    mapping = {
        "gmail_get_message": fixtures.gmail_message,
        "gmail_get_thread": fixtures.gmail_threads,
        "gmail_get_attachment": fixtures.gmail_attachment,
        "gmail_prepare_reply": fixtures.gmail_prepare_reply,
        "gmail_list_messages": fixtures.gmail_messages_list,
        "gmail_search_messages": fixtures.gmail_search_results,
        "gmail_summarize_inbox": fixtures.gmail_inbox_summary,
        "gmail_classify_messages": fixtures.gmail_classification,
        "gmail_extract_deadlines": fixtures.gmail_deadlines,
        "gmail_list_drafts": fixtures.gmail_drafts_list,
        "career_list_opportunities": fixtures.career_opportunity_list,
        "career_rank_opportunities": fixtures.career_opportunity_list,
        "career_get_opportunity": fixtures.career_opportunity_detail,
        "calendar_list_events": fixtures.calendar_events,
        "calendar_get_reminders": fixtures.calendar_reminders,
    }
    if tool_name in mapping:
        return mapping[tool_name]()

    return {"synthetic": True, "tool": tool_name, "note": "[SYNTHETIC - Cloud processing disabled]"}


def get_tool_sensitivity(tool_name: str) -> DataSensitivity:
    """Get the sensitivity level of a tool (unknown tools fail closed as PRIVATE)."""
    return TOOL_SENSITIVITY.get(tool_name, DataSensitivity.PRIVATE)


def execute_with_privacy(tool_name: str, fn: Any, kwargs: dict[str, Any]) -> dict[str, Any]:
    """Run an MCP tool fn behind the privacy boundary BEFORE real data leaves the server.

    When allow_cloud_processing=False and the tool is PRIVATE or RESTRICTED,
    we do NOT invoke the underlying private DB/Gmail/profile function at all —
    we return the filtered synthetic/blocked payload immediately.
    """
    settings = get_settings()
    sensitivity = get_tool_sensitivity(tool_name)
    if not settings.allow_cloud_processing and sensitivity != DataSensitivity.PUBLIC:
        return filter_tool_result(tool_name, {"ok": True, "result": None})
    try:
        res = fn(kwargs)
        return filter_tool_result(tool_name, {"ok": True, "result": res})
    except Exception as exc:
        return filter_tool_result(tool_name, {"ok": False, "error": type(exc).__name__, "detail": str(exc)})