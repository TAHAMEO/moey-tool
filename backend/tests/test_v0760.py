"""0.7.60: planning finds weak openings and conversations; the time bar follows a render."""

from __future__ import annotations

from clipforge.shorts import length as slength
from clipforge.shorts import production_plan as pplan

TALK = ("Wait so you work here, don't you? I do, I do, but I'll take a welcome to Nicodemus. Well, thank you for "
        "sitting down for our community interview series. Uh, would you tell everybody your name? Yes, my name is "
        "Lucrezia Horn, and I am the park ranger here at the park and I am also a sixth generation descendant so "
        "that means a lot to me and my family here in town.")


def _words(text: str) -> list[dict]:
    return [{"text": w, "start": round(i * 0.36, 2), "end": round(i * 0.36 + 0.3, 2)} for i, w in enumerate(text.split())]


def test_an_interview_is_a_conversation_not_a_tip():
    assert slength.content_type(TALK) == "conversation"
    assert slength.content_type("Here is how to fix it. You need to unplug it. Try this tonight.") == "tip"


def test_a_clip_that_starts_mid_sentence_opens_where_the_sentence_begins():
    words = _words(TALK)
    plan = pplan.review(pplan.make(words, words[2]["start"], words[-1]["end"]))
    assert "the clip starts in the middle of a sentence" in plan.risks
    assert plan.decisions["start_at"] == 0.0  # "Wait so you work here …": 0.7 s earlier
    assert any(n.startswith("opening:") for n in plan.review)


def test_an_opening_that_leans_on_earlier_talk_moves_to_the_next_full_sentence():
    text = ("Thank you. And how beautiful is that? That's a part of my family. Wonderful. What's it like to work for "
            "the Park Service at a site that you have a direct connection to? You know what, it is amazing, because "
            "every day I get to tell the story of my own family and the people who built this town, and it never "
            "gets old for me, honestly it is the best job.")
    words = _words(text)
    plan = pplan.review(pplan.make(words, words[2]["start"], words[-1]["end"]))
    assert plan.risks[0].startswith('the clip opens on "And how')
    opening = next(w for w in words if abs(w["start"] - plan.decisions["start_at"] - 0.05) < 0.02)
    assert opening["text"] == "What's"  # not "That's a part …" (leans back) nor "Wonderful." (too short)


def test_a_clip_that_starts_on_a_sentence_keeps_its_opening():
    words = _words(TALK)
    plan = pplan.review(pplan.make(words, words[0]["start"], words[-1]["end"]))
    assert "start_at" not in plan.decisions


def test_a_running_job_does_not_extrapolate_from_its_slow_first_steps():
    from datetime import UTC, datetime, timedelta

    from clipforge.db.models import Job
    from clipforge.jobs import eta

    now = datetime.now(UTC)
    # 18 % after 40 s (finding the speaker): the plan of 100 s holds, not 40 / 0.18 = 222 s
    job = Job(type="media.render", progress=0.18, started_at=now - timedelta(seconds=40))
    left = eta._remaining_child(job, 100.0, now)
    assert 40 <= left <= 75
    # half way after 50 s: its own pace (about 50 s more)
    job = Job(type="media.render", progress=0.5, started_at=now - timedelta(seconds=50))
    assert abs(eta._remaining_child(job, 100.0, now) - 50) < 3


def test_a_strong_pc_renders_two_shorts_at_once(monkeypatch):
    """0.7.60: on a strong PC (machine.py) the worker runs two renders side by side, never more."""
    import threading
    import time

    from clipforge.db.base import session_scope
    from clipforge.jobs import queue
    from clipforge.jobs.registry import HANDLERS, HandlerSpec
    from clipforge.jobs.worker import Worker
    from clipforge.media import machine

    monkeypatch.setattr(machine, "profile", lambda: machine.classify(16, 8, 4))
    monkeypatch.setattr(machine, "free_memory_gb", lambda: 12.0)
    running, peak, lock = [0], [0], threading.Lock()

    def fake_render(ctx):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        time.sleep(1.5)
        with lock:
            running[0] -= 1
        return {}

    monkeypatch.setitem(HANDLERS, "media.render", HandlerSpec(fn=fake_render, queue="media", needs_secrets=False))
    with session_scope() as db:
        ids = [queue.enqueue(db, "media.render", {"clip_id": str(n)}, queue="media").id for n in range(4)]
    Worker(["media"], worker_id="lanes-test").run(idle_exit_s=3)
    with session_scope() as db:
        from clipforge.db.models import Job

        assert all(db.get(Job, i).status == "completed" for i in ids)
    assert peak[0] == 2


def test_a_word_that_trails_off_does_not_end_the_sentence():
    """0.7.60: "… welcome to Nicodemus, but... you work here" — "but..." does not close a sentence."""
    text = "I would say welcome to Nicodemus, but... you work here, don't you? I do. " + " ".join(["more words here"] * 15)
    words = _words(text)
    start = next(w["start"] for w in words if w["text"] == "you")
    plan = pplan.review(pplan.make(words, start, words[-1]["end"]))
    assert plan.decisions["start_at"] == 0.0  # back to "I would say …"
