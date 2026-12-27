"""TikTok (Login Kit + Content Posting API v2, open.tiktokapis.com).

* OAuth: authorization code -> access token (24 h) + refresh token (365 d), refreshed before expiry.
* Posting: ``creator_info`` first (privacy options, max duration), then either
  - **direct post** (``video.publish``): the video goes live with the chosen privacy — TikTok only
    lets apps that passed its audit post publicly; an unaudited app's posts are private
    ("SELF_ONLY"), and TikTok may require the account itself to be private; or
  - **draft** (``video.upload``, default): the video lands in the creator's TikTok inbox and they
    finish posting in the TikTok app — works for every app.
* Upload: ``FILE_UPLOAD`` in chunks (5-64 MB each, the last one takes the remainder) with
  ``Content-Range``; then the publish status is polled.
* Numbers: ``video.list`` (views, likes, comments, shares) for posted videos.
"""

from __future__ import annotations

import hashlib
import logging
import math
import secrets
import time
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.models import SocialAccount
from . import apps, social
from .http import PlatformError, request

log = logging.getLogger(__name__)

SCOPES = ["user.info.basic", "video.publish", "video.upload", "video.list"]
PRIVACY = ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY")
MIN_CHUNK = 5 * 1024 * 1024
MAX_CHUNK = 64 * 1024 * 1024
TOKEN_ERRORS = ("access_token_invalid", "token_not_authorized_for_specified_open_id", "invalid_grant")
QUOTA_ERRORS = ("rate_limit_exceeded", "spam_risk_too_many_posts", "spam_risk_user_banned_from_posting",
                "reached_active_user_cap")


def _api(path: str) -> str:
    return f"{get_settings().tiktok_api_base.rstrip('/')}{path}"


def _error(response) -> PlatformError:
    return social.api_error("tiktok", response, token_codes=TOKEN_ERRORS, quota_codes=QUOTA_ERRORS)


def _ok(response) -> dict:
    """TikTok answers 200 with ``error.code == "ok"`` on success."""
    try:
        body = response.json()
    except ValueError:
        body = {}
    code = ((body.get("error") or {}).get("code") or "ok") if isinstance(body, dict) else "ok"
    if response.status_code not in (200, 201) or code != "ok":
        raise _error(response)
    return body.get("data") or {}


# ------------------------------------------------------------------ sign-in
def start(db: Session, user_id: uuid.UUID, *, origin: str | None = None) -> str:
    app = social.app_or_fail(db, "tiktok")
    params = {"client_key": app.client_id, "scope": ",".join(SCOPES), "response_type": "code"}
    verifier = None
    if app.desktop and apps.loopback_origin(origin):
        # Login Kit for Desktop: straight back to this computer, protected with PKCE. TikTok wants the
        # challenge as hex, unlike everyone else (RFC 7636 says base64url).
        verifier = secrets.token_urlsafe(48)
        params.update(code_challenge=hashlib.sha256(verifier.encode()).hexdigest(), code_challenge_method="S256")
    return social.start(db, "tiktok", user_id, f"{get_settings().tiktok_auth_base.rstrip('/')}/v2/auth/authorize/",
                        params, origin=origin, verifier=verifier)


