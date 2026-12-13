"""CLIPFORGE 0.8 clip finder: the AI review of the best candidates by the written rubric, prompt
clipping ("funny moments", "only the money clips") and its settings."""

from __future__ import annotations

import json

import pytest

from clipforge.brain import intents
from clipforge.db.models import ProviderConnection
from clipforge.media import clip_prompt, highlights
from clipforge.providers.hub import sync_models
from clipforge.services.app_settings import ClipSettings
from tests.fakes.provider_server import FakeProviderServer

STORY = [
    "When I was nineteen I moved to London with forty pounds.",
    "I had no job and nowhere to stay that winter.",
    "Then one night I walked into a small bakery near the station.",
    "The owner asked me why I looked so lost and so cold.",
    "I told him everything and he gave me a job on the spot.",
    "That bakery changed my whole life, honestly.",
]
ADVICE = [
    "Here is my advice for anyone who is starting out today.",
    "You should save ten percent of every single paycheck.",
    "Make sure you write down every expense you have.",
    "Never buy anything on credit that loses its value.",
    "The key is to automate your savings on payday.",
    "Remember to review your budget at the end of every month.",
]
FILLER = [
    "Thanks for joining us here today everyone.",
    "We still have a lot of time left in this session.",
    "The weather was nice and sunny this morning.",
    "Our next segment starts very shortly after this.",
    "Please stay with us for the rest of the show.",
    "Let's take a short break now and come back.",
]


def _words(sentences):
    words, t = [], 0.0
    for sentence in sentences:
        for token in sentence.split():
            words.append({"text": token, "start": round(t, 2), "end": round(t + 0.3, 2), "conf": 0.95})
            t += 0.35
        t += 0.8
    return words


def _select(sentences, **kw):
    words = _words(sentences)
    sigs = highlights.SourceSignals(duration=words[-1]["end"] + 1, events=[])
    req = highlights.SelectionRequest(**{"count": 1, "min_s": 5, "max_s": 20, "llm_rerank": False, **kw})
    return highlights.select(words, sigs, req)


def _inside(cand, first, last):
    """At least half of the clip's sentences are in first..last."""
    inside = sum(1 for k in range(cand.first, cand.last + 1) if first <= k <= last)
    return inside >= (cand.last - cand.first + 1) / 2


# ------------------------------------------------------------------ reading what the owner asked for
@pytest.mark.parametrize(("text", "kinds", "only", "best"), [
    ("make 3 funny clips from this", ("humor",), False, False),
    ("only the money clips please", (), True, True),
    ("find her stories about growing up", ("story",), False, False),
    ("sirf mazahiya hissay", ("humor",), True, False),
    ("صرف مزاحیہ حصے", ("humor",), True, False),
    ("सिर्फ कहानियाँ", ("story",), True, False),
    ("give me tips and advice, just the best", ("advice",), True, True),
    ("Q&A moments only", ("question-answer",), True, False),
    ("I only have 10 minutes, make clips", (), False, False),
    ("make 5 clips", (), False, False),
    ("just the parts about pricing", (), True, False),
])
def test_the_owners_words_are_read_for_kinds_only_and_strongest(text, kinds, only, best):
    asked = clip_prompt.parse(text)
    assert (asked.kinds, asked.only, asked.best) == (kinds, only, best)
    assert bool(asked) == bool(kinds or best)


def test_the_request_is_described_back_in_the_owners_terms():
    assert clip_prompt.parse("only funny moments").describe() == "funny moments, only those"
    assert clip_prompt.parse("the money clips").describe() == "only the strongest"
    assert clip_prompt.parse("stories or hot takes").describe() == "stories or opinions and hot takes"


# ------------------------------------------------------------------ prompt clipping
def test_a_prompt_moves_the_pick_to_the_kind_of_moment_asked_for():
    talk = FILLER[:2] + STORY + ADVICE + FILLER[2:]
    story, _ = _select(talk, prompt="the best stories")
    advice, _ = _select(talk, prompt="advice and tips")
    assert _inside(story[0], 2, 7) and story[0].features["prompt_kind"] == "story"
    assert _inside(advice[0], 8, 13) and advice[0].features["prompt_kind"] == "advice"
    assert story[0].reasons[0] == "Fits your request: stories"


