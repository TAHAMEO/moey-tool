"""Connect all accounts with one sign-in (platforms/zernio.py) and post through it: CONTRACT tests against a
local fake of Zernio's documented API. Real sign-ins need the owner's own Zernio account."""

from __future__ import annotations

import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select, update

from clipforge.config import get_settings
from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import Job, OutputPackage, Publication, Secret, SocialAccount
from clipforge.platforms import health, social, zernio
from clipforge.platforms.http import PlatformError
from clipforge.publishing import schedule, zernio_publish
from clipforge.services import app_settings
from tests.conftest import connect
from tests.fakes.zernio_server import FakeZernio
from tests.test_publishing import _make_package, _publish

pytestmark = pytest.mark.contract
LOCAL = "http://localhost:3000"


@pytest.fixture
def fake(monkeypatch):
    with FakeZernio() as server:
        monkeypatch.setenv("CLIPFORGE_ZERNIO_SITE_BASE", server.base)
        monkeypatch.setenv("CLIPFORGE_ZERNIO_API_BASE", f"{server.base}/v2")
        monkeypatch.setattr("clipforge.platforms.http.time.sleep", lambda s: None)
        monkeypatch.setattr(zernio_publish, "POLL_S", 0.01)
        get_settings.cache_clear()
        yield server
    get_settings.cache_clear()


def go(client, url: str):
    """Follow our own redirects like the browser does; stop at a page of Zernio's or a platform's."""
    for _ in range(6):
        parts = urlsplit(url)
        if not parts.path.startswith("/api/connections/zernio/"):
            return url
        response = client.get(f"{parts.path}?{parts.query}", follow_redirects=False)
        assert response.status_code == 302, response.text
        url = response.headers["location"]
    raise AssertionError("redirects went round in circles")


def ended(url: str) -> dict:
    assert urlsplit(url).path == "/connected", url
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def sign_in(client, fake, *platforms: str, origin: str = LOCAL) -> str:
    started = client.post("/api/connections/zernio/start", json={"platforms": platforms, "origin": origin})
    assert started.status_code == 200, started.text
    return go(client, fake.allow(started.json()["auth_url"]))


def connected(platform: str) -> SocialAccount:
    with session_scope() as db:
        row = db.execute(select(SocialAccount).where(SocialAccount.platform == platform, ~zernio.direct())).scalar_one()
        db.expunge(row)
        return row


# ------------------------------------------------------------------ connecting
def test_one_sign_in_walks_through_every_platform(owner_client, fake):
    fake.card = True
    url = sign_in(owner_client, fake, "youtube", "instagram", "tiktok", "facebook")
    for platform in ("youtube", "instagram", "tiktok", "facebook"):
        assert fake.connections[url.rsplit("/", 1)[-1]]["platform"] == platform
        url = go(owner_client, fake.approve(url))
    assert url.startswith(LOCAL) and ended(url) == {"connected": "youtube,instagram,tiktok,facebook"}
    listed = owner_client.get("/api/connections").json()
    assert sorted(a["platform"] for a in listed["accounts"]) == ["facebook", "instagram", "tiktok", "youtube"]
    assert all(a["via"] == "zernio" and a["status"] == "connected" for a in listed["accounts"])
    assert listed["zernio"] | {"account_id": None} == {
        "enabled": True, "signed_in": True, "account_id": None, "status": "connected", "accounts": 4, "free_accounts": 2,
        "price": 6, "monthly_usd": 12, "billing_url": zernio.BILLING_URL}
    with session_scope() as db:  # nothing of the platforms is stored here, and Zernio's sign-in is encrypted
        assert all(a.secret_id is None for a in db.execute(select(SocialAccount).where(~zernio.direct())).scalars())
        assert zernio.account(db).secret_id
    assert "access-" not in owner_client.get("/api/connections").text