def _token(data: dict) -> dict:
    response = request("tiktok", "POST", _api("/v2/oauth/token/"), data=data,
                       headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        body = response.json() if response.content else {}
    except ValueError:  # an error page instead of an answer
        body = {}
    if response.status_code != 200 or "access_token" not in body:
        busy = response.status_code >= 500 or response.status_code == 429  # says nothing about the sign-in itself
        raise PlatformError("tiktok", f"TikTok sign-in failed: {body.get('error_description') or body.get('error') or response.text[:200]}",
                            status=response.status_code, reason="busy" if busy else "token", retryable=busy)
    return {"access_token": body["access_token"], "refresh_token": body.get("refresh_token"),
            "open_id": body.get("open_id"), "scope": body.get("scope", ""),
            "expires_at": social.expires(body.get("expires_in"), 86_400),
            "refresh_expires_at": social.expires(body.get("refresh_expires_in"), 31_536_000)}


def check_app(client_key: str, client_secret: str) -> tuple[bool | None, str]:
    """Ask TikTok whether it knows this client key and secret, before anyone signs in (a client-credentials
    token: TikTok answers ``invalid_client`` when either is wrong)."""
    try:
        response = request("tiktok", "POST", _api("/v2/oauth/token/"), max_attempts=1, timeout=15,
                           data={"client_key": client_key, "client_secret": client_secret,
                                 "grant_type": "client_credentials"},
                           headers={"Content-Type": "application/x-www-form-urlencoded"})
        body = response.json() if response.content else {}
    except (PlatformError, OSError, ValueError) as exc:
        return None, f"Saved, but TikTok couldn't be reached to check it ({exc.__class__.__name__})."
    if response.status_code == 200 and body.get("access_token"):
        return True, "TikTok recognised the app."
    error = str(body.get("error") or "")
    if error in ("invalid_client", "unauthorized_client") or "client" in str(body.get("error_description", "")).lower():
        return False, ("TikTok doesn't recognise this client key and secret. Copy both again from TikTok for Developers "
                       "→ your app → App details (Client key / Client secret), with no spaces.")
    return None, f"Saved; TikTok's answer couldn't be interpreted ({error or response.status_code})."


def finish(db: Session, state: str, code: str, user_id: uuid.UUID) -> dict:
    row = social.take_state(db, "tiktok", state, user_id)
    app = social.app_or_fail(db, "tiktok")
    return _token({"client_key": app.client_id, "client_secret": app.client_secret, "code": code,
                   "grant_type": "authorization_code", "redirect_uri": row.redirect_uri,
                   **({"code_verifier": row.code_verifier} if row.code_verifier else {})})


def access_token(db: Session, account: SocialAccount) -> str:
    data = social.tokens(db, account)
    if social.needs_refresh(data, margin=timedelta(minutes=30)):
        app = social.app_or_fail(db, "tiktok")
        try:
            fresh = _token({"client_key": app.client_id, "client_secret": app.client_secret,
                            "grant_type": "refresh_token", "refresh_token": data.get("refresh_token") or ""})
        except PlatformError as exc:
            if exc.retryable:  # no internet, or TikTok is down: the sign-in itself is fine
                raise
            account.status = "reauth_required"
            raise PlatformError("tiktok", "TikTok access expired. Reconnect the account.", reason="token") from exc
        data.update({k: v for k, v in fresh.items() if v})
        social.update_tokens(db, account, data)
        account.meta = {**(account.meta or {}), "sign_in_ends": data.get("refresh_expires_at")}
    return data["access_token"]


#: Profile fields ``user.info.basic`` allows. ``username`` needs ``user.info.profile``: TikTok refuses
#: the whole request (``scope_not_authorized``) when a field is asked for without its scope.
BASIC_FIELDS = "open_id,union_id,avatar_url,display_name"


def me(token: str, granted: str | list[str] | None = None) -> dict:
    """The signed-in TikTok user. ``granted``: the scopes TikTok returned with the token; ``username``
    is asked for only when ``user.info.profile`` is among them."""
    scopes = set(granted.split(",") if isinstance(granted, str) else granted or [])
    fields = BASIC_FIELDS + (",username" if "user.info.profile" in scopes else "")
    response = request("tiktok", "GET", _api("/v2/user/info/"), headers={"Authorization": f"Bearer {token}"},
                       params={"fields": fields})
    return _ok(response).get("user") or {}


def revoke(db: Session, account: SocialAccount) -> None:
    try:
        app = social.app_or_fail(db, "tiktok")  # inside: with no sign-in app, disconnecting still works locally
        request("tiktok", "POST", _api("/v2/oauth/revoke/"), max_attempts=2,
                data={"client_key": app.client_id, "client_secret": app.client_secret,
                      "token": social.tokens(db, account).get("access_token", "")})
    except Exception as exc:  # noqa: BLE001 - disconnecting locally must work even if TikTok can't be reached
        log.warning("Revoking the TikTok sign-in at TikTok failed (it is deleted here anyway): %s", exc)


# ------------------------------------------------------------------ posting
def creator_info(token: str) -> dict:
    response = request("tiktok", "POST", _api("/v2/post/publish/creator_info/query/"), json={},
                       headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"})
    return _ok(response)


def chunk_plan(size: int) -> tuple[int, int]:
    """(chunk size, chunk count): one chunk under 5 MB; else 10 MB chunks (the last one takes the rest)."""
    if size <= MIN_CHUNK:
        return size, 1
    chunk = min(MAX_CHUNK, max(MIN_CHUNK, 10 * 1024 * 1024))
    return chunk, max(1, math.floor(size / chunk))


def init_upload(token: str, size: int, *, mode: str, caption: str = "", privacy: str = "SELF_ONLY",
                disable_comment: bool = False, disable_duet: bool = False, disable_stitch: bool = False,
                cover_ms: int | None = None, paid: bool = False) -> dict:
    """Start a direct post (``mode="direct"``) or a draft in the creator's inbox (``"draft"``)."""
    chunk, count = chunk_plan(size)
    body: dict = {"source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk,
                                  "total_chunk_count": count}}
    path = "/v2/post/publish/inbox/video/init/"
    if mode == "direct":
        path = "/v2/post/publish/video/init/"
        body["post_info"] = {"title": caption[:2200], "privacy_level": privacy, "disable_comment": disable_comment,
                             "disable_duet": disable_duet, "disable_stitch": disable_stitch,
                             **({"video_cover_timestamp_ms": int(cover_ms)} if cover_ms is not None else {}),
                             **({"brand_content_toggle": True} if paid else {})}
    response = request("tiktok", "POST", _api(path), json=body,
                       headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"})
    data = _ok(response)
    return {"publish_id": data["publish_id"], "upload_url": data["upload_url"], "chunk_size": chunk, "chunks": count}


def upload(upload_url: str, path: Path, *, chunk_size: int, chunks: int, start_chunk: int = 0,
           on_chunk=None, cancelled=None) -> None:
    size = path.stat().st_size
    with open(path, "rb") as handle:
        for n in range(start_chunk, chunks):
            if cancelled and cancelled():
                raise PlatformError("tiktok", "Publishing cancelled", reason="cancelled")
            first = n * chunk_size
            last = size - 1 if n == chunks - 1 else first + chunk_size - 1
            handle.seek(first)
            body = handle.read(last - first + 1)
            response = request("tiktok", "PUT", upload_url, content=body, timeout=600,
                               headers={"Content-Type": "video/mp4", "Content-Length": str(len(body)),
                                        "Content-Range": f"bytes {first}-{last}/{size}"})
            if response.status_code not in (200, 201, 206):
                raise _error(response)
            if on_chunk:
                on_chunk(n + 1, chunks)


def status(token: str, publish_id: str) -> dict:
    response = request("tiktok", "POST", _api("/v2/post/publish/status/fetch/"), json={"publish_id": publish_id},
                       headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"})
    return _ok(response)


def wait(token: str, publish_id: str, *, mode: str, timeout_s: float = 900, interval_s: float = 10,
         cancelled=None) -> dict:
    """Poll until TikTok has the post (direct) or has put it in the creator's inbox (draft)."""
    done = {"PUBLISH_COMPLETE"} if mode == "direct" else {"SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"}
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        info = status(token, publish_id)
        if info.get("status") in done:
            return info
        if info.get("status") == "FAILED":
            raise PlatformError("tiktok", f"TikTok could not post the video: {info.get('fail_reason') or 'failed'}",
                                reason=str(info.get("fail_reason") or "failed"))
        if cancelled and cancelled():
            raise PlatformError("tiktok", "Publishing cancelled", reason="cancelled")
        time.sleep(interval_s)
    raise PlatformError("tiktok", "TikTok processing did not finish in time", retryable=True, reason="timeout")


def video_url(username: str | None, post_id: str | None) -> str | None:
    if not post_id:
        return None
    return f"https://www.tiktok.com/@{username}/video/{post_id}" if username else f"https://www.tiktok.com/video/{post_id}"


def video_stats(token: str, video_ids: list[str]) -> dict[str, dict]:
    """Views, likes, comments and shares per posted video (``video.list``)."""
    response = request("tiktok", "POST", _api("/v2/video/query/"),
                       params={"fields": "id,view_count,like_count,comment_count,share_count,create_time"},
                       json={"filters": {"video_ids": video_ids[:20]}},
                       headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"})
    return {str(v.get("id")): v for v in _ok(response).get("videos", [])}
