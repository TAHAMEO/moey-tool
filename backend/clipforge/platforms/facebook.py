"""Facebook Pages: Reels through the Graph API (Facebook Login, graph.facebook.com).

* OAuth (Facebook Login): code -> user token -> long-lived user token (~60 days) -> one long-lived
  **Page** token per Page the owner manages. Each Page is connected as its own account (several
  Pages = several accounts).
* Posting a Reel (Reels Publishing API): ``video_reels`` ``upload_phase=start`` -> binary upload to
  ``rupload.facebook.com`` -> ``upload_phase=finish`` with ``video_state=PUBLISHED`` -> poll the
  video's ``status`` until it is published -> its permalink.
* An app in Development mode works for the Pages of the people who own the app (the owner's own
  Pages) without Meta's app review.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.models import SocialAccount
from . import social
from .http import PlatformError, request, sign_in_refused

SCOPES = ["pages_show_list", "pages_read_engagement", "pages_manage_posts", "read_insights"]
TOKEN_CODES = ("190",)
QUOTA_CODES = ("4", "17", "32", "613")


def _graph(path: str) -> str:
    settings = get_settings()
    return f"{settings.facebook_graph_base.rstrip('/')}/{settings.facebook_api_version}{path}"


def _error(response) -> PlatformError:
    return social.api_error("facebook", response, token_codes=TOKEN_CODES, quota_codes=QUOTA_CODES)


def _json(response) -> dict:
    if response.status_code != 200:
        raise _error(response)
    return response.json()


# ------------------------------------------------------------------ sign-in
def start(db: Session, user_id: uuid.UUID, *, origin: str | None = None) -> str:
    settings = get_settings()
    app = social.app_or_fail(db, "facebook")
    # Facebook Login for Business names its permissions in a configuration: config_id replaces scope.
    params = {"client_id": app.client_id, "response_type": "code",
              **({"config_id": app.config_id} if app.config_id else {"scope": ",".join(SCOPES)})}
    return social.start(db, "facebook", user_id,
                        f"{settings.facebook_auth_base.rstrip('/')}/{settings.facebook_api_version}/dialog/oauth",
                        params, origin=origin)


def check_app(app_id: str, app_secret: str) -> tuple[bool | None, str]:
    """Ask Meta whether this App ID and App secret belong together, before anyone signs in (an app access
    token: Meta refuses it with an OAuthException when either is wrong)."""
    try:
        response = request("facebook", "GET", _graph("/oauth/access_token"), max_attempts=1, timeout=15, params={
            "client_id": app_id, "client_secret": app_secret, "grant_type": "client_credentials"})
        body = response.json() if response.content else {}
    except (PlatformError, OSError, ValueError) as exc:
        return None, f"Saved, but Facebook couldn't be reached to check it ({exc.__class__.__name__})."
    if response.status_code == 200 and body.get("access_token"):
        return True, "Facebook recognised the app."
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    if response.status_code in (400, 401) and error.get("type") == "OAuthException":
        return False, ("Facebook doesn't accept this App ID and App secret together: " + str(error.get("message", ""))[:160]
                       + " Copy both from App settings → Basic in your Meta app (click Show next to the App secret).")
    return None, f"Saved; Facebook's answer couldn't be interpreted ({response.status_code})."


def finish(db: Session, state: str, code: str, user_id: uuid.UUID) -> dict:
    """The owner's long-lived user token."""
    row = social.take_state(db, "facebook", state, user_id)
    app = social.app_or_fail(db, "facebook")
    short = _json(request("facebook", "GET", _graph("/oauth/access_token"), params={
        "client_id": app.client_id, "client_secret": app.client_secret, "redirect_uri": row.redirect_uri,
        "code": code.split("#")[0]}))
    long = _json(request("facebook", "GET", _graph("/oauth/access_token"), params={
        "grant_type": "fb_exchange_token", "client_id": app.client_id, "client_secret": app.client_secret,
        "fb_exchange_token": short["access_token"]}))
    return {"access_token": long["access_token"], "expires_at": social.expires(long.get("expires_in"), 5_184_000)}


def pages(user_token: str) -> list[dict]:
    """The Pages the owner manages, each with its own (long-lived) Page token."""
    data = _json(request("facebook", "GET", _graph("/me/accounts"), params={
        "fields": "id,name,access_token,tasks,picture{url}", "limit": 100, "access_token": user_token}))
    return [p for p in data.get("data", []) if p.get("access_token")]


