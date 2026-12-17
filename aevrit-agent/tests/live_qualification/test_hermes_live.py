"""Separated live Hermes CLI qualification tests.

These tests are excluded from the ordinary pytest suite (`-m 'not live_hermes'`)
because Hermes v1.0.5's `live-system guard` blocks opening production state.db
under PYTEST_CURRENT_TEST without bypassing the guard, and an empty isolated
HERMES_HOME triggers a full runtime dependency bootstrap without model auth.
"""
import os
import subprocess

import pytest
from backend.core.hermes_client import HermesResult, run_prompt


@pytest.mark.live_hermes
@pytest.mark.skipif(
    not os.path.exists(r"C:\Users\rikde\AppData\Local\hermes\bin\hermes.exe")
    or subprocess.run(
        [r"C:\Users\rikde\AppData\Local\hermes\bin\hermes.exe", "--version"],
        capture_output=True,
    ).returncode != 0,
    reason="Hermes binary not available",
)
class TestLiveHermesCLI:
    def test_fresh_session_returns_session_id(self):
        result = run_prompt("Hello, this is a test.")
        assert result.ok, f"Hermes CLI failed: {result.error}"
        assert isinstance(result, HermesResult)
        assert len(result.output) > 0
        assert result.session_id is not None
        assert result.session_id.startswith("local-")

    def test_resumed_session_uses_provided_session_id(self):
        result1 = run_prompt("First message.")
        assert result1.ok, f"First Hermes call failed: {result1.error}"
        result2 = run_prompt("Second message.", hermes_session_id=result1.session_id)
        assert result2.ok, f"Resumed Hermes call failed: {result2.error}"
        assert result2.session_id == result1.session_id
        assert len(result2.output) > 0
