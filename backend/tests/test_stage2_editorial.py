"""CLIPFORGE 2.0 Stage 2 — editorial intelligence (chapters, Perfect 30-second mode, Funny mode).

Synthetic recordings with known structure (tests/editorial_fixtures.py) and, where a language
model decides, a fake local model (contract tests: the model's answers are scripted; what is
tested is CLIPFORGE's validation, fallback and use of them).
"""

from __future__ import annotations

import itertools
import json

import pytest

from clipforge.db.models import ProviderConnection
from clipforge.editorial import chapters, funny, perfect30, signals
from clipforge.editorial.contracts import EditorialTimeline, Segment, TimelineRules, check_timeline
from clipforge.media import render
from clipforge.providers.hub import sync_models
from tests import editorial_fixtures as fx
from tests.fakes.provider_server import FakeProviderServer

ALL = fx.INTRO + fx.MONEY + fx.SLEEP + fx.COOKING + fx.OUTRO
PUNCH = fx.index_of(ALL, "When I came back")
MONEY_Q = fx.index_of(ALL, "Why do most people")
MONEY_PAYOFF = fx.index_of(ALL, "That is the whole trick")
SLEEP_START = fx.index_of(ALL, "Now let's talk about sleep")
COOK_START = fx.index_of(ALL, "Moving on")


@pytest.fixture(scope="module")
def recording():
    words, sigs, _ = fx.build(laugh_after=(PUNCH,), stray_laugh_at=2.0)
    table = signals.build(words, sigs)
    return words, sigs, table


def _ollama(db, server):
    conn = ProviderConnection(provider_type="ollama", name="Ollama (this PC)", base_url=f"{server.base}/v1", is_local=True)
    db.add(conn)
    db.flush()
    sync_models(db, conn, [("qwen2.5:7b", None, {})])
    db.commit()


# ------------------------------------------------------------------ signals and chapters
def test_sentence_table_measures_cues(recording):
    _w, _s, table = recording
    rows = table.rows
    assert len(rows) == len(ALL)
    assert rows[PUNCH].laughter_after >= 0.8 and "laughter after (0.8)" in rows[PUNCH].tags
    assert rows[MONEY_Q].question and rows[MONEY_PAYOFF].conclusion
    assert rows[0].runway and rows[1].runway  # greeting and "Today I want to talk about…"
    assert rows[-1].cta


def test_chapters_follow_the_topics(recording):
    _w, _s, table = recording
    found = chapters.detect(table, min_chapter_s=20)
    starts = [c.first for c in found]
    assert len(found) >= 3
    assert any(abs(s - SLEEP_START) <= 3 for s in starts), starts
    assert any(abs(s - COOK_START) <= 3 for s in starts), starts
    assert found[0].first == 0 and found[-1].last == len(ALL) - 1
    assert all(a.last + 1 == b.first for a, b in itertools.pairwise(found))  # no gaps, no overlaps
    assert all(c.title for c in found)
    assert len(chapters.detect(table, min_chapter_s=1000)) == 1  # short recording: one chapter


# ------------------------------------------------------------------ Perfect 30 (rules)
def test_perfect30_rule_based_builds_hook_to_payoff(recording):
    _w, _s, table = recording
    found = chapters.detect(table, min_chapter_s=20)
    cfg = perfect30.PerfectConfig(target_s=30, count=3, use_llm=False)
    timelines, stats = perfect30.select(table, found, cfg)
    assert len(timelines) == 3 and stats["llm_model"] is None
    for t in timelines:
        assert 24 <= t.duration <= 36, t.duration
        assert t.segments[0].role == "hook" and t.method == "local"
        assert not check_timeline(t, cfg.rules, table.texts())
        first = min(s.first for s in t.segments)
        assert not table.rows[t.segments[0].first].runway and not table.rows[first].cta
        assert t.steps[:2] == ["analyse recording", "chapters"]
    money = next(t for t in timelines if t.segments[0].first == MONEY_Q)
    assert money.segments[-1].last == MONEY_PAYOFF and money.segments[-1].role == "payoff"
    assert any("payoff" in note for note in money.rationale)
    assert money.scores["payoff"] == 1.0 and money.scores["completeness"] == 1.0


