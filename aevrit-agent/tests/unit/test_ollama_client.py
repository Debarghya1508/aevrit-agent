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
        assert ollama_client.choose_chat_engine("Hello!", mode="auto", allow_cloud=True) == ("ollama", "qwen2.5:1.5b")
        assert ollama_client.choose_chat_engine("Check my Gmail inbox", mode="auto", allow_cloud=True) == ("hermes", None)
        assert ollama_client.choose_chat_engine("Check my Gmail inbox", mode="local", allow_cloud=True) == ("ollama", "qwen2.5:1.5b")
        assert ollama_client.choose_chat_engine("Hello!", mode="hermes", allow_cloud=True) == ("hermes", None)
        # Privacy precedence: allow_cloud=False NEVER leaks private tool prompts to cloud Hermes
        assert ollama_client.choose_chat_engine("Check my Gmail inbox CANARY-99", mode="auto", allow_cloud=False) == ("ollama", "qwen2.5:1.5b")
        assert ollama_client.choose_chat_engine("Check my Gmail inbox CANARY-99", mode="hermes", allow_cloud=False) == ("ollama", "qwen2.5:1.5b")

    with patch.object(ollama_client, "select_fast_model", return_value=None):
        assert ollama_client.choose_chat_engine("Hello!", mode="auto", allow_cloud=True) == ("hermes", None)
        assert ollama_client.choose_chat_engine("Hello!", mode="local", allow_cloud=True) == ("blocked_privacy", None)
        # Privacy precedence when Ollama offline: must block instead of leaking to cloud!
        assert ollama_client.choose_chat_engine("Read my private resume CANARY-99", mode="auto", allow_cloud=False) == ("blocked_privacy", None)
        assert ollama_client.choose_chat_engine("Read my private resume CANARY-99", mode="hermes", allow_cloud=False) == ("blocked_privacy", None)


def test_trim_history_to_budget():
    msgs = [
        {"role": "user", "content": "a" * 3000},
        {"role": "assistant", "content": "b" * 3000},
        {"role": "user", "content": "latest question"},
    ]
    trimmed = ollama_client.trim_history_to_budget(msgs, max_chars=3500)
    assert len(trimmed) == 2
    assert trimmed[-1]["content"] == "latest question"
    assert sum(len(m["content"]) for m in trimmed) <= 3500


def test_ollama_lifecycle_and_timeout_releases_lock():
    assert ollama_client.get_keep_alive(low_memory_mode=True) == "1m"
    assert ollama_client.get_keep_alive(low_memory_mode=False) == "5m"
    with patch("httpx.Client.stream", side_effect=TimeoutError("simulated timeout")):
        res = ollama_client.run_chat_stream([{"role": "user", "content": "hi"}], model="qwen2.5:1.5b", timeout_seconds=1)
        assert res.ok is False
        assert "timeout" in res.error.lower()
    # Semaphore must be released after failure
    acquired = ollama_client._INFERENCE_LOCK.acquire(blocking=False)
    assert acquired is True
    ollama_client._INFERENCE_LOCK.release()