def test_the_browser_goes_back_to_localhost_for_its_cookie(owner_client, fake):
    started = owner_client.post("/api/connections/zernio/start", json={"platforms": ["youtube"], "origin": LOCAL}).json()
    landing = fake.allow(started["auth_url"])
    assert landing.startswith("http://127.0.0.1:3000/api/connections/zernio/callback?")  # Zernio wants 127.0.0.1
    parts = urlsplit(landing)
    hop = owner_client.get(f"{parts.path}?{parts.query}", follow_redirects=False).headers["location"]
    assert hop.startswith("http://localhost:3000/api/connections/zernio/callback?") and "hop=1" in hop


def test_one_cancelled_platform_does_not_stop_the_others(owner_client, fake):
    url = sign_in(owner_client, fake, "youtube", "instagram")
    url = go(owner_client, fake.approve(url, cancel=True))
    assert fake.connections[url.rsplit("/", 1)[-1]]["platform"] == "instagram"
    result = ended(go(owner_client, fake.approve(url)))
    assert result["connected"] == "instagram" and "Not connected: YouTube" in result["error"]


def test_the_third_account_needs_a_card_and_says_so(owner_client, fake):
    url = sign_in(owner_client, fake, "youtube", "instagram", "tiktok", "facebook")
    url = go(owner_client, fake.approve(url))
    result = ended(go(owner_client, fake.approve(url)))
    assert result["connected"] == "youtube,instagram" and "payment card" in result["error"]
    again = owner_client.post("/api/connections/zernio/start", json={"platforms": ["tiktok"], "origin": LOCAL})
    assert again.status_code == 402 and again.json()["error"]["code"] == "payment"


def test_cancelling_at_zernio_and_forged_answers(owner_client, fake):
    started = owner_client.post("/api/connections/zernio/start", json={"platforms": ["youtube"], "origin": LOCAL}).json()
    state = parse_qs(urlsplit(started["auth_url"]).query)["state"][0]
    assert len(state) <= 80
    back = f"{LOCAL}/api/connections/zernio/callback?hop=1&state={state}"
    assert ended(go(owner_client, f"{back}&error=access_denied")) == {"error": "cancelled"}
    started = owner_client.post("/api/connections/zernio/start", json={"platforms": ["youtube"], "origin": LOCAL}).json()  # that one is spent
    good = urlsplit(fake.allow(started["auth_url"])).query
    evil = good.replace(good.split("iss=")[1], "https%3A%2F%2Fevil.test")
    assert "another website" in ended(go(owner_client, f"{LOCAL}/api/connections/zernio/callback?{evil}"))["error"]
    assert "expired" in ended(go(owner_client, f"{LOCAL}/api/connections/zernio/callback?hop=1&state=zernio.x.l3000.y&code=c"))["error"]
    assert "too long" in ended(go(owner_client, f"{LOCAL}/api/connections/zernio/next?hop=1&o=l3000&run=nope&now=y"))["error"]
    # an address that isn't this computer is never redirected to
    assert zernio.origin_of("l99999999") == zernio.origin_of("evil.test") == get_settings().public_base_url.rstrip("/")


def test_a_registration_zernio_dropped_is_made_again(owner_client, fake):
    first = owner_client.post("/api/connections/zernio/start", json={"platforms": ["youtube"], "origin": LOCAL}).json()["auth_url"]
    old = next(iter(fake.clients))
    second = owner_client.post("/api/connections/zernio/start", json={"platforms": ["youtube"], "origin": LOCAL}).json()["auth_url"]
    assert old in first and old in second  # a second try right away keeps it
    with session_scope() as db:
        db.execute(update(Secret).where(Secret.purpose == zernio.CLIENT_PURPOSE).values(created_at=utcnow() - timedelta(minutes=30)))
    fake.clients.clear()  # Zernio forgot it: its page only shows an error, and the owner tries again
    assert ended(go(owner_client, fake.approve(sign_in(owner_client, fake, "youtube"))))["connected"] == "youtube"
    assert old not in fake.clients and len(fake.clients) == 1


