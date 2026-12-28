"""Free connections (0.12.0): the ready key from Meta's own page, no paid service offered. CONTRACT tests against
local fakes of the documented answers; a real key needs a person at Meta's page."""

from __future__ import annotations

import time
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import AuditLog, SocialAccount
from clipforge.platforms import facebook, instagram
from clipforge.security.crypto import read_secret_json, store_secret
from clipforge.services import app_settings
from tests.test_social_platforms import social  # noqa: F401 - the fixture

pytestmark = pytest.mark.contract

IG = "IGAA" + "x1Y2z3" * 20
FB = "EAAG" + "q9W8e7" * 20
SCOPES = ["pages_show_list", "pages_read_engagement", "pages_manage_posts", "read_insights", "public_profile"]


def _key(client, platform: str, key: str):
    return client.post(f"/api/connections/{platform}/key", json={"key": key})


def _said(response) -> str:
    return response.json()["error"]["message"]


def _tokens(platform: str) -> tuple[SocialAccount, dict]:
    with session_scope() as db:
        row = db.execute(select(SocialAccount).where(SocialAccount.platform == platform)).scalars().first()
        tokens = read_secret_json(db, row.secret_id)
        db.expunge(row)
        return row, tokens


# ------------------------------------------------------------------ Instagram
def test_an_instagram_key_connects_the_account(platforms, owner_client):
    done = _key(owner_client, "instagram", f'  "{IG[:60]}\n{IG[60:]}" ')  # copied with quotes and a line break
    assert done.status_code == 200, done.text
    account = done.json()["accounts"][0]
    assert account["display_name"] == "owner_reels" and account["status"] == "connected" and account["via"] is None
    assert IG not in done.text and IG not in owner_client.get("/api/connections").text
    row, tokens = _tokens("instagram")
    assert tokens["access_token"] == IG
    assert timedelta(days=59) < row.token_expires_at - utcnow() <= timedelta(days=60)
    with session_scope() as db:
        assert "connection.add" in db.execute(select(AuditLog.action)).scalars().all()
    again = _key(owner_client, "instagram", IG + "new")  # a new key for the same account: still one account
    assert again.status_code == 200
    assert len(owner_client.get("/api/connections").json()["accounts"]) == 1


def test_the_key_is_renewed_as_soon_as_meta_allows_it(platforms, owner_client):
    _key(owner_client, "instagram", IG)
    row, _ = _tokens("instagram")

    def use() -> str:
        with session_scope() as db:
            return instagram.access_token(db, db.get(SocialAccount, row.id))

    def pasted(hours: float) -> None:
        with session_scope() as db:
            account = db.get(SocialAccount, row.id)
            tokens = read_secret_json(db, account.secret_id)
            tokens["renew_from"] = (utcnow() + timedelta(hours=25 - hours)).isoformat()
            account.secret_id = store_secret(db, f"oauth:instagram:{account.id}", tokens).id

    assert use() == IG  # just pasted: Meta wouldn't renew it yet
    platforms.ig_too_young = True
    pasted(26)
    assert use() == IG  # refused: it goes on working, and it is asked again tomorrow
    assert timedelta(hours=23) < datetime.fromisoformat(_tokens("instagram")[1]["renew_from"]) - utcnow() <= timedelta(hours=24)
    platforms.ig_too_young = False
    pasted(26)
    assert use() == "IGQrenewed"
    assert "renew_from" not in _tokens("instagram")[1] and use() == "IGQrenewed"


@pytest.mark.parametrize(("key", "says"), [
    ("IGAAshort", "whole key"), ("this is not a key at all, only a sentence someone typed in here", "whole key"),
    (FB, "This is a Facebook key"), ("dead", "Generate token")])
def test_a_wrong_instagram_key_is_explained(platforms, owner_client, key, says):
    platforms.ig_dead_keys = {"IGdead" + "0" * 60}
    refused = _key(owner_client, "instagram", "IGdead" + "0" * 60 if key == "dead" else key)
    assert refused.status_code == 422 and says in _said(refused)
    assert owner_client.get("/api/connections").json()["accounts"] == []


