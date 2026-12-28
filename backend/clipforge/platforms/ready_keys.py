"""Connect Instagram and Facebook with the ready key Meta itself shows (0.12.0): free, no review, no redirect
address, no secret.

* **Instagram**: App Dashboard -> Instagram -> *Generate access tokens* gives a key for the owner's own account
  that lasts 60 days. ``instagram.access_token`` renews it, first a day after it was pasted (Meta renews a key
  only when it is a day old): from then on its real end is known.
* **Facebook**: the Graph API Explorer gives a key for an hour; *Extend* in the Access Token Debugger makes it
  last. The keys of the owner's Pages taken from an extended one have no end date. A key of a single Page works
  too. When the owner's Meta app is saved here, the extending is done for them.

A key is checked with Meta before anything is saved, and what is missing is said in the words Meta's page uses."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import SocialAccount
from . import apps, facebook, instagram, social
from .http import PlatformError, request

log = logging.getLogger(__name__)

LASTS = timedelta(days=60)
#: Meta renews an Instagram key only once it is a day old.
RENEW_AFTER = timedelta(hours=25)
#: A Facebook key that ends sooner than this wasn't extended.
SHORT = timedelta(days=5)
NEEDED = ("pages_show_list", "pages_manage_posts", "pages_read_engagement")


def clean(platform: str, text: str) -> str:
    """The key out of what was pasted: quotes, spaces and line breaks around or inside it are dropped."""
    key = re.sub(r"\s+", "", text or "").strip("\"'`")
    if "access_token=" in key:
        key = key.split("access_token=", 1)[1].split("&", 1)[0]
    if len(key) < 40 or not re.fullmatch(r"[A-Za-z0-9_.\-|]+", key):
        raise PlatformError(platform, "That isn't the whole key. It is one long word that starts with "
                            f"{'IG' if platform == 'instagram' else 'EAA'}: press Copy next to it on Meta's page and paste it here.",
                            reason="invalid")
    return key


# ------------------------------------------------------------------ Instagram
def connect_instagram(db: Session, text: str) -> SocialAccount:
    key = clean("instagram", text)
    if key.startswith("EAA"):
        raise PlatformError("instagram", "This is a Facebook key. Instagram's key starts with IG: it is on the page "
                            "“API setup with Instagram login”, under “Generate access tokens”.", reason="invalid")
    try:
        profile = instagram.me(key)
    except PlatformError as exc:
        if exc.reason == "token":
            raise PlatformError("instagram", "Instagram doesn't accept this key. Press “Generate token” again on Meta's "
                                "page, copy the new key and paste it here.", reason="invalid") from exc
        raise
    account = save_instagram(db, profile, {"access_token": key, "expires_at": (utcnow() + LASTS).isoformat(),
                                           "renew_from": (utcnow() + RENEW_AFTER).isoformat()})
    try:
        instagram.publishing_limit(key, account.external_account_id)
    except PlatformError as exc:
        if exc.reason == "permission":
            raise PlatformError("instagram", "The key works, but it may not post. On Meta's page add the permission "
                                "“instagram_business_content_publish”, generate the key again and paste the new one.",
                                reason="invalid") from exc
        log.info("Instagram's posting limit could not be read for a new key: %s", exc)
    return account


def save_instagram(db: Session, profile: dict, tokens: dict, *, scopes: list[str] | None = None) -> SocialAccount:
    """The account behind a finished sign-in or a pasted key."""
    if not instagram.professional(profile):
        raise PlatformError("instagram", "Publishing needs an Instagram Business or Creator account. Switch it to a "
                            "professional account in the Instagram app (it's free), then connect again.")
    user_id = str(profile.get("user_id") or tokens.get("user_id") or "")
    if not user_id:
        raise PlatformError("instagram", "Instagram didn't say which account signed in. Please try again.")
    return social.save_account(db, platform="instagram", external_id=user_id, display_name=profile.get("username") or "Instagram",
                               tokens=tokens, scopes=scopes or instagram.SCOPES,
                               meta={"username": profile.get("username"),
                                     "account_type": str(profile.get("account_type")).upper(), "note": None})


# ------------------------------------------------------------------ Facebook
def _about(key: str) -> dict:
    """What Meta says about a key: whose it is, when it ends, what it may do. {} when Meta won't tell."""
    response = request("facebook", "GET", facebook._graph("/debug_token"), params={"input_token": key, "access_token": key})
    if response.status_code != 200:
        return {}
    data = (response.json() or {}).get("data")
    return data if isinstance(data, dict) else {}


