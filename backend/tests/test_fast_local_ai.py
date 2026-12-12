"""Faster local AI: easy jobs (titles, tags, chapter names, understanding a message) go to a small
model on this PC without thinking; choosing and editing clips keep the big editorial model.
CONTRACT tests against a fake Ollama server (real models can't be downloaded here)."""

from __future__ import annotations

import pytest

from clipforge.config import get_settings
from clipforge.providers.adapters import OllamaAdapter
from clipforge.providers.base import ChatMessage
from clipforge.providers.hub import TaskSpec, fast_model, hub, is_easy, model_size_b
from clipforge.services import app_settings
from tests.fakes.provider_server import FakeProviderServer
from tests.test_stage1_llm import _ollama

pytestmark = pytest.mark.contract
MSG = [ChatMessage("user", "Write a title")]


@pytest.fixture(autouse=True)
def _fresh_thinking_cache():
    OllamaAdapter._thinking_cache.clear()
    yield
    OllamaAdapter._thinking_cache.clear()


def test_picking_the_small_model():
    assert model_size_b("qwen2.5:3b") == 3 and model_size_b("llama-3.2-3b") == 3
    assert model_size_b("qwen3.5:9b-q4_K_M") == 9 and model_size_b("phi3.5") is None
    assert fast_model(["qwen3.5:9b", "llama3.2:3b", "qwen3:4b"]) == "qwen3:4b"  # best small one first
    assert fast_model(["qwen3:4b-instruct-2507-q4_K_M", "qwen3.5:4b"]) == "qwen3.5:4b"
    assert fast_model(["qwen3.5:9b", "mistral:4b"]) == "mistral:4b"  # any 1.5–4.5B model otherwise
    assert fast_model(["qwen3.5:9b", "tinyllama:1b"]) is None  # too small to write a good title
    assert fast_model(["qwen3.5:9b", "qwen3:4b"], "qwen3.5:9b") == "qwen3.5:9b"  # the owner's choice wins
    assert fast_model(["qwen3:4b"], "gemma2:2b") is None  # chosen but not installed
    assert is_easy("metadata") and is_easy("intent") and is_easy("chapter_titles:repair")
    assert not is_easy("editorial_perfect30") and not is_easy("clip_rerank") and not is_easy("assistant")


def test_a_research_only_model_is_never_the_default():
    """Qwen 2.5 3B's model card lists the Qwen Research License (no commercial use): it is not
    recommended, not suggested and not picked by itself — only when the owner names it."""
    from clipforge.providers.hub import FAST_MODELS, FAST_SUGGESTION, RESEARCH_ONLY
    from clipforge.providers.local_ai import RECOMMENDED

    assert "qwen2.5:3b" in RESEARCH_ONLY
    assert not any(m in RESEARCH_ONLY for m in FAST_MODELS) and FAST_SUGGESTION not in RESEARCH_ONLY
    assert not any(m["name"] in RESEARCH_ONLY for m in RECOMMENDED)
    assert all(m.get("licence") for m in RECOMMENDED)
    assert fast_model(["qwen3.5:9b", "qwen2.5:3b"]) is None  # installed, but not used by itself
    assert fast_model(["qwen2.5:3b", "gemma2:2b"]) == "gemma2:2b"
    assert fast_model(["qwen2.5:3b"], "qwen2.5:3b") == "qwen2.5:3b"  # the owner's own choice


def test_easy_jobs_use_the_small_model_without_thinking_and_editing_keeps_the_big_one(db):
    with FakeProviderServer() as server:
        server.behavior["capabilities"] = {"qwen3.5:9b": ["completion", "thinking"], "qwen3:4b": ["completion"]}
        server.behavior["reply"] = '{"title": "Never compete on price"}'
        _ollama(db, server, ["qwen3.5:9b", "qwen3:4b"])
        prefer = tuple(get_settings().editorial_models)
        easy = hub.complete(TaskSpec("metadata", quality=2, prefer_models=prefer), MSG)
        assert easy.model == "qwen3:4b"
        hard = hub.complete(TaskSpec("editorial_perfect30", quality=2, prefer_models=prefer), MSG)
        assert hard.model == "qwen3.5:9b"
        chats = [r["body"] for r in server.requests if r["path"] == "/api/chat"]
        assert chats[-1]["model"] == "qwen3.5:9b" and chats[-1]["think"] is True  # thinking on (the default)
        # Switched off: easy jobs go back to the usual ranking (the editor preferred) and think again.
        app_settings.update_section(db, "ai", {"fast_easy_jobs": False})
        db.commit()
        again = hub.complete(TaskSpec("metadata", quality=2, prefer_models=prefer, cache_ttl_s=None), [
            ChatMessage("user", "Write another title")])
        assert again.model == "qwen3.5:9b"
        assert [r["body"] for r in server.requests if r["path"] == "/api/chat"][-1]["think"] is True


def test_without_a_small_model_easy_jobs_still_skip_thinking(db):
    with FakeProviderServer() as server:
        server.behavior["capabilities"] = {"qwen3.5:9b": ["completion", "thinking"]}
        server.behavior["reply"] = '{"intent": "make_clips"}'
        _ollama(db, server, ["qwen3.5:9b"])
        result = hub.complete(TaskSpec("intent", quality=1), [ChatMessage("user", "make 3 shorts")])
        assert result.model == "qwen3.5:9b"
        assert [r["body"] for r in server.requests if r["path"] == "/api/chat"][-1]["think"] is False


def test_local_ai_status_names_the_fast_model(owner_client, db, monkeypatch):
    from clipforge.providers import local_ai

    with FakeProviderServer() as server:
        _ollama(db, server, ["qwen3.5:9b", "llama3.2:3b"])
        monkeypatch.setattr(local_ai, "detect", lambda: [{"kind": "ollama", "label": "Ollama", "url": server.base,
                                                          "running": True, "models": ["qwen3.5:9b", "llama3.2:3b"]}])
        monkeypatch.setattr(local_ai, "find_connection", lambda db_, kind: db_.query(
            __import__("clipforge.db.models", fromlist=["ProviderConnection"]).ProviderConnection).first())
        body = owner_client.get("/api/providers/local").json()
        assert body["fast_model"] == "llama3.2:3b" and body["fast_suggestion"] == "qwen3:4b"
