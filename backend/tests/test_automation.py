"""Full automation: trends from official APIs, topics, rights-safe sources, runs, multi-account
distribution with different Shorts per account, and learning from the owner's own numbers.

CONTRACT tests: YouTube is the local fake of the documented Data API (tests/fakes/platform_server.py).
"""

from __future__ import annotations

import itertools
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from clipforge import automation
from clipforge.automation import distribute, learn, sources, topics, trends
from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import (
    AutomationPick,
    AutomationRun,
    Clip,
    MetricSnapshot,
    OutputPackage,
    PlatformQuotaUsage,
    Project,
    Publication,
    SocialAccount,
    Source,
    Transcript,
    TrendSignal,
)
from clipforge.services import app_settings, settings_catalog
from tests.conftest import connect

pytestmark = pytest.mark.contract


def _video(vid: str, title: str, *, views: int = 200_000, hours: float = 10, tags=(), license: str = "youtube",
           channel: str = "Other Channel", channel_id: str = "UC_OTHER", duration: str = "PT8M") -> dict:
    published = (utcnow() - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"id": vid, "snippet": {"title": title, "description": "", "channelTitle": channel, "channelId": channel_id,
                                   "publishedAt": published, "tags": list(tags)},
            "statistics": {"viewCount": str(views), "likeCount": "900", "commentCount": "40"},
            "contentDetails": {"duration": duration}, "status": {"license": license, "privacyStatus": "public"}}


def _signal(title: str, keywords: list[str], velocity: float = 5000.0) -> trends.Signal:
    return trends.Signal(platform="youtube", kind="video", external_id=uuid.uuid4().hex[:11], title=title,
                         keywords=keywords, velocity=velocity)


# ------------------------------------------------------------------ topics
def test_topics_are_what_several_trending_items_share():
    signals = [_signal("Pricing mistakes freelancers make", ["pricing", "freelance"], 9000),
               _signal("Stop undercharging: pricing explained", ["pricing", "money"], 4000),
               _signal("My cat plays piano", ["cat"], 90000)]
    ranked = topics.rank(signals, [])
    assert ranked[0].name == "pricing" and ranked[0].signals == 2
    assert "cat" not in [t.name for t in ranked]  # one video's tag is not a trend
    assert "in 2 trending item(s)" in ranked[0].why
    # With a niche, only topics inside it — and the niche topic itself, as hot as its trending items.
    niche = topics.rank(signals, ["freelance pricing", "pricing"])
    assert [t.name for t in niche][:1] == ["pricing"] and all(t.niche or "pricing" in t.name for t in niche)
    # What worked before moves a topic up (explainably).
    boosted = topics.rank(signals, ["pricing"], {"pricing": 1.8})
    assert boosted[0].learned == 1.8 and "1.8x" in boosted[0].why


# ------------------------------------------------------------------ trends from the official API
def test_scan_reads_youtube_trends_and_keeps_quota_for_uploads(platforms, db):
    connect("youtube", "UC_OWNER")
    platforms.trending["US"] = [_video("TRENDING001", "Pricing mistakes everyone makes", tags=["pricing"]),
                                _video("TRENDING002", "Why pricing matters", tags=["pricing", "business"])]
    platforms.searchable = [_video("SEARCH00001", "pricing tips for designers", hours=30)]
    cfg = app_settings.get_section(db, "automation").model_copy(update={"topics": ["pricing"]})
    signals, notes = trends.scan(db, cfg)
    db.commit()
    assert {s.external_id for s in signals} == {"TRENDING001", "TRENDING002", "SEARCH00001"}
    assert signals[0].velocity and signals[0].url.startswith("https://www.youtube.com/watch?v=")
    assert db.execute(select(TrendSignal)).scalars().all()
    assert any("TikTok and Instagram give apps no trending feed" in n for n in notes)
    # Nearly out of quota: searches (100 units each) stop so uploads (1,600) still fit today.
    row = db.execute(select(PlatformQuotaUsage)).scalars().first()
    row.units = 9_000
    db.commit()
    signals, notes = trends.scan(db, cfg)
    assert {s.external_id for s in signals} == {"TRENDING001", "TRENDING002"}
    assert any("Saving today's YouTube quota" in n for n in notes)


# ------------------------------------------------------------------ sources the owner may use
def _owned_source(db, title: str, text: str) -> Source:
    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex, source_metadata={"title": title})
    db.add(source)
    db.flush()
    db.add(Transcript(source_id=source.id, origin="asr", engine="test", status="completed", text_preview=text,
                      word_count=len(text.split())))
    db.flush()
    return source


