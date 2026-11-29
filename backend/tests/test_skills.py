"""Editing skills: the bundled library, picking skills for a decision, the owner's changes, the
Skills API, and skills reaching the AI's instructions (counted only when the model answered)."""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select as sql_select

from clipforge import skills
from clipforge.brain import assistant
from clipforge.db.base import session_scope
from clipforge.db.models import ProviderConnection, User
from clipforge.db.models import Skill as SkillRow
from clipforge.media import metadata
from clipforge.providers.hub import sync_models
from clipforge.services import app_settings
from tests.fakes.provider_server import FakeProviderServer


def _uses(slug: str) -> int:
    with session_scope() as db:
        row = db.get(SkillRow, slug)
        return row.uses if row else 0


# ------------------------------------------------------------------ the library and picking
def test_the_bundled_library_is_valid_and_covers_every_kind_of_decision():
    bundled = list(skills.BUNDLED_SKILLS.values())
    assert len(bundled) >= 40
    for task in skills.TASKS:
        assert any(task in s.tasks for s in bundled), task
    assert {s.slug for s in bundled if "select" in s.always} == {"standalone-moment", "hook-first-3-seconds",
                                                                 "payoff-ending"}
    for platform in ("platform-tiktok", "platform-reels", "platform-youtube-shorts", "platform-facebook-reels",
                     "platform-pinterest"):
        assert platform in skills.BUNDLED_SKILLS
    # Recommended settings are real settings with valid values.
    assert skills.BUNDLED_SKILLS["gaming-highlights"].settings == {"clips.output_fps": "60"}
    assert all(len(s.instructions) <= 1500 for s in bundled)


def test_skills_are_picked_by_task_and_what_the_text_is_about():
    every = list(skills.BUNDLED_SKILLS.values())
    picked = [s.slug for s in skills.select("the guest tells a funny story on our podcast", "select", skills=every,
                                            use_meaning=False)]
    assert picked[:3] == ["standalone-moment", "hook-first-3-seconds", "payoff-ending"]  # the core rules first
    assert {"interview-podcast", "comedy-timing", "story-arc"} <= set(picked)
    copy = [s.slug for s in skills.select("titles for tiktok and pinterest", "copy", skills=every, use_meaning=False)]
    assert {"shorts-titles", "platform-tiktok", "platform-pinterest"} <= set(copy)
    assert "comedy-timing" not in copy  # wrong task
    # Nothing in the text: only the core rules.
    assert [s.slug for s in skills.select("hello", "edit", skills=every, use_meaning=False)] == ["clean-audio-cuts"]


def test_prompt_block_stays_within_budget_and_names_its_skills():
    block = skills.prompt_block("podcast guest funny story emotional mother cries list of mistakes " * 5, task="select")
    assert block.startswith("\n\nEditing skills to apply")
    assert len(block) <= skills.MAX_CHARS + 120
    assert block.slugs and all(slug in skills.BUNDLED_SKILLS for slug in block.slugs)
    assert _uses(block.slugs[0]) == 0  # nothing counted until a model answers
    skills.used(block)
    assert _uses(block.slugs[0]) == 1


# ------------------------------------------------------------------ the owner's changes
def test_owner_changes_switch_off_rewrite_reset_and_add(db):
    skills.save(db, {"slug": "comedy-timing", "enabled": False})
    db.commit()
    assert "comedy-timing" not in [s.slug for s in skills.select("a funny joke", "select", use_meaning=False)]
    rewritten = skills.save(db, {"slug": "hook-first-3-seconds", "enabled": True,
                                 "instructions": "Open on the loudest, most surprising sentence. Never on a greeting."})
    db.commit()
    assert rewritten.customized and rewritten.source == "bundled"
    row = db.get(SkillRow, "hook-first-3-seconds")
    assert row.instructions.startswith("Open on the loudest") and row.name is None  # only the change is stored
    assert skills.reset_or_delete(db, "hook-first-3-seconds") == "reset"
    db.commit()
    assert not next(s for s in skills.all_skills(db) if s.slug == "hook-first-3-seconds").customized
    mine = skills.save(db, {"name": "Cooking: dish first", "tasks": ["select", "edit"], "keywords": ["recipe", "cooking"],
                            "instructions": "Show the finished dish in the first second; keep every step under 5 s."})
    db.commit()
    assert mine.source == "user" and mine.slug == "cooking-dish-first"
    assert "cooking-dish-first" in [s.slug for s in skills.select("my cooking recipe video", "select", use_meaning=False)]
    with pytest.raises(skills.SkillError):
        skills.save(db, {"name": "Bad", "tasks": ["edit"], "instructions": "too short"})
    with pytest.raises(skills.SkillError):
        skills.save(db, {"name": "Bad settings", "tasks": ["edit"], "instructions": "x" * 40,
                         "settings": {"clips.warp_speed": 9}})