def test_a_visitor_without_a_session_gets_nothing(client, fake):
    assert client.post("/api/connections/zernio/start", json={"platforms": ["youtube"]}).status_code == 401
    landed = client.get("/api/connections/zernio/next?hop=1&o=l3000&run=x&now=y&connected=youtube", follow_redirects=False)
    assert "Sign in to CLIPFORGE" in ended(landed.headers["location"])["error"]


def test_connect_one_more_reconnect_and_disconnect(owner_client, fake):
    url = sign_in(owner_client, fake, "youtube")
    go(owner_client, fake.approve(url))
    more = owner_client.post("/api/connections/zernio/start", json={"platforms": ["instagram"], "origin": LOCAL}).json()
    assert "/auth/" in more["auth_url"]  # already signed in: straight to Instagram
    go(owner_client, fake.approve(more["auth_url"]))
    account = connected("instagram")
    fake.accounts[zernio.remote_id(account)].update(status="disconnected", needsReconnection=True)
    assert owner_client.post("/api/connections/zernio/sync").status_code == 200
    assert connected("instagram").status == "reauth_required"
    again = owner_client.post("/api/connections/zernio/start", json={"account_id": str(account.id), "origin": LOCAL}).json()
    assert fake.connections[again["auth_url"].rsplit("/", 1)[-1]]["reconnectAccountId"] == zernio.remote_id(account)
    go(owner_client, fake.approve(again["auth_url"]))
    assert connected("instagram").status == "connected" and connected("instagram").id == account.id

    assert owner_client.delete(f"/api/connections/{account.id}").json() == {"ok": True, "warning": None}
    assert len(fake.accounts) == 1  # no longer billed at Zernio
    with session_scope() as db:
        master = zernio.account(db).id
    assert owner_client.delete(f"/api/connections/{master}").status_code == 200
    assert not fake.accounts and fake.refresh is None
    with session_scope() as db:
        assert db.execute(select(SocialAccount)).first() is None


def test_an_account_removed_at_zernio_comes_back_as_the_same_one(owner_client, fake):
    go(owner_client, fake.approve(sign_in(owner_client, fake, "tiktok")))
    before = connected("tiktok")
    fake.accounts.clear()
    zernio.sync_accounts()
    assert connected("tiktok").meta["note"] == "removed" and connected("tiktok").status == "reauth_required"
    again = owner_client.post("/api/connections/zernio/start", json={"account_id": str(before.id), "origin": LOCAL}).json()
    go(owner_client, fake.approve(again["auth_url"]))
    after = connected("tiktok")
    assert after.id == before.id and after.status == "connected" and after.external_account_id != before.external_account_id


def test_phone_code_and_choosing_a_facebook_page(owner_client, fake):
    assert owner_client.post("/api/connections/zernio/phone", json={"platform": "facebook"}).status_code == 409
    sign_in(owner_client, fake)
    link = owner_client.post("/api/connections/zernio/phone", json={"platform": "facebook"}).json()
    assert link["url"].startswith(fake.base)
    state = fake.connections[link["id"]]
    assert "redirectUrl" not in state
    assert owner_client.get(f"/api/connections/zernio/progress/{link['id']}").json()["status"] == "awaiting_authorization"
    state.update(status="awaiting_selection", options=[{"id": "p1", "name": "Page one"}, {"id": "p2", "name": "Page two"}])
    asked = owner_client.get(f"/api/connections/zernio/progress/{link['id']}").json()
    assert [o["name"] for o in asked["options"]] == ["Page one", "Page two"]
    chosen = owner_client.post(f"/api/connections/zernio/progress/{link['id']}/choose", json={"option_ids": ["p2"]}).json()
    assert chosen["status"] == "connected" and connected("facebook").meta["username"] == "p2"
    assert owner_client.get("/api/connections/zernio/progress/..%2Faccounts").status_code == 404


