"""Force publish: the owner's chosen videos go out now, ahead of other work, with no schedule and no
CLIPFORGE daily limit; platform limits (YouTube quota, channel upload limit) are waited out and the
video then goes out by itself. CONTRACT tests against the local fake of YouTube's documented API."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, select

from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import Job, OutputPackage, PlatformQuotaUsage
from clipforge.platforms import google
from clipforge.publishing import schedule
from clipforge.services import app_settings, control
from tests.conftest import connect
from tests.test_publishing import _make_package
from tests.test_scheduling import _get, _jobs, _run_default

pytestmark = pytest.mark.contract


def _force_on(**extra) -> None:
    with session_scope() as db:
        app_settings.update_section(db, "publishing", {"force_publish": True, **extra})


def _clip_of(package_id: uuid.UUID) -> str:
    with session_scope() as db:
        return str(db.get(OutputPackage, package_id).clip_id)


def test_force_publish_must_be_switched_on(platforms, tmp_path, owner_client):
    connect("youtube", "UC_OWNER")
    package_id = _make_package(tmp_path, "youtube")
    off = owner_client.post("/api/packages/force-publish", json={"package_ids": [str(package_id)]})
    assert off.status_code == 409 and off.json()["error"]["code"] == "force_off"
    assert _jobs(package_id) == []
    _force_on(policy="draft_only")
    drafts = owner_client.post("/api/packages/force-publish", json={"package_ids": [str(package_id)]})
    assert drafts.status_code == 409 and drafts.json()["error"]["code"] == "draft_only"
    empty = owner_client.post("/api/packages/force-publish", json={})
    assert empty.status_code == 400


def test_forced_videos_skip_the_daily_limit_and_go_first(platforms, tmp_path, owner_client):
    connect("youtube", "UC_OWNER")
    _force_on(max_per_day_youtube=0)  # CLIPFORGE's own limit: nothing a day — unless forced
    normal = _make_package(tmp_path, "youtube", noise=True)  # a different file (same file = duplicate)
    forced = _make_package(tmp_path, "youtube")
    assert owner_client.post(f"/api/packages/{normal}/publish").status_code == 200
    res = owner_client.post("/api/packages/force-publish", json={"clip_ids": [_clip_of(forced)], "platforms": ["youtube"]})
    assert res.status_code == 200, res.text
    body = res.json()
    assert [s["package_id"] for s in body["started"]] == [str(forced)] and body["skipped"] == []
    job = _jobs(forced)[0]
    assert job.priority == schedule.FORCE_PRIORITY < schedule.PUBLISH_PRIORITY and job.max_attempts == schedule.FORCE_ATTEMPTS
    _run_default()  # one job: the forced one goes first, although it was asked for later
    assert _get(forced).status == "published" and _get(forced).force is True
    assert _get(normal).status == "approved"
    _run_default()  # the normal one meets the daily limit (0) and waits for tomorrow
    assert _get(normal).status == "scheduled"
    waiting = [j for j in _jobs(normal) if j.status == "queued"]
    assert waiting and waiting[0].run_after > utcnow() + timedelta(minutes=30)
    # Forcing it again: already-published videos are skipped, with the reason.
    again = owner_client.post("/api/packages/force-publish", json={"package_ids": [str(forced), str(normal)]}).json()
    assert [s["package_id"] for s in again["skipped"]] == [str(forced)] and "Already published" in again["skipped"][0]["reason"]
    assert [s["package_id"] for s in again["started"]] == [str(normal)]
    assert _get(normal).scheduled_at is None and _get(normal).status == "approved"
    _run_default()  # forced now: the daily limit no longer holds it back
    assert _get(normal).status == "published"


def test_forced_video_waits_for_the_quota_reset_then_goes_out(platforms, tmp_path, owner_client):
    from zoneinfo import ZoneInfo

    connect("youtube", "UC_OWNER")
    _force_on()
    package_id = _make_package(tmp_path, "youtube")
    platforms.quota_exceeded = True
    assert owner_client.post("/api/packages/force-publish", json={"package_ids": [str(package_id)]}).status_code == 200
    _run_default()
    later = [j for j in _jobs(package_id) if j.status == "queued"]
    assert len(later) == 1 and later[0].priority == schedule.FORCE_PRIORITY
    assert later[0].status_label == "Waiting for the platform's limit to reset"
    reset = later[0].run_after.astimezone(ZoneInfo("America/Los_Angeles"))
    assert (reset.hour, reset.minute) == (0, 10)
    assert _get(package_id).status == "scheduled" and _get(package_id).force is True
    with session_scope() as db:
        assert google.quota_remaining(db) == 0  # YouTube's word wins: nothing more is tried today
        detail = db.execute(select(Job).where(Job.id == later[0].id)).scalar_one()
        assert detail.status_label.startswith("Waiting")
    # The video shows what it waits for.
    project = owner_client.get(f"/api/projects/{_project_of(package_id)}").json()
    pkg = project["clips"][0]["packages"][0]
    assert pkg["force"] is True and pkg["publish_job"]["label"].startswith("Waiting")
    # Next day: the quota is back and the waiting job runs by itself.
    platforms.quota_exceeded = False
    with session_scope() as db:
        db.execute(delete(PlatformQuotaUsage))
        db.get(Job, later[0].id).run_after = utcnow()
    _run_default()
    assert _get(package_id).status == "published"


def test_channel_upload_limit_is_waited_out(platforms, tmp_path, owner_client):
    connect("youtube", "UC_OWNER")
    _force_on()
    package_id = _make_package(tmp_path, "youtube")
    platforms.insert_error = "uploadLimitExceeded"
    owner_client.post("/api/packages/force-publish", json={"package_ids": [str(package_id)]})
    _run_default()
    later = [j for j in _jobs(package_id) if j.status == "queued"]
    assert len(later) == 1 and later[0].status_label == "Waiting: YouTube channel upload limit"
    assert timedelta(hours=3) < later[0].run_after - utcnow() <= timedelta(hours=4, minutes=1)
    assert _get(package_id).status == "scheduled"


def test_emergency_stop_ends_force_publishing(platforms, tmp_path, owner_client):
    connect("youtube", "UC_OWNER")
    _force_on()
    package_id = _make_package(tmp_path, "youtube")
    platforms.quota_exceeded = True
    owner_client.post("/api/packages/force-publish", json={"package_ids": [str(package_id)]})
    _run_default()
    assert _get(package_id).status == "scheduled"
    with session_scope() as db:
        control.apply(db, "emergency_stop", user_id=None)
    assert _get(package_id).status == "ready" and _get(package_id).force is False
    # While stopped, forcing is refused per platform (with the reason) instead of starting anything.
    res = owner_client.post("/api/packages/force-publish", json={"package_ids": [str(package_id)]}).json()
    assert res["started"] == [] and "switched off or stopped" in res["skipped"][0]["reason"]


def test_videos_that_failed_their_checks_are_not_forced(platforms, tmp_path, owner_client):
    from clipforge.db.models import Render

    connect("youtube", "UC_OWNER")
    _force_on()
    package_id = _make_package(tmp_path, "youtube")
    with session_scope() as db:
        render = db.get(Render, db.get(OutputPackage, package_id).render_id)
        render.quality_report = {"passed": False}
    res = owner_client.post("/api/packages/force-publish", json={"package_ids": [str(package_id)]}).json()
    assert res["started"] == [] and "quality checks" in res["skipped"][0]["reason"]
    assert _get(package_id).force is False and _jobs(package_id) == []


def _project_of(package_id: uuid.UUID) -> str:
    from clipforge.db.models import Clip

    with session_scope() as db:
        return str(db.get(Clip, db.get(OutputPackage, package_id).clip_id).project_id)


def test_whole_videos_are_forced_from_my_videos_and_the_button_switches_it_on(platforms, tmp_path, owner_client):
    connect("youtube", "UC_OWNER")
    package_id = _make_package(tmp_path, "youtube")
    project_id = _project_of(package_id)
    # Only an admin may switch it on: an editor pressing the button is refused and nothing starts.
    from sqlalchemy import update

    from clipforge.db.models import User

    with session_scope() as db:
        db.execute(update(User).values(role="editor"))
    res = owner_client.post("/api/packages/force-publish", json={"project_ids": [project_id], "turn_on": True})
    assert res.status_code == 403, res.text
    assert _get(package_id).force is not True
    with session_scope() as db:
        db.execute(update(User).values(role="owner"))
    assert owner_client.get("/api/settings").json()["publishing"]["force_publish"] is False
    # Off, but pressed with turn_on (My Videos → Force publish → pick videos): switched on and started.
    res = owner_client.post("/api/packages/force-publish", json={"project_ids": [project_id], "turn_on": True})
    assert res.status_code == 200, res.text
    assert [s["package_id"] for s in res.json()["started"]] == [str(package_id)]
    assert owner_client.get("/api/settings").json()["publishing"]["force_publish"] is True
    _run_default()
    assert _get(package_id).status == "published"


def test_brain_chat_force_publishes_and_switches_it_on(platforms, tmp_path, owner_client):
    from clipforge.brain import intents

    connect("youtube", "UC_OWNER")
    package_id = _make_package(tmp_path, "youtube")
    conv = owner_client.post("/api/chat/conversations", json={}).json()["id"]
    reply = owner_client.post(f"/api/chat/conversations/{conv}/messages", json={"text": "force publish all my videos"}).json()
    assert reply["meta"]["intent"] == "publish", reply
    assert "Force publish is now on" in reply["content"] and "Force publishing 1 post" in reply["content"]
    assert _get(package_id).force is True
    _run_default()
    assert _get(package_id).status == "published"
    # The setting and questions about it are not orders to publish.
    assert intents.parse("turn off force publish").intent == "edit"
    assert intents.parse("what is force publish?").intent != "publish"
    assert intents.parse("please force publish clip 3 to youtube").clip_refs == [3]
    # "turn force publish off/on" switches the setting itself — no AI model needed.
    assert intents.parse("turn force publish off").force_switch is False
    assert intents.parse("enable force publish").force_switch is True
    reply = owner_client.post(f"/api/chat/conversations/{conv}/messages", json={"text": "turn force publish off"}).json()
    assert "Force publish is now off" in reply["content"], reply
    assert owner_client.get("/api/settings").json()["publishing"]["force_publish"] is False
    reply = owner_client.post(f"/api/chat/conversations/{conv}/messages", json={"text": "switch force publish on"}).json()
    assert "Force publish is now on" in reply["content"], reply
    assert owner_client.get("/api/settings").json()["publishing"]["force_publish"] is True


@pytest.mark.parametrize("text,intent,force,switch", [
    ("publish clip 2 but don't force it", "publish", False, None),
    ("publish clip 1, no need to force it", "publish", False, None),
    ("did you turn force publish off?", "question", False, None),
    ("is force publish on?", "question", False, None),
    ("force publish clip 2 and turn off the music", "publish", True, None),
    ("can you turn on force publish?", "edit", False, True),
    ("switch force publish off", "edit", False, False),
    ("disable force publishing", "edit", False, False),
    ("force publish now, not later", "publish", True, None),
])
def test_what_counts_as_a_force_publish_order(text, intent, force, switch):
    from clipforge.brain import intents

    parsed = intents.parse(text)
    assert (parsed.intent, parsed.force, parsed.force_switch) == (intent, force, switch), text


def test_dont_force_it_publishes_normally_and_all_clips_means_this_video(platforms, tmp_path, owner_client):
    connect("youtube", "UC_OWNER")
    older = _make_package(tmp_path, "youtube", noise=True)
    newer = _make_package(tmp_path, "youtube")
    conv = owner_client.post("/api/chat/conversations", json={}).json()["id"]
    # A normal publish request that mentions not forcing: Force publish stays off, nothing forced.
    owner_client.post(f"/api/chat/conversations/{conv}/messages", json={"text": "publish clip 1 but don't force it"})
    assert owner_client.get("/api/settings").json()["publishing"]["force_publish"] is False
    assert _get(older).force is not True and _get(newer).force is not True
    # "all clips" is the latest video's clips, not every video's.
    reply = owner_client.post(f"/api/chat/conversations/{conv}/messages", json={"text": "force publish all clips"}).json()
    assert "Force publishing 1 post" in reply["content"], reply["content"]
    assert _get(newer).force is True and _get(older).force is not True


def test_without_a_connected_account_it_says_so_instead_of_starting(platforms, tmp_path, owner_client):
    # Nothing connected (like the first day on a new PC): no "Force publishing 1 video" followed by a failed post.
    package_id = _make_package(tmp_path, "youtube")
    _force_on()
    res = owner_client.post("/api/packages/force-publish", json={"package_ids": [str(package_id)]})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["started"] == []
    assert body["skipped"][0]["reason"] == "Connect your YouTube channel in Settings → Connections first."
    assert _jobs(package_id) == [] and _get(package_id).force is not True
    # Once the channel is connected, the same press starts it.
    connect("youtube", "UC_OWNER")
    res = owner_client.post("/api/packages/force-publish", json={"package_ids": [str(package_id)]})
    assert [s["package_id"] for s in res.json()["started"]] == [str(package_id)]
