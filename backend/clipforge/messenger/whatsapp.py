"""WhatsApp, the way WhatsApp allows it (0.8.4).

A program that signs in as the owner's own WhatsApp (the "scan this QR code" bots) breaks WhatsApp's terms, and numbers
get banned for it, so CLIPFORGE doesn't do that. It uses WhatsApp's official Business API through the owner's free
Zernio sign-in, from Zernio's shared number:

1. the owner types their number; a WhatsApp message from that number arrives;
2. they answer it once: that proves the phone is theirs, and the connection is made.

WhatsApp's own rule: a business number may write freely for 24 hours after each message of the owner's. When those are
over, the first message is sent again (it is an approved one) and everything waiting follows the owner's answer.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import timedelta
from pathlib import Path

from ..db.base import session_scope, utcnow
from ..platforms import zernio
from ..platforms.http import PlatformError
from . import store

log = logging.getLogger(__name__)
CHANNEL = "whatsapp"
WINDOW = timedelta(hours=24)
MAX_VIDEO_MB = 15.5  # WhatsApp takes 16 MB
MAX_TEXT = 3500


def may_use() -> bool:
    """Signed in to Zernio with the message permission."""
    with session_scope() as db:
        row = zernio.account(db)
        return row is not None and row.status == "connected" and set(zernio.MESSAGES.split()) <= set(row.scopes or [])


def clean_phone(phone: str) -> str:
    digits = re.sub(r"[^\d+]", "", phone or "")
    digits = "+" + digits[2:] if digits.startswith("00") else digits
    if not re.fullmatch(r"\+[1-9]\d{7,14}", digits):
        raise ValueError("Type the number with its country code, for example +92 300 1234567 or +91 98765 43210.")
    return digits


def _session(body: dict) -> dict:
    s = body.get("session") or {}
    return {"phone": s.get("phoneE164"), "session": s.get("id"), "status": s.get("status") or "pending", "expires_at": s.get("expiresAt"),
            "number": body.get("sandboxNumber")}


def connect(phone: str, user_id: uuid.UUID) -> dict:
    phone = clean_phone(phone)
    body = zernio.call("POST", "/channels/whatsapp/sandbox/sessions", json={"phone": phone}, key=f"clipforge-wa-{uuid.uuid4()}")
    return store.change(CHANNEL, lambda old: {**(old if old.get("phone") == phone else {}), **_session(body), "phone": phone,
                                              "user_id": str(user_id), "asked_at": utcnow().isoformat(),
                                              "since": old.get("since") or utcnow().isoformat()})


def check() -> dict | None:
    """The session as Zernio sees it: "pending" until the owner answered, then "active"."""
    mine = store.load().get(CHANNEL)
    if not mine:
        return None
    body = zernio.call("GET", "/channels/whatsapp/sandbox/sessions")
    found = next((s for s in body.get("data") or [] if s.get("phoneE164") == mine["phone"]), None)
    if found is None:
        return store.change(CHANNEL, {"status": "expired"})
    fresh = _session({"session": found, "sandboxNumber": body.get("sandboxNumber")})
    if fresh["status"] == "active" and mine.get("status") != "active":
        # The answer that proved the phone also opened WhatsApp's 24 hours.
        fresh["last_in"] = max(found.get("activatedAt") or "", mine.get("last_in") or "") or utcnow().isoformat()
    return store.change(CHANNEL, {k: v for k, v in fresh.items() if v})


def disconnect() -> None:
    mine = store.load().get(CHANNEL) or {}
    if mine.get("session"):
        try:
            zernio.call("DELETE", f"/channels/whatsapp/sandbox/sessions/{mine['session']}")
        except PlatformError as exc:
            log.info("Zernio did not confirm ending the WhatsApp session: %s", exc)
    store.change(CHANNEL, None)


def open_until(state: dict):
    last = zernio.parse_time(state.get("last_in"))
    return last + WINDOW if last else None


def can_write(state: dict) -> bool:
    until = open_until(state)
    return state.get("status") == "active" and until is not None and until > utcnow() + timedelta(minutes=2)


def ask_again(state: dict) -> None:
    """The 24 hours are over: send the approved first message once more (at most once in 20 hours)."""
    asked = zernio.parse_time(state.get("asked_at"))
    if asked and asked > utcnow() - timedelta(hours=20):
        return
    body = zernio.call("POST", "/channels/whatsapp/sandbox/sessions", json={"phone": state["phone"]}, key=f"clipforge-wa-{uuid.uuid4()}")
    store.change(CHANNEL, {**{k: v for k, v in _session(body).items() if v}, "asked_at": utcnow().isoformat()})


def _conversation(state: dict) -> str | None:
    if state.get("conversation"):
        return state["conversation"]
    digits = re.sub(r"\D", "", state["phone"])
    body = zernio.call("GET", "/conversations", params={"platform": "whatsapp", "limit": 50})
    for c in body.get("data") or []:
        if c.get("id") and digits in (re.sub(r"\D", "", str(c.get("participantId") or "")), re.sub(r"\D", "", str(c.get("platformConversationId") or ""))):
            store.change(CHANNEL, {"conversation": c["id"]})
            state["conversation"] = c["id"]
            return c["id"]
    return None


def incoming(state: dict) -> list[dict]:
    """The owner's new messages, oldest first: ``{"id", "text", "at"}``. Reads this one conversation only."""
    conversation = _conversation(state)
    if conversation is None:
        return []
    body = zernio.call("GET", f"/conversations/{conversation}/messages", params={"limit": 20, "sort": "sent-desc"})
    out = [{"id": m["id"], "text": m.get("message") or "", "at": m.get("sentAt") or m.get("createdAt") or ""}
           for m in body.get("data") or [] if m.get("direction") == "incoming"]
    return out[::-1]


def send(state: dict, text: str, *, video: Path | None = None, key: str = "") -> None:
    conversation = _conversation(state)
    if conversation is None:
        raise PlatformError("whatsapp", "WhatsApp isn't connected yet: answer the first message on your phone.", reason="closed")
    body: dict = {"conversationId": conversation, "message": re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)[:MAX_TEXT]}
    if video is not None:
        body |= {"attachmentUrl": zernio.upload(video, "video/mp4"), "attachmentType": "video"}
    try:
        zernio.call("POST", "/messages", json=body, key=key or f"clipforge-msg-{uuid.uuid4()}", timeout=90)
    except PlatformError as exc:
        if "131047" in str(exc) or "24" in str(exc) and "window" in str(exc).lower():
            store.change(CHANNEL, {"last_in": None})
            raise PlatformError("whatsapp", "WhatsApp's 24 hours are over. Send any message there and I can write again.", reason="closed") from exc
        raise
