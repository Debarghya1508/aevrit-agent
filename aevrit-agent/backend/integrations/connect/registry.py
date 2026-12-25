"""Unified Communication & Social Platform Capability Registry (AEVRIT 3.4)."""
from __future__ import annotations

from typing import Any

from backend.integrations.calendar import auth as calendar_auth
from backend.integrations.calendar import service as calendar_service
from backend.integrations.connect import social as social_connect
from backend.integrations.gmail import auth as gmail_auth


def build_capability_registry(sends_enabled: bool = False, publishes_enabled: bool = False) -> dict[str, Any]:
    """Return live, truthful capability descriptors for every communication platform.

    Never equates OAuth connection alone with full write integration.
    """
    gmail_conn = gmail_auth.get_credentials() is not None
    cal_conn = calendar_auth.get_credentials() is not None
    cal_writes = calendar_service.calendar_writes_enabled()

    li = social_connect.linkedin_connection_status()

    platforms: list[dict[str, Any]] = [
        {
            "id": "gmail",
            "name": "Gmail",
            "connection_state": "connected" if gmail_conn else "disconnected",
            "access_level": "read_only" if (gmail_conn and not sends_enabled) else ("write_enabled" if gmail_conn else "none"),
            "writes_disabled_by_aevrit": not sends_enabled,
            "supported_actions": ["list_messages", "read_thread", "search", "classify", "local_draft", "gmail_draft"]
            if gmail_conn else ["local_draft"],
            "restricted_actions": [] if sends_enabled else ["send_email (SENDS_ENABLED=False)"],
            "scopes": ["gmail.readonly", "gmail.compose", "gmail.send"] if gmail_conn else [],
            "blocker": None if gmail_conn else "Gmail OAuth not authorized.",
        },
        {
            "id": "calendar",
            "name": "Google Calendar",
            "connection_state": "connected" if cal_conn else "disconnected",
            "access_level": "read_only" if (cal_conn and not cal_writes) else ("write_enabled" if cal_conn else "none"),
            "writes_disabled_by_aevrit": not cal_writes,
            "supported_actions": ["list_events", "upcoming_reminders", "event_draft", "ics_export"]
            if cal_conn else ["event_draft", "ics_export"],
            "restricted_actions": [] if cal_writes else ["create_event (CALENDAR_WRITES_ENABLED=False)"],
            "scopes": ["calendar.readonly"] if cal_conn else [],
            "blocker": None if cal_conn else "Google Calendar OAuth not authorized.",
        },
        {
            "id": "linkedin",
            "name": "LinkedIn",
            "connection_state": li.get("status", "companion_only"),
            "access_level": "write_permission_available" if (li.get("connected") and li.get("has_publish_scope")) else ("read_only" if li.get("connected") else "companion_only"),
            "writes_disabled_by_aevrit": not publishes_enabled,
            "supported_actions": ["get_profile", "jd_analysis", "post_draft", "outreach_draft"],
            "restricted_actions": ["job_scraping", "inmail_automation", "connection_automation"]
            + ([] if publishes_enabled else ["publish_post (disabled)"]),
            "scopes": li.get("scopes", []),
            "account": li.get("account"),
            "member_urn": li.get("member_urn"),
            "blocker": li.get("blocker"),
        },
    ]

    return {
        "platforms": platforms,
        "global_gates": {
            "sends_enabled": sends_enabled,
            "publishes_enabled": publishes_enabled,
            "calendar_writes_enabled": cal_writes,
        },
        "connected_count": sum(1 for p in platforms if p["connection_state"] in ("connected", "sandbox")),
        "total_platforms": len(platforms),
    }