def test_a_personal_account_and_a_key_that_may_not_post_save_nothing(platforms, owner_client):
    platforms.ig_personal = True
    assert "Business or Creator" in _said(_key(owner_client, "instagram", IG))
    platforms.ig_personal, platforms.ig_may_not_post = False, True
    assert "instagram_business_content_publish" in _said(_key(owner_client, "instagram", IG))
    assert owner_client.get("/api/connections").json()["accounts"] == []


# ------------------------------------------------------------------ Facebook
def test_an_extended_facebook_key_connects_every_page(social, owner_client):  # noqa: F811
    social.facebook_keys[FB] = {"is_valid": True, "type": "USER", "scopes": SCOPES, "expires_at": int(time.time()) + 59 * 86400}
    done = _key(owner_client, "facebook", FB)
    assert done.status_code == 200, done.text
    assert sorted(a["display_name"] for a in done.json()["accounts"]) == ["Moey Clips", "Moey Gaming"]
    row, tokens = _tokens("facebook")
    assert tokens["access_token"] == f"fb-page-{row.external_account_id}"  # the Page's own key, not the owner's
    with session_scope() as db:
        assert facebook.access_token(db, db.get(SocialAccount, row.id)).startswith("fb-page-")
    assert "fb-page-" not in done.text


def test_a_key_for_an_hour_asks_for_extend_unless_the_app_is_saved(social, owner_client):  # noqa: F811
    social.facebook_keys[FB] = {"is_valid": True, "type": "USER", "scopes": SCOPES, "expires_at": int(time.time()) + 3600}
    refused = _key(owner_client, "facebook", FB)
    assert refused.status_code == 422 and "in about an hour" in _said(refused) and "Extend Access Token" in _said(refused)
    assert refused.json()["error"]["code"] == "short"
    owner_client.put("/api/connections/apps/facebook", json={"client_id": "1234567890", "client_secret": "fb-secret-value-1"})
    assert _key(owner_client, "facebook", FB).status_code == 200


def test_a_key_of_one_page_works_too(social, owner_client):  # noqa: F811
    social.facebook_keys[FB] = {"is_valid": True, "type": "PAGE", "scopes": SCOPES, "expires_at": 0}
    done = _key(owner_client, "facebook", FB)
    assert [a["display_name"] for a in done.json()["accounts"]] == ["Moey Clips"]
    assert _tokens("facebook")[1] == {"access_token": FB, "user_expires_at": None}


@pytest.mark.parametrize(("about", "says"), [
    ({"is_valid": False}, "doesn't accept this key"),
    ({"is_valid": True, "type": "USER", "scopes": ["pages_show_list", "pages_read_engagement"], "expires_at": 0}, "Add pages_manage_posts"),
    ({"is_valid": True, "type": "USER", "scopes": SCOPES, "expires_at": 0, "no_pages": True}, "tick your Page")])
def test_a_facebook_key_that_cannot_post_says_what_is_missing(social, owner_client, about, says):  # noqa: F811
    social.facebook_keys[FB] = about
    refused = _key(owner_client, "facebook", FB)
    assert refused.status_code == 422 and says in _said(refused)
    assert "starts with EAA" in _said(_key(owner_client, "facebook", IG))
    assert owner_client.get("/api/connections").json()["accounts"] == []


# ------------------------------------------------------------------ nothing paid
def test_the_paid_service_is_only_there_when_asked_for(owner_client, db):
    assert owner_client.get("/api/connections").json()["zernio"]["enabled"] is False
    app_settings.update_section(db, "publishing", {"paid_service": True})
    db.commit()
    assert owner_client.get("/api/connections").json()["zernio"]["enabled"] is True


def test_an_older_choice_does_not_bring_the_paid_service_back(db):
    from clipforge.db.models import AppSetting

    db.add(AppSetting(key="publishing", value={"connect_all": True, "timezone": "Asia/Karachi"}))
    db.flush()
    kept = app_settings.get_section(db, "publishing")
    assert kept.paid_service is False and kept.timezone == "Asia/Karachi"
