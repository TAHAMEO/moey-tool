"""CLIPFORGE 2.0 Stage 1 — "AI second look" v2 (contract tests with a fake local model).

The model sees each shortlisted clip sentence by sentence with two sentences of context on each
side and measured audio cues, and may move the start/end inside that range. Every move is
validated (range, order, requested length) before it is applied.
"""

from __future__ import annotations

import json

import pytest

from clipforge.db.models import ProviderConnection
from clipforge.media import highlights
from clipforge.providers.hub import sync_models
from tests.fakes.provider_server import FakeProviderServer

pytestmark = pytest.mark.contract

SENTENCES = [
    "Welcome back to the show everyone.",
    "Today we talk about saving money.",
    "So why do most people never save anything?",          # 2: the question (setup)
    "Because they save whatever is left at the end of the month.",
    "And there is never anything left.",
    "The fix is to pay yourself first, on payday.",          # 5
    "Move ten percent the moment your salary arrives.",
    "That is the whole trick, honestly.",                    # 7: payoff / conclusion
    "Anyway, let's move on to credit cards.",                # 8: topic change
    "Credit cards are a different story.",
]


def _words():
    words, t = [], 0.0
    for sentence in SENTENCES:
        for token in sentence.split():
            words.append({"text": token, "start": round(t, 2), "end": round(t + 0.3, 2), "conf": 0.95})
            t += 0.35
        t += 0.8  # pause between sentences
    return words


def _ollama(db, server):
    conn = ProviderConnection(provider_type="ollama", name="Ollama (this PC)", base_url=f"{server.base}/v1", is_local=True)
    db.add(conn)
    db.flush()
    sync_models(db, conn, [("qwen2.5:7b", None, {})])
    db.commit()


def _setup(req):
    words = _words()
    sigs = highlights.SourceSignals(duration=words[-1]["end"] + 1, events=[])
    prep = highlights.prepare(words, sigs, req)
    # Laughter right after sentence 7.
    s7 = prep.idx.sents[7]
    sigs.events.append({"t": s7.end + 0.5, "laughter": 0.8})
    return words, sigs, prep


def _rating(n, **kw):
    base = {"id": n, "hook": 6, "standalone": 7, "value": 7, "payoff": 8, "overall": 7,
            "title": "Pay yourself first", "reason": "complete tip with payoff"}
    return {**base, **kw}


def test_second_look_moves_the_start_to_include_the_question(db):
    req = highlights.SelectionRequest(count=1, min_s=5, max_s=40)
    _, _, prep = _setup(req)
    cand = highlights.score_window(prep, 3, 6, req)  # opens on "Because…", stops before the payoff
    with FakeProviderServer() as server:
        server.behavior["reply"] = json.dumps({"ratings": [_rating(0, start=2, end=7)]})
        _ollama(db, server)
        cands = [cand]
        model = highlights.llm_rerank(cands, req, prep)
        assert model == "qwen2.5:7b"
        moved = cands[0]
        assert (moved.first, moved.last) == (2, 7)
        assert moved.hook.startswith("So why do most people")
        assert any(note.startswith("AI second look: starts 1 sentence(s) earlier, ends 1 sentence(s) later")
                   for note in moved.adjusted)
        assert moved.features["original_sentences"] == [3, 6] and moved.llm["payoff"] == 8
        prompt = next(r for r in server.requests if r["path"] == "/api/chat")["body"]["messages"][-1]["content"]
        assert "> 3 " in prompt and "  1 " in prompt and "[question" in prompt and "laughter" in prompt
        assert "you may move the start/end anywhere in 1-8" in prompt


@pytest.mark.parametrize(("start", "end", "why"), [(0, 9, "out-of-range"), (1, 8, "outside the requested length")])
def test_invalid_boundary_moves_are_refused(db, start, end, why):
    req = highlights.SelectionRequest(count=1, min_s=5, max_s=20)
    _w, _s, prep = _setup(req)
    cand = highlights.score_window(prep, 3, 6, req)
    with FakeProviderServer() as server:
        server.behavior["reply"] = json.dumps({"ratings": [_rating(0, start=start, end=end)]})
        _ollama(db, server)
        cands = [cand]
        highlights.llm_rerank(cands, req, prep)
        assert (cands[0].first, cands[0].last) == (3, 6)
        assert any(why in note for note in cands[0].adjusted)


def test_select_runs_the_second_look_and_reports_moves(db):
    # The 0.7 rules (Settings → Clips → Smarter clip finder off); the 0.8 AI review: test_clip_finder_08.py.
    req = highlights.SelectionRequest(count=1, min_s=5, max_s=30, llm_rerank=True, rules="0.7")
    words, sigs, _prep = _setup(req)

    def reply(body):
        prompt = body["messages"][-1]["content"]
        ratings = []
        for n in range(12):
            if f"[{n}] current clip" not in prompt:
                break
            ratings.append(_rating(n, overall=3))
        return json.dumps({"ratings": ratings})

    with FakeProviderServer() as server:
        server.behavior["reply"] = reply
        _ollama(db, server)
        chosen, stats = highlights.select(words, sigs, req)
    assert chosen and stats["llm_model"] == "qwen2.5:7b" and stats["boundaries_moved"] == 0
    assert chosen[0].method == "local_heuristic+llm:qwen2.5:7b"


def test_without_a_model_selection_still_works_locally(db):
    req = highlights.SelectionRequest(count=2, min_s=5, max_s=30, llm_rerank=True)
    words, sigs, _prep = _setup(req)
    chosen, stats = highlights.select(words, sigs, req)
    assert chosen and stats["llm_model"] is None and all(c.method == "local_heuristic" for c in chosen)
