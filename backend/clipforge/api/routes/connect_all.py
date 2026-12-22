"""Connect all accounts with one sign-in (0.8.1, platforms/zernio.py).

The browser goes: Zernio's consent page -> ``/callback`` -> the first platform's own page -> ``/next`` -> the
second platform's -> … -> the result. One window, and the owner only presses "Allow". A platform that is
cancelled or fails is skipped and named at the end; what was connected before it stays connected.

Zernio returns to 127.0.0.1. The owner's browser may use ``localhost``, whose sign-in cookie isn't sent there,
so both landing pages first send the browser back to the address it started from (``hop``)."""

from __future__ import annotations

import logging
import secrets
import uuid
from datetime import timedelta
from typing import Literal
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db.base import get_db, utcnow
from ...db.models import OAuthState, SocialAccount
from ...ingestion.urls import display_name
from ...platforms import zernio
from ...platforms.http import PlatformError
from ...security.audit import audit
from ..deps import Principal, admin, client_ip, current_principal

router = APIRouter(prefix="/connections/zernio", tags=["connections"])
log = logging.getLogger(__name__)

Platform = Literal["youtube", "instagram", "tiktok", "facebook"]
#: One round through the platforms: long enough to look up a password or two.
RUN = "zernio-run"
RUN_TTL = timedelta(hours=1)


class Start(BaseModel):
    platforms: list[Platform] = Field(default_factory=list, max_length=4)
    #: Sign this account in again (instead of adding one).
    account_id: uuid.UUID | None = None
    origin: str | None = Field(None, max_length=100)


class Phone(BaseModel):
    platform: Platform
    account_id: uuid.UUID | None = None


class Choice(BaseModel):
    option_ids: list[str] = Field(..., min_length=1, max_length=25)


def summary(db: Session) -> dict:
    """What Settings → Accounts shows about "Connect all"."""
    from ...services import app_settings

    row = zernio.account(db)
    count = len(db.execute(select(SocialAccount.id).where(~zernio.direct())).all())
    return {"enabled": app_settings.get_section(db, "publishing").connect_all, "signed_in": row is not None,
            "account_id": str(row.id) if row else None, "status": row.status if row else None, "accounts": count,
            "free_accounts": zernio.FREE_ACCOUNTS, "price": zernio.PRICE_3_TO_10, "monthly_usd": zernio.monthly_cost(count),
            "billing_url": zernio.BILLING_URL}


def _refuse(exc: PlatformError) -> HTTPException:
    code = {"zernio_reauth": "sign_in", "payment": "payment"}.get(exc.reason or "", "platform")
    return HTTPException({"sign_in": 409, "payment": 402}.get(code, 502 if exc.retryable else 400),
                         {"code": code, "message": str(exc)})


def _reconnect_id(db: Session, account_id: uuid.UUID | None) -> tuple[str | None, str | None]:
    """(platform, Zernio's id) of the account to sign in again. One removed at Zernio is simply added again."""
    account = db.get(SocialAccount, account_id) if account_id else None
    if account_id and (account is None or not zernio.is_via(account)):
        raise HTTPException(404, {"code": "not_found", "message": "Connection not found."})
    if account is None:
        return None, None
    return account.platform, None if (account.meta or {}).get("note") == "removed" else zernio.remote_id(account)


