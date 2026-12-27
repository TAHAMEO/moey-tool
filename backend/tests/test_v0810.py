"""0.8.1: Google sign-in from the downloaded file, TikTok straight to this computer, posting by hand and from a
phone, and saying so before a sign-in ends."""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from clipforge import share
from clipforge.config import get_settings
from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import Job, OutputPackage, Publication, SocialAccount
from clipforge.platforms import apps, google_file
from clipforge.publishing import by_hand, schedule
from tests.conftest import connect
from tests.test_publishing import _make_package, _publish
from tests.test_social_platforms import social  # noqa: F401 - a fixture

CLIENT = "123456789012-abcdefghijklmnopqrstuvwxyz012345.apps.googleusercontent.com"


def google_json(client_id: str = CLIENT, kind: str = "installed") -> str:
    return json.dumps({kind: {"client_id": client_id, "project_id": "personal-mode-app", "client_secret": "GOCSPX-abcdefghijklmnop",
                              "auth_uri": "https://accounts.google.com/o/oauth2/auth", "redirect_uris": ["http://localhost"]}})


# ------------------------------------------------------------------ Google's file
def test_reading_googles_file():
    assert apps.read_google_file(google_json())["kind"] == "desktop"
    assert apps.read_google_file(google_json(kind="web"))["kind"] == "web"
    for bad in ("", "[]", "null", "{}", '{"installed": []}', '{"installed": {"client_id": "x", "client_secret": "y"}}', "\x00" * 10,
                '{"type": "service_account", "private_key": "k"}'):
        with pytest.raises(ValueError):
            apps.read_google_file(bad)
    assert "project=123456789012" in apps.google_enable_url(CLIENT) and apps.google_enable_url("cid") is None


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    monkeypatch.setattr(google_file, "downloads", lambda: folder)
    monkeypatch.setenv("CLIPFORGE_LOCAL_MODE", "true")
    get_settings.cache_clear()
    yield folder
    get_settings.cache_clear()


def test_the_file_is_found_in_downloads_and_used_only_after_a_yes(owner_client, downloads, monkeypatch):
    monkeypatch.setattr("clipforge.platforms.google.check_app", lambda app: (True, "Google knows this app."))
    old = connect("youtube", "UC_OLD")
    since = time.time()
    (downloads / "notes.json").write_text('{"a": 1}')
    (downloads / "old.json").write_text(google_json())
    os.utime(downloads / "old.json", (since - 900, since - 900))
    url = f"/api/connections/apps/google/found?since={since}"
    assert owner_client.get(url).json() == {"found": None}
    (downloads / "client_secret_1.json").write_text(google_json())
    found = owner_client.get(url)
    assert found.json()["found"] == {"name": "client_secret_1.json", "kind": "desktop", "project": "123456789012"}
    assert "GOCSPX" not in found.text
    assert not owner_client.get("/api/connections").json()["apps"]["google"]["configured"]  # nothing used yet
    for bad in ("../client_secret_1.json", "nothing.json", "notes.json"):
        assert owner_client.post("/api/connections/apps/google/file", json={"found": bad}).status_code == 422
    saved = owner_client.post("/api/connections/apps/google/file", json={"found": "client_secret_1.json"})
    assert saved.status_code == 200 and saved.json()["verified"] is True
    app = owner_client.get("/api/connections").json()["apps"]["google"]
    assert app["configured"] and app["enable_url"].endswith("project=123456789012")
    with session_scope() as db:  # nothing was set up before: the account is left alone
        assert db.get(SocialAccount, old).status == "connected"
    other = CLIENT.replace("123456789012", "999999999999")
    assert owner_client.post("/api/connections/apps/google/file", json={"text": google_json(other)}).status_code == 200
    with session_scope() as db:  # Google renews a sign-in only for the client that made it
        assert db.get(SocialAccount, old).status == "reauth_required"


def test_downloads_are_never_read_on_a_server(owner_client):
    assert owner_client.get("/api/connections/apps/google/found?since=0").json() == {"found": None}
    assert owner_client.post("/api/connections/apps/google/file", json={"found": "x.json"}).status_code == 422


