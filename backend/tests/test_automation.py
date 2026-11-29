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
           channel: str = "Other Channel", channel_id: str = "UC_OTHER", duration: str = "PT8M", category: str = "22") -> dict:
    published = (utcnow() - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"id": vid, "snippet": {"title": title, "description": "", "channelTitle": channel, "channelId": channel_id,
                                   "publishedAt": published, "tags": list(tags), "categoryId": category},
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


# ------------------------------------------------------------------ trending videos by other creators
def test_trending_videos_and_shorts_are_used_credited_and_wait_for_your_ok(platforms, db):
    connect("youtube", "UC_OWNER")
    platforms.trending["US"] = [
        _video("TRENDVID001", "Pricing mistakes that cost me $10k #shorts", views=2_000_000, channel="Big Creator",
               channel_id="UC_BIG", duration="PT9M", tags=["pricing", "shorts", "viral"]),
        _video("TRENDMUS001", "Pricing (Official Music Video)", category="10", duration="PT3M30S"),
        _video("TRENDSHT001", "pricing tip", duration="PT25S"),
        _video("TRENDALW001", "pricing negotiation live", channel="Clip Me Please", channel_id="UC_ALLOW", duration="PT40M"),
        {**_video("TRENDAGE001", "pricing horror story", duration="PT12M"),
         "contentDetails": {"duration": "PT12M", "contentRating": {"ytRating": "ytAgeRestricted"}}},
    ]
    platforms.searchable = [_video("SHORTS00001", "Pricing in 90 seconds #shorts", duration="PT1M30S", views=900_000,
                                   hours=20, channel="Shorts Maker", channel_id="UC_SHORTS")]
    app_settings.update_section(db, "automation", {
        "enabled": True, "topics": ["pricing"], "sources": ["trending_videos"], "permission_channels": ["UC_ALLOW"],
        "videos_per_run": 5, "auto_publish": True, "auto_publish_licensed": True, "trending_min_seconds": 60})
    db.commit()
    result = automation.run(trigger="manual")
    assert result["status"] == "done", result
    picked = {p["source"]: p for p in result["picks"]}
    # Trending chart + the week's most viewed Shorts; music and too-short videos are skipped, and said so.
    assert set(picked) == {"youtube:TRENDVID001", "youtube:TRENDALW001", "youtube:SHORTS00001"}
    assert any("music video" in n for n in result["notes"]) and any("shorter than 60 s" in n for n in result["notes"])
    assert any("age-restricted" in n for n in result["notes"])
    shorts_search = [q for q in platforms.searches if q.get("videoDuration") == "short"]
    assert len(shorts_search) == 1 and shorts_search[0]["q"] == "pricing #shorts"
    assert "shorts" not in [t["name"] for t in result["topics"]] and "viral" not in [t["name"] for t in result["topics"]]
    assert picked["youtube:TRENDVID001"]["rights"] == "third_party" and "views/hour" in picked["youtube:TRENDVID001"]["reason"]
    assert picked["youtube:TRENDALW001"]["rights"] == "permission"
    with session_scope() as s:
        projects = {p.request["automation"]["rights"] + ":" + p.title[:12]: p for p in s.execute(select(Project)).scalars()}
        other = next(p for k, p in projects.items() if k.startswith("third_party:Pricing mist"))
        allowed = next(p for k, p in projects.items() if k.startswith("permission:"))
        # Someone else's trending video: credited, asked to publish but never by itself — it waits for your OK.
        assert other.request["publish_requested"] is True and other.request["auto_publish"] is False
        assert "rights_cleared" not in other.request
        assert "Big Creator" in other.request["credit"] and "watch?v=TRENDVID001" in other.request["credit"]
        assert other.request["focus"] == "pricing"
        # A creator who allows clipping: published by itself once you allowed that (both switches on).
        assert allowed.request["auto_publish"] is True and allowed.request["rights_cleared"] == "permission"
        assert "used with permission" in allowed.request["credit"]
    # Another creator's video isn't used again (for any topic) within the reuse window.
    again = automation.run(trigger="manual")
    assert again["picks"] == [] and any("used in the last 30 days" in n for n in again["notes"])


def test_other_creators_videos_need_public_downloads(platforms, db):
    connect("youtube", "UC_OWNER")
    platforms.trending["US"] = [_video("TRENDVID001", "Robot build", views=2_000_000, tags=["robot"]),
                                _video("TRENDVID002", "Robot race", views=900_000, tags=["robot"])]
    app_settings.update_section(db, "sources", {"public_downloads": False})
    app_settings.update_section(db, "automation", {"enabled": True, "sources": ["own_videos", "trending_videos"]})
    db.commit()
    result = automation.run(trigger="manual")
    assert result["status"] == "done" and result["picks"] == [] and result["projects"] == []
    assert any("Download public videos" in n for n in result["notes"])


def test_without_a_niche_the_hottest_trending_videos_win():
    hot = trends.Signal(platform="youtube", kind="video", external_id="HOT00000001", title="Giant robot build",
                        url="https://www.youtube.com/watch?v=HOT00000001", channel="Maker", channel_id="UC_M",
                        velocity=400_000, duration_s=900, keywords=["robot", "build"])
    warm = trends.Signal(platform="youtube", kind="video", external_id="WARM0000001", title="Desk tour",
                         url="https://www.youtube.com/watch?v=WARM0000001", channel="Desk", channel_id="UC_D",
                         velocity=3_000, duration_s=600, keywords=["desk"], license="creativeCommon")
    found, notes = sources.trending([warm, hot], [], niche=False, permission_channels=[])
    assert notes == []
    picked = sources.choose(found, 2, used=set(), busy=set())
    assert [c.source_key for c in picked] == ["youtube:HOT00000001", "youtube:WARM0000001"]
    assert picked[0].rights == "third_party" and picked[0].topic == "robot" and picked[0].meta["focus"] is False
    assert picked[1].rights == "cc_by" and "licensed CC BY" in picked[1].credit
    # Too short or music: skipped (both are settings).
    short = trends.Signal(platform="youtube", kind="video", external_id="SHORT000001", title="30 s clip",
                          url="https://www.youtube.com/watch?v=SHORT000001", duration_s=30, velocity=9e5)
    assert sources.trending([short], [], niche=False, permission_channels=[], min_seconds=20)[0]
    assert not sources.trending([short], [], niche=False, permission_channels=[], min_seconds=60)[0]
    # Age-restricted: can't be downloaded without signing in, so not even tried.
    adult = trends.Signal(platform="youtube", kind="video", external_id="ADULT000001", title="Horror trailer",
                          url="https://www.youtube.com/watch?v=ADULT000001", duration_s=300, velocity=9e5,
                          age_restricted=True)
    found, notes = sources.trending([adult], [], niche=False, permission_channels=[])
    assert found == [] and "age-restricted" in notes[0]
    # Your own video in the trending chart is yours: no credit, may post by itself.
    mine = trends.Signal(platform="youtube", kind="video", external_id="MINE0000001", title="My big video",
                         url="https://www.youtube.com/watch?v=MINE0000001", channel="Me", channel_id="UC_OWNER",
                         duration_s=600, velocity=5e4, keywords=["big"])
    found, _ = sources.trending([mine], [], niche=False, permission_channels=[], own_channels={"UC_OWNER"})
    assert found[0].rights == "owned" and found[0].credit == ""


def test_gate_always_holds_shorts_made_from_other_creators_trending_videos(tmp_path):
    from clipforge.handlers.video_workflow import publish_gate_node
    from tests.test_publishing import _make_package

    package_id = _make_package(tmp_path, "youtube")
    with session_scope() as s:
        package = s.get(OutputPackage, package_id)
        clip = s.get(Clip, package.clip_id)
        project = s.get(Project, clip.project_id)
        project.request = {"publish_requested": True, "auto_publish": True,
                           "automation": {"run_id": str(uuid.uuid4()), "topic": "pricing", "rights": "third_party"}}
        app_settings.update_section(s, "publishing", {"policy": "auto_publish"})
        state = {"project_id": str(project.id), "access": {"method": "upload", "owned": True},
                 "packages": [{"package_id": str(package_id), "platform": "youtube", "rank": 1, "qc_passed": True,
                               "review_words": 0, "clip_id": str(clip.id)}]}
    # Even with auto-publish everywhere and an access check that looks like your own file: it waits for you.
    with pytest.raises(Exception):  # noqa: B017 - langgraph's interrupt outside a graph run = waits for you
        publish_gate_node(state, {"configurable": {"thread_id": "x"}})
    with session_scope() as s:
        gate = s.get(Clip, s.get(OutputPackage, package_id).clip_id).shorts["publish_gate_result"]
    assert gate["result"] == "held" and any("another creator's video" in r for r in gate["reasons"])


# ------------------------------------------------------------------ switching it on, the page
def test_switching_on_automation_always_asks_first():
    assert settings_catalog.needs_confirmation("automation", "enabled", False, True)
    assert settings_catalog.needs_confirmation("automation", "auto_publish_licensed", False, True)
    assert settings_catalog.needs_confirmation("automation", "enabled", True, False) is None
    # Using other creators' trending videos changes whose videos are used: asked first too.
    assert settings_catalog.needs_confirmation("automation", "sources", ["own_videos"], ["own_videos", "trending_videos"])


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


def test_shorts_waiting_for_your_ok_are_listed_and_approved_in_one_click(owner_client):
    from clipforge.db.models import Job

    package_id = str(uuid.uuid4())
    with session_scope() as s:
        source = Source(platform="youtube", source_type="video", external_id="TRENDVID001",
                        normalized_url="https://www.youtube.com/watch?v=TRENDVID001")
        s.add(source)
        s.flush()
        project = Project(source_id=source.id, title="Pricing mistakes", status="awaiting_approval",
                          request={"automation": {"topic": "pricing", "rights": "third_party"},
                                   "credit": "Original video: “Pricing mistakes” by Big Creator (https://www.youtube.com/watch?v=TRENDVID001)."})
        s.add(project)
        s.flush()
        job = Job(type="workflow.video", queue="default", status="waiting", project_id=project.id,
                  checkpoint={"waiting": {"type": "approval", "label": "Waiting for your approval",
                                          "packages": [{"package_id": package_id, "platform": "youtube", "title": "Pricing mistakes"}],
                                          "flags": [{"package_id": package_id,
                                                     "reason": "made from another creator's video — confirm you may republish it"}]}})
        s.add(job)
        s.flush()
        job_id = str(job.id)
    waiting = owner_client.get("/api/automation").json()["waiting"]
    assert len(waiting) == 1 and waiting[0]["job_id"] == job_id and waiting[0]["rights"] == "third_party"
    assert "Big Creator" in waiting[0]["credit"] and "another creator" in waiting[0]["shorts"][0]["reason"]
    approved = owner_client.post(f"/api/jobs/{job_id}/approve", json={"approved": [package_id]})
    assert approved.status_code == 200 and approved.json()["approved"] == [package_id]


def test_with_trending_on_trending_videos_come_before_your_own(platforms, db):
    """Own videos and trending videos both on: trending ones are used first (the owner asked for that);
    own videos only fill the places left over. A trending Short of 25 s is used by default."""
    connect("youtube", "UC_OWNER")
    platforms.trending["US"] = [_video("TRENDSHT001", "Robot dance #shorts", duration="PT25S", views=3_000_000,
                                       channel="Shorts Maker", channel_id="UC_SHORTS", tags=["robot"])]
    platforms.channel_uploads = [_video("MYROBOT0001", "My robot build", duration="PT12M", tags=["robot"], channel_id="UC_OWNER")]
    app_settings.update_section(db, "automation", {"enabled": True, "sources": ["own_videos", "trending_videos"],
                                                   "videos_per_run": 1})
    db.commit()
    assert app_settings.get_section(db, "automation").prefer_trending is True
    result = automation.run(trigger="manual")
    assert result["status"] == "done", result
    assert [p["source"] for p in result["picks"]] == ["youtube:TRENDSHT001"]
    assert result["picks"][0]["rights"] == "third_party"


def test_prefer_trending_off_keeps_the_best_match_rule():
    own = sources.Candidate(source_key="youtube:MINE", url="u", title="mine", topic="robot", rights="owned", score=1.0,
                            reason="", credit="", meta={})
    hot = sources.Candidate(source_key="youtube:HOT", url="u", title="hot", topic="robot", rights="third_party",
                            score=1.2, reason="", credit="", meta={"trending": True})
    assert sources.choose([hot, own], 1, used=set(), busy=set())[0].source_key == "youtube:MINE"
    assert sources.choose([hot, own], 1, used=set(), busy=set(), prefer_trending=True)[0].source_key == "youtube:HOT"
    both = sources.choose([own, hot], 2, used=set(), busy=set(), prefer_trending=True)
    assert [c.source_key for c in both] == ["youtube:HOT", "youtube:MINE"]
