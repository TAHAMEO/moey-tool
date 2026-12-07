"""TikTok, Facebook Pages and Pinterest: sign-in, publishing and new download sources.

CONTRACT tests against a local fake of the documented APIs (tests/fakes/social_server.py) — real
posting needs the owner's own platform apps and is not claimed here.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from clipforge.config import get_settings
from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import Clip, Job, OutputPackage, Project, Publication, SocialAccount, Source
from clipforge.ingestion import public_download, resolver
from clipforge.ingestion.urls import detect
from clipforge.jobs.worker import Worker
from clipforge.media import metadata
from clipforge.platforms import tiktok
from clipforge.publishing import social_publish
from clipforge.security.crypto import read_secret_json, store_secret
from clipforge.services import app_settings
from tests.fakes.social_server import FakeSocial
from tests.test_publishing import _make_package, _publish

pytestmark = pytest.mark.contract


@pytest.fixture
def social(monkeypatch):
    with FakeSocial() as fake:
        for key in ("TIKTOK_AUTH_BASE", "TIKTOK_API_BASE", "FACEBOOK_AUTH_BASE", "FACEBOOK_GRAPH_BASE",
                    "FACEBOOK_UPLOAD_BASE", "PINTEREST_AUTH_BASE", "PINTEREST_API_BASE"):
            monkeypatch.setenv(f"CLIPFORGE_{key}", fake.base)
        monkeypatch.setenv("CLIPFORGE_PUBLIC_BASE_URL", "https://clips.example.com")
        monkeypatch.setattr(social_publish, "POLL_S", 0.05)
        get_settings.cache_clear()
        yield fake
    get_settings.cache_clear()


def _account(platform: str, external_id: str, tokens: dict, meta: dict | None = None) -> uuid.UUID:
    with session_scope() as db:
        account = SocialAccount(platform=platform, external_account_id=external_id, display_name=platform, meta=meta or {},
                                status="connected")
        db.add(account)
        db.flush()
        account.secret_id = store_secret(db, f"oauth:{platform}:{account.id}", tokens).id
        return account.id


def _later(days: float = 30) -> str:
    return (utcnow() + timedelta(days=days)).isoformat()


def _publication() -> Publication:
    with session_scope() as db:
        row = db.execute(select(Publication)).scalar_one()
        db.expunge(row)
        return row


# ------------------------------------------------------------------ connecting (one-time app + one click)
def _sign_in(owner_client, provider: str, client_id: str, secret: str, code: str):
    saved = owner_client.put(f"/api/connections/apps/{provider}", json={"client_id": client_id, "client_secret": secret})
    assert saved.status_code == 200, saved.text
    started = owner_client.post(f"/api/connections/{provider}/start", json={"origin": "https://clips.example.com"})
    assert started.status_code == 200, started.text
    query = parse_qs(urlsplit(started.json()["auth_url"]).query)
    assert query["redirect_uri"] == [f"https://clips.example.com/api/connections/{provider}/callback"]
    done = owner_client.get(f"/api/connections/{provider}/callback", params={"state": query["state"][0], "code": code},
                            follow_redirects=False)
    assert done.status_code in (302, 307) and f"connected={provider}" in done.headers["location"], done.headers.get("location")
    return query


def test_connect_tiktok_facebook_and_pinterest(owner_client, social):
    query = _sign_in(owner_client, "tiktok", "ttkey12345", "tt-secret-value-1", social.tiktok_code)
    assert query["client_key"] == ["ttkey12345"] and "video.publish" in query["scope"][0]
    _sign_in(owner_client, "facebook", "1234567890", "fb-secret-value-1", social.facebook_code)
    _sign_in(owner_client, "pinterest", "1234567", "pin-secret-value-1", social.pinterest_code)
    accounts = owner_client.get("/api/connections").json()["accounts"]
    by_platform = {}
    for a in accounts:
        by_platform.setdefault(a["platform"], []).append(a)
    assert by_platform["tiktok"][0]["display_name"] == "Moey"
    assert sorted(a["display_name"] for a in by_platform["facebook"]) == ["Moey Clips", "Moey Gaming"]  # one per Page
    pin = by_platform["pinterest"][0]
    assert pin["meta"]["board_id"] == "b-1" and len(pin["meta"]["boards"]) == 2
    picked = owner_client.patch(f"/api/connections/{pin['id']}", json={"board_id": "b-2"}).json()
    assert picked["meta"]["board_id"] == "b-2"
    assert owner_client.patch(f"/api/connections/{pin['id']}", json={"board_id": "nope"}).status_code == 400
    with session_scope() as db:
        page = db.execute(select(SocialAccount).where(SocialAccount.external_account_id == "111")).scalar_one()
        assert read_secret_json(db, page.secret_id)["access_token"] == "fb-page-111"  # the Page's own token
    apps_status = owner_client.get("/api/connections").json()["apps"]
    assert apps_status["tiktok"]["configured"] and apps_status["tiktok"]["source"] == "saved"


def test_sign_in_needs_https_or_the_relay(owner_client, social, monkeypatch):
    monkeypatch.setenv("CLIPFORGE_PUBLIC_BASE_URL", "http://localhost:3000")
    get_settings.cache_clear()
    owner_client.put("/api/connections/apps/tiktok", json={"client_id": "ttkey12345", "client_secret": "tt-secret-value-1"})
    # Nothing to host: the shared relay page is used by default, so connecting is like YouTube.
    shared = owner_client.post("/api/connections/tiktok/start", json={"origin": "http://localhost:3000"}).json()
    assert parse_qs(urlsplit(shared["auth_url"]).query)["redirect_uri"] == [get_settings().shared_relay_url]
    status = owner_client.get("/api/connections?origin=http://localhost:3000").json()["apps"]["tiktok"]
    assert status["redirect_uri"] == status["shared_relay_url"] == get_settings().shared_relay_url
    # With the shared relay switched off (and no relay of one's own), an http:// copy is refused, plainly.
    monkeypatch.setenv("CLIPFORGE_SHARED_RELAY_URL", "off")
    get_settings.cache_clear()
    refused = owner_client.post("/api/connections/tiktok/start", json={"origin": "http://localhost:3000"})
    assert refused.status_code == 400 and "relay" in refused.json()["error"]["message"]
    owner_client.put("/api/connections/apps/tiktok", json={"client_id": "ttkey12345", "client_secret": "tt-secret-value-1",
                                                           "relay_url": "https://moey.github.io/relay/connect.html"})
    started = owner_client.post("/api/connections/tiktok/start", json={"origin": "http://localhost:3000"}).json()
    query = parse_qs(urlsplit(started["auth_url"]).query)
    assert query["redirect_uri"] == ["https://moey.github.io/relay/connect.html"]
    assert query["state"][0].startswith("tiktok.") and query["state"][0].endswith(".l3000")  # where the relay forwards
    bad = owner_client.put("/api/connections/apps/tiktok", json={"client_id": "not valid!", "client_secret": "x" * 20})
    assert bad.status_code == 422
    # A copy with its own https:// address never goes through the shared relay.
    monkeypatch.setenv("CLIPFORGE_SHARED_RELAY_URL", "https://relay.example/connect.html")
    monkeypatch.setenv("CLIPFORGE_PUBLIC_BASE_URL", "https://clips.example.com")
    get_settings.cache_clear()
    owner_client.put("/api/connections/apps/tiktok", json={"client_id": "ttkey12345", "client_secret": "tt-secret-value-1"})
    direct = owner_client.post("/api/connections/tiktok/start", json={"origin": "https://clips.example.com"}).json()
    assert parse_qs(urlsplit(direct["auth_url"]).query)["redirect_uri"] == ["https://clips.example.com/api/connections/tiktok/callback"]


# ------------------------------------------------------------------ TikTok
def test_tiktok_draft_goes_to_the_inbox_in_chunks(social, tmp_path):
    _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh", "expires_at": _later()},
             {"username": "moey"})
    package_id = _make_package(tmp_path, "tiktok")
    with session_scope() as db:  # its clips are ready, as after a real run
        db.get(Project, db.get(Clip, db.get(OutputPackage, package_id).clip_id).project_id).status = "ready"
    job = _publish(package_id)
    assert job.status == "completed" and job.status_label == "In your TikTok inbox", job.error
    upload = next(iter(social.tiktok_uploads.values()))
    assert upload["direct"] is False and upload["post_info"] is None  # inbox: the creator finishes in TikTok
    assert upload["received"] == upload["source"]["video_size"] and upload["ranges"][0].startswith("bytes 0-")
    # Not published: the creator still has to post it from the TikTok app.
    pub = _publication()
    assert pub.status == "in_inbox" and pub.verification["draft"] is True and pub.external_url is None
    with session_scope() as db:
        package = db.get(OutputPackage, package_id)
        assert package.status == "in_inbox"
        assert db.get(Project, db.get(Clip, package.clip_id).project_id).status_label == "In your TikTok inbox"
        assert not db.execute(select(Job).where(Job.type == "analytics.collect")).scalars().all()  # nothing to measure yet
    # Publishing it again sends nothing: it is in the inbox already.
    again = _publish(package_id)
    assert again.status == "completed" and again.status_label == "Already in your TikTok inbox"
    assert len(social.tiktok_uploads) == 1

    # Until the creator posts it, the check finds it still waiting.
    assert social_publish.check_tiktok_inbox() == {"checked": 1, "posted": 0, "errors": 0}
    assert _publication().status == "in_inbox"
    upload["posted_from_inbox"] = True  # the creator posts it in the TikTok app
    assert social_publish.check_tiktok_inbox() == {"checked": 1, "posted": 1, "errors": 0}
    pub = _publication()
    assert pub.status == "published" and pub.verification["from_inbox"] is True
    assert pub.external_url == "https://www.tiktok.com/@moey/video/7400000000000000001"
    with session_scope() as db:
        package = db.get(OutputPackage, package_id)
        assert package.status == "published"
        assert db.get(Project, db.get(Clip, package.clip_id).project_id).status_label == "Published"
        assert db.execute(select(Job).where(Job.type == "analytics.collect")).scalars().all()  # numbers from now on
    assert social_publish.check_tiktok_inbox() == {"checked": 0, "posted": 0, "errors": 0}  # nothing left to ask


def test_tiktok_inbox_drafts_are_asked_about_for_a_week(social, tmp_path):
    _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh", "expires_at": _later()},
             {"username": "moey"})
    assert _publish(_make_package(tmp_path, "tiktok")).status == "completed"
    later = utcnow() + timedelta(days=social_publish.INBOX_CHECK_DAYS, minutes=1)
    assert social_publish.check_tiktok_inbox(now=later) == {"checked": 0, "posted": 0, "errors": 0}
    assert _publication().status == "in_inbox"  # still honest: sent to the inbox, never seen posted


def test_tiktok_direct_post_with_the_owners_privacy_choice(social, tmp_path):
    _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh", "expires_at": _later()},
             {"username": "moey"})
    with session_scope() as db:
        app_settings.update_section(db, "publishing", {"tiktok_mode": "direct", "tiktok_privacy": "PUBLIC_TO_EVERYONE",
                                                       "tiktok_allow_comments": False})
    job = _publish(_make_package(tmp_path, "tiktok"))
    assert job.status == "completed", job.error
    upload = next(iter(social.tiktok_uploads.values()))
    info = upload["post_info"]
    assert upload["direct"] and info["privacy_level"] == "PUBLIC_TO_EVERYONE"
    assert info["disable_comment"] is True and info["disable_stitch"] is True  # owner's choice; creator has stitch off
    assert info["title"].startswith("Never compete on price.") and info["video_cover_timestamp_ms"] == 500
    pub = _publication()
    assert pub.external_url == "https://www.tiktok.com/@moey/video/7400000000000000001"
    with session_scope() as db:
        assert db.execute(select(Job).where(Job.type == "analytics.collect")).scalars().all()


def test_tiktok_refuses_what_the_account_cannot_post(social, tmp_path):
    _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh", "expires_at": _later()})
    with session_scope() as db:
        app_settings.update_section(db, "publishing", {"tiktok_mode": "direct", "tiktok_privacy": "MUTUAL_FOLLOW_FRIENDS"})
    job = _publish(_make_package(tmp_path, "tiktok"))
    assert job.status == "failed" and "can't post as mutual follow friends" in job.error["message"]
    social.tiktok_max_duration = 1
    with session_scope() as db:
        app_settings.update_section(db, "publishing", {"tiktok_privacy": "SELF_ONLY"})
    job = _publish(_make_package(tmp_path, "tiktok", seconds=3))
    assert job.status == "failed" and "up to 1 s" in job.error["message"]
    assert social.tiktok_uploads == {}


def test_tiktok_posting_limit_moves_the_post_later(social, tmp_path):
    _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh", "expires_at": _later()})
    social.tiktok_spam_limit = True
    job = _publish(_make_package(tmp_path, "tiktok"))
    assert job.status == "completed" and job.status_label == "Scheduled", job.error


def test_tiktok_refreshes_an_expired_access_token(social):
    account_id = _account("tiktok", "tt-open-1", {"access_token": "tt-old", "refresh_token": "tt-refresh",
                                                  "expires_at": (utcnow() - timedelta(minutes=5)).isoformat()})
    with session_scope() as db:
        store_secret(db, "oauth-app:tiktok", {"client_id": "ttkey12345", "client_secret": "tt-secret-value-1"})
    with session_scope() as db:
        token = tiktok.access_token(db, db.get(SocialAccount, account_id))
        assert token == "tt-access-2"
        assert read_secret_json(db, db.get(SocialAccount, account_id).secret_id)["access_token"] == "tt-access-2"


def test_tiktok_chunk_plan():
    assert tiktok.chunk_plan(4 * 1024 * 1024) == (4 * 1024 * 1024, 1)  # under 5 MB: one chunk
    chunk, count = tiktok.chunk_plan(25 * 1024 * 1024)
    assert chunk == 10 * 1024 * 1024 and count == 2  # the last chunk takes the remaining 15 MB


# ------------------------------------------------------------------ Facebook
def test_facebook_reel_on_a_page(social, tmp_path):
    _account("facebook", "111", {"access_token": "fb-page-111"}, {"page_name": "Moey Clips"})
    job = _publish(_make_package(tmp_path, "facebook"))
    assert job.status == "completed", job.error
    reel = next(iter(social.facebook_reels.values()))
    assert reel["page"] == "111" and reel["finished"] and reel["description"].startswith("Never compete on price.")
    pub = _publication()
    assert pub.external_url.startswith("https://www.facebook.com/reel/") and pub.verification["page_id"] == "111"


# ------------------------------------------------------------------ Pinterest
def test_pinterest_video_pin_on_the_chosen_board(social, tmp_path):
    _account("pinterest", "moeyclips", {"access_token": "pin-access", "refresh_token": "pin-refresh", "expires_at": _later()},
             {"board_id": "b-2", "boards": [{"id": "b-2", "name": "Tips"}]})
    social.pinterest_hide_pins = 1  # Pinterest is a moment slow to show the new Pin
    job = _publish(_make_package(tmp_path, "pinterest"))
    assert job.status == "completed", job.error
    pin = social.pins[0]
    assert pin["board_id"] == "b-2" and pin["title"] == "Never compete on price #shorts"[:100]
    assert pin["media_source"]["cover_image_key_frame_time"] == 0
    publication = _publication()
    assert publication.external_url == f"https://www.pinterest.com/pin/{pin['id']}/"
    # Read back from Pinterest before it counts as published.
    reads = [r for r in social.requests if r["path"] == f"/v5/pins/{pin['id']}"]
    assert len(reads) == 2 and publication.verification["created_at"] == pin["created_at"]


def test_a_pin_pinterest_does_not_show_is_not_counted_as_published(social, tmp_path):
    _account("pinterest", "moeyclips", {"access_token": "pin-access", "refresh_token": "pin-refresh", "expires_at": _later()},
             {"board_id": "b-2", "boards": [{"id": "b-2", "name": "Tips"}]})
    social.pinterest_hide_pins = social_publish.PIN_CHECKS
    job = _publish(_make_package(tmp_path, "pinterest"))
    assert job.status == "queued" and "doesn't show the new Pin" in job.error["message"]  # checked again later
    publication = _publication()
    assert publication.status == "processing" and publication.external_id == social.pins[0]["id"]
    with session_scope() as db:
        db.get(Job, job.id).run_after = utcnow()
    Worker(["default"], worker_id="pin-check").run(max_jobs=1)
    with session_scope() as db:
        assert db.get(Job, job.id).status == "completed"
    assert len(social.pins) == 1 and _publication().status == "published"  # the same Pin, not a second one


def test_a_pin_whose_answer_was_lost_is_not_pinned_twice(social, tmp_path):
    """The Pin was made but its answer never came back (a gateway timeout). The retry finds it on the
    board instead of pinning the clip a second time."""
    _account("pinterest", "moeyclips", {"access_token": "pin-access", "refresh_token": "pin-refresh", "expires_at": _later()},
             {"board_id": "b-2", "boards": [{"id": "b-2", "name": "Tips"}]})
    social.pinterest_lose_pin_answer = True
    job = _publish(_make_package(tmp_path, "pinterest"))
    assert job.status == "queued" and "may have gone through" in job.error["message"]  # tried again later
    assert len(social.pins) == 1
    with session_scope() as db:
        db.get(Job, job.id).run_after = utcnow()
    Worker(["default"], worker_id="pin-retry").run(max_jobs=1)
    with session_scope() as db:
        job = db.get(Job, job.id)
        assert job.status == "completed", job.error
    assert len(social.pins) == 1  # found, not pinned again
    assert _publication().external_id == social.pins[0]["id"]


def test_pinterest_needs_a_board(social, tmp_path):
    _account("pinterest", "moeyclips", {"access_token": "pin-access", "refresh_token": "pin-refresh", "expires_at": _later()})
    job = _publish(_make_package(tmp_path, "pinterest"))
    assert job.status == "failed" and "Pinterest board" in job.error["message"]


# ------------------------------------------------------------------ copy per platform
def test_copy_for_every_platform():
    copy = metadata.local_copy("The biggest pricing mistake is charging by the hour. Charge for the result instead. "
                               "Clients pay for outcomes.", "The biggest pricing mistake is charging by the hour.")
    tik = copy.for_platform("tiktok")
    assert tik["caption"].startswith("The biggest pricing mistake") and len(tik["hashtags"]) <= 4
    pin = copy.for_platform("pinterest")
    assert "#shorts" not in pin["title"] and len(pin["title"]) <= 100 and pin["description"]
    fb = copy.for_platform("facebook")
    assert "#reels" not in fb["caption"] and fb["title"]
    assert copy.for_platform("youtube")["title"].endswith("#shorts")


# ------------------------------------------------------------------ downloading from more sites
@pytest.mark.parametrize(("url", "platform", "external_id"), [
    ("https://www.tiktok.com/@moey/video/7312345678901234567", "tiktok", "7312345678901234567"),
    ("https://www.facebook.com/reel/112233445566", "facebook", "112233445566"),
    ("https://www.twitch.tv/videos/2134567890", "twitch", "2134567890"),
    ("https://clips.twitch.tv/FunnySlug-abc", "twitch", "clip:FunnySlug-abc"),
    ("https://www.pinterest.com/pin/123456789012345678/", "pinterest", "123456789012345678"),
    ("https://x.com/user/status/1790000000000000000", "x", "1790000000000000000"),
    ("https://vimeo.com/76979871", "vimeo", "76979871"),
    ("https://www.reddit.com/r/videos/comments/abc123/title/", "reddit", "abc123"),
    ("https://www.dailymotion.com/video/x8abc12", "dailymotion", "x8abc12"),
])
def test_links_from_more_sites_are_recognised(url, platform, external_id):
    found = detect(url)
    assert found.valid and found.platform == platform and found.external_id == external_id


def test_a_twitch_channel_is_explained_not_downloaded():
    found = detect("https://www.twitch.tv/somestreamer")
    assert not found.valid and "past broadcast" in found.hint


def test_social_sources_download_publicly_or_explain(db):
    source = Source(platform="tiktok", source_type="short", external_id="7312345678901234567",
                    normalized_url="https://www.tiktok.com/@moey/video/7312345678901234567",
                    original_url="https://www.tiktok.com/@moey/video/7312345678901234567")
    db.add(source)
    db.flush()
    result = resolver.resolve(db, source)
    assert result.method == "public_download" and result.acquire["url"].startswith("https://www.tiktok.com/")
    app_settings.update_section(db, "sources", {"public_downloads": False})
    result = resolver.resolve(db, source)
    assert result.method is None and any(a["action"] == "enable_downloads" for a in result.alternatives)
    for name in ("tiktok", "facebook", "twitch:vod", "twitch:clips", "pinterest", "twitter", "vimeo", "reddit"):
        assert name in public_download.ALLOWED_EXTRACTORS


def test_tiktok_numbers_are_collected_for_learning(social, tmp_path):
    from clipforge.analytics import collect

    _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh", "expires_at": _later()},
             {"username": "moey"})
    with session_scope() as db:
        app_settings.update_section(db, "publishing", {"tiktok_mode": "direct", "tiktok_privacy": "SELF_ONLY"})
    assert _publish(_make_package(tmp_path, "tiktok")).status == "completed"
    with session_scope() as db:
        publication = db.execute(select(Publication)).scalar_one()
        snapshot = collect.collect(db, publication)
        assert snapshot.metrics == {"views": 1200.0, "likes": 80.0, "comments": 4.0, "shares": 9.0}
        assert "watch_time" in snapshot.unavailable  # reported as unavailable, never invented


def test_the_relay_page_can_be_downloaded_from_the_app(owner_client):
    page = owner_client.get("/api/connections/relay-page")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert 'PROVIDERS = ["instagram", "tiktok", "facebook", "pinterest"]' in page.text
    assert "connect.html" in page.headers.get("content-disposition", "")


def test_the_shared_sign_in_page_is_offered_only_while_it_is_online(monkeypatch):
    """Until the page is published (GitHub Pages), set-up must not hand out an address that ends on a 404."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from clipforge.config import get_settings
    from clipforge.platforms import apps

    class Page(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            found = self.path == "/connect.html"
            body = b"<title>CLIPFORGE sign-in</title>" if found else b"404 not found"
            self.send_response(200 if found else 404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(get_settings(), "shared_relay_check", True)
    monkeypatch.setattr(apps, "_relay_checks", {})
    try:
        assert apps.relay_online(f"{base}/connect.html") is True
        assert apps.relay_online(f"{base}/missing.html") is False
        assert apps.relay_online("http://127.0.0.1:9/connect.html") is False  # nothing answers there
    finally:
        server.shutdown()
    # Not online: no shared address (set-up asks for a relay page, as before); online: offered.
    monkeypatch.setattr(apps, "relay_online", lambda url: False)
    assert apps.shared_relay() is None
    monkeypatch.setattr(apps, "relay_online", lambda url: True)
    assert apps.shared_relay() == get_settings().shared_relay_url


def test_a_downloaded_videos_real_title_replaces_the_stand_in(owner_client):
    # Found on real Windows: a Dailymotion video stayed "Dailymotion video x5kesuj" in My Videos although
    # the download brought its real title (YouTube's comes earlier, from its details, and always worked).
    from sqlalchemy import select

    from clipforge.db.base import session_scope
    from clipforge.db.models import Project
    from clipforge.handlers import video_workflow

    conv = owner_client.post("/api/chat/conversations", json={}).json()["id"]
    reply = owner_client.post(f"/api/chat/conversations/{conv}/messages",
                              json={"text": "Make 2 shorts from https://www.dailymotion.com/video/x5kesuj"}).json()
    assert reply["meta"]["intent"] == "process_source", reply
    with session_scope() as db:
        project = db.execute(select(Project).order_by(Project.created_at.desc())).scalars().first()
        project_id, stand_in = str(project.id), project.title
    assert stand_in == "Dailymotion video x5kesuj"
    video_workflow._adopt_title(project_id, "  ")  # no title in the download: the stand-in stays
    video_workflow._adopt_title(project_id, "Office Christmas Party Review")
    video_workflow._adopt_title(project_id, "A later title")  # only the stand-in is replaced, once
    assert owner_client.get(f"/api/projects/{project_id}").json()["title"] == "Office Christmas Party Review"


def test_a_tiktok_account_can_be_disconnected_without_the_sign_in_app(owner_client, social):
    """Disconnecting must always work locally: with no TikTok sign-in app set up (e.g. it was removed first),
    the revoke at TikTok can't be sent, but the account is still removed (it used to fail with a server error)."""
    account_id = _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh",
                                                  "expires_at": _later()})
    removed = owner_client.delete(f"/api/connections/{account_id}")
    assert removed.status_code == 200, removed.text
    with session_scope() as db:
        assert db.get(SocialAccount, account_id) is None


