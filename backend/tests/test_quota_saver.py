"""YouTube quota saver: what used the day's quota, how many Shorts still fit, a warning when the Shorts
waiting today don't fit, YouTube's own "quota exceeded" trusted over CLIPFORGE's count, a configurable
daily quota, and trend searches that stop early to keep room for the Shorts waiting to upload."""

from __future__ import annotations

import pytest

from clipforge.automation import trends
from clipforge.db.base import session_scope
from clipforge.db.models import OutputPackage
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
    assert status["used"] == 1600 + 400 + 50 + 200 and status["remaining"] == 10_000 - status["used"]
    assert status["by_operation"] == {"videos.insert": 1600, "captions.insert": 400, "search.list": 200, "thumbnails.set": 50}
    assert next(iter(status["by_operation"])) == "videos.insert"  # biggest first
    assert google.UPLOAD_COST == 1600 + 400 + 50 + 50 + 4
    assert status["uploads_left"] == status["remaining"] // google.UPLOAD_COST == 3
    assert status["warning"] is None
    # More Shorts waiting today than fit: warned.
    assert "only about 3 fit" in google.quota_status(db, waiting_uploads=5)["warning"]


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
        for _ in range(3):  # 4,800 used, 5,200 left: the old fixed reserve (3,500) would still have searched,
            google.record_quota(db, "videos.insert")  # but 3 waiting Shorts need 6,312
        auth = trends.youtube_auth(db)
        with pytest.raises(PlatformError) as err:
            trends.youtube_search(db, auth, "pricing", "US")
        assert err.value.reason == "quota_reserve"
    body = owner_client.get("/api/connections").json()
    quota = body["youtube_quota"]
    assert quota["waiting_uploads"] == 3 and quota["uploads_left"] == 2
    assert "3 Shorts are waiting but only about 2 fit" in quota["warning"]
    assert body["youtube_quota_remaining"] == 5_200  # the old field stays for older pages
