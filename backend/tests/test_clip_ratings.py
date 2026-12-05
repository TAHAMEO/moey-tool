"""👍 / 👎 on clips and what CLIPFORGE learns from them (learning/taste.py)."""

from __future__ import annotations

import uuid

from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import Clip, Project, Source
from clipforge.learning import taste
from clipforge.media import highlights
from clipforge.services import app_settings


def _project(db) -> Project:
    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
    db.add(source)
    db.flush()
    project = Project(source_id=source.id, title="p", request={})
    db.add(project)
    db.flush()
    return project


def _clip(db, project, *, rating=None, reason=None, hook=0.5, emotion=0.5, duration=30.0, text="A clip about saving money."):
    clip = Clip(project_id=project.id, source_id=project.source_id, rank=1, start_s=0, end_s=duration, hook=text,
                transcript_text=text, scores={"hook": hook, "emotion": emotion, "information": 0.5, "relevance": 0.9},
                features={"duration": duration}, rating=rating, rating_reason=reason,
                rated_at=utcnow() if rating else None)
    db.add(clip)
    db.flush()
    return clip


def _words(sentences: list[str]) -> list[dict]:
    words, t = [], 0.3
    for sentence in sentences:
        for token in sentence.split():
            words.append({"text": token, "start": round(t, 3), "end": round(t + 0.3, 3), "conf": 0.95})
            t += 0.38
        t += 0.6
    return words


# ------------------------------------------------------------------ the API
def test_rating_a_clip_saves_it_and_the_video_page_shows_it(owner_client):
    with session_scope() as db:
        project = _project(db)
        clip_id = str(_clip(db, project).id)
        project_id = str(project.id)

    r = owner_client.put(f"/api/clips/{clip_id}/rating", json={"rating": -1, "reason": "weak_start"})
    assert r.status_code == 200, r.text
    assert r.json()["rating"] == -1 and r.json()["rating_reason"] == "weak_start"
    assert r.json()["taste"]["disliked"] == 1
    detail = owner_client.get(f"/api/projects/{project_id}").json()
    assert detail["clips"][0]["rating"] == -1 and detail["clips"][0]["rating_reason"] == "weak_start"

    # Changing the mind: 👍 replaces 👎 (and its reason).
    r = owner_client.put(f"/api/clips/{clip_id}/rating", json={"rating": 1})
    assert r.json()["rating"] == 1 and r.json()["rating_reason"] is None
    # Taking it back.
    r = owner_client.put(f"/api/clips/{clip_id}/rating", json={"rating": 0})
    assert r.json()["rating"] is None
    with session_scope() as db:
        clip = db.get(Clip, uuid.UUID(clip_id))
        assert clip.rating is None and clip.rated_at is None


def test_a_reason_must_match_the_rating(owner_client):
    with session_scope() as db:
        clip_id = str(_clip(db, _project(db)).id)
    assert owner_client.put(f"/api/clips/{clip_id}/rating", json={"rating": 1, "reason": "weak_start"}).status_code == 422
    assert owner_client.put(f"/api/clips/{clip_id}/rating", json={"rating": -1, "reason": "made_up"}).status_code == 422
    assert owner_client.put(f"/api/clips/{clip_id}/rating", json={"rating": 0, "reason": "boring"}).status_code == 422
    assert owner_client.put(f"/api/clips/{clip_id}/rating", json={"rating": 2}).status_code == 422
    assert owner_client.put(f"/api/clips/{uuid.uuid4()}/rating", json={"rating": 1}).status_code == 404


def test_learning_center_explains_what_was_learned(owner_client):
    r = owner_client.get("/api/learning/taste")
    assert r.status_code == 200
    body = r.json()
    assert body["active"] is False and body["enabled"] is True
    assert "Rate a few clips" in body["needs"]
    assert {o["key"] for o in body["reasons"]} >= {"weak_start", "too_long", "not_my_topic", "great_hook"}


# ------------------------------------------------------------------ learning
def test_nothing_is_learned_from_too_few_ratings(db):
    project = _project(db)
    for _ in range(2):
        _clip(db, project, rating=1, hook=0.9)
        _clip(db, project, rating=-1, hook=0.2)
    learned = taste.compute(db)
    assert learned.weights == {} and learned.target_s is None
    assert "Rate at least 3 clips" in learned.to_dict()["needs"]


