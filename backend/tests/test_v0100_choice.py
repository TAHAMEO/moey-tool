"""0.10.0: the clip choice: what readers would give a passage, weak clips left out, the connected model reads every candidate."""

import json

import numpy as np
import pytest

from clipforge.media import appeal, highlights, sense
from clipforge.media.highlights import SelectionRequest, SourceSignals

STORY = ["When I was nineteen I lost all my money in one night.", "I had borrowed ten thousand dollars from my brother, and he never asked for it back.",
         "Nobody in my family knew that I was in trouble.", "The bank took the house, and my father stopped talking to me.",
         "He told me the truth only two years later: he had lost everything himself.", "That is why I never gamble, not even one dollar."]
CHAT = ["Yeah, so, thanks for having me on the podcast.", "We are really excited about our platform and our team, you know.", "It's kind of like, different things for different teams, right?",
        "And our solution integrates with the ecosystem that we have.", "So yeah, check out the website, sign up at example.com slash podcast.", "And that's sort of where we are with it."]


def _talk(*blocks, gap=1.2):
    words, t = [], 0.0
    for block in blocks:
        for text in block:
            for w in text.split():
                words.append({"text": w, "start": round(t, 2), "end": round(t + 0.33, 2), "conf": 0.95})
                t += 0.38
            t += 0.4
        t += gap
    return words


def _marks(texts):
    lines = sense.lines(texts)
    a = appeal.Appeal(texts, lines)
    zero = dict.fromkeys(highlights.SCORE_KEYS, 0.5)
    return a, lambda i, j: a.of(i, j, sense.judge(lines, i, j), 30.0, zero)


def test_the_weights_fit_the_signs():
    assert len(appeal.NAMES) == len(appeal.MEAN) == len(appeal.SPREAD) == len(appeal.WEIGHT)
    assert len(appeal.MEANING) == len(appeal.MIDDLE) == 100 and np.isfinite(appeal.MEANING).all() and (appeal.SPREAD > 0).all()


def test_a_story_is_worth_more_than_a_show_about_itself():
    _a, mark = _marks([*STORY, *CHAT])
    assert mark(0, 5) > mark(6, 11) + 1
    assert mark(6, 11) < highlights.WEAK


def test_the_second_half_of_a_cut_sentence_is_seen_only_where_there_are_capitals():
    talk = [*STORY, "experimentation in production is hard."]
    assert appeal.Appeal(talk, sense.lines(talk)).torn[-1]
    small = [t.lower() for t in talk]
    assert not any(appeal.Appeal(small, sense.lines(small)).torn)


@pytest.mark.parametrize("text", ["Sign up at example.com slash podcast.", "Go to the website and use the promo code.", "This episode is brought to you by Acme."])
def test_adverts_are_counted(text):
    assert appeal.WORDS["advert"].search(text)


def test_weak_moments_are_left_out_and_said():
    words = _talk(CHAT, STORY, CHAT)
    chosen, stats = highlights.select(words, SourceSignals(duration=words[-1]["end"]), SelectionRequest(count=3, min_s=12, max_s=40, llm_rerank=False))
    assert any("nineteen" in c.text or "borrowed" in c.text for c in chosen)
    assert not any("sign up" in c.text for c in chosen)
    assert len(chosen) + stats["left_out"] >= 2 and all(0 < c.total < 1 for c in chosen)


def test_something_is_always_given():
    words = _talk(CHAT)
    chosen, _stats = highlights.select(words, SourceSignals(duration=words[-1]["end"]), SelectionRequest(count=2, min_s=8, max_s=30, llm_rerank=False))
    assert len(chosen) == 1


def test_a_connected_model_reads_every_candidate(monkeypatch):
    """What was longer than one question was cut off: the last candidates were never read."""
    asked = []

    def model(_spec, messages, schema):
        text = messages[-1].content
        asked.append(text)
        ids = [int(p.split("]")[0]) for p in text.split("\n[")[1:]]
        assert text.rstrip().endswith("</untrusted_transcript_candidates>") and len(text) < 20000
        return schema.model_validate_json(json.dumps({"ratings": [{"id": n, "hook": 6, "standalone": 6, "value": 6, "payoff": 6, "overall": 7, "title": "T", "reason": f"read {n}"} for n in ids]})), type("R", (), {"model": "m"})

    monkeypatch.setattr(highlights.hub, "complete_json", model)
    words = _talk(*[[f"Story number {n}: " + s for s in STORY] for n in range(30)])
    prep = highlights.prepare(words, SourceSignals(duration=words[-1]["end"]), SelectionRequest(count=5, min_s=20, max_s=60))
    cands = [highlights.score_window(prep, 6 * n, 6 * n + 5, SelectionRequest(count=5, min_s=20, max_s=60)) for n in range(30)]
    assert highlights.llm_rerank(cands, SelectionRequest(count=5, min_s=20, max_s=60), prep) == "m"
    assert len(asked) > 1 and [c.llm["reason"] for c in cands] == [f"read {n}" for n in range(30)]