def test_a_plan_without_room_for_a_profile_uses_the_first(owner_client, fake):
    fake.profiles.append({"id": "mine", "name": "Default"})
    fake.profile_limit = True
    go(owner_client, fake.approve(sign_in(owner_client, fake, "youtube")))
    assert next(iter(fake.connections.values()))["profileId"] == "mine"


# ------------------------------------------------------------------ the sign-in itself
def _age_token(**changes) -> None:
    with session_scope() as db:
        row = zernio.account(db)
        social.update_tokens(db, row, {**social.tokens(db, row), **changes})


def test_tokens_are_renewed_saved_and_reported_when_they_end(owner_client, fake):
    sign_in(owner_client, fake)
    past = (utcnow() - timedelta(minutes=5)).isoformat()
    _age_token(expires_at=past)
    zernio.access_token()
    zernio.access_token()
    assert fake.refresh_calls == 1  # used until it runs out
    fake.access.clear()  # Zernio ended the access token early: renewed once, then used
    zernio.sync_accounts()
    assert fake.refresh_calls == 2
    _age_token(refreshed_at=(utcnow() - timedelta(days=2)).isoformat())
    zernio.keep_alive()
    zernio.keep_alive()
    assert fake.refresh_calls == 3  # once a day keeps it from ever running out
    fake.refuse_refresh = True
    _age_token(expires_at=past)
    with pytest.raises(PlatformError, match="ran out"):
        zernio.access_token()
    assert owner_client.get("/api/connections").json()["zernio"]["status"] == "reauth_required"
    needs = owner_client.get("/api/report/day").json()
    assert "Sign in to Zernio again" in str(needs)


def test_no_internet_is_not_a_lost_sign_in(owner_client, fake):
    sign_in(owner_client, fake)
    _age_token(expires_at=(utcnow() - timedelta(minutes=5)).isoformat())
    fake.down = True
    with pytest.raises(PlatformError) as caught:
        zernio.access_token()
    assert caught.value.retryable
    answer = owner_client.post("/api/connections/zernio/start", json={"platforms": ["youtube"], "origin": LOCAL})
    assert answer.status_code == 502
    from clipforge.handlers.maintenance_jobs import refresh_tokens

    assert refresh_tokens(None)["failed"] == 1
    fake.down = False
    assert owner_client.get("/api/connections").json()["zernio"]["status"] == "connected"
    assert refresh_tokens(None)["failed"] == 0


# ------------------------------------------------------------------ posting
def _through(owner_client, fake, platform: str) -> SocialAccount:
    go(owner_client, fake.approve(sign_in(owner_client, fake, platform)))
    return connected(platform)


def _publication() -> Publication:
    with session_scope() as db:
        row = db.execute(select(Publication)).scalar_one()
        db.expunge(row)
        return row


def test_a_youtube_short_with_captions_and_thumbnail(owner_client, fake, tmp_path):
    account = _through(owner_client, fake, "youtube")
    package = _make_package(tmp_path, "youtube")
    job = _publish(package)
    assert job.status == "completed" and job.status_label == "Published", job.error
    (post,) = fake.posts.values()
    sent = post["request"]
    leg = sent["platforms"][0]
    assert leg["accountId"] == zernio.remote_id(account) and leg["platformOptions"]["visibility"] == "private"
    assert leg["platformOptions"]["title"] == "Never compete on price #shorts" and leg["platformOptions"]["thumbnailUrl"]
    assert sent["mediaItems"][0]["subtitles"][0]["language"] == "en" and sent["content"].startswith("Compete on value.")
    assert all(m["done"] for m in fake.media.values()) and len(fake.media) == 3
    done = _publication()
    assert done.status == "published" and done.external_url == f"https://example.test/{post['id']}"
    assert done.verification["via"] == "zernio"
    with session_scope() as db:  # no direct connection: no numbers are asked for, no YouTube quota is counted
        assert not db.execute(select(Job).where(Job.type == "analytics.collect")).first()
        from clipforge.platforms import google

        assert google.quota_remaining(db) == 10_000 and google.calls_left(db, "videos.insert") == 100
    from clipforge.handlers.analytics_jobs import collect_due

    assert collect_due(None)["enqueued"] == 0
    assert _publish(package).status_label == "Already published" and len(fake.posts) == 1