def _extended(db: Session, key: str) -> tuple[str, int] | None:
    """The key made long-lasting with the owner's saved app; None without one, or when it belongs to another app."""
    app = apps.oauth_app(db, "facebook")
    if app is None:
        return None
    response = request("facebook", "GET", facebook._graph("/oauth/access_token"), params={
        "grant_type": "fb_exchange_token", "client_id": app.client_id, "client_secret": app.client_secret,
        "fb_exchange_token": key})
    body = response.json() if response.status_code == 200 else {}
    return (body["access_token"], int(body.get("expires_in") or LASTS.total_seconds())) if body.get("access_token") else None


def connect_facebook(db: Session, text: str) -> list[SocialAccount]:
    key = clean("facebook", text)
    if key.startswith("IG"):
        raise PlatformError("facebook", "This is an Instagram key. Facebook's key starts with EAA: it comes from Meta's "
                            "Graph API Explorer.", reason="invalid")
    about = _about(key)
    if about.get("is_valid") is False:
        raise PlatformError("facebook", "Facebook doesn't accept this key any more. Generate a new one, press Extend and "
                            "paste it here.", reason="invalid")
    missing = [p for p in NEEDED if p not in about["scopes"]] if about.get("scopes") else []
    if missing:
        raise PlatformError("facebook", f"The key may not post yet. Add {' and '.join(missing)} in the Graph API Explorer, "
                            "press “Generate Access Token” again and paste the new key.", reason="invalid")
    ends = _ends(about)
    if ends is not None and ends - utcnow() < SHORT:
        longer = _extended(db, key)
        if longer is None:
            raise PlatformError("facebook", f"This key stops working {_in(ends - utcnow())}. Open the Access Token Debugger, paste it, "
                                "press “Debug”, then “Extend Access Token” at the bottom, and paste the new key here.", reason="short")
        key, seconds = longer
        ends = utcnow() + timedelta(seconds=seconds)
    pages = [_one_page(key)] if str(about.get("type") or "").upper() == "PAGE" else facebook.pages(key)
    if not pages:
        raise PlatformError("facebook", "The key works, but it shows no Page. Generate it again and, in Facebook's window, "
                            "tick your Page. Reels go to Pages, not to a personal profile.", reason="invalid")
    return save_pages(db, pages, user_expires_at=ends.isoformat() if ends else None)


def _ends(about: dict) -> datetime | None:
    try:
        at = int(about.get("expires_at") or 0)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(at, UTC) if at > 0 else None


def _in(left: timedelta) -> str:
    hours = left.total_seconds() / 3600
    return "in about an hour" if hours < 2 else f"in {round(hours)} hours" if hours < 36 else f"in {round(hours / 24)} days"


def _one_page(key: str) -> dict:
    page = facebook._json(request("facebook", "GET", facebook._graph("/me"), params={"fields": "id,name", "access_token": key}))
    return {**page, "access_token": key}


def save_pages(db: Session, pages: list[dict], *, user_expires_at: str | None) -> list[SocialAccount]:
    """Every Page as an account of its own."""
    return [social.save_account(db, platform="facebook", external_id=str(page["id"]), display_name=page.get("name") or "Page",
                                tokens={"access_token": page["access_token"], "user_expires_at": user_expires_at},
                                scopes=facebook.SCOPES, meta={"page_name": page.get("name"), "tasks": page.get("tasks"), "note": None})
            for page in pages]
