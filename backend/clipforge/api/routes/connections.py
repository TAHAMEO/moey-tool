"""Social and storage account connections via official OAuth flows.

Passwords are never handled: the owner signs in on Google's or Instagram's own
page; CLIPFORGE receives an authorization code (bound to a single-use,
user-bound, 15-minute ``state``) and stores the resulting tokens encrypted.

Connecting is one click once the OAuth app is known (built into this copy, or
saved once in Settings → Accounts — see platforms/apps.py). The sign-in runs in
a popup that closes itself and tells the Settings page the result.
"""

from __future__ import annotations

import logging
import uuid
from typing import Literal
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db.base import get_db
from ...db.models import OAuthState, SocialAccount
from ...jobs import queue
from ...platforms import (
    apps,
    drive,
    facebook,
    google,
    google_file,
    health,
    instagram,
    social,
    tiktok,
    youtube,
    zernio,
)
from ...platforms.http import PlatformError
from ...publishing import account_test, schedule
from ...security.audit import audit
from ...security.crypto import delete_secret, store_secret
from ..deps import Principal, admin, client_ip, current_principal, viewer
from . import connect_all

router = APIRouter(prefix="/connections", tags=["connections"])
log = logging.getLogger(__name__)


class GoogleStart(BaseModel):
    purpose: Literal["youtube", "google_drive"] = "youtube"
    #: The browser's origin (window.location.origin): a Desktop-app client returns there.
    origin: str | None = Field(None, max_length=100)


class InstagramStart(BaseModel):
    origin: str | None = Field(None, max_length=100)


class GoogleAppIn(BaseModel):
    client_id: str = Field(..., max_length=200)
    client_secret: str = Field(..., max_length=200)
    kind: Literal["web", "desktop"] = "desktop"


class MetaAppIn(BaseModel):
    app_id: str = Field(..., max_length=40)
    app_secret: str = Field(..., max_length=200)
    relay_url: str | None = Field(None, max_length=500)


def _account(a: SocialAccount) -> dict:
    via = zernio.is_via(a)
    return {"id": str(a.id), "platform": a.platform, "display_name": a.display_name, "external_id": a.external_account_id,
            "status": a.status, "scopes": a.scopes, "connected_at": a.connected_at, "token_expires_at": a.token_expires_at,
            "test_upload": account_test.ZERNIO_EXPLAINED if via else account_test.UPLOAD_EXPLAINED.get(a.platform),
            "via": zernio.PLATFORM if via else None, "sign_in_ends": health.sign_in_ends(a),
            "ends_soon": health.ends_soon(a) is not None,
            "meta": {k: v for k, v in (a.meta or {}).items()
                     if k in ("username", "account_type", "channel_title", "email", "page_name",
                              "default", "label", "avatar_url", "last_test", "note", "profile_url")}}


@router.get("/relay-page")
def relay_page(_: Principal = Depends(viewer)):
    """The sign-in relay page to publish once on any HTTPS host (GitHub Pages…): TikTok, Facebook,
    and Instagram only return to https:// addresses (docs/ONE_CLICK_CONNECT.md)."""
    from pathlib import Path

    from fastapi.responses import FileResponse

    root = Path(__file__).resolve().parents[4]
    page = root / "deploy" / "oauth-relay" / "connect.html"
    if not page.is_file():
        raise HTTPException(404, {"code": "not_found", "message": "The relay page isn't part of this installation."})
    return FileResponse(page, media_type="text/html", filename="connect.html")


