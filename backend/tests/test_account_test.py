"""Settings → Accounts → Test: a quick check, or one test upload that is never posted
(publishing/account_test.py).

CONTRACT tests against the local fakes of the documented platform APIs (tests/fakes/). They prove
what CLIPFORGE sends and that it never publishes; a real test upload needs the owner's own accounts.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from clipforge.db.base import session_scope
from clipforge.db.models import Job, PlatformQuotaUsage, SocialAccount
from clipforge.jobs.worker import Worker
from clipforge.platforms import google
from clipforge.publishing import account_test
from tests.conftest import connect
from tests.test_social_platforms import _account, _later, social  # noqa: F401 - the fake TikTok/Facebook/Pinterest

pytestmark = pytest.mark.contract


@pytest.fixture(autouse=True)
def _fast_polls(monkeypatch):
    monkeypatch.setattr(account_test, "POLL_S", 0.05)


def _quota_units() -> int:
    with session_scope() as db:
        row = db.execute(select(PlatformQuotaUsage)).scalar_one_or_none()
        return row.units if row else 0


def _labels(result: dict) -> list[str]:
    return [s["label"] for s in result["steps"]]


# ------------------------------------------------------------------ YouTube
def test_youtube_test_upload_is_private_and_deleted_again(platforms):
    account_id = connect("youtube", "UC_OWNER")
    result = account_test.run(account_id, "upload")
    assert result["ok"], result
    assert _labels(result) == ["Sign in", "Read the channel", "YouTube quota left today", "Upload the test video",
                               "YouTube received it", "Delete it again"]
    (upload,) = platforms.uploads.values()
    assert upload["meta"]["status"]["privacyStatus"] == "private"
    assert 100_000 < upload["total"] < 5_000_000  # a real (small) video file
    assert len(platforms.deleted_videos) == 1 and platforms.uploaded_videos == {}
    assert result["left_behind"] is None
    assert _quota_units() == 1 + account_test.YOUTUBE_TEST_COST  # the check, the upload, one status read, the delete


def test_youtube_quick_check_uploads_nothing(platforms):
    account_id = connect("youtube", "UC_OWNER")
    result = account_test.run(account_id, "check")
    assert result["ok"] and result["summary"].startswith("Working")
    assert result["steps"][1]["detail"] == "Owner Channel"
    assert platforms.uploads == {} and _quota_units() == 1


def test_youtube_test_upload_is_refused_when_the_quota_is_low(platforms):
    account_id = connect("youtube", "UC_OWNER")
    with session_scope() as db:
        for _ in range(5):
            google.record_quota(db, "videos.insert")  # 8,000 of 10,000 used
        google.record_quota(db, "captions.download")
        google.record_quota(db, "search.list")
        for _ in range(4):
            google.record_quota(db, "captions.update")  # 9,800 + 1,800 > 10,000 - test cost
    result = account_test.run(account_id, "upload")
    assert not result["ok"] and result["steps"][-1]["label"] == "YouTube quota"
    assert "Quick check" in result["summary"]
    assert platforms.uploads == {}


def test_a_youtube_test_video_that_cannot_be_deleted_is_reported(platforms):
    account_id = connect("youtube", "UC_OWNER")
    platforms.delete_error = "insufficientPermissions"
    result = account_test.run(account_id, "upload")
    assert result["ok"]  # posting works; only the clean-up failed
    assert result["steps"][-1] == {"label": "Delete it again", "ok": False,
                                   "detail": result["steps"][-1]["detail"]}
    (video_id,) = platforms.uploaded_videos
    assert f"https://studio.youtube.com/video/{video_id}/edit" in result["left_behind"]


def test_youtube_channel_upload_limit_is_not_called_a_connection_problem(platforms):
    account_id = connect("youtube", "UC_OWNER")
    platforms.insert_error = "uploadLimitExceeded"
    result = account_test.run(account_id, "upload")
    assert not result["ok"] and not result["reconnect"]
    assert "daily upload limit" in result["summary"] and "tomorrow" in result["summary"]


# ------------------------------------------------------------------ Instagram
def test_instagram_test_upload_is_processed_but_never_published(platforms):
    account_id = connect("instagram", platforms.ig_user_id, meta={"account_type": "BUSINESS", "username": "owner_reels"})
    result = account_test.run(account_id, "upload")
    assert result["ok"], result
    (container,) = platforms.containers.values()
    assert container["params"]["upload_type"] == "resumable" and container["uploaded"]
    assert platforms.published == {} and platforms.publish_calls == []
    assert "1 of 50" in next(s["detail"] for s in result["steps"] if s["label"] == "Posting limit")


def test_instagram_personal_accounts_are_explained(platforms, monkeypatch):
    from clipforge.platforms import instagram

    account_id = connect("instagram", platforms.ig_user_id, meta={"account_type": "BUSINESS"})
    monkeypatch.setattr(instagram, "me", lambda token: {"username": "owner", "account_type": "PERSONAL"})
    result = account_test.run(account_id, "upload")
    assert not result["ok"] and "professional" in result["summary"]
    assert platforms.containers == {}  # nothing was uploaded


# ------------------------------------------------------------------ Facebook, Pinterest, TikTok
def test_facebook_test_reel_is_never_finished_and_is_deleted(social):  # noqa: F811
    account_id = _account("facebook", "111", {"access_token": "fb-page-111"}, {"page_name": "Moey Clips"})
    result = account_test.run(account_id, "upload")
    assert result["ok"], result
    assert result["steps"][1] == {"label": "Read the Page", "ok": True, "detail": "Moey Clips"}
    assert social.facebook_deleted and social.facebook_reels == {}
    finishes = [r for r in social.requests if r["query"].get("upload_phase") == "finish"]
    assert finishes == []  # never posted


def test_pinterest_test_upload_makes_no_pin(social):  # noqa: F811
    account_id = _account("pinterest", "moeyclips", {"access_token": "pin-access", "refresh_token": "pin-refresh",
                                                     "expires_at": _later()}, {"board_id": "b-1"})
    result = account_test.run(account_id, "upload")
    assert result["ok"], result
    assert any(m["uploaded"] for m in social.pinterest_media.values())
    assert social.pins == []


def test_pinterest_without_a_board_says_what_to_do(social):  # noqa: F811
    account_id = _account("pinterest", "moeyclips", {"access_token": "pin-access", "refresh_token": "pin-refresh",
                                                     "expires_at": _later()})
    result = account_test.run(account_id, "check")
    assert not result["ok"] and "Pick the board" in result["summary"]


def test_tiktok_test_upload_goes_to_the_inbox_as_a_draft(social):  # noqa: F811
    account_id = _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh",
                                                  "expires_at": _later()}, {"username": "moey"})
    result = account_test.run(account_id, "upload")
    assert result["ok"], result
    (upload,) = social.tiktok_uploads.values()
    assert upload["direct"] is False and upload["received"] == upload["source"]["video_size"]
    assert "TikTok inbox" in result["left_behind"]


# ------------------------------------------------------------------ problems, in plain words
def test_a_lost_sign_in_asks_to_reconnect(social):  # noqa: F811
    account_id = _account("facebook", "111", {"access_token": "fb-page-expired"})
    result = account_test.run(account_id, "check")
    assert not result["ok"] and result["reconnect"]
    assert "Reconnect the account" in result["summary"]
    with session_scope() as db:  # the account list and the dashboard say so too
        assert db.get(SocialAccount, account_id).status == "reauth_required"


def test_a_refused_youtube_sign_in_is_marked_and_a_working_test_clears_it(platforms):
    account_id = connect("youtube", "UC_OWNER")
    platforms.auth_error = True
    result = account_test.run(account_id, "upload")
    assert not result["ok"] and result["reconnect"] and "Reconnect the account" in result["summary"]
    with session_scope() as db:
        assert db.get(SocialAccount, account_id).status == "reauth_required"
    platforms.auth_error = False  # reconnected
    assert account_test.run(account_id, "check")["ok"]
    with session_scope() as db:
        assert db.get(SocialAccount, account_id).status == "connected"


def test_a_missing_permission_does_not_mark_the_account(platforms):
    account_id = connect("youtube", "UC_OWNER")
    platforms.insert_error = "forbidden"  # 403: the sign-in works, it just may not upload
    result = account_test.run(account_id, "upload")
    assert not result["ok"] and "missing a permission" in result["summary"]
    with session_scope() as db:
        assert db.get(SocialAccount, account_id).status == "connected"


def test_a_missing_token_marks_the_account_for_reconnecting(social):  # noqa: F811
    account_id = _account("facebook", "111", {})
    result = account_test.run(account_id, "check")
    assert not result["ok"] and result["reconnect"] and result["steps"][-1]["label"] == "Sign in"
    with session_scope() as db:
        assert db.get(SocialAccount, account_id).status == "reauth_required"


def test_an_unknown_account_is_reported():
    result = account_test.run(uuid.uuid4(), "check")
    assert not result["ok"] and "not connected" in result["summary"]


# ------------------------------------------------------------------ the API and the job
def test_settings_runs_a_check_at_once_and_an_upload_as_a_job(owner_client, social):  # noqa: F811
    account_id = _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh",
                                                  "expires_at": _later()})
    listed = owner_client.get("/api/connections").json()
    tiktok_row = next(a for a in listed["accounts"] if a["id"] == str(account_id))
    assert "TikTok inbox" in tiktok_row["test_upload"]

    checked = owner_client.post(f"/api/connections/{account_id}/test", json={"mode": "check"})
    assert checked.status_code == 200 and checked.json()["ok"], checked.text
    assert social.tiktok_uploads == {}

    started = owner_client.post(f"/api/connections/{account_id}/test", json={"mode": "upload"})
    assert started.status_code == 200, started.text
    job_id = started.json()["job_id"]
    import clipforge.handlers  # noqa: F401 - registers the job handlers, as `clipforge worker` does

    Worker(["default"], worker_id="test-account").run(idle_exit_s=3)
    job = owner_client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "completed" and job["result"]["ok"], job.get("error")
    assert any(e["message"] == "TikTok received it" for e in job["events"])
    with session_scope() as db:
        assert db.get(Job, uuid.UUID(job_id)).type == "account.test"

    assert owner_client.post(f"/api/connections/{uuid.uuid4()}/test", json={"mode": "check"}).status_code == 404
    assert owner_client.post(f"/api/connections/{account_id}/test", json={"mode": "post"}).status_code == 422