def test_own_videos_come_first_and_licensed_ones_are_verified_and_credited(platforms, db):
    connect("youtube", "UC_OWNER")
    mine = _owned_source(db, "Workshop recording", "Today we talk about pricing and how pricing kills deals")
    _owned_source(db, "Gardening", "Tomatoes need sun")
    platforms.searchable = [_video("CCVIDEO0001", "pricing secrets", license="creativeCommon", channel="Open Teacher"),
                            _video("CCSHORT0001", "pricing in 20s", license="creativeCommon", duration="PT20S")]
    ranked = [topics.Topic(name="pricing", score=5.0)]
    own = sources.own_sources(db, ranked)
    assert [c.source_id for c in own] == [str(mine.id)] and own[0].rights == "owned"
    auth = trends.youtube_auth(db)
    licensed = sources.licensed(db, auth, ranked, "US")
    assert [c.source_key for c in licensed] == ["youtube:CCVIDEO0001"]  # a 20 s video is too short to cut Shorts from
    assert licensed[0].rights == "cc_by" and "Open Teacher" in licensed[0].credit and "CC BY" in licensed[0].credit
    assert all(q.get("videoLicense") == "creativeCommon" for q in platforms.searches)
    picked = sources.choose(own + licensed, 1, used=set(), busy=set())
    assert picked[0].rights == "owned"  # at equal fit, your own video wins


def test_a_run_starts_projects_with_their_topic_and_rights(platforms, db):
    connect("youtube", "UC_OWNER")
    _owned_source(db, "Workshop recording", "pricing pricing pricing for freelancers")
    platforms.trending["US"] = [_video("TRENDING001", "Pricing mistakes", tags=["pricing"]),
                                _video("TRENDING002", "Pricing again", tags=["pricing"])]
    platforms.searchable = [_video("CCVIDEO0001", "pricing explained", license="creativeCommon", channel="Open Teacher")]
    app_settings.update_section(db, "automation", {"enabled": True, "topics": ["pricing"], "videos_per_run": 2,
                                                   "sources": ["own_videos", "creative_commons"], "auto_publish": True})
    db.commit()
    result = automation.run(trigger="manual")
    assert result["status"] == "done" and len(result["projects"]) == 2, result
    with session_scope() as s:
        run = s.execute(select(AutomationRun)).scalar_one()
        assert run.summary["topics"][0]["name"] == "pricing" and run.summary["picks"]
        projects = s.execute(select(Project)).scalars().all()
        by_rights = {p.request["automation"]["rights"]: p for p in projects}
        assert set(by_rights) == {"owned", "cc_by"}
        own, cc = by_rights["owned"], by_rights["cc_by"]
        assert own.request["focus"] == "pricing" and own.request["auto_publish"] is True
        # Licensed: credited, and NOT auto-published unless the owner allows licensed videos separately.
        assert "Open Teacher" in cc.request["credit"] and cc.request["auto_publish"] is False
        assert "rights_cleared" not in cc.request
    # The same videos aren't picked again for the same topic.
    again = automation.run(trigger="manual")
    assert again["projects"] == [] and again["picks"] == []


def test_scheduled_runs_wait_for_their_interval_and_the_switch(db):
    assert not automation.due(db)  # off by default
    app_settings.update_section(db, "automation", {"enabled": True, "run_every_hours": 6})
    db.add(AutomationRun(trigger="schedule", status="done", summary={}, started_at=utcnow() - timedelta(hours=1)))
    db.commit()
    assert not automation.due(db)
    assert automation.run(trigger="schedule")["status"] == "skipped"


# ------------------------------------------------------------------ several accounts, different Shorts
def _project_with_clips(db, texts: list[str]) -> tuple[uuid.UUID, list[str]]:
    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
    db.add(source)
    db.flush()
    project = Project(source_id=source.id, title="Talk", request={"automation": {"topic": "pricing"}})
    db.add(project)
    db.flush()
    package_ids = []
    for rank, text in enumerate(texts, start=1):
        clip = Clip(project_id=project.id, source_id=source.id, rank=rank, start_s=0, end_s=30, title=text,
                    transcript_text=text, status="rendered")
        db.add(clip)
        db.flush()
        package = OutputPackage(clip_id=clip.id, platform="tiktok", status="approved")
        db.add(package)
        db.flush()
        package_ids.append(str(package.id))
    db.commit()
    return project.id, package_ids