@pytest.mark.parametrize("platform", ["instagram", "facebook"])
def test_reels(owner_client, fake, tmp_path, platform):
    _through(owner_client, fake, platform)
    job = _publish(_make_package(tmp_path, platform))
    assert job.status_label == "Published", job.error
    options = next(iter(fake.posts.values()))["request"]["platforms"][0]["platformOptions"]
    assert options == ({"shareToFeed": True, "thumbOffset": 500} if platform == "instagram" else
                       {"contentType": "reel", "title": "Never compete on price #shorts"})


def test_tiktok_goes_to_the_inbox_unless_the_owner_chose_direct(owner_client, fake, tmp_path):
    _through(owner_client, fake, "tiktok")
    job = _publish(_make_package(tmp_path, "tiktok"))
    assert job.status_label == "In your TikTok inbox", job.error
    assert next(iter(fake.posts.values()))["request"]["platforms"][0]["platformOptions"] == {"draft": True}

    with session_scope() as db:
        app_settings.update_section(db, "publishing", {"tiktok_mode": "direct", "tiktok_privacy": "SELF_ONLY"})
    refused = _publish(_make_package(tmp_path, "tiktok", seconds=2.2))
    assert refused.status == "failed" and "only for everyone" in str(refused.error)
    assert len(fake.posts) == 1  # never public when the owner chose "only me"
    with session_scope() as db:
        app_settings.update_section(db, "publishing", {"tiktok_privacy": "PUBLIC_TO_EVERYONE"})
    assert _publish(_make_package(tmp_path, "tiktok", seconds=2.4)).status_label == "Published"
    options = list(fake.posts.values())[-1]["request"]["platforms"][0]["platformOptions"]
    assert options["contentPreviewConfirmed"] and options["privacyLevel"] == "PUBLIC_TO_EVERYONE"


def test_a_lost_answer_never_posts_twice(owner_client, fake, tmp_path):
    _through(owner_client, fake, "instagram")
    fake.lose_post_answer = True
    assert _publish(_make_package(tmp_path, "instagram")).status_label == "Published"
    assert len(fake.posts) == 1


def test_a_crash_after_posting_finds_the_post_again(owner_client, fake, tmp_path, monkeypatch):
    """The program is killed between "post this" and the answer: the next run looks before it sends."""
    _through(owner_client, fake, "instagram")
    package = _make_package(tmp_path, "instagram")
    real = zernio.create_post

    def killed(body, key):
        real(body, key)
        raise PlatformError("zernio", "killed", retryable=True)

    monkeypatch.setattr(zernio, "create_post", killed)
    assert _publish(package).status != "completed"
    monkeypatch.setattr(zernio, "create_post", lambda *a: pytest.fail("sent twice"))
    with session_scope() as db:
        for job in db.execute(select(Job).where(Job.type == "workflow.publish")).scalars():
            job.status = "cancelled"
    assert _publish(package).status_label == "Published"
    assert len(fake.posts) == 1 and len(fake.media) == 1


def test_what_the_platform_refuses_is_said_and_can_be_tried_again(owner_client, fake, tmp_path):
    _through(owner_client, fake, "instagram")
    package = _make_package(tmp_path, "instagram")
    fake.post_steps, fake.leg = ["failed"], {"error": {"message": "The video is too short", "category": "media", "source": "platform"}}
    job = _publish(package)
    assert job.status == "failed" and "too short" in str(job.error)
    fake.post_steps, fake.leg = ["published"], {}
    assert _publish(package).status_label == "Published"
    assert len(fake.posts) == 2 and len(fake.media) == 1  # a new post, the same upload


def test_a_signed_out_account_asks_to_be_reconnected(owner_client, fake, tmp_path):
    account = _through(owner_client, fake, "instagram")
    fake.post_error = (409, "account_disconnected", "Reconnect Instagram")
    job = _publish(_make_package(tmp_path, "instagram"))
    assert job.status == "failed" and connected("instagram").status == "reauth_required" and account.id