@router.get("")
def list_connections(origin: str | None = None, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    settings = get_settings()
    # Pinterest was removed (0.7.72): an account connected before isn't shown or used.
    accounts = db.execute(select(SocialAccount).where(SocialAccount.platform.not_in(("pinterest", zernio.PLATFORM)))
                          .order_by(SocialAccount.connected_at)).scalars()
    return {
        "accounts": [_account(a) for a in accounts],
        "apps": {**apps.status(db, origin), "youtube_api_key": settings.youtube_api_key is not None},
        "zernio": connect_all.summary(db),
        "youtube_quota_remaining": google.quota_remaining(db),
        "youtube_quota": google.quota_status(db, waiting_uploads=schedule.youtube_uploads_waiting(db)),
    }


# ------------------------------------------------------------ app set-up (once)
@router.put("/apps/google")
def save_google_app(body: GoogleAppIn, request: Request, db: Session = Depends(get_db, scope="function"),
                    principal: Principal = Depends(admin)) -> dict:
    """Save the Google OAuth client in CLIPFORGE (encrypted); used right away, no restart."""
    current = apps.google_app(db)
    before = current.client_id if current else None
    try:
        app = apps.save_google(db, client_id=body.client_id, client_secret=body.client_secret, kind=body.kind)
    except ValueError as exc:
        raise HTTPException(422, {"code": "invalid", "message": str(exc)}) from exc
    verdict, detail = google.check_app(app)
    if verdict is False:
        db.rollback()
        raise HTTPException(422, {"code": "rejected", "message": detail})
    audit(db, "connection.app_saved", user_id=principal.id, target_type="oauth_app", target_id=None,
          details={"provider": "google", "kind": body.kind, "verified": verdict}, ip=client_ip(request))
    _new_google_client(db, before, body.client_id.strip())
    return {"ok": True, "verified": verdict, "detail": detail}


def _new_google_client(db: Session, before: str | None, client_id: str) -> None:
    """Google renews a sign-in only for the client that made it: with another one, say "reconnect" now
    instead of when the next post fails."""
    if before and before != client_id:
        for account in db.execute(select(SocialAccount).where(SocialAccount.platform.in_(("youtube", "google_drive")),
                                                              SocialAccount.status == "connected", zernio.direct())).scalars():
            account.status = "reauth_required"


class GoogleFile(BaseModel):
    #: What is in the file Google Cloud downloaded (chosen or dropped by the owner) …
    text: str | None = Field(None, max_length=20_000)
    #: … or the name of one CLIPFORGE found in Downloads, after the owner said yes.
    found: str | None = Field(None, max_length=200)


@router.get("/apps/google/found")
def find_google_file(since: float = 0, _: Principal = Depends(admin)) -> dict:
    """While the set-up window is open: did Google's file land in Downloads? Only its name is told; nothing
    is used until the owner says so."""
    return {"found": google_file.look(since) if get_settings().local_mode else None}


@router.post("/apps/google/file")
def save_google_file(body: GoogleFile, request: Request, db: Session = Depends(get_db, scope="function"),
                     principal: Principal = Depends(admin)) -> dict:
    """Google sign-in from the downloaded file: nothing to copy or paste."""
    try:
        text = body.text
        if text is None:
            if not get_settings().local_mode or not body.found:
                raise ValueError("Choose the file Google downloaded.")
            text = google_file.read(body.found)
        client = apps.read_google_file(text)
    except ValueError as exc:
        raise HTTPException(422, {"code": "invalid", "message": str(exc)}) from exc
    return save_google_app(GoogleAppIn(**client), request, db, principal)


@router.put("/apps/instagram")
def save_instagram_app(body: MetaAppIn, request: Request, db: Session = Depends(get_db, scope="function"),
                       principal: Principal = Depends(admin)) -> dict:
    try:
        apps.save_meta(db, app_id=body.app_id, app_secret=body.app_secret, relay_url=body.relay_url)
    except ValueError as exc:
        raise HTTPException(422, {"code": "invalid", "message": str(exc)}) from exc
    audit(db, "connection.app_saved", user_id=principal.id, target_type="oauth_app", target_id=None,
          details={"provider": "instagram", "relay": bool(body.relay_url)}, ip=client_ip(request))
    return {"ok": True, "verified": None, "detail": "Saved. Instagram checks it when you connect."}


class SocialAppIn(BaseModel):
    client_id: str = Field(..., max_length=80)
    client_secret: str = Field(..., max_length=200)
    relay_url: str | None = Field(None, max_length=500)
    #: Facebook Login for Business only: the configuration's ID (it replaces the list of permissions).
    config_id: str | None = Field(None, max_length=40)
    #: TikTok only: the app has Login Kit for Desktop (it returns straight to this computer, no relay page).
    desktop: bool = False


Social = Literal["tiktok", "facebook"]
CLIENTS = {"tiktok": tiktok, "facebook": facebook}


@router.put("/apps/{provider}")
def save_social_app(provider: Social, body: SocialAppIn, request: Request, db: Session = Depends(get_db, scope="function"),
                    principal: Principal = Depends(admin)) -> dict:
    """Save the TikTok or Facebook app once (encrypted); used right away."""
    try:
        app = apps.save_oauth_app(db, provider, client_id=body.client_id, client_secret=body.client_secret,
                                  relay_url=body.relay_url, config_id=body.config_id, desktop=body.desktop)
    except ValueError as exc:
        raise HTTPException(422, {"code": "invalid", "message": str(exc)}) from exc
    verdict, detail = None, f"Saved. {apps.SOCIAL_APPS[provider]['label']} checks it when you connect."
    if provider in ("tiktok", "facebook"):
        verdict, detail = CLIENTS[provider].check_app(app.client_id, app.client_secret)
        if verdict is False:
            db.rollback()
            raise HTTPException(422, {"code": "rejected", "message": detail})
    audit(db, "connection.app_saved", user_id=principal.id, target_type="oauth_app", target_id=None,
          details={"provider": provider, "relay": bool(body.relay_url), "verified": verdict}, ip=client_ip(request))
    return {"ok": True, "verified": verdict, "detail": detail}


@router.delete("/apps/{provider}")
def forget_app(provider: Literal["google", "instagram", "tiktok", "facebook"], request: Request,
               db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    if provider in CLIENTS:
        apps.forget_oauth_app(db, provider)
    else:
        apps.forget(db, provider)
    audit(db, "connection.app_removed", user_id=principal.id, target_type="oauth_app", target_id=None,
          details={"provider": provider}, ip=client_ip(request))
    return {"ok": True}


# --------------------------------------------------------------- landing pages
def _landing(db: Session, state: str) -> str:
    """Where the browser goes after the sign-in: the address it started from."""
    row = db.get(OAuthState, state) if state else None
    if row is not None:
        parts = urlsplit(row.redirect_uri)
        if apps.loopback_origin(f"{parts.scheme}://{parts.netloc}"):
            return f"{parts.scheme}://{parts.netloc}"
        target = state.rsplit(".", 1)[-1] if state.count(".") == 2 else ""
        if target[:1] in ("l", "i") and target[1:].isdigit():
            return f"http://{'localhost' if target[0] == 'l' else '127.0.0.1'}:{target[1:]}"
    return get_settings().public_base_url.rstrip("/")


def _done(origin: str, *, connected: str | None = None, error: str | None = None) -> RedirectResponse:
    query = f"connected={connected}" if connected else f"error={quote((error or 'cancelled')[:160])}"
    return RedirectResponse(f"{origin}/connected?{query}")


def _refused(label: str, error: str, description: str = "", reason: str = "") -> str:
    """What the platform said when it didn't sign in: its own explanation, not only a code."""
    if not error:
        return "cancelled"
    if error in ("access_denied", "user_denied", "user_cancelled") and not description:
        return "cancelled"
    detail = description or reason
    return f"{label} refused the sign-in: {error}" + (f" ({detail})" if detail and detail != error else "")


def _unexpected(label: str, exc: Exception) -> str:
    """A sign-in that broke on something CLIPFORGE didn't expect: logged in full, and a reason shown
    instead of a bare "Internal Server Error" page in the pop-up."""
    log.exception("%s sign-in failed unexpectedly", label)
    return f"{label} sign-in failed: {exc.__class__.__name__}: {str(exc)[:120]}"


@router.post("/google/start")
def google_start(body: GoogleStart, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    try:
        return {"auth_url": google.start(db, principal.id, body.purpose, origin=body.origin)}
    except google.OAuthNotConfigured as exc:
        raise HTTPException(400, {"code": "not_configured", "message": str(exc)}) from exc


@router.get("/google/callback")
def google_callback(request: Request, state: str = "", code: str = "", error: str = "",
                    db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(current_principal)):
    base = _landing(db, state)
    if error or not code:
        return _done(base, error=error or "cancelled")
    try:
        purpose, tokens = google.finish(db, state, code, principal.id)
        if purpose == "youtube":
            channel = youtube.my_channel(youtube.Auth(access_token=tokens["access_token"]))
            if channel is None:
                raise PlatformError("google", "This Google account has no YouTube channel.")
            account = google.save_account(db, platform="youtube", external_id=channel["id"],
                                          display_name=channel["snippet"]["title"], tokens=tokens,
                                          meta={"channel_title": channel["snippet"]["title"]})
        else:
            user = drive.about(tokens["access_token"])
            account = google.save_account(db, platform="google_drive", external_id=user.get("emailAddress", "drive"),
                                          display_name=user.get("displayName", "Google Drive"), tokens=tokens,
                                          meta={"email": user.get("emailAddress")})
    except PlatformError as exc:
        if exc.reason in ("accessNotConfigured", "SERVICE_DISABLED"):
            return _done(base, error=API_OFF)
        return _done(base, error=str(exc))
    except Exception as exc:  # noqa: BLE001 - the pop-up must say what went wrong
        db.rollback()
        return _done(base, error=_unexpected("Google", exc))
    audit(db, "connection.add", user_id=principal.id, target_type="social_account", target_id=account.id,
          details={"platform": account.platform}, ip=client_ip(request))
    return _done(base, connected=account.platform)


@router.post("/instagram/start")
def instagram_start(body: InstagramStart | None = None, db: Session = Depends(get_db, scope="function"),
                    principal: Principal = Depends(admin)) -> dict:
    try:
        return {"auth_url": instagram.start(db, principal.id, origin=body.origin if body else None)}
    except PlatformError as exc:
        raise HTTPException(400, {"code": "not_configured", "message": str(exc)}) from exc


@router.get("/instagram/callback")
def instagram_callback(request: Request, state: str = "", code: str = "", error: str = "", error_description: str = "",
                       error_reason: str = "", db: Session = Depends(get_db, scope="function"),
                       principal: Principal = Depends(current_principal)):
    base = _landing(db, state)
    if error or not code:
        return _done(base, error=_refused("Instagram", error, error_description, error_reason))
    try:
        tokens = instagram.finish(db, state, code, principal.id)
        profile = instagram.me(tokens["access_token"])
        if not instagram.professional(profile):
            raise PlatformError("instagram", "Publishing needs an Instagram Business or Creator account. Switch it to a "
                                "professional account in the Instagram app (it's free), then connect again.")
        user_id = str(profile.get("user_id") or tokens.get("user_id") or "")
        if not user_id:
            raise PlatformError("instagram", "Instagram didn't say which account signed in. Please try again.")
        account = db.execute(select(SocialAccount).where(SocialAccount.platform == "instagram",
                                                         SocialAccount.external_account_id == user_id)).scalar_one_or_none()
        if account is None:
            account = SocialAccount(platform="instagram", external_account_id=user_id)
            db.add(account)
            db.flush()
        if account.secret_id:
            delete_secret(db, account.secret_id)
        account.secret_id = store_secret(db, f"oauth:instagram:{account.id}", tokens, hint="oauth tokens").id
        account.display_name = profile.get("username", "")
        account.scopes = tokens.get("permissions") or instagram.SCOPES
        account.status = "connected"
        kept = {k: v for k, v in (account.meta or {}).items() if k in ("default", "label")}  # the owner's choices stay
        account.meta = {**kept, "username": profile.get("username"),
                        "account_type": str(profile.get("account_type")).upper()}
    except PlatformError as exc:
        return _done(base, error=str(exc))
    except Exception as exc:  # noqa: BLE001 - the pop-up must say what went wrong
        db.rollback()
        return _done(base, error=_unexpected("Instagram", exc))
    audit(db, "connection.add", user_id=principal.id, target_type="social_account", target_id=account.id,
          details={"platform": "instagram"}, ip=client_ip(request))
    return _done(base, connected="instagram")


#: Shown with a button to Google's page that switches them on (``enable_url``).
API_OFF = "The YouTube API is still switched off in your Google project. Switch it on, wait a minute, then connect again."


class SocialStart(BaseModel):
    origin: str | None = Field(None, max_length=100)


@router.post("/{provider}/start")
def social_start(provider: Social, body: SocialStart | None = None, db: Session = Depends(get_db, scope="function"),
                 principal: Principal = Depends(admin)) -> dict:
    try:
        return {"auth_url": CLIENTS[provider].start(db, principal.id, origin=body.origin if body else None)}
    except PlatformError as exc:
        raise HTTPException(400, {"code": "not_configured", "message": str(exc)}) from exc


@router.get("/{provider}/callback")
def social_callback(provider: Social, request: Request, state: str = "", code: str = "", error: str = "",
                    error_description: str = "", error_reason: str = "",
                    db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(current_principal)):
    base = _landing(db, state)
    label = apps.SOCIAL_APPS[provider]["label"]
    if error or not code:
        return _done(base, error=_refused(label, error, error_description, error_reason))
    try:
        accounts = _connect(db, provider, state, code, principal.id)
    except PlatformError as exc:
        return _done(base, error=str(exc))
    except Exception as exc:  # noqa: BLE001 - the pop-up must say what went wrong
        db.rollback()
        return _done(base, error=_unexpected(label, exc))
    for account in accounts:
        audit(db, "connection.add", user_id=principal.id, target_type="social_account", target_id=account.id,
              details={"platform": provider}, ip=client_ip(request))
    return _done(base, connected=provider)


def _connect(db: Session, provider: str, state: str, code: str, user_id) -> list[SocialAccount]:
    """Finish the sign-in and save the account(s): TikTok gives one account, Facebook
    one per Page the owner manages."""
    tokens = CLIENTS[provider].finish(db, state, code, user_id)
    if provider == "tiktok":
        profile = tiktok.me(tokens["access_token"], tokens.get("scope"))
        return [social.save_account(db, platform="tiktok", external_id=str(profile.get("open_id") or tokens.get("open_id")),
                                    display_name=profile.get("display_name") or profile.get("username") or "TikTok",
                                    tokens=tokens, scopes=tokens.get("scope", "").split(","),
                                    meta={"username": profile.get("username"), "avatar_url": profile.get("avatar_url")})]
    pages = facebook.pages(tokens["access_token"])
    if not pages:
        raise PlatformError("facebook", "Facebook gave CLIPFORGE no Page. Reels are posted to Pages: connect again and, "
                            "in Facebook's dialog, choose Edit access (or Edit settings) and tick your Page(s). The "
                            "account must manage a Page with full control.")
    return [social.save_account(db, platform="facebook", external_id=str(page["id"]), display_name=page.get("name", "Page"),
                                tokens={"access_token": page["access_token"], "user_expires_at": tokens["expires_at"]},
                                scopes=facebook.SCOPES, meta={"page_name": page.get("name"), "tasks": page.get("tasks")})
            for page in pages]


class AccountPatch(BaseModel):
    default: bool | None = None
    label: str | None = Field(None, max_length=60)


@router.patch("/{account_id}")
def update_account(account_id: uuid.UUID, body: AccountPatch, db: Session = Depends(get_db, scope="function"),
                   principal: Principal = Depends(admin)) -> dict:
    """Account choices: the default account for its platform, a label."""
    account = db.get(SocialAccount, account_id)
    if account is None:
        raise HTTPException(404, {"code": "not_found", "message": "Connection not found."})
    meta = dict(account.meta or {})
    if body.label is not None:
        meta["label"] = body.label.strip()
    if body.default:
        for other in db.execute(select(SocialAccount).where(SocialAccount.platform == account.platform)).scalars():
            other.meta = {**(other.meta or {}), "default": other.id == account.id}
        meta["default"] = True
    account.meta = meta
    return _account(account)


class AccountTest(BaseModel):
    #: "check": read the account (nothing is uploaded); "upload": one test video, never posted.
    mode: Literal["check", "upload"] = "check"


@router.post("/{account_id}/test")
def test_account(account_id: uuid.UUID, body: AccountTest, request: Request, db: Session = Depends(get_db, scope="function"),
                 principal: Principal = Depends(admin)) -> dict:
    """Settings → Accounts → Test. A quick check answers at once; a test upload runs as a job."""
    account = db.get(SocialAccount, account_id)
    if account is None:
        raise HTTPException(404, {"code": "not_found", "message": "Connection not found."})
    if account.platform not in account_test.PLATFORMS:
        raise HTTPException(400, {"code": "invalid", "message": "Only accounts CLIPFORGE posts to can be tested."})
    audit(db, "connection.test", user_id=principal.id, target_type="social_account", target_id=account_id,
          details={"platform": account.platform, "mode": body.mode}, ip=client_ip(request))
    if body.mode == "check":
        db.commit()  # the check uses its own sessions (and may mark the account "reconnect")
        return account_test.run(account_id, "check")
    job = queue.enqueue(db, "account.test", {"account_id": str(account_id)}, user_id=principal.id, priority=40,
                        max_attempts=1, dedupe_key=f"account-test:{account_id}", status_label="Testing the account")
    return {"job_id": str(job.id)}


@router.delete("/{account_id}")
def disconnect(account_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
               principal: Principal = Depends(admin)) -> dict:
    account = db.get(SocialAccount, account_id)
    if account is None:
        raise HTTPException(404, {"code": "not_found", "message": "Connection not found."})
    warning = None
    if account.platform == zernio.PLATFORM:
        through = db.execute(select(SocialAccount).where(~zernio.direct())).scalars().all()
        problems = [w for w in [zernio.disconnect(db, a) for a in through] if w]
        warning = problems[0] if problems else None
        for a in through:
            db.delete(a)
        zernio.revoke(db, account)
    elif zernio.is_via(account):
        warning = zernio.disconnect(db, account)
        zernio.remember_leaving(db, zernio.remote_id(account))
    elif account.platform in ("youtube", "google_drive") and account.secret_id:
        google.revoke(db, account)
    elif account.platform == "tiktok" and account.secret_id:
        tiktok.revoke(db, account)
    secret_id = account.secret_id
    db.delete(account)
    db.flush()
    delete_secret(db, secret_id)
    audit(db, "connection.remove", user_id=principal.id, target_type="social_account", target_id=account_id,
          details={"platform": account.platform}, ip=client_ip(request))
    return {"ok": True, "warning": warning}