# The answers the real platforms gave a refused sign-in (installer/windows/tests/platform_check.py on GitHub's
# Windows servers, 2026-12-06).
REAL_REFUSALS = {
    "facebook": (400, {"error": {"message": "Invalid OAuth access token - Cannot parse access token",
                                 "type": "OAuthException", "code": 190, "fbtrace_id": "AakFvoj3zPfy0V1ihc_B_9-"}}),
    "instagram": (400, {"error": {"message": "Invalid OAuth access token - Cannot parse access token",
                                  "type": "OAuthException", "code": 190, "fbtrace_id": "Aln7s5i45kGM3m70XSakoNU"}}),
    "pinterest": (401, {"code": 2, "message": "Authentication failed.", "status": "failure"}),
}


def _answer(status: int, body: dict):
    import httpx

    return lambda *args, **kwargs: httpx.Response(status, json=body, request=httpx.Request("GET", "https://x"))


def test_statistics_say_when_the_platform_refuses_the_sign_in(monkeypatch):
    """Statistics used to turn a refused sign-in into "not returned by Facebook/Pinterest" for every number,
    hiding that the account must be reconnected. Other errors (no numbers yet) still mean "nothing yet"."""
    from clipforge.platforms import facebook, instagram, pinterest
    from clipforge.platforms.http import PlatformError, sign_in_refused

    calls = {"facebook": lambda: facebook.reel_insights("t", "1"),
             "instagram": lambda: instagram.reel_insights("t", "1"),
             "pinterest": lambda: pinterest.pin_metrics("t", "1", "2026-01-01", "2026-01-31")}
    modules = {"facebook": facebook, "instagram": instagram, "pinterest": pinterest}
    for platform, call in calls.items():
        monkeypatch.setattr(modules[platform], "request", _answer(*REAL_REFUSALS[platform]))
        with pytest.raises(PlatformError) as refused:
            call()
        assert sign_in_refused(refused.value), platform
    not_yet = {"error": {"message": "(#100) The metric is not available yet", "type": "OAuthException", "code": 100}}
    monkeypatch.setattr(facebook, "request", _answer(400, not_yet))
    assert facebook.reel_insights("t", "1") == {}
    monkeypatch.setattr(pinterest, "request", _answer(404, {"code": 50, "message": "Pin not found."}))
    assert pinterest.pin_metrics("t", "1", "2026-01-01", "2026-01-31") == {}