# ------------------------------------------------------------------ TikTok
def test_tiktok_returns_straight_to_this_computer(owner_client, social):  # noqa: F811
    saved = owner_client.put("/api/connections/apps/tiktok", json={
        "client_id": "ttkey12345", "client_secret": "tt-secret-value-1", "desktop": True})
    assert saved.status_code == 200, saved.text
    status = owner_client.get("/api/connections?origin=http://localhost:3000").json()["apps"]["tiktok"]
    assert status["desktop"] and status["desktop_redirect_uri"] == "http://localhost:*/api/connections/tiktok/callback"
    started = owner_client.post("/api/connections/tiktok/start", json={"origin": "http://localhost:3000"}).json()
    query = parse_qs(urlsplit(started["auth_url"]).query)
    assert query["redirect_uri"] == ["http://localhost:3000/api/connections/tiktok/callback"]
    assert len(query["code_challenge"][0]) == 64 and int(query["code_challenge"][0], 16)  # hex, as TikTok wants it
    social.tiktok_challenge = query["code_challenge"][0]
    back = owner_client.get(f"/api/connections/tiktok/callback?state={query['state'][0]}&code={social.tiktok_code}",
                            follow_redirects=False)
    assert back.headers["location"] == "http://localhost:3000/connected?connected=tiktok"


# ------------------------------------------------------------------ by hand
def test_a_name_the_owner_recognises():
    assert by_hand.filename('My "best" tip: 50% off? #shorts #tips') == "My best tip 50% off.mp4"
    assert by_hand.filename("///", 3) == "Short 3.mp4" and by_hand.filename("CON", 1) == "Short 1.mp4"
    assert by_hand.filename("قیمت کم نہ کریں") == "قیمت کم نہ کریں.mp4"
    assert len(by_hand.filename("a" * 300)) == 84
    assert by_hand.filename("Number three, and potentially most importantly,") == "Number three, and potentially most importantly.mp4"


def test_posting_by_hand(owner_client, tmp_path):
    package = _make_package(tmp_path, "instagram")
    base = f"/api/packages/{package}/by-hand"
    info = owner_client.get(base).json()
    assert info["text"] == "Never compete on price.\n\n#Pricing #reels" and info["upload_page"].startswith("https://www.instagram.com")
    video = owner_client.get(info["video_url"])
    assert video.status_code == 200 and "Never%20compete%20on%20price.mp4" in video.headers["content-disposition"].replace(
        'filename="Never compete on price.mp4"', "Never%20compete%20on%20price.mp4")
    assert owner_client.post(f"{base}/posted", json={"url": "https://evil.test/x"}).status_code == 422
    assert owner_client.post(f"{base}/posted", json={"url": "javascript:alert(1)"}).status_code == 422
    with session_scope() as db:
        schedule.schedule(db, db.get(OutputPackage, package), utcnow() + timedelta(hours=3))
    done = owner_client.post(f"{base}/posted", json={"url": "https://www.instagram.com/reel/abc/"})
    assert done.json() == {"ok": True, "status": "published"}
    with session_scope() as db:
        row = db.execute(select(Publication)).scalar_one()
        assert row.verification == {"by_hand": True} and row.external_url == "https://www.instagram.com/reel/abc/"
        assert all(j.status == "cancelled" for j in db.execute(select(Job).where(Job.type == "workflow.publish")).scalars())
    assert owner_client.post(f"{base}/posted", json={}).status_code == 409
    assert owner_client.post(f"/api/packages/{package}/publish", json={}).status_code == 409  # never sent again
    from clipforge.handlers.analytics_jobs import collect_due

    assert collect_due(None)["enqueued"] == 0
    assert owner_client.post(f"{base}/posted", json={"undo": True}).json()["status"] == "ready"
    assert owner_client.post(f"{base}/posted", json={"undo": True}).status_code == 422
    assert owner_client.get(f"/api/packages/{uuid.uuid4()}/by-hand").status_code == 404


def test_a_real_post_is_never_undone_as_by_hand(owner_client, platforms, tmp_path):
    connect("youtube", "UC_OWNER")
    package = _make_package(tmp_path, "youtube")
    assert _publish(package).status_label == "Published"
    assert owner_client.post(f"/api/packages/{package}/by-hand/posted", json={"undo": True}).status_code == 422
    assert owner_client.post(f"/api/packages/{package}/by-hand/posted", json={}).status_code == 409


