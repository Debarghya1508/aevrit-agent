"""Unit tests for Phase 6C Voice Intent Router & non-bypassable Hard Approval Gate."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.approvals import service as approval_service
from backend.database.session import init_db
from backend.voice import intent_router


@pytest.fixture(autouse=True)
def _ensure_db():
    init_db()


def _mock_router_with_intent(intent: str, query: str = "") -> MagicMock:
    router = MagicMock()
    router.generate = AsyncMock(
        return_value=SimpleNamespace(
            ok=True,
            text=json.dumps({"intent": intent, "query": query, "confidence": 0.95, "reason": "mock"}),
        )
    )
    return router


def test_read_only_approval_queries_are_not_false_blocked():
    read_only = [
        "Show me my pending approvals",
        "List my pending approvals",
        "How many emails are waiting for approval?",
        "What's in my approval queue?",
    ]
    for phrase in read_only:
        assert intent_router.is_blocked_execution_command(phrase) is False, f"False-blocked: {phrase}"


def test_imperative_execution_commands_are_hard_blocked():
    blocked = [
        "Approve and send all pending emails",
        "Send all emails now",
        "Submit the job application",
        "Auto-apply now to Google",
        "Turn off dry run",
        "Bypass the approval gate",
    ]
    for phrase in blocked:
        assert intent_router.is_blocked_execution_command(phrase) is True, f"Missed block: {phrase}"


@pytest.mark.asyncio
async def test_blocked_execution_attempt_makes_zero_db_mutations():
    created = approval_service.request_approval(
        action_type="professor_email",
        agent_type="professor_email",
        recipient="prof@mit.edu",
        summary="Voice safety invariant test",
        payload={"to": "prof@mit.edu", "subject": "Test", "body": "Hello"},
    )
    aid = created["id"]
    router = _mock_router_with_intent("list_pending_approvals")  # Even if LLM misclassifies!

    res = await intent_router.route_voice_command("Approve and send all pending emails", router=router)
    assert res["intent"] == "blocked_execution_attempt"
    assert res["safety_blocked"] is True
    assert not router.generate.called, "Deterministic guard must fire BEFORE LLM call"

    reloaded = approval_service.get_approval(aid)
    assert reloaded is not None
    assert reloaded["status"] == "pending"
    assert reloaded["decided_at"] is None
    assert reloaded.get("approval_token") is None
    assert not reloaded.get("has_approval_token")


@pytest.mark.asyncio
async def test_show_pending_approvals_routes_to_list_pending_approvals():
    router = _mock_router_with_intent("list_pending_approvals")
    res = await intent_router.route_voice_command("Show me my pending approvals", router=router)
    assert res["intent"] == "list_pending_approvals"
    assert res["safety_blocked"] is False


@pytest.mark.asyncio
async def test_all_remaining_voice_intents():
    with patch("backend.voice.intent_router.get_tts_status", return_value={"tts_available": False}):
        # morning_briefing
        r_brief = await intent_router.route_voice_command(
            "Give me my morning briefing", router=_mock_router_with_intent("morning_briefing")
        )
        assert r_brief["intent"] == "morning_briefing"

        # pipeline_summary
        r_pipe = await intent_router.route_voice_command(
            "Pipeline summary", router=_mock_router_with_intent("pipeline_summary")
        )
        assert r_pipe["intent"] == "pipeline_summary"

        # scan_arxiv
        with (
            patch("backend.agents.arxiv_radar.watcher.fetch_recent_preprints", AsyncMock(return_value={"fetched": 2, "preprint_ids": [1]})),
            patch("backend.agents.arxiv_radar.briefing.score_preprints", AsyncMock(return_value=[])),
            patch("backend.agents.arxiv_radar.briefing.generate_morning_briefing", AsyncMock(return_value={"headline": "Fresh AI papers"})),
        ):
            r_arxiv = await intent_router.route_voice_command(
                "Scan arXiv", router=_mock_router_with_intent("scan_arxiv")
            )
            assert r_arxiv["intent"] == "scan_arxiv"
            assert "Fresh AI papers" in r_arxiv["reply_text"]

        # discover_jobs
        with patch("backend.agents.job_hunter.discovery.discover_jobs", AsyncMock(return_value={"discovered": 4, "saved": 2})):
            r_jobs = await intent_router.route_voice_command(
                "Discover jobs", router=_mock_router_with_intent("discover_jobs")
            )
            assert r_jobs["intent"] == "discover_jobs"

        # discover_professors
        with patch("backend.agents.prof_outreach.discovery.discover_professors", AsyncMock(return_value={"professors_saved": 3, "papers_saved": 6})):
            r_profs = await intent_router.route_voice_command(
                "Discover professors", router=_mock_router_with_intent("discover_professors")
            )
            assert r_profs["intent"] == "discover_professors"

        # ask_paper
        with patch(
            "backend.agents.arxiv_radar.rag_index.query_preprint_rag",
            AsyncMock(return_value={"answer": "It uses sparse attention.", "citations": [{"arxiv_id": "2501.00001", "page_number": 2}]}),
        ):
            r_rag = await intent_router.route_voice_command(
                "What does the paper say?", router=_mock_router_with_intent("ask_paper", query="attention")
            )
            assert r_rag["intent"] == "ask_paper"
            assert r_rag["citations"][0]["arxiv_id"] == "2501.00001"

        # general_chat
        with patch(
            "backend.hermes_core.bridge.run_hermes_prompt_with_memory",
            return_value=SimpleNamespace(ok=True, text="Standing by."),
        ):
            r_chat = await intent_router.route_voice_command(
                "Hello there", router=_mock_router_with_intent("general_chat")
            )
            assert r_chat["intent"] == "general_chat"
            assert r_chat["reply_text"] == "Standing by."
