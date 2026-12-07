"""Pinterest API v5: video Pins.

* OAuth: authorization code (client credentials in HTTP Basic auth) -> access token (30 days) +
  refresh token, refreshed before expiry.
* Posting a video Pin: register the upload (``POST /v5/media``) -> upload the file to the address it
  returns (a form POST with the given fields) -> wait until the media is ``succeeded`` -> create the
  Pin on the chosen board with a title, description, link and a cover frame.
* Pins go to the board picked for the account (Settings → Accounts); the first board is used until
  one is picked.
* New Pinterest apps start with Trial access (lower limits); Standard access is requested in the
  Pinterest developer portal.
"""

from __future__ import annotations

import time
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.models import SocialAccount
from . import social
from .http import PlatformError, request, sign_in_refused

SCOPES = ["boards:read", "pins:read", "pins:write", "user_accounts:read"]


def _api(path: str) -> str:
    return f"{get_settings().pinterest_api_base.rstrip('/')}{path}"


def _error(response) -> PlatformError:
    return social.api_error("pinterest", response, token_codes=("2", "3"), quota_codes=("8", "429"))


def _json(response, ok: tuple[int, ...] = (200, 201)) -> dict:
    if response.status_code not in ok:
        raise _error(response)
    return response.json() if response.content else {}


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ------------------------------------------------------------------ sign-in
def start(db: Session, user_id: uuid.UUID, *, origin: str | None = None) -> str:
    app = social.app_or_fail(db, "pinterest")
    return social.start(db, "pinterest", user_id, f"{get_settings().pinterest_auth_base.rstrip('/')}/oauth/",
                        {"client_id": app.client_id, "scope": ",".join(SCOPES), "response_type": "code"}, origin=origin)


def _token(db: Session, data: dict) -> dict:
    app = social.app_or_fail(db, "pinterest")
    response = request("pinterest", "POST", _api("/v5/oauth/token"), data=data, auth=(app.client_id, app.client_secret))
    body = _json(response)
    if "access_token" not in body:
        raise PlatformError("pinterest", "Pinterest sign-in failed: no access token in the answer.", reason="token")
    return {"access_token": body["access_token"], "refresh_token": body.get("refresh_token"),
            "scope": body.get("scope", ""), "expires_at": social.expires(body.get("expires_in"), 2_592_000)}


def finish(db: Session, state: str, code: str, user_id: uuid.UUID) -> dict:
    row = social.take_state(db, "pinterest", state, user_id)
    return _token(db, {"grant_type": "authorization_code", "code": code, "redirect_uri": row.redirect_uri})


def access_token(db: Session, account: SocialAccount) -> str:
    data = social.tokens(db, account)
    if social.needs_refresh(data, margin=timedelta(days=2)):
        try:
            fresh = _token(db, {"grant_type": "refresh_token", "refresh_token": data.get("refresh_token") or ""})
        except PlatformError as exc:
            account.status = "reauth_required"
            raise PlatformError("pinterest", "Pinterest access expired. Reconnect the account.", reason="token") from exc
        data.update({k: v for k, v in fresh.items() if v})
        social.update_tokens(db, account, data)
    return data["access_token"]


def me(token: str) -> dict:
    return _json(request("pinterest", "GET", _api("/v5/user_account"), headers=_auth(token)))


def boards(token: str) -> list[dict]:
    data = _json(request("pinterest", "GET", _api("/v5/boards"), params={"page_size": 100}, headers=_auth(token)))
    return [{"id": b["id"], "name": b.get("name", ""), "privacy": b.get("privacy")} for b in data.get("items", [])]


# ------------------------------------------------------------------ posting a video Pin
def register_media(token: str) -> dict:
    data = _json(request("pinterest", "POST", _api("/v5/media"), json={"media_type": "video"}, headers=_auth(token)))
    return {"media_id": str(data["media_id"]), "upload_url": data["upload_url"],
            "upload_parameters": data.get("upload_parameters") or {}}


