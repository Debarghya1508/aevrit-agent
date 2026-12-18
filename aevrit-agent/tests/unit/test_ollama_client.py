"""Unit tests for Fast Local Ollama streaming chat client and engine routing."""
from unittest.mock import patch

from backend.core import ollama_client


def test_needs_hermes_tools_routing():
    assert ollama_client.needs_hermes_tools("Summarize my Gmail inbox") is True
    assert ollama_client.needs_hermes_tools("Find AI internships with upcoming deadlines") is True
    assert ollama_client.needs_hermes_tools("Explain how attention works in transformers") is False
    assert ollama_client.needs_hermes_tools("Write a Python binary search function") is False


def test_choose_chat_engine_modes():
    with patch.object(ollama_client, "select_fast_model", return_value="qwen2.5:1.5b"):
        assert ollama_client.choose_chat_engine("Hello!", mode="auto") == ("ollama", "qwen2.5:1.5b")
        assert ollama_client.choose_chat_engine("Check my Gmail inbox", mode="auto") == ("hermes", None)
        assert ollama_client.choose_chat_engine("Check my Gmail inbox", mode="local") == ("ollama", "qwen2.5:1.5b")
        assert ollama_client.choose_chat_engine("Hello!", mode="hermes") == ("hermes", None)

    with patch.object(ollama_client, "select_fast_model", return_value=None):
        assert ollama_client.choose_chat_engine("Hello!", mode="auto") == ("hermes", None)
        assert ollama_client.choose_chat_engine("Hello!", mode="local") == ("hermes", None)