def test_statistics_with_a_refused_sign_in_mark_the_account(social, tmp_path):
    from clipforge.jobs import queue
    from clipforge.jobs.worker import Worker
    from clipforge.security.crypto import update_secret

    account_id = _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh",
                                                  "expires_at": _later()}, {"username": "moey"})
    with session_scope() as db:
        app_settings.update_section(db, "publishing", {"tiktok_mode": "direct", "tiktok_privacy": "SELF_ONLY"})
    assert _publish(_make_package(tmp_path, "tiktok")).status == "completed"
    with session_scope() as db:  # the owner revoked CLIPFORGE's access in TikTok
        from clipforge.db.models import Secret

        account = db.get(SocialAccount, account_id)
        update_secret(db, db.get(Secret, account.secret_id), {"access_token": "revoked", "refresh_token": "tt-refresh",
                                                              "expires_at": _later()})
        publication = db.execute(select(Publication)).scalar_one()
        job_id = queue.enqueue(db, "analytics.collect", {"publication_id": str(publication.id)}, max_attempts=1).id
    Worker(["default"], worker_id="analytics-refused").run(idle_exit_s=2)
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job.status == "failed" and "reconnect" in str(job.error).lower(), job.error
        assert db.get(SocialAccount, account_id).status == "reauth_required"


