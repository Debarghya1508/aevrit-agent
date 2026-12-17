"""Unit tests for hermes_client.py output parsing."""

import pytest
from backend.core.hermes_client import _extract_answer, run_prompt, HermesResult


class TestExtractAnswer:
    """Tests for _extract_answer function to ensure robust parsing of Hermes CLI output."""

    def test_fresh_session_extracts_answer_only(self):
        """Fresh session output should return only the answer, no session metadata."""
        raw = (
            "✨ Welcome to Hermes v1.0.5!\n"
            "Session: local-abc123\n"
            "hermes --resume local-abc123 to continue\n"
            "\n"
            "☤ Hermes: Hello! How can I help you today?\n"
        )
        result = _extract_answer(raw)
        assert result == "Hello! How can I help you today?"

    def test_resumed_session_extracts_answer_only(self):
        """Resumed session output should return only the answer, no resume banner."""
        raw = (
            "↻ Resumed session local-abc123 (1 user message, 2 total messages)\n"
            "\n"
            "☤ Hermes: Your name is Alice.\n"
        )
        result = _extract_answer(raw)
        assert result == "Your name is Alice."

    def test_multi_paragraph_answer_preserved(self):
        """Multi-paragraph answers should be preserved with newlines."""
        raw = (
            "↻ Resumed session local-abc123 (2 user messages, 4 total messages)\n"
            "\n"
            "☤ Hermes: First paragraph here.\n"
            "\n"
            "Second paragraph continues.\n"
            "\n"
            "Third paragraph ends it.\n"
        )
        result = _extract_answer(raw)
        assert "First paragraph here." in result
        assert "Second paragraph continues." in result
        assert "Third paragraph ends it." in result
        assert result.count("\n\n") >= 2

    def test_strips_ansi_color_codes(self):
        """ANSI escape sequences should be stripped from output."""
        raw = (
            "\x1b[32m✨ Welcome to Hermes!\x1b[0m\n"
            "Session: local-abc123\n"
            "\n"
            "\x1b[36m☤ Hermes:\x1b[0m \x1b[33mHello there!\x1b[0m\n"
        )
        result = _extract_answer(raw)
        assert result == "Hello there!"
        assert "\x1b" not in result

    def test_strips_reasoning_trace_markers(self):
        """Reasoning trace markers like 'Direct Acknowledgement' should be removed."""
        raw = (
            "↻ Resumed session local-abc123 (1 user message, 2 total messages)\n"
            "\n"
            "Direct Acknowledgement\n"
            "Thought for 0s\n"
            "\n"
            "☤ Hermes: The answer is 42.\n"
        )
        result = _extract_answer(raw)
        assert result == "The answer is 42."
        assert "Direct Acknowledgement" not in result
        assert "Thought for" not in result

    def test_unicode_hermes_marker_handled(self):
        """Unicode U+2624 (☤ STAFF OF HERMES) marker should be handled correctly."""
        raw = (
            "☤ Hermes: Answer with the correct marker.\n"
        )
        result = _extract_answer(raw)
        assert result == "Answer with the correct marker."

    def test_comet_marker_not_confused_with_hermes(self):
        """Unicode U+2604 (☄ COMET) should not be treated as Hermes marker."""
        raw = (
            "☄ Some other output with comet marker\n"
            "☤ Hermes: Real answer here.\n"
        )
        result = _extract_answer(raw)
        assert result == "Real answer here."
        assert "comet" not in result.lower()

    def test_empty_output_returns_empty_string(self):
        """Empty or whitespace-only output should return empty string."""
        assert _extract_answer("") == ""
        assert _extract_answer("   \n\n  ") == ""

    def test_no_hermes_marker_returns_full_output(self):
        """If no Hermes marker found, return cleaned output (fallback)."""
        raw = "Just some output without marker"
        result = _extract_answer(raw)
        assert result == "Just some output without marker"


class TestRunPrompt:
    """Integration-style tests for run_prompt (require Hermes binary).

    Note: Hermes v1.0.5's live-system guard blocks opening production state.db
    when PYTEST_CURRENT_TEST is inherited in the subprocess environment unless
    HERMES_STATE_DB_GUARD_BYPASS=1 is set explicitly for live CLI tests.
    """

    @pytest.mark.skipif(
        not __import__("os").path.exists(r"C:\Users\rikde\AppData\Local\hermes\bin\hermes.exe") or
        __import__("subprocess").run([r"C:\Users\rikde\AppData\Local\hermes\bin\hermes.exe", "--version"], capture_output=True).returncode != 0,
        reason="Hermes binary not available"
    )
    def test_fresh_session_returns_session_id(self, monkeypatch):
        """Fresh session should return a session ID."""
        monkeypatch.setenv("HERMES_STATE_DB_GUARD_BYPASS", "1")
        result = run_prompt("Hello, this is a test.")
        assert result.ok, f"Hermes CLI failed: {result.error}"
        assert isinstance(result, HermesResult)
        assert isinstance(result.output, str)
        assert len(result.output) > 0
        assert result.session_id is not None
        assert result.session_id.startswith("local-")

    @pytest.mark.skipif(
        not __import__("os").path.exists(r"C:\Users\rikde\AppData\Local\hermes\bin\hermes.exe") or
        __import__("subprocess").run([r"C:\Users\rikde\AppData\Local\hermes\bin\hermes.exe", "--version"], capture_output=True).returncode != 0,
        reason="Hermes binary not available"
    )
    def test_resumed_session_uses_provided_session_id(self, monkeypatch):
        """Resumed session should use the provided session ID."""
        monkeypatch.setenv("HERMES_STATE_DB_GUARD_BYPASS", "1")
        result1 = run_prompt("First message.")
        assert result1.ok, f"First Hermes call failed: {result1.error}"
        session_id = result1.session_id
        result2 = run_prompt("Second message.", hermes_session_id=session_id)
        assert result2.ok, f"Resumed Hermes call failed: {result2.error}"
        assert result2.session_id == session_id
        assert isinstance(result2.output, str)
        assert len(result2.output) > 0