def test_only_with_nothing_that_fits_says_so_and_keeps_the_closest():
    chosen, stats = _select(STORY + ADVICE, prompt="only funny moments")
    assert chosen
    assert stats["prompt"] == "funny moments, only those"
    assert stats["prompt_note"].startswith("Nothing in this video clearly fits")


def test_only_leaves_out_windows_that_do_not_fit():
    chosen, stats = _select(FILLER + STORY + FILLER, prompt="only stories", count=3)
    assert stats["prompt_fitting"] >= 1
    assert all(c.features["prompt_fit"] >= highlights.ONLY_FIT for c in chosen)


def test_the_money_clips_keeps_only_clips_close_to_the_best():
    chosen, stats = _select(FILLER + STORY + ADVICE + FILLER, prompt="only the money clips", count=4)
    assert chosen
    assert all(c.total >= highlights.BEST_SHARE * chosen[0].total for c in chosen)
    if len(chosen) < 4:
        assert stats["prompt_note"].startswith("Only the strongest:")


def test_the_07_rules_ignore_the_prompt():
    chosen, stats = _select(FILLER[:2] + STORY + ADVICE + FILLER[2:], prompt="the best stories", rules="0.7")
    assert "prompt_fit" not in chosen[0].features and "prompt" not in stats


# ------------------------------------------------------------------ the AI review (rubric)
def _ollama(db, server):
    conn = ProviderConnection(provider_type="ollama", name="Ollama (this PC)", base_url=f"{server.base}/v1",
                              is_local=True)
    db.add(conn)
    db.flush()
    sync_models(db, conn, [("qwen2.5:7b", None, {})])
    db.commit()


def _rubric(n, **kw):
    return {"id": n, "hook": 8, "standalone": 6, "payoff": 7, "emotion": 5, "novelty": 4, "quotable": 3,
            "start": None, "end": None, "reason": "clear story with a payoff", **kw}


def _rated(prompt: str) -> list[dict]:
    return [_rubric(n) for n in range(12) if f"[{n}] current clip" in prompt]


def _candidates(req, count=12):
    words = _words(FILLER + STORY + ADVICE)
    sigs = highlights.SourceSignals(duration=words[-1]["end"] + 1, events=[])
    prep = highlights.prepare(words, sigs, req)
    return prep, [highlights.score_window(prep, k, k + 2, req) for k in range(count)]


def test_the_review_rates_candidates_in_batches_of_ten_and_blends_half_and_half(db):
    req = highlights.SelectionRequest(count=3, min_s=5, max_s=30)
    prep, cands = _candidates(req)
    local = [c.total for c in cands]
    with FakeProviderServer() as server:
        server.behavior["reply"] = lambda body: json.dumps({"ratings": _rated(body["messages"][-1]["content"])})
        _ollama(db, server)
        model = highlights.rubric_review(cands, req, prep)
        prompts = [r["body"]["messages"] for r in server.requests if r["path"] == "/api/chat"]
    assert model == "qwen2.5:7b"
    assert len(prompts) == 2
    assert "[9] current clip" in prompts[0][-1]["content"] and "[2] current clip" not in prompts[1][-1]["content"]
    system = prompts[0][0]["content"]
    assert "hook" in system and "quotable" in system and "steps that need the screen" in system
    score = 0.25 * 8 + 0.25 * 6 + 0.20 * 7 + 0.10 * 5 + 0.10 * 4 + 0.10 * 3
    for before, cand in zip(local, cands, strict=True):
        assert cand.method == "local_heuristic+rubric:qwen2.5:7b"
        assert cand.total == round(0.5 * before + 0.5 * score / 10, 4)
        assert cand.llm["score"] == round(score, 2) and cand.reasons[0] == "clear story with a payoff"


def test_a_batch_the_model_cannot_answer_keeps_its_local_scores_and_the_next_batch_is_still_rated(db):
    req = highlights.SelectionRequest(count=3, min_s=5, max_s=30)
    prep, cands = _candidates(req)
    calls = {"n": 0}

    def reply(body):
        calls["n"] += 1
        prompt = body["messages"][-1]["content"]
        if "[9] current clip" in prompt or "JSON" in prompt and "fix" in prompt.lower():
            return "sorry, I can't"  # the first batch (and its one repair) fails
        return json.dumps({"ratings": _rated(prompt)})

    with FakeProviderServer() as server:
        server.behavior["reply"] = reply
        _ollama(db, server)
        model = highlights.rubric_review(cands, req, prep)
    assert model == "qwen2.5:7b"
    assert all(c.method == "local_heuristic" for c in cands[:10])
    assert all(c.method.startswith("local_heuristic+rubric") for c in cands[10:])