def test_timeline_rules_catch_editorial_mistakes():
    texts = ["Opening line.", "Then the middle and", "Final words."]

    def tl(segs):
        return EditorialTimeline(mode="perfect30", segments=[Segment(role=r, first=a, last=b, start_s=s, end_s=e)
                                                              for r, a, b, s, e in segs])

    rules = TimelineRules(target_s=10, tolerance=0.2, min_s=2, max_hook_s=4)
    assert not check_timeline(tl([("hook", 0, 0, 0, 3), ("payoff", 2, 2, 6, 13)]), rules, texts)
    overlap = check_timeline(tl([("hook", 0, 0, 0, 5), ("payoff", 1, 1, 4, 10)]), rules, texts)
    assert any("overlap" in p for p in overlap)
    assert any("outside the target" in p for p in check_timeline(tl([("hook", 0, 0, 0, 3)]), rules, texts))
    assert any("hook runs" in p for p in check_timeline(tl([("hook", 0, 0, 0, 9), ("payoff", 2, 2, 10, 11)]), rules, texts))
    assert any("dangling" in p for p in check_timeline(tl([("hook", 0, 0, 0, 3), ("payoff", 1, 1, 4, 11)]), rules, texts))


# ------------------------------------------------------------------ Perfect 30 (language model)
def test_perfect30_uses_a_valid_model_timeline(db, recording):
    _w, _s, table = recording
    found = chapters.detect(table, min_chapter_s=20)
    answer = {"timelines": [{
        "segments": [{"role": "hook", "first": MONEY_Q, "last": MONEY_Q},
                     {"role": "context", "first": MONEY_Q + 1, "last": MONEY_Q + 1},
                     {"role": "development", "first": MONEY_Q + 7, "last": MONEY_Q + 8},
                     {"role": "payoff", "first": MONEY_PAYOFF - 1, "last": MONEY_PAYOFF}],
        "hook_text": "never save money", "title": "Why you never save money", "reason": "question, fix, result"}]}
    with FakeProviderServer() as server:
        server.behavior["reply"] = json.dumps(answer)
        _ollama(db, server)
        cfg = perfect30.PerfectConfig(target_s=30, count=2, use_llm=True)
        timelines, stats = perfect30.select(table, found, cfg)
        prompt = next(r for r in server.requests if r["path"] == "/api/chat")["body"]["messages"]
    assert stats["llm_model"] == "qwen2.5:7b" and stats["llm_accepted"] == 1
    model_tl = timelines[0]
    assert model_tl.method == "llm:qwen2.5:7b" and model_tl.title == "Why you never save money"
    assert [s.role for s in model_tl.segments] == ["hook", "context", "development", "payoff"]
    assert model_tl.hook_text == "never save money"  # every word was spoken
    assert len(timelines) == 2 and timelines[1].method == "local"  # the second moment: rule-based
    system, user = prompt[0]["content"], prompt[-1]["content"]
    assert "PLAY ORDER" in system and "±20%" in system
    assert "CHAPTERS" in user and "[question" in user and "laughter after" in user


def test_perfect30_rejects_a_broken_model_timeline_and_falls_back(db, recording):
    _w, _s, table = recording
    found = chapters.detect(table, min_chapter_s=20)
    broken = {"timelines": [{
        "segments": [{"role": "hook", "first": MONEY_Q, "last": MONEY_PAYOFF}],  # the whole minute: too long
        "hook_text": "free money glitch", "title": "x", "reason": "y"}]}
    with FakeProviderServer() as server:
        server.behavior["reply"] = json.dumps(broken)
        _ollama(db, server)
        timelines, stats = perfect30.select(table, found, perfect30.PerfectConfig(target_s=30, count=1, use_llm=True))
        chats = [r["body"] for r in server.requests if r["path"] == "/api/chat"]
    assert len(chats) == 2 and "break the rules" in chats[1]["messages"][-1]["content"]  # one correction round
    assert stats["llm_accepted"] == 0 and any("outside the target" in p for p in stats["llm_problems"])
    assert timelines and timelines[0].method == "local"
    assert "failed the rules" in timelines[0].rationale[0]


