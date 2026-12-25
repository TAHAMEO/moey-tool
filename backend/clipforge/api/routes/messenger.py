"""Settings → Phone messages: connect WhatsApp or Telegram, try it, disconnect (0.8.4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...db.base import get_db
from ...messenger import service, store, telegram, whatsapp
from ...platforms import zernio
from ...platforms.http import PlatformError
from ...security.audit import audit
from ..deps import Principal, admin, client_ip, viewer

router = APIRouter(prefix="/messenger", tags=["messenger"])


def _refuse(exc: Exception) -> HTTPException:
    reason = getattr(exc, "reason", None)
    if reason == "zernio_reauth" or "scope" in str(reason or ""):
        return HTTPException(409, {"code": "sign_in", "message": "Sign in to Zernio first (one click, free)."})
    return HTTPException(502 if getattr(exc, "retryable", False) else 400, {"code": reason or "refused", "message": str(exc)})


@router.get("")
def status(_: Principal = Depends(viewer)) -> dict:
    return service.status()


class SignIn(BaseModel):
    origin: str | None = Field(None, max_length=100)


@router.post("/whatsapp/sign-in")
def sign_in(body: SignIn, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    """Zernio's page, asking for the message permission too."""
    try:
        return {"auth_url": zernio.start(db, principal.id, origin=body.origin, platforms=[], messages=True)}
    except PlatformError as exc:
        raise _refuse(exc) from exc


class Phone(BaseModel):
    phone: str = Field(min_length=6, max_length=30)


@router.post("/whatsapp")
def connect_whatsapp(body: Phone, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    if not whatsapp.may_use():
        raise HTTPException(409, {"code": "sign_in", "message": "Sign in to Zernio first (one click, free)."})
    audit(db, "messenger.connect", user_id=principal.id, target_type="messenger", target_id=None, details={"channel": "whatsapp"}, ip=client_ip(request))
    db.commit()
    try:
        whatsapp.connect(body.phone, principal.id)
    except (PlatformError, ValueError) as exc:
        raise _refuse(exc) from exc
    return service.status()


class BotKey(BaseModel):
    key: str = Field(min_length=20, max_length=120)


@router.post("/telegram")
def connect_telegram(body: BotKey, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    audit(db, "messenger.connect", user_id=principal.id, target_type="messenger", target_id=None, details={"channel": "telegram"}, ip=client_ip(request))
    db.commit()
    try:
        telegram.setup(body.key, principal.id)
    except (PlatformError, ValueError) as exc:
        raise _refuse(exc) from exc
    return service.status()


def _channel(channel: str) -> dict:
    state = store.load().get(channel) if channel in service.CHANNELS else None
    if state is None:
        raise HTTPException(404, {"code": "not_found", "message": "That phone isn't connected."})
    return state


@router.post("/{channel}/check")
def check(channel: str, _: Principal = Depends(admin)) -> dict:
    """Asked every few seconds while the page waits for the owner's answer on the phone."""
    _channel(channel)
    if channel == "whatsapp":
        try:
            whatsapp.check()
        except PlatformError as exc:
            raise _refuse(exc) from exc
    return service.status()


@router.post("/{channel}/test")
def test(channel: str, _: Principal = Depends(admin)) -> dict:
    state = _channel(channel)
    try:
        if channel == "whatsapp" and not whatsapp.can_write(state):
            raise PlatformError("whatsapp", "Send “Hi” in the WhatsApp chat first: WhatsApp lets me write for 24 hours after each message of yours.", reason="closed")
        service.CHANNELS[channel].send(state, f"It works! {service.hello()}")
    except PlatformError as exc:
        raise _refuse(exc) from exc
    return {"sent": True}


@router.delete("/{channel}")
def disconnect(channel: str, _: Principal = Depends(admin)) -> dict:
    _channel(channel)
    service.CHANNELS[channel].disconnect()
    return service.status()
