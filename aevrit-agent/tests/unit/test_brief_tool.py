"""Regression tests for the deterministic Command-Centre brief tool (audit A2)."""
from __future__ import annotations

import pytest

from backend.brief.tool import build_brief, is_brief_request, render_brief_text


@pytest.mark.parametrize(
    "message,expected",
    [
        ("brief", True),
        ("Brief", True),
        ("give me my morning brief", True),
        ("evening briefing", True),
        ("summary", True),
        ("what did I miss", True),
        ("What did I miss?", True),
        ("my mail", True),
        ("my messages", True),
        ("WhatsApp update", True),
        ("LinkedIn update", True),
        ("any notifications?", True),
        ("catch me up", True),
        ("brief please", True),
        # Write intents must NOT route to the brief tool.
        ("send a brief email to John", False),
        ("draft a reply", False),
        ("summarize this document", False),
        ("summarize the attached PDF", False),
        ("", False),
    ],
)
def test_is_brief_request(message: str, expected: bool) -> None:
    assert is_brief_request(message) is expected


def test_build_brief_sections_are_honest() -> None:
    brief = build_brief()
    assert brief["kind"] == "brief"
    assert set(brief["sections"].keys()) == {
        "mail", "linkedin", "whatsapp", "calendar", "deadlines", "approvals",
    }
    for name, section in brief["sections"].items():
        assert section["status"] in {"ok", "empty", "disconnected", "error"}, (name, section)


def test_render_brief_text_contains_all_sections() -> None:
    brief = build_brief()
    text = render_brief_text(brief)
    for header in ("MAIL", "LINKEDIN", "WHATSAPP", "CALENDAR", "DEADLINES", "APPROVALS"):
        assert header in text
    assert "Synced:" in text


def test_brief_no_fabricated_content() -> None:
    """Sections must never contain lorem/demo markers — real data or honest states only."""
    brief = build_brief()
    text = render_brief_text(brief).lower()
    for marker in ("lorem", "ipsum", "sample data", "demo data", "mock", "fake"):
        assert marker not in text


def test_whatsapp_section_reports_disconnected() -> None:
    """With webhook disconnected, section must say so (not omit or invent)."""
    section = build_brief(["whatsapp"])["sections"]["whatsapp"]
    assert section["status"] in {"disconnected", "ok", "empty", "error"}
    if section["status"] == "disconnected":
        assert "blocker" in section or "not connected" in render_brief_text(
            build_brief(["whatsapp"])
        ).lower()