def test_each_account_gets_different_shorts_that_fit_it(db):
    gaming = connect("tiktok", "tt-gaming", meta={"automation": {"enabled": True, "topics": ["game", "gaming"]}})
    cooking = connect("tiktok", "tt-cooking", meta={"automation": {"enabled": True, "topics": ["recipe", "cooking"]}})
    connect("tiktok", "tt-off", meta={"automation": {"enabled": False}})
    with session_scope() as s:
        for account in s.execute(select(SocialAccount)).scalars():
            account.status = "connected"
    project_id, package_ids = _project_with_clips(db, ["best gaming setup", "easy pasta recipe", "gaming tips",
                                                       "cooking with garlic"])
    with session_scope() as s:
        times, notes = distribute.assign(s, project_id, package_ids, {})
    assert len(times) == 4 and not notes
    with session_scope() as s:
        rows = {p.id: p for p in s.execute(select(OutputPackage)).scalars()}
        by_account: dict[uuid.UUID, list[str]] = {}
        for pid in package_ids:
            package = rows[uuid.UUID(pid)]
            clip = s.get(Clip, package.clip_id)
            by_account.setdefault(package.account_id, []).append(clip.title)
            assert package.status == "scheduled"
        assert sorted(by_account[gaming]) == ["best gaming setup", "gaming tips"]
        assert sorted(by_account[cooking]) == ["cooking with garlic", "easy pasta recipe"]
        # Posts of one account are at least 3 hours apart.
        for account_id in (gaming, cooking):
            when = sorted(p.scheduled_at for p in rows.values() if p.account_id == account_id)
            assert all(b - a >= timedelta(hours=3) for a, b in itertools.pairwise(when))


def test_each_account_has_its_own_daily_limit(db):
    first = connect("tiktok", "tt-a", meta={"automation": {"topics": ["pricing"]}})
    connect("tiktok", "tt-b", meta={"automation": {"topics": ["pricing"]}})
    with session_scope() as s:
        for account in s.execute(select(SocialAccount)).scalars():
            account.status = "connected"
    app_settings.update_section(db, "publishing", {"max_per_day_tiktok": 1})
    db.commit()
    project_id, package_ids = _project_with_clips(db, ["pricing one", "pricing two"])
    with session_scope() as s:
        distribute.assign(s, project_id, package_ids, {})
    with session_scope() as s:
        packages = [s.get(OutputPackage, uuid.UUID(pid)) for pid in package_ids]
        assert {p.account_id for p in packages} == {first, packages[1].account_id} and len({p.account_id for p in packages}) == 2
        # Both on the first free day: the limit (1 a day) is per account, not per platform.
        assert len({p.scheduled_at.date() for p in packages}) == 1


# ------------------------------------------------------------------ learning from the owner's own numbers
def test_learning_prefers_topics_and_hours_that_worked(db):
    account_id = connect("youtube", "UC_OWNER")
    source = Source(platform="upload", source_type="file", external_id="x")
    db.add(source)
    db.flush()
    base = utcnow().replace(hour=18, minute=0) - timedelta(days=5)
    for n, (topic, views, hour) in enumerate([("pricing", 9000, 18), ("pricing", 8000, 18), ("pricing", 10000, 18),
                                              ("gardening", 1000, 9), ("gardening", 1200, 9), ("other", 3000, 12)]):
        project = Project(source_id=source.id, title="t", request={"automation": {"topic": topic}} if topic != "other" else {})
        db.add(project)
        db.flush()
        clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=0, end_s=30, status="rendered")
        db.add(clip)
        db.flush()
        package = OutputPackage(clip_id=clip.id, platform="youtube", status="published")
        db.add(package)
        db.flush()
        publication = Publication(package_id=package.id, account_id=account_id, platform="youtube", status="published",
                                  idempotency_key=f"k{n}", published_at=base.replace(hour=hour) + timedelta(days=n % 2))
        db.add(publication)
        db.flush()
        db.add(MetricSnapshot(publication_id=publication.id, platform="youtube", age_hours=48, metrics={"views": views},
                              source="api"))
    db.commit()
    learned = learn.update(db)
    assert learned["topics"]["pricing"] > 1.0 > learned["topics"]["gardening"]
    assert 0.5 <= learned["topics"]["gardening"] and learned["topics"]["pricing"] <= 2.0  # kept within bounds
    assert learned["topics"]["pricing"] < 3.0 * 1.0  # shrunk for few posts
    assert learned["hours"][str(account_id)][0] == 18


# ------------------------------------------------------------------ switching it on, the page
def test_switching_on_automation_always_asks_first():
    assert settings_catalog.needs_confirmation("automation", "enabled", False, True)
    assert settings_catalog.needs_confirmation("automation", "auto_publish_licensed", False, True)
    assert settings_catalog.needs_confirmation("automation", "enabled", True, False) is None


def test_autopilot_page_api(owner_client, platforms):
    account_id = connect("tiktok", "tt-main")
    data = owner_client.get("/api/automation").json()
    assert data["settings"]["enabled"] is False and data["runs"] == []
    assert any(a["id"] == str(account_id) and a["automation"]["enabled"] for a in data["accounts"])
    updated = owner_client.patch(f"/api/automation/accounts/{account_id}", json={"topics": ["Gaming ", "gaming", "Esports"]})
    assert updated.json()["automation"]["topics"] == ["gaming", "esports"]
    job = owner_client.post("/api/automation/run").json()
    assert job["job_id"]
    with session_scope() as s:
        assert s.execute(select(AutomationPick)).scalars().all() == []
