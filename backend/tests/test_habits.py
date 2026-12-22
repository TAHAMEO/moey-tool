"""CLIPFORGE adapts to how the owner works (learning/habits.py)."""

from __future__ import annotations

import uuid
from datetime import datetime

from clipforge.db.base import session_scope
from clipforge.db.models import AppSetting, Clip, Project, Source
from clipforge.learning import habits
from clipforge.media import highlights
from clipforge.services import app_settings


def _clip(duration: float = 40.0) -> str:
    with session_scope() as db:
        source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
        db.add(source)
        db.flush()
        project = Project(source_id=source.id, title="p", request={})
        db.add(project)
        db.flush()
        clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=10, end_s=10 + duration, hook="h",
                    transcript_text="t", scores={}, features={})
        db.add(clip)
        db.flush()
        return str(clip.id)


def _reset():
    with session_scope() as db:
        row = db.get(AppSetting, habits.KEY)
        if row is not None:
            db.delete(row)


def test_nothing_is_learned_from_a_few_actions():
    assert habits.compute_from({"seen": {"caption_style": ["bold_pop", "bold_pop"], "trim": [[40, 20]] * 3,
                                         "post_time": [{"platform": "youtube", "hour": 18}] * 2,
                                         "decision": ["approved"] * 9}}) == []
    # Mixed choices are no habit either.
    assert habits.compute_from({"seen": {"caption_style": ["bold_pop", "boxed", "kinetic", "bold_pop", "boxed"]}}) == []


def test_clear_habits_are_learned_and_explained():
    learned = {h.key: h for h in habits.compute_from({"seen": {
        "caption_style": ["boxed", "bold_pop", "bold_pop", "bold_pop", "bold_pop"],
        "trim": [[40, 28], [50, 31], [45, 30], [38, 29]],
        "post_time": [{"platform": "youtube", "hour": 18}, {"platform": "youtube", "hour": 18}, {"platform": "youtube", "hour": 9}],
        "decision": ["approved"] * 10,
    }})}
    assert learned["caption_style"].value == "bold_pop" and "4 of the last 5" in learned["caption_style"].evidence
    assert learned["trim"].value == 30 and "shorter" in learned["trim"].text
    assert learned["post_time:youtube"].value == 18 and "6 pm" in learned["post_time:youtube"].text
    assert learned["decision"].suggestion["value"] == "auto_publish"  # suggested, never changed by itself


def test_editing_clips_teaches_the_caption_style_and_new_clips_get_it(owner_client):
    _reset()
    for _ in range(3):
        r = owner_client.patch(f"/api/clips/{_clip()}", json={"caption_style": "bold_pop", "rerender": False})
        assert r.status_code == 200, r.text
    summary = owner_client.get("/api/learning/habits").json()
    assert summary["enabled"] is True
    caption = next(h for h in summary["habits"] if h["key"] == "caption_style")
    assert caption["value"] == "bold_pop" and "bold pop" in caption["text"]
    with session_scope() as db:
        saved = app_settings.get_section(db, "clips")
        adapted = habits.adapt_clip_settings(db, saved)
        assert saved.caption_style == "signature" and adapted.caption_style == "bold_pop"  # the setting itself is unchanged
        assert any("bold pop" in line for line in habits.for_chat(db))
    # The memory copy is brought up to date in the background.
    with session_scope() as db:
        from sqlalchemy import select

        from clipforge.db.models import Job

        assert db.execute(select(Job).where(Job.type == "learning.habits_memory")).scalars().first() is not None

    forgotten = owner_client.delete("/api/learning/habits/caption_style")
    assert forgotten.status_code == 200 and not any(h["key"] == "caption_style" for h in forgotten.json()["habits"])
    assert owner_client.delete("/api/learning/habits/nonsense").status_code == 404


def test_trimming_by_hand_sets_the_length_new_clips_aim_at(owner_client):
    _reset()
    for _ in range(4):
        clip_id = _clip(40.0)
        r = owner_client.patch(f"/api/clips/{clip_id}", json={"start_s": 10, "end_s": 35, "rerender": False})
        assert r.status_code == 200, r.text
    req = highlights.SelectionRequest(count=3, min_s=15, max_s=59)
    with session_scope() as db:
        assert habits.for_selection(db, req) == ["length"]
    assert req.target_s == 25
    asked = highlights.SelectionRequest(count=3, min_s=15, max_s=59, target_s=45)
    with session_scope() as db:
        assert habits.for_selection(db, asked) == []  # what was asked for wins
    assert asked.target_s == 45


def test_turning_it_off_stops_learning_and_adapting(owner_client):
    _reset()
    assert owner_client.patch("/api/settings/clips", json={"adapt_to_habits": False}).status_code == 200
    try:
        for _ in range(3):
            owner_client.patch(f"/api/clips/{_clip()}", json={"caption_style": "boxed", "rerender": False})
        summary = owner_client.get("/api/learning/habits").json()
        assert summary["enabled"] is False and summary["habits"] == [] and not summary["observed"].get("caption_style")
    finally:
        owner_client.patch("/api/settings/clips", json={"adapt_to_habits": True})


def test_scheduled_posts_and_approvals_are_noted():
    _reset()
    with session_scope() as db:
        for _ in range(3):
            habits.post_scheduled(db, "tiktok", datetime(2026, 12, 20, 19, 30))
        habits.decided(db, approved=3, rejected=9)
    with session_scope() as db:
        learned = {h.key: h for h in habits.compute(db).habits}
    assert learned["post_time:tiktok"].value == 19
    assert learned["decision"].text.startswith("Rejects most")


def test_the_memory_copy_follows_the_habits(monkeypatch):
    _reset()
    stored: dict[str, str] = {}

    class FakeMemory:
        def remember(self, text, **_):
            new = f"m{len(stored) + 1}"
            stored[new] = text
            return [{"event": "ADD", "id": new}]

        def update(self, memory_id, text):
            stored[memory_id] = text

        def delete(self, memory_id):
            stored.pop(memory_id, None)

    import clipforge.memory.service as memory_service

    monkeypatch.setattr(memory_service, "get_memory", lambda: FakeMemory())
    with session_scope() as db:
        for _ in range(3):
            habits.observe(db, "caption_style", "kinetic")
        assert habits.sync_memory(db, str(uuid.uuid4()))["added"] == 1
    assert list(stored.values()) == ["How I work: Prefers the kinetic captions for clips."]
    with session_scope() as db:
        assert habits.sync_memory(db, "x") == {"added": 0, "updated": 0, "deleted": 0}  # nothing changed
        habits.forget(db, "caption_style")
        assert habits.sync_memory(db, "x")["deleted"] == 1
    assert stored == {}
