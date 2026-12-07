"""The first-run guide (services/guide.py) and the “What happened today” report (services/daily_report.py)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import (
    AppSetting,
    AutomationPick,
    AutomationRun,
    Clip,
    Job,
    MetricSnapshot,
    OutputPackage,
    Project,
    ProviderConnection,
    Publication,
    Render,
    SocialAccount,
    Source,
    User,
    WorkerHeartbeat,
)
from clipforge.services import app_settings, daily_report, guide
from tests.conftest import connect


# ------------------------------------------------------------------ helpers
def _project(db, title="My video", status="ready", created_at=None, errors=None) -> Project:
    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
    db.add(source)
    db.flush()
    project = Project(source_id=source.id, title=title, request={}, status=status, status_label=status.title(),
                      errors=errors or [])
    if created_at:
        project.created_at = created_at
    db.add(project)
    db.flush()
    return project


def _clip(db, project, title="Clip one", rendered_at=None, rating=None) -> Clip:
    clip = Clip(project_id=project.id, source_id=project.source_id, rank=1, start_s=0, end_s=30, title=title,
                rating=rating)
    db.add(clip)
    db.flush()
    if rendered_at is not False:
        render = Render(clip_id=clip.id, aspect="9:16", status="done")
        if rendered_at:
            render.created_at = rendered_at
        db.add(render)
        db.flush()
    return clip


def _package(db, clip, platform="youtube", status="ready", title="My best tip", privacy="private",
             scheduled_at=None) -> OutputPackage:
    package = OutputPackage(clip_id=clip.id, platform=platform, status=status, title=title, privacy=privacy,
                            scheduled_at=scheduled_at)
    db.add(package)
    db.flush()
    return package


def _published(db, package, at=None, verification=None, url="https://www.youtube.com/shorts/abc",
               status="published") -> Publication:
    publication = Publication(package_id=package.id, platform=package.platform, idempotency_key=uuid.uuid4().hex,
                              status=status, published_at=at or utcnow(), external_url=url,
                              verification=verification or {})
    db.add(publication)
    package.status = status
    db.flush()
    return publication


def _failed_job(db, job_type, *, code, message, payload=None, project_id=None, at=None) -> Job:
    job = Job(type=job_type, status="failed", status_label="Not published", payload=payload or {},
              error={"code": code, "message": message}, project_id=project_id, finished_at=at or utcnow())
    db.add(job)
    db.flush()
    return job


def _beat(db, *, queues="media,default", engines=("faster_whisper",), at=None) -> None:
    db.add(WorkerHeartbeat(worker_id=uuid.uuid4().hex, queues=queues, hostname="pc", pid=1,
                           capabilities={"transcription": list(engines)}, seen_at=at or utcnow()))
    db.flush()


def _guide(client) -> dict:
    response = client.get("/api/guide")
    assert response.status_code == 200, response.text
    return response.json()


def _steps(data: dict) -> dict[str, dict]:
    return {s["key"]: s for s in data["steps"]}


# ------------------------------------------------------------------ the guide
def test_a_fresh_install_shows_the_five_steps_and_what_to_do_first(owner_client):
    data = _guide(owner_client)
    assert [s["key"] for s in data["steps"]] == ["video", "shorts", "connect", "test", "publish"]
    assert (data["done"], data["total"], data["finished"], data["hidden"]) == (0, 5, False, False)
    assert data["next"] == "video"
    video = _steps(data)["video"]
    assert video["state"] == "todo" and video["action"] == {"label": "Open Brain Chat", "href": "/"}
    assert "Paste a YouTube link" in video["detail"]
    publish = _steps(data)["publish"]
    assert "private" in publish["detail"]  # new YouTube posts are private by default: the owner is told
    assert [e["key"] for e in data["extras"]] == ["ai", "rate"]


def test_each_step_ticks_from_what_really_happened(owner_client):
    with session_scope() as db:
        project = _project(db, title="Podcast episode 12")
    data = _guide(owner_client)
    assert _steps(data)["video"]["done"] and "Podcast episode 12" in _steps(data)["video"]["detail"]
    assert data["next"] == "shorts"

    with session_scope() as db:
        clip = _clip(db, db.get(Project, project.id))
    data = _guide(owner_client)
    assert _steps(data)["shorts"]["done"] and _steps(data)["shorts"]["detail"] == "1 Short made so far."

    account_id = connect("youtube", "UC123")
    data = _guide(owner_client)
    assert _steps(data)["connect"]["done"] and _steps(data)["connect"]["title"] == "Connect YouTube"
    test = _steps(data)["test"]
    assert test["state"] == "todo" and "Quick check" in test["detail"] and test["action"]["href"] == "/settings#connections"

    from clipforge.publishing import account_test

    account_test.remember(account_id, {"ok": True, "mode": "check", "summary": "Working: CLIPFORGE can post."})
    data = _guide(owner_client)
    assert _steps(data)["test"]["done"] and "YouTube" in _steps(data)["test"]["detail"]
    assert data["next"] == "publish" and not data["finished"]

    with session_scope() as db:
        _published(db, _package(db, db.get(Clip, clip.id)))
    data = _guide(owner_client)
    assert data["finished"] and data["done"] == 5 and data["next"] is None
    assert data["finished_at"] and not data["hidden"]  # went through it here: it says "all set" until closed
    assert "My best tip" in _steps(data)["publish"]["detail"]


def test_a_step_that_is_under_way_or_stuck_says_so(owner_client):
    with session_scope() as db:
        project = _project(db, title="Long interview", status="running")
        db.add(Job(type="workflow.video", status="running", status_label="Transcribing", project_id=project.id))
    shorts = _steps(_guide(owner_client))["shorts"]
    assert shorts["state"] == "working" and "Transcribing" in shorts["detail"]
    assert shorts["action"]["href"] == f"/videos/{project.id}"

    with session_scope() as db:
        for job in db.query(Job).all():
            db.delete(job)
        failed = db.get(Project, project.id)
        failed.status = "failed"
        failed.errors = [{"code": "no_highlights", "message": "I couldn't find complete, self-contained moments."}]
    shorts = _steps(_guide(owner_client))["shorts"]
    assert shorts["state"] == "problem" and "couldn't find complete" in shorts["detail"]
    assert shorts["detail"].endswith("moments. Try another video, or press Retry on it.")

    # A long technical error is cut on a whole word, not in the middle of one.
    with session_scope() as db:
        db.get(Project, project.id).errors = [{"code": "transcribe", "message": "No speech model is installed and "
                                               "downloading one failed (" + "Could not download the model: 403 "
                                               "Forbidden; " * 12 + ")"}]
    detail = _steps(_guide(owner_client))["shorts"]["detail"]
    reason = detail.removeprefix("Your last video could not be made: ").removesuffix(" Try another video, or press Retry on it.")
    assert reason.endswith("…") and len(reason) <= 220 and reason[:-1].split()[-1] in {"Could", "not", "download",
                                                                                        "the", "model", "403", "Forbidden"}

    # An account the platform stopped accepting: reconnect.
    account_id = connect("tiktok", "tt-1")
    with session_scope() as db:
        db.get(SocialAccount, account_id).status = "reauth_required"
    connect_step = _steps(_guide(owner_client))["connect"]
    assert connect_step["state"] == "problem" and connect_step["action"]["label"] == "Reconnect"

    # A failed test says what it found; reconnecting clears the stale failure.
    with session_scope() as db:
        db.get(SocialAccount, account_id).status = "connected"
    from clipforge.publishing import account_test

    account_test.remember(account_id, {"ok": False, "mode": "check",
                                       "summary": "Not working: TikTok refused the sign-in. Reconnect the account."})
    test = _steps(_guide(owner_client))["test"]
    assert test["state"] == "problem" and "TikTok refused the sign-in" in test["detail"]
    assert "Not working" not in test["detail"]
    from clipforge.platforms import social

    with session_scope() as db:
        social.save_account(db, platform="tiktok", external_id="tt-1", display_name="me", tokens={"access_token": "t"},
                            scopes=[], meta={"username": "me"})
    assert _steps(_guide(owner_client))["test"]["state"] == "todo"


def test_shorts_waiting_for_an_ok_are_the_next_thing_to_do(owner_client):
    with session_scope() as db:
        project = _project(db)
        _clip(db, project)
        db.add(Job(type="workflow.video", status="waiting", project_id=project.id,
                   checkpoint={"waiting": {"type": "approval", "packages": [{"package_id": "x"}]}}))
    publish = _steps(_guide(owner_client))["publish"]
    assert "waiting for your OK" in publish["detail"] and publish["action"]["href"] == f"/videos/{project.id}"


def test_hiding_is_remembered_for_each_person(owner_client):
    assert not _guide(owner_client)["hidden"]
    r = owner_client.post("/api/guide/hide")
    assert r.status_code == 200 and r.json()["hidden"]
    assert _guide(owner_client)["hidden"]
    with session_scope() as db:
        other = User(email="editor@example.com", password_hash="x", role="editor")
        db.add(other)
        db.flush()
        assert not guide.build(db, other.id)["hidden"]  # someone else still sees it
    r = owner_client.post("/api/guide/show")
    assert r.status_code == 200 and not r.json()["hidden"]
    assert owner_client.post("/api/guide/nonsense").status_code == 400
    with session_scope() as db:  # kept with the app's data, but never listed with the settings
        assert db.query(AppSetting).filter(AppSetting.key.like("guide:%")).count() == 2
    assert not any(key.startswith("guide") for key in owner_client.get("/api/settings").json())


def test_two_first_requests_at_once_dont_fail(owner_client, monkeypatch):
    # The menu and the page ask at the same moment on the first visit: both find nothing stored yet.
    hidden = owner_client.post("/api/guide/hide")
    assert hidden.status_code == 200 and hidden.json()["hidden"]
    real_state = guide._state
    monkeypatch.setattr(guide, "_state", lambda db, user_id: (None, {}))  # as if the other request hadn't saved yet
    data = _guide(owner_client)
    assert data["hidden"]  # what the other request stored is kept, and nothing failed
    monkeypatch.setattr(guide, "_state", real_state)
    assert _guide(owner_client)["hidden"]
    # Showing it again while "nothing is stored" replaces the stored state instead of failing.
    monkeypatch.setattr(guide, "_state", lambda db, user_id: (None, {}))
    assert owner_client.post("/api/guide/show").status_code == 200
    monkeypatch.setattr(guide, "_state", real_state)
    assert not _guide(owner_client)["hidden"]


def test_someone_who_did_everything_before_never_sees_it(owner_client):
    account_id = connect("youtube", "UC9")
    with session_scope() as db:
        project = _project(db)
        _published(db, _package(db, _clip(db, project)))
        account = db.get(SocialAccount, account_id)
        assert account is not None
    data = _guide(owner_client)
    assert data["finished"] and data["hidden"]
    # A Short that went out also proves the account works, without a Test.
    assert _steps(data)["test"]["done"] and "already went out" in _steps(data)["test"]["detail"]


def test_optional_steps_and_the_speech_model_note(owner_client):
    with session_scope() as db:
        project = _project(db)
        for _ in range(3):
            _clip(db, project, rendered_at=False, rating=1)
        db.add(ProviderConnection(provider_type="ollama", name="Local AI on this PC", is_local=True))
        _beat(db, engines=())
    data = _guide(owner_client)
    extras = {e["key"]: e for e in data["extras"]}
    assert extras["ai"]["done"] and "Local AI on this PC" in extras["ai"]["detail"]
    assert not extras["rate"]["done"] and extras["rate"]["progress"] == {"value": 3, "goal": 10}
    assert "3 of 10 rated" in extras["rate"]["detail"]
    # No speech model yet: the first video downloads it by itself (said, not a step).
    assert any("downloads its speech model" in note for note in data["notes"]) and data["total"] == 5


def test_without_automatic_downloads_an_admin_gets_the_model_step(owner_client, monkeypatch):
    from clipforge.config import get_settings

    monkeypatch.setenv("CLIPFORGE_AUTO_DOWNLOAD_SPEECH_MODEL", "false")
    get_settings.cache_clear()
    try:
        with session_scope() as db:
            _beat(db, engines=())
        data = _guide(owner_client)
        assert data["steps"][0]["key"] == "speech" and data["total"] == 6
    finally:
        get_settings.cache_clear()


def test_a_test_result_is_kept_on_the_account_and_listed(owner_client):
    from clipforge.publishing import account_test

    account_id = connect("youtube", "UC77")
    account_test.remember(account_id, {"ok": True, "mode": "upload", "summary": "Working: nothing was posted."})
    account_test.remember(uuid.uuid4(), {"ok": True})  # an account that's gone: nothing happens
    listed = owner_client.get("/api/connections").json()["accounts"]
    last = next(a for a in listed if a["id"] == str(account_id))["meta"]["last_test"]
    assert last["ok"] is True and last["mode"] == "upload" and last["at"]
    # A test of an account that no longer exists still answers in plain words.
    result = account_test.run(uuid.uuid4(), "check")
    assert result["ok"] is False and "not connected any more" in result["summary"]


# ------------------------------------------------------------------ the report
NOW = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)


def _report(db, *, day=None, zone="UTC", now=NOW) -> dict:
    return daily_report.build(db, day=day, zone=ZoneInfo(zone), now=now)


def test_long_reasons_are_cut_on_a_whole_word():
    text = "Could not download the faster-whisper model: 403 Forbidden (agent proxy: no rule allows this host)"
    short = daily_report.cut(text, 60)
    assert short == "Could not download the faster-whisper model: 403 Forbidden…"
    assert daily_report.cut("  Fine,\n  thanks. ", 60) == "Fine, thanks."
    assert daily_report.cut("x" * 100, 20) == "x" * 19 + "…"  # one long word: cut it anyway
    assert daily_report.sentence("It failed") == "It failed."
    assert [daily_report.sentence(t) for t in ("Done.", "Cut…", "Why?")] == ["Done.", "Cut…", "Why?"]


def test_a_quiet_day_says_so(owner_client):
    r = owner_client.get("/api/report/day", params={"tz": "UTC"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["is_today"] and data["label"] == "Today" and data["timezone"] == "UTC"
    assert data["headline"] == "Nothing has happened yet today."
    assert data["posted"] == [] and data["failed"] == [] and data["videos"] == []
    # No worker in the tests: the report says nothing is being made or posted.
    assert "worker" in [n["kind"] for n in data["needs_you"]]


def test_posted_failed_and_made_are_reported_with_what_to_do(db, monkeypatch):
    monkeypatch.setattr(daily_report, "LOW_DISK_BYTES", 0)  # whatever this machine's disk has free
    _beat(db, at=NOW)
    morning = NOW - timedelta(hours=5)
    project = _project(db, title="Podcast 12", created_at=morning)
    clip = _clip(db, project, rendered_at=morning)
    _clip(db, project, title="Clip two", rendered_at=morning)
    published = _published(db, _package(db, clip), at=NOW - timedelta(hours=2))
    db.add(MetricSnapshot(publication_id=published.id, platform="youtube", metrics={"views": 120}, source="youtube"))
    tiktok = _package(db, clip, platform="tiktok", title="Tip for TikTok")
    _published(db, tiktok, at=NOW - timedelta(hours=1), verification={"draft": True}, url=None, status="in_inbox")
    failed_pkg = _package(db, clip, platform="instagram", status="failed", title="Reel one")
    reauth = _failed_job(db, "workflow.publish", code="reauth", message="Instagram access expired; reconnect the account.",
                         payload={"package_id": str(failed_pkg.id)}, at=NOW - timedelta(hours=3))
    broken = _project(db, title="Silent film", status="failed", created_at=morning)
    _failed_job(db, "workflow.video", code="no_highlights", message="I couldn't find complete, self-contained moments.",
                project_id=broken.id, at=NOW - timedelta(hours=4))
    _failed_job(db, "analytics.collect", code="analytics", message="Analytics unavailable", at=NOW)  # housekeeping

    data = _report(db)
    # The TikTok draft is listed with what went out, but it isn't posted until the creator posts it.
    assert data["summary"] == {"posted": 1, "in_inbox": 1, "failed_posts": 1, "failed_videos": 1, "failed": 2,
                               "shorts_made": 2, "videos_added": 2, "videos_in_progress": 0, "needs_you": 0, "views": 120}
    assert data["headline"] == ("1 Short posted, 1 draft sent to your TikTok inbox, 1 post failed, 2 Shorts made and "
                                "1 video could not be made.")
    youtube, draft = data["posted"]
    assert youtube["platform_name"] == "YouTube" and youtube["views"] == 120 and youtube["tag"] == "private"
    assert draft["tag"] == "draft in your TikTok inbox" and "open TikTok" in draft["note"]
    post, video = sorted(data["failed"], key=lambda f: f["kind"])
    assert post["kind"] == "post" and post["title"] == "Reel one" and post["platform_name"] == "Instagram"
    assert "reconnect" in post["why"] and post["fix"]["action"] == {"label": "Reconnect", "href": "/settings#connections"}
    assert post["retry_job_id"] == str(reauth.id) and not post["resolved"]
    assert video["kind"] == "video" and "longer video" in video["fix"]["what"] and video["retry_job_id"] is None
    assert {v["title"]: v["shorts"] for v in data["videos"]} == {"Podcast 12": 2, "Silent film": 0}


def test_the_same_post_failing_twice_is_one_line_and_a_fixed_one_is_marked(db):
    _beat(db, at=NOW)
    clip = _clip(db, _project(db, created_at=NOW - timedelta(days=3)), rendered_at=NOW - timedelta(days=3))
    package = _package(db, clip, status="failed")
    for hours in (3, 2):
        _failed_job(db, "workflow.publish", code="platform", message="YouTube said no.",
                    payload={"package_id": str(package.id)}, at=NOW - timedelta(hours=hours))
    data = _report(db)
    assert len(data["failed"]) == 1 and data["failed"][0]["times"] == 2
    assert data["summary"]["shorts_made"] == 0  # made on another day
    _published(db, package, at=NOW - timedelta(hours=1))
    data = _report(db)
    assert data["failed"][0]["resolved"] and data["failed"][0]["retry_job_id"] is None
    assert data["summary"]["failed"] == 0 and data["headline"] == "1 Short posted."


def test_a_video_still_being_made_is_added_in_the_headline(db):
    _beat(db, at=NOW)
    _project(db, title="Long talk", status="running", created_at=NOW - timedelta(hours=1))
    data = _report(db)
    assert data["summary"]["videos_in_progress"] == 1 and data["headline"] == "1 video added."


def test_the_same_video_failing_the_same_way_again_is_one_line(db):
    _beat(db, at=NOW)
    attempts = []
    for hours in (5, 4, 3):  # the owner tried the same file three times
        project = _project(db, title="talk.mp4", status="failed", created_at=NOW - timedelta(hours=hours, minutes=5))
        attempts.append(_failed_job(db, "workflow.video", code="transcribe", message="No speech model is installed.",
                                    project_id=project.id, at=NOW - timedelta(hours=hours)))
    other = _project(db, title="podcast.mp4", status="failed", created_at=NOW - timedelta(hours=2, minutes=5))
    _failed_job(db, "workflow.video", code="transcribe", message="No speech model is installed.",
                project_id=other.id, at=NOW - timedelta(hours=2))
    data = _report(db)
    talk = [f for f in data["failed"] if f["title"] == "talk.mp4"]
    assert len(talk) == 1 and talk[0]["times"] == 3
    assert talk[0]["retry_job_id"] == str(attempts[-1].id)  # Retry re-runs the latest attempt
    assert talk[0]["fix"]["what"].startswith("Press Retry.")
    assert len(data["failed"]) == 2 and data["summary"]["failed_videos"] == 2
    assert data["headline"] == "2 videos could not be made."

    # One of the attempts worked after all (Retry on its video page): the line is marked fixed.
    db.get(Project, attempts[0].project_id).status = "ready"
    db.flush()
    talk = next(f for f in _report(db)["failed"] if f["title"] == "talk.mp4")
    assert talk["resolved"] and talk["retry_job_id"] is None


def test_days_follow_the_viewers_time_zone(db, owner_client):
    clip = _clip(db, _project(db), rendered_at=False)
    _published(db, _package(db, clip), at=datetime(2026, 12, 5, 20, 0, tzinfo=UTC))  # 01:00 on the 6th in Karachi
    assert len(_report(db, day=date(2026, 12, 5), zone="UTC")["posted"]) == 1
    assert len(_report(db, day=date(2026, 12, 5), zone="Asia/Karachi")["posted"]) == 0
    karachi = _report(db, day=date(2026, 12, 6), zone="Asia/Karachi")
    assert len(karachi["posted"]) == 1 and karachi["label"] == "Today"
    assert _report(db, day=date(2026, 12, 5))["label"] == "Yesterday"
    assert _report(db, day=date(2026, 11, 3))["label"] == "Tuesday 3 November"
    start, end = daily_report.bounds(date(2026, 3, 29), ZoneInfo("Europe/London"))  # clocks go forward
    assert end - start == timedelta(hours=23)
    # Over the API: an unknown zone falls back to Settings → Publishing; bad and future dates are refused.
    db.commit()
    assert owner_client.get("/api/report/day", params={"date": "2026-12-05", "tz": "Mars/Base"}).status_code == 200
    assert owner_client.get("/api/report/day", params={"date": "yesterday"}).status_code == 400
    future = owner_client.get("/api/report/day", params={"date": "2999-01-01"})
    assert future.status_code == 400 and future.json()["error"]["message"] == "That day hasn't happened yet."


def test_needs_you_lists_what_needs_the_owner_now(db):
    app_settings.update_section(db, "control", {"emergency_stop": True})
    account_id = connect("instagram", "ig-1")
    project = _project(db, title="Weekly vlog")
    clip = _clip(db, project)
    _package(db, clip, status="missed")
    db.add(Job(type="workflow.video", status="waiting", project_id=project.id,
               checkpoint={"waiting": {"type": "approval", "packages": [{"package_id": "a"}, {"package_id": "b"}]}}))
    db.flush()
    with session_scope() as other:
        other.get(SocialAccount, account_id).status = "reauth_required"
    db.expire_all()
    data = _report(db, now=utcnow())
    kinds = [n["kind"] for n in data["needs_you"]]
    assert kinds[0] == "stopped"
    assert {"worker", "reconnect", "missed", "approval"} <= set(kinds)
    approval = next(n for n in data["needs_you"] if n["kind"] == "approval")
    assert "Weekly vlog" in approval["title"] and "2 Shorts to review" in approval["detail"]
    assert next(n for n in data["needs_you"] if n["kind"] == "missed")["title"] == "1 post missed its time"
    # A past day lists only what happened then.
    past = _report(db, day=utcnow().date() - timedelta(days=1), now=utcnow())
    assert past["needs_you"] == [] and past["upcoming"] == []


def test_coming_up_and_full_automation(db):
    _beat(db)
    clip = _clip(db, _project(db))
    _package(db, clip, status="scheduled", title="Tomorrow's tip", scheduled_at=NOW + timedelta(hours=5))
    _package(db, clip, platform="tiktok", status="scheduled", title="Next week", scheduled_at=NOW + timedelta(days=6))
    app_settings.update_section(db, "automation", {"enabled": True})
    run = AutomationRun(status="done", summary={"notes": ["No trending topic matched your niche this time."]},
                        started_at=NOW - timedelta(hours=6))
    failed = AutomationRun(status="failed", error="YouTube quota used up", started_at=NOW - timedelta(hours=1))
    db.add_all([run, failed])
    db.flush()
    db.add(AutomationPick(run_id=run.id, source_key="youtube:abc", topic="money tips", rights="cc_by"))
    db.flush()
    data = _report(db)
    assert [u["title"] for u in data["upcoming"]] == ["Tomorrow's tip"]
    auto = data["automation"]
    assert auto["enabled"] and auto["runs"] == 2 and auto["notes"] == ["No trending topic matched your niche this time."]
    assert auto["picked"] == [{"title": "youtube:abc", "topic": "money tips", "rights": "Creative Commons (credited)",
                               "project_id": None}]
    assert auto["failed"][0]["why"] == "YouTube quota used up."


# ------------------------------------------------------------------ Brain Chat
def test_brain_chat_answers_what_happened_today(owner_client):
    from clipforge.brain import intents

    assert intents.parse("What happened today?").intent == "today"
    assert intents.parse("what did you post yesterday?").days_ago == 1
    assert intents.parse("Post clip 1 today at 6pm").intent == "publish"  # an order, not a question
    with session_scope() as db:
        clip = _clip(db, _project(db))
        _published(db, _package(db, clip, title="Best tip"))
    conversation = owner_client.post("/api/chat/conversations", json={}).json()["id"]
    reply = owner_client.post(f"/api/chat/conversations/{conversation}/messages",
                              json={"text": "what happened today?", "timezone": "UTC"}).json()
    assert reply["meta"]["intent"] == "today"
    assert reply["content"].startswith("Today: 1 Short posted")
    assert "• “Best tip” on YouTube (private)" in reply["content"]
    assert {"type": "link", "href": "/today", "label": "Open the full report"} in reply["meta"]["cards"]
    yesterday = owner_client.post(f"/api/chat/conversations/{conversation}/messages",
                                  json={"text": "what happened yesterday?", "timezone": "UTC"}).json()
    assert yesterday["content"].startswith("Yesterday: Nothing happened on this day.")
    assert yesterday["meta"]["cards"][0]["href"].startswith("/today?date=")


def test_brain_chat_keeps_failures_short(owner_client):
    long = "No speech model is installed and downloading one failed (" + "Could not download the model: 403 Forbidden; " * 8
    with session_scope() as db:
        for _ in range(2):  # the same file tried twice
            project = _project(db, title="talk.mp4", status="failed")
            _failed_job(db, "workflow.video", code="transcribe", message=long, project_id=project.id)
    conversation = owner_client.post("/api/chat/conversations", json={}).json()["id"]
    reply = owner_client.post(f"/api/chat/conversations/{conversation}/messages",
                              json={"text": "what happened today?", "timezone": "UTC"}).json()
    lines = [line for line in reply["content"].splitlines() if "talk.mp4" in line]
    assert len(lines) == 1 and lines[0].startswith("• “talk.mp4” (failed 2 times): No speech model is installed")
    assert "…" in lines[0] and "Press Retry." in lines[0] and len(lines[0]) < 400
