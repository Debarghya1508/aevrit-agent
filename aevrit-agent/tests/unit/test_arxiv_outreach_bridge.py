"""Unit tests for Phase 6B 48h Outreach Bridge, Telegram fail-closed push & MCP tools."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import desc, select

from backend.agents.arxiv_radar.briefing import generate_morning_briefing, get_latest_briefing
from backend.agents.arxiv_radar.outreach_bridge import stage_preprint_outreach
from backend.agents.arxiv_radar.watcher import upsert_preprints
from backend.approvals import service as approval_service
from backend.approvals.guards import verify_grounded_citations
from backend.database.models import ArxivPreprint, PaperSource, ProfessorContact, ResearchBriefing
from backend.database.session import init_db, session_scope
from backend.integrations.telegram.bot import TelegramApprovalBot
from mcp_servers.aevrit_tools import server as mcp_server


@pytest.fixture(autouse=True)
def _setup_db():
    init_db()


def _make_preprint(arxiv_id: str, author: str, title: str, abstract: str = "We present a grounded method.") -> int:
    ids = upsert_preprints([{
        "arxiv_id": arxiv_id,
        "version": "v1",
        "title": title,
        "authors": [author],
        "categories": ["cs.AI"],
        "abstract": abstract,
        "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}v1.pdf",
        "abs_url": f"https://arxiv.org/abs/{arxiv_id}v1",
        "published_at": datetime.now(timezone.utc),
        "raw_xml": "<entry/>",
    }])
    return ids[0]


@pytest.mark.asyncio
async def test_outreach_bridge_refuses_to_fabricate_email():
    pid = _make_preprint("2612.60001", "Dr. NoEmail Unique", "Paper Without Published Email")
    res = await stage_preprint_outreach(pid, skip_pdf_download=True)
    assert res["ok"] is False
    assert res["status"] == "needs_email_verification"
    assert res["professor"]["email"] is None
    assert res["professor"]["email_verified"] is False


@pytest.mark.asyncio
async def test_outreach_bridge_pins_focus_paper_and_guards_duplicates():
    # Ensure professor already has a DIFFERENT newer paper in DB so focus_paper_ids is truly tested.
    author_name = "Prof. FocusPin Test"
    with session_scope() as session:
        existing_prof = session.execute(
            select(ProfessorContact).where(ProfessorContact.name == author_name)
        ).scalar_one_or_none()
        if existing_prof is None:
            existing_prof = ProfessorContact(
                name=author_name,
                institution="MIT",
                email="focuspin@mit.edu",
                email_verified=False,
                status="discovered",
            )
            session.add(existing_prof)
            session.flush()
        session.add(PaperSource(
            professor_id=existing_prof.id,
            source_api="openalex",
            external_id="W99999999",
            title="Unrelated Older Paper",
            year=2028,
            raw_response={"id": "W99999999"},
        ))

    pid = _make_preprint("2612.60002", author_name, "Verifiable Retrieval Benchmarks")

    fake_router = AsyncMock()
    fake_router.complete.return_value = SimpleNamespace(
        ok=True,
        provider="openai",
        model="gpt-4o-mini",
        text=json.dumps({
            "subject": "Question on Verifiable Retrieval Benchmarks",
            "body": (
                "Hi Prof. Test,\n\n"
                "I read your preprint Verifiable Retrieval Benchmarks and noticed the retrieval evaluation setup "
                "connects closely with my local agent pipeline.\n\n"
                "Would you consider a short research internship inquiry?\n\n"
                "Best,\nApplicant"
            ),
        }),
        warnings=[],
    )

    with patch("backend.documents.latex_compiler.tailor_resume_for_target", new_callable=AsyncMock) as mock_tailor:
        mock_tailor.return_value = {
            "status": "compiler_unavailable",
            "compiler_used": "none",
            "using_tailored_pdf": False,
        }
        res = await stage_preprint_outreach(
            pid,
            email_override="focuspin@mit.edu",
            verify_email=True,
            router=fake_router,
            skip_pdf_download=True,
        )

    assert res["ok"] is True
    assert res["status"] == "staged"
    assert res["professor"]["email_verified"] is True

    # Pinned preprint MUST be present in grounded_sources & pass verify_grounded_citations
    sources = res["grounded_sources"]
    assert any(s["source_api"] == "arxiv" and s["external_id"] == "2612.60002" for s in sources)
    verify_grounded_citations({"grounded_sources": sources}, require_non_empty=True)

    # Duplicate outreach guard returns existing active approval instead of creating another
    res2 = await stage_preprint_outreach(pid, router=fake_router, skip_pdf_download=True)
    assert res2["status"] == "already_staged"
    assert res2["approval"]["id"] == res["approval"]["id"]

    # Reject prior approval -> re-staging is now allowed
    approval_service.decide(res["approval"]["id"], "reject", actor="human:test")
    with patch("backend.documents.latex_compiler.tailor_resume_for_target", new_callable=AsyncMock) as mock_tailor:
        mock_tailor.return_value = {
            "status": "compiler_unavailable",
            "compiler_used": "none",
            "using_tailored_pdf": False,
        }
        res3 = await stage_preprint_outreach(pid, router=fake_router, skip_pdf_download=True)
    assert res3["status"] == "staged"
    assert res3["approval"]["id"] != res["approval"]["id"]


@pytest.mark.asyncio
async def test_briefing_ordering_and_resilient_telegram_fail_closed():
    pid = _make_preprint("2612.60003", "Dr. Brief", "Morning Briefing Preprint")
    fake_router = AsyncMock()
    fake_router.complete.return_value = SimpleNamespace(
        ok=True,
        provider="gemini",
        model="gemini-2.5-flash",
        text=json.dumps({
            "headline": "Fresh AI Systems Papers",
            "bullets": [{"arxiv_id": "2612.60003", "text": "Introduces compact retrieval scoring."}],
        }),
        warnings=[],
    )

    # Empty allowlist Telegram bot fails closed and never fails briefing generation
    disabled_bot = TelegramApprovalBot(bot_token="tok", allowed_chat_ids=[])
    assert disabled_bot.enabled is False
    out = await generate_morning_briefing(
        preprint_ids=[pid],
        router=fake_router,
        push_telegram=True,
        telegram_bot=disabled_bot,
    )
    assert out["ok"] is True
    assert out["telegram"]["ok"] is False
    assert out["telegram"]["reason"] == "bot_disabled_fail_closed"

    # Network exception during Telegram push is caught cleanly
    exploding_bot = AsyncMock()
    exploding_bot.send_briefing_message.side_effect = RuntimeError("network down")
    out2 = await generate_morning_briefing(
        preprint_ids=[pid],
        router=fake_router,
        push_telegram=True,
        telegram_bot=exploding_bot,
    )
    assert out2["ok"] is True
    assert out2["telegram"]["ok"] is False

    # Latest briefing is ordered by created_at DESC, id DESC
    latest = get_latest_briefing()
    assert latest is not None
    assert latest["id"] == out2["briefing"]["id"]


def test_mcp_exposes_radar_tools_and_refuses_execute():
    assert "jarvis_run_arxiv_radar" in mcp_server.EXPOSED_TOOL_NAMES
    assert "jarvis_get_latest_briefing" in mcp_server.EXPOSED_TOOL_NAMES
    res = mcp_server.call_tool("jarvis_get_latest_briefing")
    assert res["ok"] is True
    with pytest.raises(PermissionError):
        mcp_server.call_tool("jarvis_approve_and_send")