def access_token(db: Session, account: SocialAccount) -> str:
    """The Page token (long-lived Page tokens don't expire while the owner keeps access)."""
    data = social.tokens(db, account)
    if not data.get("access_token"):
        account.status = "reauth_required"
        raise PlatformError("facebook", "Facebook access was lost. Reconnect the Page.", reason="token")
    return data["access_token"]


def page_info(token: str, page_id: str) -> dict:
    """The Page's name — proves the stored Page token still works."""
    return _json(request("facebook", "GET", _graph(f"/{page_id}"), params={"fields": "id,name", "access_token": token}))


def delete_video(token: str, video_id: str) -> bool:
    """Remove a video (used for the never-finished test upload). True when Facebook confirms it."""
    response = request("facebook", "DELETE", _graph(f"/{video_id}"), params={"access_token": token}, max_attempts=2)
    return response.status_code == 200 and bool((response.json() or {}).get("success"))


# ------------------------------------------------------------------ posting a Reel
def start_reel(token: str, page_id: str) -> dict:
    data = _json(request("facebook", "POST", _graph(f"/{page_id}/video_reels"),
                         params={"upload_phase": "start", "access_token": token}))
    return {"video_id": data["video_id"], "upload_url": data.get("upload_url")}


def upload_reel(token: str, video_id: str, path: Path, *, upload_url: str | None = None) -> None:
    settings = get_settings()
    url = upload_url or f"{settings.facebook_upload_base.rstrip('/')}/video-upload/{settings.facebook_api_version}/{video_id}"
    size = path.stat().st_size
    response = request("facebook", "POST", url, content=path.read_bytes(), timeout=900,
                       headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    if response.status_code != 200 or not (response.json() or {}).get("success", True):
        raise _error(response)


def finish_reel(token: str, page_id: str, video_id: str, *, description: str, title: str | None = None) -> dict:
    params = {"upload_phase": "finish", "video_id": video_id, "video_state": "PUBLISHED",
              "description": description[:2200], "access_token": token}
    if title:
        params["title"] = title[:255]
    return _json(request("facebook", "POST", _graph(f"/{page_id}/video_reels"), params=params))


def reel_status(token: str, video_id: str) -> dict:
    return _json(request("facebook", "GET", _graph(f"/{video_id}"),
                         params={"fields": "status,permalink_url", "access_token": token}))


def wait_published(token: str, video_id: str, *, timeout_s: float = 900, interval_s: float = 10, cancelled=None) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        info = reel_status(token, video_id)
        status = info.get("status") or {}
        publishing = (status.get("publishing_phase") or {}).get("status")
        if status.get("video_status") == "error" or "error" in (publishing or ""):
            detail = (status.get("processing_phase") or {}).get("errors") or status
            raise PlatformError("facebook", f"Facebook could not process the Reel: {detail}", reason="processing")
        if publishing == "complete" or (status.get("video_status") == "ready" and publishing is None):
            return info
        if cancelled and cancelled():
            raise PlatformError("facebook", "Publishing cancelled", reason="cancelled")
        time.sleep(interval_s)
    raise PlatformError("facebook", "Facebook processing did not finish in time", retryable=True, reason="timeout")


def set_thumbnail(token: str, video_id: str, image: Path) -> None:
    """The Page's own picture for a video (at most 10 MB)."""
    response = request("facebook", "POST", _graph(f"/{video_id}/thumbnails"), data={"is_preferred": "true", "access_token": token}, files={"source": ("cover.jpg", image.read_bytes(), "image/jpeg")})
    if response.status_code != 200 or not (response.json() or {}).get("success", True):
        raise _error(response)


def permalink(info: dict, video_id: str) -> str:
    link = info.get("permalink_url") or f"/reel/{video_id}"
    return link if link.startswith("http") else f"https://www.facebook.com{link}"


def reel_insights(token: str, video_id: str) -> dict:
    """Plays and reactions for a posted Reel (what the API returns; nothing is invented)."""
    response = request("facebook", "GET", _graph(f"/{video_id}/video_insights"), params={"access_token": token})
    if response.status_code != 200:
        error = _error(response)
        if sign_in_refused(error):  # not "no numbers yet": the account has to be reconnected
            raise error
        return {}
    out = {}
    for row in response.json().get("data", []):
        values = row.get("values") or [{}]
        value = values[0].get("value") if values else None
        if isinstance(value, int | float):
            out[row.get("name")] = float(value)
    return out
