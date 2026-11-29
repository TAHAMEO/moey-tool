"""CLIPFORGE 2.0 Stage 1 — local LLM integration (contract tests against a fake Ollama server).

Real Qwen models cannot be downloaded in the test environment (the Ollama registry is not
reachable), so these tests check CLIPFORGE's own behaviour with documented Ollama API shapes:
editorial model preference (qwen3.5:9b, then qwen2.5:7b), thinking switched off for reasoning
models, fallback when a server refuses the flag, and one repair attempt for invalid JSON.
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel, Field

from clipforge.config import get_settings
from clipforge.db.models import ProviderConnection
from clipforge.providers import local_ai
from clipforge.providers.adapters import OllamaAdapter
from clipforge.providers.base import ChatMessage, ChatParams
from clipforge.providers.hub import TaskSpec, extract_json, hub, model_matches, sync_models
from tests.fakes.provider_server import FakeProviderServer

pytestmark = pytest.mark.contract


class Decision(BaseModel):
    start_sentence: int = Field(ge=0)
    end_sentence: int = Field(ge=0)
    reason: str = Field(max_length=200)


def _ollama(db, server, models):
    conn = ProviderConnection(provider_type="ollama", name="Ollama (this PC)", base_url=f"{server.base}/v1", is_local=True)
    db.add(conn)
    db.flush()
    sync_models(db, conn, [(m, None, {}) for m in models])
    db.commit()
    return conn


@pytest.fixture(autouse=True)
def _fresh_thinking_cache():
    OllamaAdapter._thinking_cache.clear()
    yield
    OllamaAdapter._thinking_cache.clear()


def test_model_name_matching():
    assert model_matches("qwen3.5:9b", "qwen3.5:9b") and model_matches("qwen3.5:9b-q4_K_M", "qwen3.5:9b")
    assert not model_matches("qwen3.5:27b", "qwen3.5:9b") and not model_matches("qwen2.5:7b", "qwen3.5:9b")
    assert model_matches("qwen2.5:7b", "qwen2.5") and not model_matches("qwen2.5-coder:7b", "qwen2.5")


def test_editorial_preference_picks_qwen35_then_qwen25(db):
    assert get_settings().editorial_models == ["qwen3.5:9b", "qwen2.5:7b"]
    with FakeProviderServer() as server:
        server.behavior["reply"] = '{"start_sentence": 2, "end_sentence": 5, "reason": "complete thought"}'
        _ollama(db, server, ["llama3.2:3b", "qwen2.5:7b", "qwen3.5:9b"])
        prefer = tuple(get_settings().editorial_models)
        _parsed, result = hub.complete_json(TaskSpec("editorial", quality=2, prefer_models=prefer), [
            ChatMessage("user", "pick")], Decision)
        assert result.model == "qwen3.5:9b"
        # Without qwen3.5 installed the fallback wins over a same-tier model.
        db.query(ProviderConnection).delete()
        db.commit()
        _ollama(db, server, ["llama3.2:3b", "qwen2.5:7b"])
        _parsed, result = hub.complete_json(TaskSpec("editorial", quality=2, prefer_models=prefer), [
            ChatMessage("user", "pick again")], Decision)
        assert result.model == "qwen2.5:7b"
    assert local_ai.editorial_model(["llama3.2:3b", "qwen2.5:7b", "qwen3.5:9b-q4_K_M"]) == "qwen3.5:9b-q4_K_M"
    assert local_ai.editorial_model(["llama3.2:3b"]) is None


def test_thinking_is_switched_off_for_reasoning_models_only():
    with FakeProviderServer() as server:
        server.behavior["capabilities"] = {"qwen3.5:9b": ["completion", "vision", "tools", "thinking"],
                                           "qwen2.5:7b": ["completion", "tools"]}
        ollama = OllamaAdapter(api_key=None, base_url=f"{server.base}/v1")
        ollama.chat([ChatMessage("user", "hi")], "qwen3.5:9b", ChatParams(max_tokens=50, json_mode=True))
        ollama.chat([ChatMessage("user", "hi")], "qwen2.5:7b", ChatParams(max_tokens=50))
        chats = [r["body"] for r in server.requests if r["path"] == "/api/chat"]
        assert chats[0]["think"] is False and chats[0]["keep_alive"] == "10m"
        assert "think" not in chats[1]
        # /api/show unavailable: the model family decides.
        server.behavior["capabilities"] = {}
        ollama.chat([ChatMessage("user", "hi")], "qwen3:8b", ChatParams(max_tokens=50))
        assert [r["body"] for r in server.requests if r["path"] == "/api/chat"][-1]["think"] is False


def test_a_server_that_refuses_the_think_flag_is_asked_again_without_it():
    with FakeProviderServer() as server:
        server.behavior.update(capabilities={"qwen3.5:9b": ["completion", "thinking"]}, reject_think=True,
                               reply='{"ok": true}')
        ollama = OllamaAdapter(api_key=None, base_url=f"{server.base}/v1")
        out = ollama.chat([ChatMessage("user", "hi")], "qwen3.5:9b", ChatParams(max_tokens=50))
        assert out.text == '{"ok": true}'
        chats = [r["body"] for r in server.requests if r["path"] == "/api/chat"]
        assert len(chats) == 2 and "think" in chats[0] and "think" not in chats[1]
        ollama.chat([ChatMessage("user", "again")], "qwen3.5:9b", ChatParams(max_tokens=50))
        assert "think" not in [r["body"] for r in server.requests if r["path"] == "/api/chat"][-1]  # remembered


def test_thinking_switch_can_be_turned_back_on(monkeypatch):
    # The environment default (CLIPFORGE_OLLAMA_THINK) applies when the caller doesn't say; since
    # 2026-11-29 thinking is asked for explicitly (Settings → AI → think before answering).
    monkeypatch.setattr(get_settings(), "ollama_think", True)
    with FakeProviderServer() as server:
        server.behavior["capabilities"] = {"qwen3.5:9b": ["completion", "thinking"]}
        OllamaAdapter(api_key=None, base_url=f"{server.base}/v1").chat(
            [ChatMessage("user", "hi")], "qwen3.5:9b", ChatParams(max_tokens=50))
        assert [r["body"] for r in server.requests if r["path"] == "/api/chat"][-1]["think"] is True


def test_reasoning_text_before_the_json_is_ignored():
    text = '<think>The user wants {"start": 1}... let me check</think>\n{"start_sentence": 1, "end_sentence": 3, "reason": "x"}'
    assert extract_json(text) == {"start_sentence": 1, "end_sentence": 3, "reason": "x"}


def test_invalid_json_gets_one_repair_attempt_on_the_same_model(db):
    with FakeProviderServer() as server:
        replies = iter(['{"start_sentence": -1, "end_sentence": 4, "reason": "bad index"}',
                        '{"start_sentence": 1, "end_sentence": 4, "reason": "fixed"}'])
        server.behavior["reply"] = lambda body: next(replies)
        _ollama(db, server, ["qwen2.5:7b"])
        parsed, result = hub.complete_json(TaskSpec("editorial", quality=2), [ChatMessage("user", "pick")], Decision)
        assert parsed.reason == "fixed" and result.model == "qwen2.5:7b"
        second = [r["body"] for r in server.requests if r["path"] == "/api/chat"][1]
        assert "does not match the required JSON schema" in second["messages"][-1]["content"]
        assert "start_sentence" in second["messages"][-1]["content"]  # the validation error is quoted


def test_repair_can_be_disabled_and_failure_is_reported(db):
    from clipforge.providers.base import NoProviderAvailable

    with FakeProviderServer() as server:
        server.behavior["reply"] = "not json at all"
        _ollama(db, server, ["qwen2.5:7b"])
        with pytest.raises(NoProviderAvailable):
            hub.complete_json(TaskSpec("editorial", quality=2, repair_json=False), [ChatMessage("user", "x")], Decision)
        assert len([r for r in server.requests if r["path"] == "/api/chat"]) == 1


def test_recommended_models_lead_with_the_editor_and_report_memory_fit(monkeypatch):
    names = [m["name"] for m in local_ai.RECOMMENDED]
    assert names[:2] == ["qwen3.5:9b", "qwen2.5:7b"]
    monkeypatch.setattr(local_ai, "total_memory_gb", lambda: 12.0)
    fits = {m["name"]: m["fits"] for m in local_ai.recommended()}
    assert fits["qwen3.5:9b"] is False and fits["qwen2.5:3b"] is True
    monkeypatch.setattr(local_ai, "total_memory_gb", lambda: None)
    assert all(m["fits"] is None for m in local_ai.recommended())