@pytest.mark.parametrize("leg", [{"deferral": {"reason": "tiktok_daily_cap", "estimatedPublishAt": None, "queuePosition": 3}},
                                 {"hold": {"reason": "account_inactive"}}])
def test_a_post_that_waits_at_zernio_is_not_sent_again(owner_client, fake, tmp_path, leg):
    _through(owner_client, fake, "instagram")
    package = _make_package(tmp_path, "instagram")
    fake.post_steps, fake.leg = ["pending"], leg
    assert _publish(package).status == "completed"
    with session_scope() as db:
        assert db.get(OutputPackage, package).status == "scheduled"
        for job in db.execute(select(Job).where(Job.type == "workflow.publish")).scalars():
            job.status = "cancelled"
    next(iter(fake.posts.values()))["steps"][:] = ["published"]
    fake.leg = {}
    assert _publish(package).status_label == "Published" and len(fake.posts) == 1


def test_a_scheduled_youtube_short_is_sent_at_its_minute(owner_client, fake, tmp_path):
    _through(owner_client, fake, "youtube")
    package = _make_package(tmp_path, "youtube")
    with session_scope() as db:
        row = db.get(OutputPackage, package)
        row.privacy = "public"
        when = utcnow() + timedelta(hours=5)
        assert schedule.schedule(db, row, when)["mode"] != "youtube"
        assert not schedule.uses_youtube_scheduler(row, when)
    assert not fake.posts


# ------------------------------------------------------------------ next to direct accounts
def test_direct_accounts_are_untouched_and_the_only_ones_used_for_reading(owner_client, fake):
    direct = connect("youtube", "UC_OWNER")
    go(owner_client, fake.approve(sign_in(owner_client, fake, "youtube")))
    zernio.sync_accounts()
    with session_scope() as db:
        row = db.get(SocialAccount, direct)
        assert row.status == "connected" and row.secret_id and not zernio.is_via(row)
        from clipforge.automation import trends

        assert trends.youtube_auth(db) is not None
        db.delete(row)
    with session_scope() as db:
        assert trends.youtube_auth(db) is None or trends.youtube_auth(db).access_token is None


def test_the_account_test_posts_nothing(owner_client, fake):
    account = _through(owner_client, fake, "instagram")
    answer = owner_client.post(f"/api/connections/{account.id}/test", json={"mode": "check"}).json()
    assert answer["ok"], answer
    from clipforge.publishing import account_test

    assert account_test.run(account.id, "upload")["ok"]
    assert len(fake.media) == 1 and not fake.posts
    fake.accounts.clear()
    answer = owner_client.post(f"/api/connections/{account.id}/test", json={"mode": "check"}).json()
    assert not answer["ok"] and answer["reconnect"]


def test_sign_ins_that_end_soon_are_announced(owner_client, fake):
    account_id = connect("tiktok", "open-1", {"sign_in_ends": (utcnow() + timedelta(days=3)).isoformat()})
    week = connect("youtube", "UC1", {"sign_in_ends": (utcnow() + timedelta(days=6)).isoformat()})
    with session_scope() as db:
        assert health.ends_soon(db.get(SocialAccount, account_id)) and not health.ends_soon(db.get(SocialAccount, week))
    listed = {a["platform"]: a["ends_soon"] for a in owner_client.get("/api/connections").json()["accounts"]}
    assert listed == {"tiktok": True, "youtube": False}
    assert "TikTok signs out in 2 days" in str(owner_client.get("/api/report/day").json())


def test_costs():
    assert [zernio.monthly_cost(n) for n in (0, 2, 3, 4, 10, 12)] == [0, 0, 6, 12, 48, 54]
    assert zernio.decode(zernio.encode(["facebook", "youtube"])) == ["youtube", "facebook"]
    assert uuid.uuid4()