def test_liked_clips_with_stronger_hooks_make_hooks_count_more(db):
    project = _project(db)
    for _ in range(3):
        _clip(db, project, rating=1, hook=0.9, emotion=0.5)
        _clip(db, project, rating=-1, hook=0.3, emotion=0.52)
    learned = taste.compute(db)
    assert 1.0 < learned.weights["hook"] <= taste.MAX_UP
    assert "emotion" not in learned.weights  # no clear difference: unchanged
    assert any("strong opening hook" in n for n in learned.notes)

    req = highlights.SelectionRequest(count=3, min_s=15, max_s=59)
    before = dict(req.weights)
    assert "weights" in taste.apply(learned, req)
    assert req.weights["hook"] > before["hook"] and req.weights["clarity"] == before["clarity"]


def test_learned_weights_are_bounded(db):
    project = _project(db)
    for _ in range(5):
        _clip(db, project, rating=1, hook=1.0, emotion=0.0)
        _clip(db, project, rating=-1, hook=0.0, emotion=1.0)
    for _ in range(3):
        _clip(db, project, rating=1, reason="great_hook", hook=1.0, emotion=0.0)
    learned = taste.compute(db)
    assert learned.weights["hook"] == taste.MAX_UP
    assert learned.weights["emotion"] == taste.MAX_DOWN


def test_reasons_nudge_what_they_name(db):
    project = _project(db)
    _clip(db, project, rating=-1, reason="cut_off")
    assert taste.compute(db).weights == {}  # once is not enough
    _clip(db, project, rating=-1, reason="cut_off")
    assert taste.compute(db).weights["completeness"] == taste.REASON_STEP


def test_length_follows_liked_clips_and_too_long(db):
    project = _project(db)
    for seconds in (20.0, 24.0, 28.0):
        _clip(db, project, rating=1, duration=seconds)
    assert taste.compute(db).target_s == 24.0
    _clip(db, project, rating=-1, reason="too_long", duration=50.0)
    _clip(db, project, rating=-1, reason="too_long", duration=55.0)
    assert taste.compute(db).target_s == round(24.0 * 0.81, 1)  # 10% shorter per net "too long" (2 of them)

    req = highlights.SelectionRequest(count=3, min_s=15, max_s=59)
    taste.apply(taste.compute(db), req)
    assert req.target_s == 19.4
    req = highlights.SelectionRequest(count=3, min_s=25, max_s=59)
    taste.apply(taste.compute(db), req)
    assert req.target_s == 25  # never outside the requested range
    req = highlights.SelectionRequest(count=3, min_s=15, max_s=59, target_s=40.0)
    taste.apply(taste.compute(db), req)
    assert req.target_s == 40.0  # a strategy's own length (an experiment) is left alone


def test_not_my_topic_makes_similar_moments_less_relevant(db):
    project = _project(db)
    football = "The football match last night was amazing and the striker scored three goals."
    _clip(db, project, rating=-1, reason="not_my_topic", text=football)
    learned = taste.compute(db)
    assert learned.avoid == [football]

    words = _words([football, "Saving money starts with paying yourself first every single payday."])
    sigs = highlights.SourceSignals(duration=words[-1]["end"] + 1)
    plain = highlights.SelectionRequest(count=1, min_s=1, max_s=60)
    avoiding = highlights.SelectionRequest(count=1, min_s=1, max_s=60)
    taste.apply(learned, avoiding)
    sport_plain = highlights.score_window(highlights.prepare(words, sigs, plain), 0, 0, plain)
    sport_avoid = highlights.score_window(highlights.prepare(words, sigs, avoiding), 0, 0, avoiding)
    money_plain = highlights.score_window(highlights.prepare(words, sigs, plain), 1, 1, plain)
    money_avoid = highlights.score_window(highlights.prepare(words, sigs, avoiding), 1, 1, avoiding)
    assert sport_avoid.scores["relevance"] < sport_plain.scores["relevance"]
    assert money_avoid.scores["relevance"] == money_plain.scores["relevance"]  # an unrelated topic is unaffected


def test_learning_from_ratings_can_be_switched_off(db):
    project = _project(db)
    for _ in range(3):
        _clip(db, project, rating=1, hook=0.9)
        _clip(db, project, rating=-1, hook=0.2)
    req = highlights.SelectionRequest(count=3, min_s=15, max_s=59)
    assert taste.for_selection(db, req)
    app_settings.update_section(db, "clips", {"learn_from_ratings": False})
    req = highlights.SelectionRequest(count=3, min_s=15, max_s=59)
    assert taste.for_selection(db, req) == []
    assert req.weights == highlights.DEFAULT_WEIGHTS
