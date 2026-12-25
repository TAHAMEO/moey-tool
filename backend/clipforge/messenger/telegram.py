"""Telegram (0.8.4): the owner's own bot. Free, no time limit, files up to 50 MB.

BotFather makes the bot in a minute; its key is pasted once (stored encrypted, never logged). Then a QR code opens the
bot on the phone with a one-time code; only the chat that sent that code is ever read or written to.
"""

from __future__ import annotations

import logging
import re
import secrets
import uuid
from pathlib import Path

import httpx
from sqlalchemy import select

from ..config import get_settings
from ..db.base import session_scope, utcnow
from ..db.models import Secret
from ..platforms.http import PlatformError
from ..security.crypto import delete_secret, read_secret, store_secret
from . import store

log = logging.getLogger(__name__)
CHANNEL = "telegram"
PURPOSE = "telegram-bot"
MAX_VIDEO_MB = 49.0
MAX_TEXT = 4000


def _token() -> str:
    with session_scope() as db:
        row = db.execute(select(Secret).where(Secret.purpose == PURPOSE).order_by(Secret.created_at.desc())).scalars().first()
        if row is None:
            raise PlatformError("telegram", "Telegram isn't set up.", reason="token")
        return read_secret(db, row.id)


def _call(method: str, *, token: str | None = None, answer_within: float = 30, files: dict | None = None, **data) -> dict | list:
    """One Bot API call. The key is part of the address, so no address and no library error is ever logged or shown."""
    token = token or _token()
    try:
        with httpx.Client(timeout=httpx.Timeout(answer_within, connect=15)) as client:
            answer = client.post(f"{get_settings().telegram_api_base.rstrip('/')}/bot{token}/{method}", **({"data": data, "files": files} if files else {"json": data}))
        body = answer.json()
    except httpx.HTTPError as exc:
        raise PlatformError("telegram", f"Telegram did not answer ({exc.__class__.__name__}).", retryable=True) from None
    except ValueError:
        raise PlatformError("telegram", "Telegram gave an answer that can't be read.", retryable=True) from None
    if not body.get("ok"):
        said = str(body.get("description") or answer.status_code)[:200]
        if answer.status_code in (401, 404):
            raise PlatformError("telegram", "Telegram doesn't know this bot key. Copy it again from BotFather.", reason="token")
        raise PlatformError("telegram", f"Telegram: {said}", status=answer.status_code, reason="blocked" if answer.status_code == 403 else None,
                            retryable=answer.status_code == 429 or answer.status_code >= 500)
    return body["result"]


def setup(token: str, user_id: uuid.UUID) -> dict:
    token = token.strip()
    if not re.fullmatch(r"\d{5,14}:[A-Za-z0-9_-]{30,60}", token):
        raise ValueError("That doesn't look like a bot key. BotFather's key looks like 123456789:AAE…")
    me = _call("getMe", token=token)
    _call("deleteWebhook", token=token)  # messages are fetched, not sent to an address
    with session_scope() as db:
        for row in db.execute(select(Secret).where(Secret.purpose == PURPOSE)).scalars().all():
            delete_secret(db, row.id)
        store_secret(db, PURPOSE, token, hint=f"@{me['username']}")
    return store.change(CHANNEL, lambda old: {"bot": me["username"], "status": "pending", "code": secrets.token_urlsafe(12), "user_id": str(user_id),
                                              "offset": 0, "since": utcnow().isoformat()})


def link(state: dict) -> str | None:
    return f"https://t.me/{state['bot']}?start={state['code']}" if state.get("status") == "pending" else f"https://t.me/{state['bot']}"


def disconnect() -> None:
    with session_scope() as db:
        for row in db.execute(select(Secret).where(Secret.purpose == PURPOSE)).scalars().all():
            delete_secret(db, row.id)
    store.change(CHANNEL, None)


def incoming(state: dict, *, wait_s: int = 0) -> list[dict]:
    """New messages from the connected chat. While pending, the one-time code connects the chat that sends it."""
    updates = _call("getUpdates", answer_within=wait_s + 30, offset=int(state.get("offset") or 0), timeout=wait_s, allowed_updates=["message"])
    out, offset, patch = [], int(state.get("offset") or 0), {}
    for u in updates:
        offset = max(offset, int(u["update_id"]) + 1)
        message = u.get("message") or {}
        chat, text = message.get("chat") or {}, message.get("text") or message.get("caption") or ""
        if state.get("status") == "pending":
            if chat.get("type") == "private" and text.strip() == f"/start {state['code']}":
                patch = {"status": "active", "chat": chat["id"], "code": None}
                state.update(patch)
                out.append({"id": f"tg{u['update_id']}", "text": "", "at": utcnow().isoformat(), "hello": True})
        elif chat.get("id") == state.get("chat"):
            out.append({"id": f"tg{u['update_id']}", "text": re.sub(r"^/start\b.*", "hello", text), "at": utcnow().isoformat()})
    if updates:
        store.change(CHANNEL, {**patch, "offset": offset})
        state["offset"] = offset
    return out


def send(state: dict, text: str, *, video: Path | None = None, key: str = "") -> None:
    text = text.replace("**", "")
    if video is None:
        _call("sendMessage", chat_id=state["chat"], text=text[:MAX_TEXT], link_preview_options={"is_disabled": True})
        return
    with video.open("rb") as f:
        _call("sendVideo", answer_within=300, files={"video": (video.name, f, "video/mp4")}, chat_id=str(state["chat"]), caption=text[:1000], supports_streaming="true")