def test_without_a_model_the_review_changes_nothing(db):
    req = highlights.SelectionRequest(count=3, min_s=5, max_s=30)
    prep, cands = _candidates(req)
    before = [(c.first, c.last, c.total) for c in cands]
    assert highlights.rubric_review(cands, req, prep) is None
    assert [(c.first, c.last, c.total) for c in cands] == before


def test_with_a_prompt_the_review_also_rates_the_fit(db):
    req = highlights.SelectionRequest(count=3, min_s=5, max_s=30, prompt="funny moments")
    prep, cands = _candidates(req, count=2)
    with FakeProviderServer() as server:
        server.behavior["reply"] = lambda body: json.dumps(
            {"ratings": [{**r, "fit": 2} for r in _rated(body["messages"][-1]["content"])]})
        _ollama(db, server)
        highlights.rubric_review(cands, req, prep)
        messages = next(r for r in server.requests if r["path"] == "/api/chat")["body"]["messages"]
    assert "also rate fit 0-10" in messages[0]["content"]
    assert messages[-1]["content"].startswith("The owner asked for: funny moments")
    rubric = 0.25 * 8 + 0.25 * 6 + 0.20 * 7 + 0.10 * 5 + 0.10 * 4 + 0.10 * 3
    assert cands[0].llm["score"] == round(0.6 * rubric + 0.4 * 2, 2)


def test_ratings_a_little_out_of_range_are_kept_at_the_edge():
    rating = highlights.RubricRating.model_validate(
        {"id": 0, "hook": 11, "standalone": -1, "payoff": "7", "emotion": 5, "novelty": 4, "quotable": 3,
         "reason": "x" * 400})
    assert (rating.hook, rating.standalone, rating.payoff) == (10.0, 0.0, 7.0) and len(rating.reason) == 160


def test_select_reviews_the_best_candidates_with_the_08_rules_and_the_07_look_otherwise(db):
    words = _words(FILLER + STORY + ADVICE)
    sigs = highlights.SourceSignals(duration=words[-1]["end"] + 1, events=[])
    with FakeProviderServer() as server:
        def reply(body):
            prompt = body["messages"][-1]["content"]
            if "quotable" in body["messages"][0]["content"]:
                return json.dumps({"ratings": _rated(prompt)})
            return json.dumps({"ratings": [{"id": n, "hook": 6, "standalone": 7, "value": 7, "overall": 7,
                                            "title": "t", "reason": "r"} for n in range(12)
                                           if f"[{n}] current clip" in prompt]})

        server.behavior["reply"] = reply
        _ollama(db, server)
        new, stats_new = highlights.select(words, sigs, highlights.SelectionRequest(count=2, min_s=5, max_s=20,
                                                                                   review_top=5))
        old, stats_old = highlights.select(words, sigs, highlights.SelectionRequest(count=2, min_s=5, max_s=20,
                                                                                   rules="0.7"))
    assert stats_new["llm_model"] == "qwen2.5:7b" and 1 <= stats_new["reviewed"] <= 5
    assert all(c.method.startswith("local_heuristic+rubric") for c in new if c.llm)
    assert stats_old["llm_model"] == "qwen2.5:7b" and "reviewed" not in stats_old
    assert all(c.method == "local_heuristic+llm:qwen2.5:7b" for c in old)


# ------------------------------------------------------------------ settings and chat
def test_the_smarter_clip_finder_is_on_by_default_and_reviews_thirty():
    clips = ClipSettings()
    assert clips.smarter_clip_finder is True and clips.ai_review_candidates == 30


def test_chat_keeps_the_owners_words_for_the_clip_finder():
    parsed = intents.parse("only the money clips from https://youtu.be/abc123def45 please")
    assert parsed.intent == "process_source" and parsed.prompt and "money clips" in parsed.prompt
    assert "youtu" not in parsed.prompt
    plain = intents.parse("make 3 clips from https://youtu.be/abc123def45")
    assert plain.prompt is None