# ------------------------------------------------------------------ the phone's page
def test_a_phone_opens_one_video_and_nothing_else(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    video = tmp_path / "v.mp4"
    video.write_bytes(bytes(range(256)) * 40)
    link = share.add_phone_link(tmp_path, video=video, filename="Mera “video”.mp4", title="", text='<script>alert("x")</script> {{page}}',
                                platform="tiktok", page="https://www.tiktok.com/upload")
    token = next((tmp_path / "phone").glob("*.json")).stem
    assert all(u.endswith(f":{share.PORT}/p/{token}") for u in link["urls"]) and share.phone_links_open(tmp_path)

    async def visit():
        async with TestClient(TestServer(share.make_app(tmp_path, 9))) as phone:
            page = await phone.get(f"/p/{token}")
            html = await page.text()
            assert page.status == 200 and "<script>alert" not in html and "&lt;script&gt;" in html and "{{page}}" in html
            part = await phone.get(f"/p/{token}/video", headers={"Range": "bytes=10-19"})
            assert part.status == 206 and await part.read() == bytes(range(10, 20))
            whole = await phone.get(f"/p/{token}/video?save=1")
            assert await whole.read() == video.read_bytes() and whole.headers["Content-Disposition"].startswith("attachment")
            # sharing is off: nothing else opens, whatever is asked for
            for path in ("/", "/pair", "/api/connections", "/p/", f"/p/{token}/../../share.json", f"/p/{token}/other", "/p/" + "a" * 40):
                assert (await phone.get(path)).status in (403, 404), path
            assert (await phone.post(f"/p/{token}")).status == 404
            assert (await phone.get(f"/p/{token}", headers={"Host": "evil.test"})).status == 403
            path = tmp_path / "phone" / f"{token}.json"
            path.write_text(json.dumps({**json.loads(path.read_text()), "expires": time.time() - 1}))
            assert (await phone.get(f"/p/{token}")).status == 404

    asyncio.run(visit())
    assert not share.phone_links_open(tmp_path) and not list((tmp_path / "phone").glob("*.json"))


def test_broken_phone_files_are_cleared(tmp_path):
    (tmp_path / "phone").mkdir()
    for text in ("", "[]", '{"expires": "soon"}', "\x00"):
        (tmp_path / "phone" / f"{uuid.uuid4().hex}.json").write_text(text)
    assert not share.phone_links_open(tmp_path) and not list((tmp_path / "phone").iterdir())


def test_the_phone_route(owner_client, tmp_path, monkeypatch):
    package = _make_package(tmp_path, "tiktok")
    assert owner_client.post(f"/api/packages/{package}/by-hand/phone").status_code == 400  # a server has its own address
    monkeypatch.setenv("CLIPFORGE_LOCAL_MODE", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(share, "addresses", lambda: ["192.168.1.5"])
    link = owner_client.post(f"/api/packages/{package}/by-hand/phone").json()
    assert link["urls"][0].startswith("http://192.168.1.5:38110/p/") and link["minutes"] == 30
    monkeypatch.setattr(share, "addresses", list)
    assert owner_client.post(f"/api/packages/{package}/by-hand/phone").status_code == 409
    get_settings.cache_clear()


# ------------------------------------------------------------------ renewing sign-ins
def test_one_broken_account_never_costs_another_its_new_token(social, tmp_path):  # noqa: F811
    from clipforge.handlers.maintenance_jobs import refresh_tokens
    from clipforge.security.crypto import read_secret_json, store_secret

    ids = {}
    with session_scope() as db:
        apps.save_oauth_app(db, "tiktok", client_id="ttkey12345", client_secret="tt-secret-value-1", relay_url=None)
        for name, refresh in (("good", "tt-refresh"), ("bad", "gone")):
            row = SocialAccount(platform="tiktok", external_account_id=name, display_name=name, meta={})
            db.add(row)
            db.flush()
            row.secret_id = store_secret(db, f"oauth:tiktok:{row.id}", {
                "access_token": "old", "refresh_token": refresh, "expires_at": utcnow().isoformat()}).id
            ids[name] = row.id
    assert refresh_tokens(None) == {"checked": 1, "failed": 1}
    with session_scope() as db:
        good, bad = db.get(SocialAccount, ids["good"]), db.get(SocialAccount, ids["bad"])
        assert read_secret_json(db, good.secret_id)["access_token"] == "tt-access-2" and good.meta["sign_in_ends"]
        assert good.status == "connected" and bad.status == "reauth_required"
