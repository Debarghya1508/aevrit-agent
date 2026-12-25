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


def filter_tool_result(tool_name: str, result: dict[str, Any]) -> dict[str, Any]:
    """Filter/redact tool result based on privacy settings.
    
    If `allow_cloud_processing=False`:
    - PUBLIC tools: pass through unchanged
    - PRIVATE/RESTRICTED tools: honest privacy_blocked failure (never fabricate)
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
        # Honest fail-closed: never fabricate tool output. The model sees a
        # privacy policy error instead of invented emails/opportunities.
        return {
            "ok": False,
            "error": "privacy_blocked",
            "detail": f"Tool '{tool_name}' returns private data and cloud "
                      "processing is disabled. Enable AEVRIT_ALLOW_CLOUD_PROCESSING=true "
                      "to allow the cloud runtime to access this data, or use the "
                      "local Studio interfaces which read real data directly.",
        }

    if sensitivity == DataSensitivity.RESTRICTED:
        return {
            "ok": False,
            "error": "privacy_blocked",
            "detail": f"Tool '{tool_name}' returns restricted personal data. "
                      "Enable AEVRIT_ALLOW_CLOUD_PROCESSING=true to access.",
        }

    return result


def get_tool_sensitivity(tool_name: str) -> DataSensitivity:
    """Get the sensitivity level of a tool (unknown tools fail closed as PRIVATE)."""
    return TOOL_SENSITIVITY.get(tool_name, DataSensitivity.PRIVATE)



def execute_with_privacy(tool_name: str, fn: Any, kwargs: dict[str, Any]) -> dict[str, Any]:
    """Run an MCP tool fn behind the privacy boundary BEFORE real data leaves the server.

    When allow_cloud_processing=False and the tool is PRIVATE or RESTRICTED,
    we do NOT invoke the underlying private DB/Gmail/profile function at all —
    the caller receives an honest privacy_blocked failure (never fabricated data).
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
