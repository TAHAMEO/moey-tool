"""YouTube quota saver: what used the day's quota, how many Shorts still fit, a warning when the Shorts
waiting today don't fit, YouTube's own "quota exceeded" trusted over CLIPFORGE's count, a configurable
daily quota, and trend searches that stop early to keep room for the Shorts waiting to upload."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from clipforge.automation import trends
from clipforge.db.base import session_scope
from clipforge.db.models import OutputPackage, PlatformQuotaUsage
from clipforge.platforms import google
from clipforge.platforms.http import PlatformError
from clipforge.publishing import schedule
from clipforge.services import app_settings
from tests.conftest import connect
from tests.test_publishing import _make_package


def test_quota_status_counts_what_used_it_and_how_many_shorts_fit(db):
    for op in ("videos.insert", "captions.insert", "thumbnails.set", "search.list", "search.list"):
        google.record_quota(db, op)
    status = google.quota_status(db)
    # Uploads and searches have daily limits of their own (100 each) and cost none of the shared 10,000 units.
    assert status["used"] == 400 + 50 and status["remaining"] == 10_000 - status["used"]
    assert status["by_operation"] == {"captions.insert": 400, "thumbnails.set": 50}
    assert next(iter(status["by_operation"])) == "captions.insert"  # biggest first
    assert status["uploads"] == {"used": 1, "limit": 100} and status["searches"] == {"used": 2, "limit": 100}
    assert google.UPLOAD_COST == 400 + 50 + 50 + 4
    assert status["uploads_left"] == status["remaining"] // google.UPLOAD_COST == 18
    assert status["warning"] is None
    # More Shorts waiting today than fit: warned.
    assert "only about 18 fit" in google.quota_status(db, waiting_uploads=20)["warning"]


def test_uploads_stop_at_their_own_daily_limit(db):
    app_settings.update_section(db, "publishing", {"youtube_daily_uploads": 2})
    google.record_quota(db, "videos.insert")
    assert google.can_upload(db, margin=500) and google.quota_status(db)["uploads_left"] == 1
    google.record_quota(db, "videos.insert")
    assert not google.can_upload(db) and google.quota_remaining(db) == 10_000
    for _ in range(100):
        google.record_quota(db, "search.list")
    assert google.calls_left(db, "search.list") == 0


def test_units_an_older_version_counted_today_are_not_uploads(db):
    """Updated in the middle of a day: 0.8.0 wrote 1,600 units per upload under the plain name."""
    google.record_quota(db, "videos.list")
    row = db.execute(select(PlatformQuotaUsage)).scalar_one()
    row.operations, row.units = {"videos.insert": 3200, "videos.list": 1}, 3201
    db.flush()
    assert google.calls_left(db, "videos.insert") == 100 and google.quota_status(db)["remaining"] == 6_799


def test_youtubes_quota_exceeded_wins_over_our_count(db):
    google.record_quota(db, "videos.list")
    assert google.quota_remaining(db) == 9_999
    google.mark_quota_exhausted(db)
    assert google.quota_remaining(db) == 0
    status = google.quota_status(db)
    assert status["exhausted"] is True and status["uploads_left"] == 0 and "used up" in status["warning"]


def test_daily_quota_can_be_raised(db):
    app_settings.update_section(db, "publishing", {"youtube_daily_quota": 50_000})
    assert google.quota_remaining(db) == 50_000
    assert google.quota_status(db)["uploads_left"] == 50_000 // google.UPLOAD_COST
    with pytest.raises(app_settings.SettingsError):
        app_settings.update_section(db, "publishing", {"youtube_daily_quota": 10})


@pytest.mark.contract
def test_trend_searches_keep_room_for_the_shorts_waiting_today(platforms, tmp_path, owner_client):
    connect("youtube", "UC_OWNER")
    packages = [_make_package(tmp_path, "youtube", noise=True) for _ in range(3)]
    with session_scope() as db:
        assert trends.upload_reserve(db) == trends.QUOTA_RESERVE  # nothing waiting: the usual reserve
        for package_id in packages:
            db.get(OutputPackage, package_id).status = "approved"
    with session_scope() as db:
        assert schedule.youtube_uploads_waiting(db) == 3
        assert trends.upload_reserve(db) == 3 * google.UPLOAD_COST
        for _ in range(22):  # 8,800 used, 1,200 left: more than the usual reserve,
            google.record_quota(db, "captions.insert")  # but 3 waiting Shorts need 1,512
        auth = trends.youtube_auth(db)
        with pytest.raises(PlatformError) as err:
            trends.youtube_search(db, auth, "pricing", "US")
        assert err.value.reason == "quota_reserve"
    body = owner_client.get("/api/connections").json()
    quota = body["youtube_quota"]
    assert quota["waiting_uploads"] == 3 and quota["uploads_left"] == 2
    assert "3 Shorts are waiting but only about 2 fit" in quota["warning"]
    assert body["youtube_quota_remaining"] == 1_200  # the old field stays for older pages