def upload_media(upload_url: str, parameters: dict, path: Path) -> None:
    with open(path, "rb") as handle:
        response = request("pinterest", "POST", upload_url, timeout=900, data=parameters,
                           files={"file": (path.name, handle, "video/mp4")}, max_attempts=3)
    if response.status_code not in (200, 201, 204):
        raise _error(response)


def wait_media(token: str, media_id: str, *, timeout_s: float = 900, interval_s: float = 5, cancelled=None) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        info = _json(request("pinterest", "GET", _api(f"/v5/media/{media_id}"), headers=_auth(token)))
        if info.get("status") == "succeeded":
            return info
        if info.get("status") == "failed":
            raise PlatformError("pinterest", "Pinterest could not process the video.", reason="processing")
        if cancelled and cancelled():
            raise PlatformError("pinterest", "Publishing cancelled", reason="cancelled")
        time.sleep(interval_s)
    raise PlatformError("pinterest", "Pinterest processing did not finish in time", retryable=True, reason="timeout")


def create_pin(token: str, *, board_id: str, media_id: str, title: str, description: str, link: str | None,
               cover_time_s: float | None = None) -> dict:
    source: dict = {"source_type": "video_id", "media_id": media_id}
    source["cover_image_key_frame_time"] = max(0, int(cover_time_s or 0))
    body = {"board_id": board_id, "title": title[:100], "description": description[:800], "media_source": source}
    if link:
        body["link"] = link
    # Each call is a new Pin: never sent twice by itself (see board_pins for what a retry looks for).
    return _json(request("pinterest", "POST", _api("/v5/pins"), json=body, headers=_auth(token), idempotent=False))


def get_pin(token: str, pin_id: str) -> dict | None:
    """A Pin as Pinterest shows it (board, link, when it was made), or None when it has no such Pin."""
    response = request("pinterest", "GET", _api(f"/v5/pins/{pin_id}"), headers=_auth(token))
    if response.status_code == 404:
        return None
    return _json(response)


def board_pins(token: str, board_id: str, *, page_size: int = 25) -> list[dict]:
    """The board's latest Pins."""
    data = _json(request("pinterest", "GET", _api(f"/v5/boards/{board_id}/pins"), params={"page_size": page_size},
                         headers=_auth(token)))
    return list(data.get("items") or [])


def pin_url(pin_id: str) -> str:
    return f"https://www.pinterest.com/pin/{pin_id}/"


def pin_metrics(token: str, pin_id: str, start: str, end: str) -> dict:
    """Impressions, saves, clicks and video views for a Pin (what the API returns)."""
    response = request("pinterest", "GET", _api(f"/v5/pins/{pin_id}/analytics"), headers=_auth(token), params={
        "start_date": start, "end_date": end,
        "metric_types": "IMPRESSION,SAVE,PIN_CLICK,OUTBOUND_CLICK,VIDEO_MRC_VIEW,VIDEO_AVG_WATCH_TIME"})
    if response.status_code != 200:
        error = _error(response)
        if sign_in_refused(error):  # not "no numbers yet": the account has to be reconnected
            raise error
        return {}
    summary = (response.json().get("all") or {}).get("lifetime_metrics") or {}
    return {k.lower(): float(v) for k, v in summary.items() if isinstance(v, int | float)}


def trends(token: str, region: str, *, trend_type: str = "growing", limit: int = 20) -> list[dict]:
    """Pinterest Trends: the keywords growing fastest in a region (keyword, week-on-week growth %)."""
    data = _json(request("pinterest", "GET", _api(f"/v5/trends/keywords/{region}/top/{trend_type}"),
                         params={"limit": limit}, headers=_auth(token)))
    return [{"keyword": t.get("keyword", ""), "pct_growth_wow": t.get("pct_growth_wow")} for t in data.get("trends", [])
            if t.get("keyword")]
