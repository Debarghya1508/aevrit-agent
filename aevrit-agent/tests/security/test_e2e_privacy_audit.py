"""End-to-end privacy boundary audit tests (allow_cloud_processing=False).

Verifies with synthetic canary strings that NO execution path leaks private
data to hermes_client.run_prompt / run_prompt_stream when cloud processing is disabled.
"""
import time
from unittest.mock import patch

import pytest

from backend.agents import coordinator
from backend.cognition import planner as cognition_planner
from backend.core import agent_service, hermes_client, ollama_client
from backend.core.configuration import get_settings
from backend.database.session import init_db
from backend.skills import manager as skills_manager

CANARY = "AEVRIT_PRIVATE_CANARY_XYZ_987"


@pytest.fixture(autouse=True)
def _force_privacy_off(monkeypatch):
    init_db()
    monkeypatch.setattr(get_settings(), "allow_cloud_processing", False)


def test_legacy_send_message_blocks_cloud_canary():
    sess = agent_service.create_session("Canary Sync Test")
    with (
        patch.object(ollama_client, "select_fast_model", return_value=None),
        patch.object(hermes_client, "run_prompt") as mock_cloud,
    ):
        # Note: message deliberately avoids brief keywords (mail/email/summary/...)
        # so this exercises the blocked-privacy engine path, not the brief tool.
        msg = agent_service.send_message(sess["id"], f"Analyze dossier {CANARY}")
        mock_cloud.assert_not_called()
        assert "privacy policy" in (msg.get("error") or "").lower()


def test_start_run_blocks_cloud_canary_when_ollama_offline():
    sess = agent_service.create_session("Canary SSE Test")
    with (
        patch.object(ollama_client, "select_fast_model", return_value=None),
        patch.object(hermes_client, "run_prompt_stream") as mock_stream,
    ):
        run = agent_service.start_run(sess["id"], f"Read my private resume {CANARY}", mode="hermes")
        for _ in range(40):
            cur = agent_service.get_run(run["id"])
            if cur and cur["status"] in ("failed", "completed", "cancelled"):
                break
            time.sleep(0.05)
        cur = agent_service.get_run(run["id"])
        mock_stream.assert_not_called()
        assert cur is not None and cur["status"] == "failed"
        assert "privacy policy" in (cur.get("error") or "").lower()


def test_cognition_planner_blocks_cloud_canary():
    with patch.object(hermes_client, "run_prompt") as mock_cloud:
        res = cognition_planner.generate_cognitive_plan(
            f"Plan career outreach using private dossier {CANARY}",
            mode="dynamic_llm",
        )
        mock_cloud.assert_not_called()
        assert res["planner_source"] == "deterministic_privacy_guarded"
        assert "allow_cloud_processing=False" in (res.get("fallback_reason") or "")


def test_coordinator_mission_blocks_cloud_canary():
    with patch.object(hermes_client, "run_prompt") as mock_cloud:
        res = coordinator.run_mission(
            f"Analyze my private career & email notes {CANARY}",
            use_model=True,
        )
        mock_cloud.assert_not_called()
        assert res["status"] == "completed"


def test_skill_execution_hermes_blocks_cloud_canary():
    skills_manager.ensure_default_skills()
    skills = skills_manager.list_skills()
    assert len(skills) > 0
    skill_id = skills[0]["id"]
    with patch.object(hermes_client, "run_prompt") as mock_cloud:
        with pytest.raises(ValueError, match="privacy policy"):
            skills_manager.execute_skill(
                skill_id,
                context={"prompt": f"Process private file {CANARY}"},
                use_hermes=True,
            )
        mock_cloud.assert_not_called()