@router.post("/start")
def start(body: Start, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    """The page to open: Zernio's consent page, or the first platform's when already signed in there."""
    platform, reconnect = _reconnect_id(db, body.account_id)
    platforms = [platform] if platform else [p for p in zernio.PLATFORMS if p in body.platforms]
    row = zernio.account(db)
    try:
        if row is not None and row.status == "connected" and platforms:
            _browser, returns_to, code = zernio.landing(body.origin)
            run = _new_run(db, principal.id, reconnect)
            db.commit()  # the calls below use transactions of their own
            try:
                zernio.access_token()
                return {"auth_url": _open(returns_to, code, run, platforms[0], platforms[1:], reconnect)}
            except PlatformError as exc:
                if exc.reason != "zernio_reauth":
                    raise
        return {"auth_url": zernio.start(db, principal.id, origin=body.origin, platforms=platforms)}
    except PlatformError as exc:
        raise _refuse(exc) from exc


def _new_run(db: Session, user_id: uuid.UUID, reconnect: str | None = None) -> str:
    run = secrets.token_urlsafe(24)
    db.add(OAuthState(state=run, provider=RUN, user_id=user_id, redirect_uri=reconnect or ""))
    return run


def _open(returns_to: str, code: str, run: str, platform: str, left: list[str], reconnect: str | None = None,
          done: str = "", skipped: str = "") -> str:
    back = f"{returns_to}{zernio.NEXT}?" + urlencode({
        "o": code, "run": run, "now": zernio.LETTERS[platform], "left": zernio.encode(left), "done": done, "skipped": skipped})
    return zernio.open_connection(platform, returns_to=back, reconnect=reconnect)["authUrl"]


def _bounce(request: Request, code: str) -> RedirectResponse | None:
    """Send a browser that uses ``localhost`` back there (once): its sign-in cookie lives there."""
    if code[:1] != "l" or request.query_params.get("hop"):
        return None
    query = urlencode([*request.query_params.multi_items(), ("hop", "1")])
    return RedirectResponse(f"{zernio.origin_of(code)}{request.url.path}?{query}", status_code=302)


def _result(origin: str, connected: list[str], problem: str | None) -> RedirectResponse:
    query = {}
    if connected:
        query["connected"] = ",".join(connected)
    if problem or not connected:
        query["error"] = (problem or "cancelled")[:400]
    return RedirectResponse(f"{origin}/connected?{urlencode(query, quote_via=quote)}", status_code=302)


def _principal(request: Request, db: Session) -> Principal | None:
    try:
        return current_principal(request, db)
    except HTTPException:
        return None


NOT_HERE = "Sign in to CLIPFORGE in this browser first, then connect again."


@router.get("/callback")
def callback(request: Request, state: str = "", code: str = "", iss: str = "", error: str = "", error_description: str = "",
             db: Session = Depends(get_db, scope="function")):
    parts = state.split(".")
    where = parts[2] if len(parts) == 4 else ""
    if (bounced := _bounce(request, where)) is not None:
        return bounced
    origin, platforms = zernio.read_state(state)
    principal = _principal(request, db)
    if principal is None:
        return _result(origin, [], NOT_HERE)
    if error or not code:
        if (row := db.get(OAuthState, state)) is not None and row.user_id == principal.id:
            db.delete(row)  # answered: Zernio knows CLIPFORGE's registration
        refused = "" if error in ("", "access_denied") else f"Zernio refused the sign-in: {error_description or error}"
        return _result(origin, [], refused or "cancelled")
    try:
        row = db.get(OAuthState, state)
        returns_to = row.redirect_uri.partition("#")[0].removesuffix(zernio.CALLBACK) if row is not None else ""
        account = zernio.finish(db, state, code, iss, principal.id)
        audit(db, "connection.add", user_id=principal.id, target_type="social_account", target_id=account.id,
              details={"platform": zernio.PLATFORM}, ip=client_ip(request))
        run = _new_run(db, principal.id)
        db.commit()  # signed in: kept whatever happens next
        connected = [a["platform"] for a in zernio.sync_accounts() if a["status"] == "connected"]
        platforms = [p for p in platforms if p not in connected]  # connected in an earlier round
        if not platforms:
            return _result(origin, [zernio.PLATFORM], None)
        return RedirectResponse(_open(returns_to, where, run, platforms[0], platforms[1:]), status_code=302)
    except PlatformError as exc:
        return _result(origin, [], str(exc))
    except Exception as exc:
        db.rollback()
        log.exception("Connecting all accounts failed unexpectedly")
        return _result(origin, [], f"The sign-in failed: {exc.__class__.__name__}")


@router.get("/next", name="zernio_next")
def next_platform(request: Request, o: str = "", run: str = "", now: str = "", left: str = "", done: str = "", skipped: str = "",
                  db: Session = Depends(get_db, scope="function")):
    """One platform answered: remember it and open the next one's page."""
    if (bounced := _bounce(request, o)) is not None:
        return bounced
    origin = zernio.origin_of(o)
    principal = _principal(request, db)
    if principal is None:
        return _result(origin, [], NOT_HERE)
    row = db.get(OAuthState, run) if run else None
    if row is None or row.provider != RUN or row.user_id != principal.id or row.created_at < utcnow() - RUN_TTL:
        return _result(origin, [], "This sign-in took too long or was started elsewhere. Please try again.")
    answer = request.query_params
    if answer.get("connected") and not answer.get("error"):
        done += now
        audit(db, "connection.add", user_id=principal.id, target_type="social_account", target_id=None,
              details={"platform": answer.get("connected", "")[:20], "via": zernio.PLATFORM}, ip=client_ip(request))
    else:
        skipped += now
    db.commit()
    problem = None
    try:
        zernio.sync_accounts()
        platforms = zernio.decode(left)
        while platforms:
            try:
                _b, returns_to, code = zernio.landing(origin)
                return RedirectResponse(_open(returns_to, code, run, platforms[0], platforms[1:], None, done, skipped),
                                        status_code=302)
            except PlatformError as exc:
                if exc.reason in ("payment", "zernio_reauth"):
                    raise
                log.warning("Zernio could not open %s: %s", platforms[0], exc)
                skipped += zernio.LETTERS[platforms.pop(0)]
    except PlatformError as exc:
        problem = str(exc)
    except Exception:
        db.rollback()
        log.exception("Connecting the next account failed unexpectedly")
        problem = "The next account could not be opened. Press Connect again."
    if row := db.get(OAuthState, run):
        db.delete(row)
    names = ", ".join(display_name(p) for p in zernio.decode(skipped))
    said = answer.get("error_message") if len(skipped) == 1 and answer.get("error") else None
    if names and problem is None:
        problem = f"Not connected: {names}." + (f" {said[:200]}" if said else "")
    return _result(origin, zernio.decode(done), problem)


@router.post("/phone")
def phone(body: Phone, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(admin)) -> dict:
    """A link to scan with the phone's camera: the owner allows it there, where the apps are signed in."""
    _platform, reconnect = _reconnect_id(db, body.account_id)
    if zernio.account(db) is None:
        raise HTTPException(409, {"code": "sign_in", "message": "Sign in to Zernio on this computer first (once)."})
    db.commit()
    try:
        opened = zernio.open_connection(body.platform, phone=True, reconnect=reconnect)
    except PlatformError as exc:
        raise _refuse(exc) from exc
    link = (opened.get("phoneHandoff") or {}).get("url")
    if not link:
        raise HTTPException(502, {"code": "platform", "message": "Zernio gave no link for the phone. Connect on this computer."})
    return {"id": opened["id"], "url": link, "expires_at": opened.get("expiresAt")}


def _progress(state: dict) -> dict:
    status = state.get("status")
    if status == "connected":
        zernio.sync_accounts()
    problem = state.get("error") or {}
    return {"status": status, "opened": bool((state.get("phoneHandoff") or {}).get("openedAt")),
            "message": str(problem.get("message") or "")[:300] or None,
            "options": [{"id": str(o["id"]), "name": o.get("name") or "", "detail": o.get("detail"),
                         "picture": o.get("pictureUrl")} for o in state.get("options") or [] if o.get("id")]}


@router.get("/progress/{connection_id}")
def progress(connection_id: str, _: Principal = Depends(admin)) -> dict:
    """Asked every few seconds while the QR code is shown."""
    try:
        return _progress(zernio.connection(_safe(connection_id)))
    except PlatformError as exc:
        raise _refuse(exc) from exc


@router.post("/progress/{connection_id}/choose")
def choose(connection_id: str, body: Choice, _: Principal = Depends(admin)) -> dict:
    """Facebook gave several Pages: connect these."""
    try:
        return _progress(zernio.choose(_safe(connection_id), body.option_ids))
    except PlatformError as exc:
        raise _refuse(exc) from exc


@router.post("/sync")
def sync(_: Principal = Depends(admin)) -> dict:
    """Read the accounts from Zernio again (one added or removed on zernio.com)."""
    try:
        return {"accounts": zernio.sync_accounts()}
    except PlatformError as exc:
        raise _refuse(exc) from exc


def _safe(connection_id: str) -> str:
    if not connection_id.replace("-", "").replace("_", "").isalnum() or len(connection_id) > 80:
        raise HTTPException(404, {"code": "not_found", "message": "Connection not found."})
    return connection_id
