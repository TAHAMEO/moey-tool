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


def test_a_clip_that_starts_mid_sentence_opens_on_the_next_full_sentence():
    words = _words(TALK)
    plan = pplan.review(pplan.make(words, words[2]["start"], words[-1]["end"]))
    assert "the clip starts in the middle of a sentence" in plan.risks
    opening = next(w for w in words if abs(w["start"] - plan.decisions["start_at"] - 0.05) < 0.02)
    assert opening["text"] == "Well,"  # not "I do, I do" (an answer)
    assert any(n.startswith("opening:") for n in plan.review)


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