def test_tiktok_refusing_a_renewal_with_200_and_an_error_asks_to_reconnect(monkeypatch):
    """The real TikTok answers a refused token renewal with HTTP 200 and an error in the body (seen by
    platform_check.py on GitHub's Windows servers): that must not count as a new sign-in."""
    from clipforge.platforms import apps
    from clipforge.platforms.http import PlatformError
    from clipforge.publishing import account_test

    account_id = _account("tiktok", "tt-open-1", {"access_token": "old", "refresh_token": "revoked",
                                                  "expires_at": _later(-1)})
    with session_scope() as db:
        apps.save_oauth_app(db, "tiktok", client_id="clipforgecheck00", client_secret="clipforge-check-secret",
                            relay_url=None)
    monkeypatch.setattr(tiktok, "request", _answer(200, {"error": "invalid_grant",
                                                         "error_description": "Refresh token is invalid or expired.",
                                                         "log_id": "20261206000000"}))
    with session_scope() as db, pytest.raises(PlatformError) as refused:
        tiktok.access_token(db, db.get(SocialAccount, account_id))
    assert refused.value.reason == "token"
    result = account_test.run(account_id, "check")
    assert not result["ok"] and result["reconnect"] and result["steps"][-1]["label"] == "Sign in"
    with session_scope() as db:
        assert db.get(SocialAccount, account_id).status == "reauth_required"