# ------------------------------------------------------------------ the Skills API
def test_skills_api(owner_client):
    listed = owner_client.get("/api/skills").json()
    assert len(listed["skills"]) >= 40 and listed["tasks"] == ["select", "edit", "copy", "strategy"]
    created = owner_client.post("/api/skills", json={"name": "Gaming: kill cam", "tasks": ["select", "edit"],
                                                     "keywords": ["kill", "clutch"],
                                                     "instructions": "Always end gaming clips on the kill cam replay."})
    assert created.status_code == 200, created.text
    assert created.json()["slug"] == "gaming-kill-cam" and not created.json()["bundled"]
    assert owner_client.post("/api/skills", json={"name": "Gaming: kill cam", "tasks": ["edit"],
                                                  "instructions": "Duplicate name, different text here."}).status_code == 409
    off = owner_client.patch("/api/skills/comedy-timing", json={"enabled": False}).json()
    assert off["enabled"] is False and off["bundled"]
    assert owner_client.delete("/api/skills/comedy-timing").json()["result"] == "reset"
    assert owner_client.delete("/api/skills/gaming-kill-cam").json()["result"] == "deleted"
    assert owner_client.delete("/api/skills/gaming-kill-cam").status_code == 404
    # Apply a skill's recommended settings: plain ones are applied.
    applied = owner_client.post("/api/skills/gaming-highlights/apply-settings").json()
    assert applied["applied"] == {"clips.output_fps": "60"} and not applied["skipped"]
    with session_scope() as db:
        assert app_settings.get_section(db, "clips").output_fps == "60"


@pytest.mark.contract
def test_the_ai_drafts_a_skill_and_the_draft_is_validated(owner_client):
    with FakeProviderServer() as ollama:
        ollama.behavior.update(models=["qwen2.5:7b"], reply=lambda body: "OK" if "skill" not in json.dumps(body) else json.dumps(
            {"name": "Cooking: dish first", "category": "selection", "tasks": ["select", "edit"],
             "keywords": ["cooking", "recipe"], "instructions": "Show the finished dish in the first second, then the steps."}))
        assert owner_client.post("/api/providers", json={"provider_type": "ollama", "base_url": f"{ollama.base}/v1"}).status_code == 200
        res = owner_client.post("/api/skills/draft", json={"description": "cooking videos should open on the dish"})
    assert res.status_code == 200, res.text
    assert res.json()["draft"]["slug"] == "cooking-dish-first" and res.json()["model"] == "qwen2.5:7b"
    assert owner_client.post("/api/skills/draft", json={"description": "no model connected now"}).status_code == 409


# ------------------------------------------------------------------ skills in the AI's instructions
@pytest.mark.contract
def test_titles_follow_the_copy_skills_and_count_them(db):
    with FakeProviderServer() as server:
        systems: list[str] = []

        def reply(body):
            systems.append(body["messages"][0]["content"])
            return json.dumps({"youtube_title": "Pricing mistake that costs you clients", "youtube_description": "d",
                               "youtube_tags": ["pricing"], "instagram_caption": "c", "instagram_hashtags": ["#pricing"],
                               "thumbnail_text": "PRICING"})

        server.behavior["reply"] = reply
        conn = ProviderConnection(provider_type="ollama", name="Ollama (this PC)", base_url=f"{server.base}/v1", is_local=True)
        db.add(conn)
        db.flush()
        sync_models(db, conn, [("qwen2.5:7b", None, {})])
        db.commit()
        copy = metadata.generate("The biggest pricing mistake is charging by the hour.", "pricing mistake")
    assert copy.youtube_title.startswith("Pricing mistake")
    assert "Titles that get clicks honestly" in systems[0] and "Captions and hashtags" in systems[0]
    assert _uses("shorts-titles") == 1


def test_brain_chat_saves_a_skill_the_owner_describes(db):
    user = User(email="o@example.com", password_hash="x", role="owner")
    db.add(user)
    db.commit()
    plan = assistant.Plan(steps=[assistant.Step(action="create_skill", skill_name="Never caps in titles", tasks=["copy"],
                                                keywords=["title"], instructions="Titles never use ALL CAPS words.")])
    out = assistant.execute(plan, {"project": None, "clips": []}, user_id=str(user.id), role="owner")
    assert out["done"][0]["step"] == "Saved a skill" and not out["problems"]
    with session_scope() as s:
        row = s.execute(sql_select(SkillRow).where(SkillRow.slug == "never-caps-in-titles")).scalar_one()
        assert row.source == "user" and row.created_by == user.id
    viewer = assistant.execute(plan, {"project": None, "clips": []}, user_id=str(uuid.uuid4()), role="viewer")
    assert viewer["problems"]