# ------------------------------------------------------------------ Funny mode
def test_funny_mode_finds_setup_punchline_and_ends_after_the_laugh(recording):
    _w, sigs, table = recording
    found = chapters.detect(table, min_chapter_s=20)
    moments, stats = funny.select(table, sigs.events, found, funny.FunnyConfig(use_llm=False))
    assert len(moments) == 1
    m = moments[0]
    roles = [s.role for s in m.segments]
    assert roles[0] == "setup" and "punchline" in roles
    punch = next(s for s in m.segments if s.role == "punchline")
    assert punch.first == PUNCH
    assert m.segments[0].first <= PUNCH - 2  # the story before the joke is kept
    laugh = funny.laughs(sigs.events, threshold=0.3)
    laugh_end = max(lg.end for lg in laugh)
    next_line = table.rows[PUNCH + 1].start
    assert m.segments[-1].end_s <= next_line and m.segments[-1].end_s >= min(laugh_end, next_line - 0.05)
    assert any("no line before it" in r for r in stats["rejected"])  # the giggle during the greeting


def test_funny_mode_without_laughter_says_so(recording):
    words, sigs, _ = fx.build()
    table = signals.build(words, sigs)
    moments, stats = funny.select(table, sigs.events, [], funny.FunnyConfig(use_llm=False))
    assert moments == [] and "instead of guessing" in stats["explanation"]


def test_funny_mode_model_can_veto_laughter_that_is_not_a_joke(db, recording):
    _w, sigs, table = recording
    with FakeProviderServer() as server:
        server.behavior["reply"] = json.dumps({"verdicts": [
            {"id": 0, "is_comedy": False, "funny": 2, "setup_first": None, "reason": "nervous laughter"}]})
        _ollama(db, server)
        moments, stats = funny.select(table, sigs.events, [], funny.FunnyConfig(use_llm=True))
    assert stats["llm_model"] == "qwen2.5:7b"
    assert moments[0].warnings and "not to follow a joke" in moments[0].warnings[0]
    assert moments[0].method == "local+llm:qwen2.5:7b"


# ------------------------------------------------------------------ rendering a timeline
def test_timeline_plan_keeps_play_order_and_comedic_timing():
    words = [{"text": f"w{i}", "start": i * 1.0, "end": i * 1.0 + 0.4} for i in range(30) if i != 13]
    silences = [(i * 1.0 + 0.45, i * 1.0 + 0.95) for i in range(30)] + [(12.45, 13.95)]  # no word at 13 s
    segments = [{"role": "hook", "start_s": 20.0, "end_s": 23.0},       # cold open from later
                {"role": "setup", "start_s": 5.0, "end_s": 15.0},
                {"role": "punchline", "start_s": 15.0, "end_s": 19.0}]
    plan = render.plan_timeline(segments, silences, words, min_silence_s=0.4, aspect="9:16")
    assert plan.keep[0][0] == 20.0  # plays first although it is later in the source
    setup_parts = [k for k in plan.keep if 5.0 <= k[0] < 15.0]
    assert len(setup_parts) > 1  # the setup's long pause (12.4-14.0) was tightened
    assert (15.0, 19.0) in plan.keep  # the punchline keeps its pauses
    assert plan.clip_start == 5.0 and plan.clip_end == 23.0
    assert plan.notes[0].startswith("editorial timeline: 3 segments")
    out = render.remap_words(words, plan.keep)
    assert out[0].text == "w20" and all(a.end <= b.start + 1e-6 for a, b in itertools.pairwise(out))


# ------------------------------------------------------------------ settings and chat
def test_editorial_settings_section_is_validated(owner_client):
    settings = owner_client.get("/api/settings").json()["editorial"]
    assert settings["default_mode"] == "standard" and settings["perfect_target_s"] == 30  # existing installs unchanged
    ok = owner_client.patch("/api/settings/editorial", json={"default_mode": "perfect30", "perfect_target_s": 45})
    assert ok.status_code == 200 and ok.json()["perfect_target_s"] == 45
    assert owner_client.patch("/api/settings/editorial", json={"default_mode": "viral"}).status_code == 400
    assert owner_client.patch("/api/settings/editorial", json={"funny_tail_s": 9}).status_code == 400


def test_chat_requests_choose_the_mode():
    from clipforge.brain import intents

    url = "https://www.youtube.com/watch?v=abcdefghijk"
    perfect = intents.parse(f"Make 3 perfect 30 second shorts from {url}")
    assert (perfect.intent, perfect.mode, perfect.target_seconds) == ("process_source", "perfect30", 30.0)
    assert intents.parse(f"perfect 45s clips from {url}").target_seconds == 45.0
    assert intents.parse(f"Find the funniest moments in this video {url}").mode == "funny"
    assert intents.parse(f"Make 3 shorts from {url}").mode is None  # owner's default applies
