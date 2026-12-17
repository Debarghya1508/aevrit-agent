"""Gmail MCP-style tools exposed to Hermes.

Scope rules:
- Read tools: safe, exposed directly.
- Send: NOT exposed. Only `gmail_request_send_approval` is exposed, which creates
  a pending approval; a human approves via the Approval Centre, and the send is
  executed by the approved path only.
"""
from typing import Any, Callable

from backend.approvals import service as approvals
from backend.integrations.gmail import service as gmail
from backend.core.privacy import filter_tool_result, get_tool_sensitivity


def _serialize(obj: Any) -> Any:
    if hasattr(obj, "__dict__") and not isinstance(obj, type):
        return {k: v for k, v in obj.__dict__.items()}
    if isinstance(obj, list):
        return [_serialize(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    return obj


def _run(fn: Callable[..., Any], args: dict[str, Any]) -> dict[str, Any]:
    try:
        return {"ok": True, "result": _serialize(fn(**args))}
    except gmail.GmailNotAuthorized as e:
        return {"ok": False, "error": "gmail_not_authorized", "detail": str(e)}
    except approvals.ApprovalError as e:
        return {"ok": False, "error": "approval_required_or_invalid", "detail": str(e)}
    except Exception as e:  # surface real errors, never fake success
        return {"ok": False, "error": type(e).__name__, "detail": str(e)}


TOOLS: dict[str, dict[str, Any]] = {
    "gmail_connection_status": {
        "description": "Check Gmail OAuth connection status and account info.",
        "input_schema": {"type": "object", "properties": {}},
        "fn": gmail.connection_status,
    },
    "gmail_list_messages": {
        "description": "List recent Gmail messages with metadata (no full bodies).",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Gmail search query (optional)"},
                "max_results": {"type": "integer", "minimum": 1, "maximum": 100},
                "page_token": {"type": "string", "description": "Pagination token from previous call"},
            },
        },
        "fn": lambda query="", max_results=25, page_token=None: {
            "messages": [m.__dict__ for m in gmail.list_messages(query=query, max_results=max_results, page_token=page_token)[0]],
            "next_page_token": gmail.list_messages(query=query, max_results=max_results, page_token=page_token)[1],
        },
    },
    "gmail_search_messages": {
        "description": "Search Gmail with a query string.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "max_results": {"type": "integer"},
                "page_token": {"type": "string", "description": "Pagination token from previous call"},
            },
            "required": ["query"],
        },
        "fn": lambda query, max_results=25, page_token=None: {
            "messages": [m.__dict__ for m in gmail.search_messages(query=query, max_results=max_results, page_token=page_token)[0]],
            "next_page_token": gmail.search_messages(query=query, max_results=max_results, page_token=page_token)[1],
        },
    },
    "gmail_get_message": {
        "description": "Get a full message (headers, decoded body, attachment metadata).",
        "input_schema": {
            "type": "object",
            "properties": {"message_id": {"type": "string"}},
            "required": ["message_id"],
        },
        "fn": gmail.get_message,
    },
    "gmail_get_thread": {
        "description": "Get all messages in a thread.",
        "input_schema": {
            "type": "object",
            "properties": {"thread_id": {"type": "string"}},
            "required": ["thread_id"],
        },
        "fn": gmail.get_thread,
    },
    "gmail_get_attachment": {
        "description": "Fetch an authorized attachment's metadata/content (base64).",
        "input_schema": {
            "type": "object",
            "properties": {"message_id": {"type": "string"}, "attachment_id": {"type": "string"}},
            "required": ["message_id", "attachment_id"],
        },
        "fn": gmail.get_attachment,
    },
    "gmail_summarize_inbox": {
        "description": "Deterministic categorized summary of recent inbox.",
        "input_schema": {"type": "object", "properties": {"max_results": {"type": "integer"}}},
        "fn": gmail.summarize_inbox,
    },
    "gmail_classify_messages": {
        "description": "Classify recent messages into recruiter/interview/deadline/newsletter/professor/other.",
        "input_schema": {"type": "object", "properties": {"max_results": {"type": "integer"}}},
        "fn": lambda max_results=25: [
            {**m.__dict__, "category": gmail.classify(m.from_addr, m.subject, m.snippet)}
            for m in gmail.list_messages(max_results=max_results)[0]
        ],
    },
    "gmail_extract_deadlines": {
        "description": "Extract deadline mentions from recent messages (deterministic).",
        "input_schema": {"type": "object", "properties": {}},
        "fn": gmail.extract_deadlines,
    },
    "gmail_create_draft": {
        "description": "Create a Gmail draft (no sending).",
        "input_schema": {
            "type": "object",
            "properties": {
                "to": {"type": "string"}, "subject": {"type": "string"},
                "body": {"type": "string"}, "thread_id": {"type": "string"},
            },
            "required": ["to", "subject", "body"],
        },
        "fn": gmail.create_draft,
    },
    "gmail_list_drafts": {
        "description": "List existing Gmail drafts.",
        "input_schema": {"type": "object", "properties": {"max_results": {"type": "integer"}}},
        "fn": gmail.list_drafts,
    },
    "gmail_prepare_reply": {
        "description": "Prepare a thread-aware reply skeleton for a message (no send).",
        "input_schema": {
            "type": "object",
            "properties": {"message_id": {"type": "string"}},
            "required": ["message_id"],
        },
        "fn": gmail.prepare_reply,
    },
    "gmail_request_send_approval": {
        "description": (
            "Request human approval to send an email. Does NOT send. The user must approve "
            "via the Approval Centre; sending is executed only after approval."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}},
            "required": ["to", "subject", "body"],
        },
        "fn": lambda to, subject, body: approvals.request_approval(
            action_type="gmail_send",
            payload={"to": to, "subject": subject, "body": body},
            source="model_tool",
        ),
    },
}


async def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    entry = TOOLS.get(name)
    if entry is None:
        return {"ok": False, "error": "unknown_tool", "detail": name}
    result = _run(entry["fn"], args)
    # Apply privacy filter to result before returning to Hermes
    return filter_tool_result(name, result)


def tool_manifest() -> list[dict[str, Any]]:
    from backend.core.privacy import get_tool_sensitivity
    return [
        {
            "name": name,
            "description": spec["description"],
            "inputSchema": spec["input_schema"],
            "privacyLevel": get_tool_sensitivity(name).value
        }
        for name, spec in TOOLS.items()
    ]
