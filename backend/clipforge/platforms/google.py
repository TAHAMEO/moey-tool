"""Google OAuth 2.0 (authorization code flow with PKCE) for YouTube and Google Drive.

The OAuth app comes from :mod:`.apps` (saved in CLIPFORGE, built into this
copy, or environment). A *desktop* app returns to CLIPFORGE on this computer
(``http://localhost:<port>``) without any redirect registration; a *web* app
returns to the registered public address. CLIPFORGE never sees the Google
password. Tokens are stored encrypted; refresh tokens are used automatically
and revoked on disconnect.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import uuid
from datetime import UTC, datetime, time, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.base import utcnow
from ..db.models import OAuthState, PlatformQuotaUsage, SocialAccount
from ..security.crypto import read_secret_json, store_secret, update_secret
from . import apps
from .http import PlatformError, request

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPES = {
    "youtube": [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.force-ssl",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/yt-analytics.readonly",
    ],
    "google_drive": ["https://www.googleapis.com/auth/drive.readonly"],
}
STATE_TTL = timedelta(minutes=15)


class OAuthNotConfigured(RuntimeError):
    pass


def configured(db: Session | None = None) -> bool:
    return apps.google_app(db) is not None


def _app(db: Session) -> apps.GoogleApp:
    app = apps.google_app(db)
    if app is None:
        raise PlatformError("google", "Google sign-in isn't set up any more. Set it up again in Settings → Accounts, "
                                      "then reconnect.", reason="reauth")
    return app


def start(db: Session, user_id: uuid.UUID, purpose: str, *, origin: str | None = None) -> str:
    app = apps.google_app(db)
    if app is None:
        raise OAuthNotConfigured("Google sign-in isn't set up yet.")
    if purpose not in SCOPES:
        raise ValueError("Unknown Google connection purpose")
    redirect, problem = apps.google_redirect(app, origin)
    if problem:
        raise OAuthNotConfigured(problem)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = f"google:{purpose}:{secrets.token_urlsafe(24)}"
    db.add(OAuthState(state=state, provider="google", user_id=user_id, code_verifier=verifier, redirect_uri=redirect))
    params = {
        "client_id": app.client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": " ".join(SCOPES[purpose]),
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def _token_url() -> str:
    return get_settings().google_oauth_base.rstrip("/") + "/token"


def finish(db: Session, state: str, code: str, user_id: uuid.UUID) -> tuple[str, dict]:
    """Exchange the authorization code. Returns (purpose, token payload)."""
    row = db.get(OAuthState, state)
    if row is None or row.provider != "google" or row.user_id != user_id or row.created_at < utcnow() - STATE_TTL:
        raise PlatformError("google", "This sign-in link expired or was not started from this account. Please try again.")
    db.delete(row)
    app = _app(db)
    response = request("google", "POST", _token_url(), data={
        "code": code, "client_id": app.client_id, "client_secret": app.client_secret, "redirect_uri": row.redirect_uri,
        "grant_type": "authorization_code", "code_verifier": row.code_verifier,
    })
    if response.status_code != 200:
        raise PlatformError("google", f"Google rejected the sign-in ({response.json().get('error', response.status_code)}).")
    tokens = response.json()
    tokens["expires_at"] = (utcnow() + timedelta(seconds=int(tokens.get("expires_in", 3600)))).isoformat()
    return state.split(":")[1], tokens


def check_app(app: apps.GoogleApp) -> tuple[bool | None, str]:
    """Ask Google whether it knows this client (a deliberately invalid code: 'invalid_client' means it doesn't)."""
    try:
        response = request("google", "POST", _token_url(), max_attempts=1, data={
            "code": "clipforge-credential-check", "client_id": app.client_id, "client_secret": app.client_secret,
            "redirect_uri": "http://localhost", "grant_type": "authorization_code"})
        error = response.json().get("error") if "json" in response.headers.get("content-type", "") else None
    except (PlatformError, OSError, ValueError) as exc:
        return None, f"Saved, but Google couldn't be reached to check it ({exc.__class__.__name__})."
    if error in ("invalid_client", "unauthorized_client"):
        return False, "Google doesn't recognise this client ID and secret. Copy both again from Google Cloud → Credentials."
    if error in ("invalid_grant", "redirect_uri_mismatch", "invalid_request"):
        return True, "Google recognised the app."
    return None, f"Saved; Google's answer couldn't be interpreted ({error or response.status_code})."


def save_account(db: Session, *, platform: str, external_id: str, display_name: str, tokens: dict, meta: dict) -> SocialAccount:
    account = db.execute(select(SocialAccount).where(SocialAccount.platform == platform,
                                                     SocialAccount.external_account_id == external_id)).scalar_one_or_none()
    scopes = tokens.get("scope", "").split()
    if account is None:
        account = SocialAccount(platform=platform, external_account_id=external_id)
        db.add(account)
        db.flush()
    if account.secret_id:
        from ..db.models import Secret

        previous = read_secret_json(db, account.secret_id)
        if not tokens.get("refresh_token") and previous.get("refresh_token"):
            tokens["refresh_token"] = previous["refresh_token"]
        update_secret(db, db.get(Secret, account.secret_id), tokens, hint="oauth tokens")
    else:
        account.secret_id = store_secret(db, f"oauth:{platform}:{account.id}", tokens, hint="oauth tokens").id
    account.display_name = display_name
    account.scopes = scopes
    account.status = "connected"
    # The owner's own choices (default account, label) stay when an account is connected again. An app in
    # Google's "testing" state gets a sign-in that ends after 7 days: Google says so, and CLIPFORGE warns.
    ends = tokens.get("refresh_token_expires_in")
    merged = {**(account.meta or {}), **meta,
              "sign_in_ends": (utcnow() + timedelta(seconds=int(ends))).isoformat() if ends else None}
    if isinstance(merged.get("last_test"), dict) and not merged["last_test"].get("ok"):
        merged.pop("last_test")  # a failed test from before is out of date
    account.meta = merged
    account.token_expires_at = utcnow() + timedelta(seconds=int(tokens.get("expires_in", 3600)))
    db.flush()
    return account


def access_token(db: Session, account: SocialAccount) -> str:
    """Valid access token, refreshing it when it expires within a minute."""
    from datetime import datetime

    from ..db.models import Secret

    tokens = read_secret_json(db, account.secret_id)
    expires_at = datetime.fromisoformat(tokens["expires_at"]) if tokens.get("expires_at") else utcnow()
    if expires_at > utcnow() + timedelta(seconds=60):
        return tokens["access_token"]
    if not tokens.get("refresh_token"):
        account.status = "reauth_required"
        raise PlatformError("google", "Google access expired and no refresh token is stored. Reconnect the account.", reason="reauth")
    app = _app(db)
    response = request("google", "POST", _token_url(), data={
        "client_id": app.client_id, "client_secret": app.client_secret,
        "refresh_token": tokens["refresh_token"], "grant_type": "refresh_token",
    })
    if response.status_code != 200:
        error = response.json().get("error") if response.headers.get("content-type", "").startswith("application/json") else None
        if error in ("invalid_grant", "invalid_client", "unauthorized_client"):
            account.status = "reauth_required"
            raise PlatformError("google", "Google access was revoked or expired. Reconnect the account.", reason="reauth")
        raise PlatformError("google", f"Token refresh failed ({response.status_code})", retryable=response.status_code >= 500)
    fresh = response.json()
    tokens.update({"access_token": fresh["access_token"],
                   "expires_at": (utcnow() + timedelta(seconds=int(fresh.get("expires_in", 3600)))).isoformat()})
    update_secret(db, db.get(Secret, account.secret_id), tokens, hint="oauth tokens")
    account.token_expires_at = utcnow() + timedelta(seconds=int(fresh.get("expires_in", 3600)))
    account.status = "connected"
    return tokens["access_token"]


def revoke(db: Session, account: SocialAccount) -> None:
    try:
        tokens = read_secret_json(db, account.secret_id)
        token = tokens.get("refresh_token") or tokens.get("access_token")
        if token:
            request("google", "POST", get_settings().google_oauth_base.rstrip("/") + "/revoke", params={"token": token},
                    max_attempts=2)
    except Exception as exc:  # noqa: BLE001 - revocation is best effort; local deletion always proceeds
        log.warning("Token revocation at Google failed (tokens are deleted locally anyway): %s", exc)


# YouTube quota resets at midnight Pacific Time. Since June 1, 2026 uploads and searches are counted on their own
# (https://developers.google.com/youtube/v3/determine_quota_cost): 100 calls a day each, nothing from the 10,000
# units everything else shares.
OWN_LIMITS = {"videos.insert": 100, "search.list": 100}
QUOTA_COST = {"videos.list": 1, "channels.list": 1, "videos.update": 50, "videos.delete": 50,
              "captions.insert": 400,
              "captions.list": 50,
              "captions.download": 200, "captions.update": 450, "thumbnails.set": 50, "playlistItems.insert": 50,
              "playlistItems.list": 1}
DAILY_QUOTA = 10_000
#: One Short on YouTube, besides the upload itself: its caption track, the thumbnail, a playlist entry and a few
#: checks.
UPLOAD_COST = (QUOTA_COST["captions.insert"] + QUOTA_COST["thumbnails.set"]
               + QUOTA_COST["playlistItems.insert"] + 4 * QUOTA_COST["videos.list"])


def _quota_day() -> str:
    return utcnow().astimezone(ZoneInfo("America/Los_Angeles")).date().isoformat()


def _quota_row(db: Session, *, create: bool = False) -> PlatformQuotaUsage | None:
    day = _quota_day()
    row = db.execute(select(PlatformQuotaUsage).where(PlatformQuotaUsage.platform == "youtube",
                                                      PlatformQuotaUsage.day == day)).scalar_one_or_none()
    if row is None and create:
        row = PlatformQuotaUsage(platform="youtube", day=day, units=0, calls=0, operations={}, exhausted=False)
        db.add(row)
    return row


def daily_quota(db: Session) -> int:
    """The project's daily YouTube API quota: 10,000 units unless Google granted more (Settings → Publishing)."""
    from ..services import app_settings

    return int(app_settings.get_section(db, "publishing").youtube_daily_quota)


def record_quota(db: Session, operation: str) -> int:
    row = _quota_row(db, create=True)
    own = operation in OWN_LIMITS
    cost = 0 if own else QUOTA_COST.get(operation, 1)
    name = f"calls:{operation}" if own else operation  # a new name: older versions wrote units under the plain one
    row.units = (row.units or 0) + cost
    row.calls = (row.calls or 0) + 1
    row.operations = {**(row.operations or {}), name: int((row.operations or {}).get(name, 0)) + (1 if own else cost)}
    db.flush()
    return row.units


def mark_quota_exhausted(db: Session) -> None:
    """YouTube answered "quota exceeded": its count is the real one, so nothing more is tried until the reset."""
    row = _quota_row(db, create=True)
    row.exhausted = True
    db.flush()


def next_quota_reset() -> datetime:
    """A few minutes after the next midnight Pacific Time, when the daily quota is restored."""
    pacific = ZoneInfo("America/Los_Angeles")
    tomorrow = utcnow().astimezone(pacific).date() + timedelta(days=1)
    return datetime.combine(tomorrow, time(0, 10), pacific).astimezone(UTC)


def quota_remaining(db: Session) -> int:
    row = _quota_row(db)
    if row is not None and row.exhausted:
        return 0
    return daily_quota(db) - (row.units if row else 0)


def calls_limit(db: Session, operation: str) -> int:
    from ..services import app_settings

    if operation == "videos.insert":
        return int(app_settings.get_section(db, "publishing").youtube_daily_uploads)
    return OWN_LIMITS[operation]


def calls_left(db: Session, operation: str) -> int:
    """How many uploads (``videos.insert``) or searches (``search.list``) are left today."""
    row = _quota_row(db)
    if row is not None and row.exhausted:
        return 0
    used = int(((row.operations or {}) if row else {}).get(f"calls:{operation}", 0))
    return max(0, calls_limit(db, operation) - used)


def can_upload(db: Session, *, margin: int = 0) -> bool:
    """An upload is left today, and ``margin`` units for the steps after it."""
    row = _quota_row(db)
    return not (row is not None and row.exhausted) and calls_left(db, "videos.insert") >= 1 and quota_remaining(db) >= margin


def quota_status(db: Session, *, waiting_uploads: int = 0) -> dict:
    """Today's YouTube quota for the dashboard: used, left, what used it, Shorts that still fit, and a
    warning when the Shorts waiting to go out today don't fit."""
    row = _quota_row(db)
    limit = daily_quota(db)
    remaining = quota_remaining(db)
    bucket = calls_left(db, "videos.insert")
    uploads_left = max(0, min(bucket, remaining // UPLOAD_COST))
    operations = (row.operations or {}) if row else {}
    if row is not None and row.exhausted:
        warning = "YouTube says today's quota is used up. Uploads wait for the reset and then go out by themselves."
    elif uploads_left == 0:
        warning = "Not enough quota left today for another Short. Uploads wait for the reset and then go out by themselves."
    elif waiting_uploads > uploads_left:
        warning = (f"{waiting_uploads} Shorts are waiting but only about {uploads_left} fit in today's quota; "
                   "the rest go out after the reset.")
    elif uploads_left <= 1:
        warning = "Only about one more Short fits in today's quota."
    else:
        warning = None
    return {"limit": limit, "used": row.units if row else 0,
            "remaining": remaining, "upload_cost": UPLOAD_COST, "uploads_left": uploads_left,
            "waiting_uploads": waiting_uploads, "exhausted": bool(row is not None and row.exhausted),
            "resets_at": next_quota_reset().isoformat(),
            "uploads": {"used": int(operations.get("calls:videos.insert", 0)), "limit": calls_limit(db, "videos.insert")},
            "searches": {"used": int(operations.get("calls:search.list", 0)), "limit": OWN_LIMITS["search.list"]},
            "by_operation": dict(sorted(((k, v) for k, v in operations.items() if not k.startswith("calls:")),
                                        key=lambda kv: -kv[1])),
            "warning": warning}
