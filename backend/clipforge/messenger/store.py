"""What CLIPFORGE knows about each connected phone (one row in the settings table; the Telegram bot's key is encrypted)."""

from __future__ import annotations

from collections.abc import Callable

from ..db.base import session_scope
from ..db.models import AppSetting

KEY = "messenger:state"


def load() -> dict:
    with session_scope() as db:
        row = db.get(AppSetting, KEY)
        return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


def change(channel: str, how: Callable[[dict], dict | None] | dict | None) -> dict | None:
    """Update one channel under a lock (the page and the worker both write). A function gets the present state and
    returns the new one; a dict is merged in; None forgets the channel."""
    with session_scope() as db:
        row = db.get(AppSetting, KEY, with_for_update=True)
        if row is None:
            row = AppSetting(key=KEY, value={})
            db.add(row)
        whole = dict(row.value or {})
        now = whole.get(channel)
        new = None if how is None else how(dict(now or {})) if callable(how) else {**now, **how} if now else None
        if new is None:
            whole.pop(channel, None)
        else:
            whole[channel] = new
        row.value = whole
        return new
