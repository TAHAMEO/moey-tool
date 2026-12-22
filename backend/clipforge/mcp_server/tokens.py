"""Access tokens for the HTTP MCP endpoint (``/api/mcp``).

One token per installation, made by the owner (Settings → Claude (MCP), or ``clipforge mcp-token``)
and shown once. Only its SHA-256 is kept (encrypted, like every secret); making a new one replaces
the old one, and removing it switches the HTTP endpoint off. stdio connections need no token: they
run on this computer with this installation's own settings.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import Secret
from ..security.crypto import delete_secret, read_secret_json, store_secret

PURPOSE = "mcp-token"
PREFIX = "cfmcp_"


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create(db: Session, user_id: uuid.UUID) -> str:
    """A new token for ``user_id`` (the old one stops working). Returned once; never stored in clear."""
    revoke(db)
    token = PREFIX + secrets.token_urlsafe(32)
    store_secret(db, PURPOSE, {"sha256": _digest(token), "user_id": str(user_id), "created_at": utcnow().isoformat()},
                 hint=token[:10] + "…")
    return token


def revoke(db: Session) -> bool:
    rows = db.execute(select(Secret).where(Secret.purpose == PURPOSE)).scalars().all()
    for row in rows:
        delete_secret(db, row.id)
    return bool(rows)


def _current(db: Session) -> tuple[Secret, dict] | None:
    row = db.execute(select(Secret).where(Secret.purpose == PURPOSE).order_by(Secret.created_at.desc())).scalars().first()
    if row is None:
        return None
    try:
        return row, read_secret_json(db, row.id)
    except Exception:  # noqa: BLE001 - an unreadable token (e.g. after a key change) just doesn't work
        return None


def check(db: Session, token: str | None) -> uuid.UUID | None:
    """The user a presented token acts as, or None."""
    if not token or not token.startswith(PREFIX) or len(token) > 200:
        return None
    current = _current(db)
    if current is None:
        return None
    _, data = current
    if not hmac.compare_digest(_digest(token), str(data.get("sha256", ""))):
        return None
    try:
        return uuid.UUID(data["user_id"])
    except (KeyError, ValueError):
        return None


def info(db: Session) -> dict | None:
    current = _current(db)
    if current is None:
        return None
    row, data = current
    return {"hint": row.hint, "created_at": data.get("created_at")}


# ------------------------------------------------------------------ "is Claude connected?"
CONNECTION_KEY = "mcp.last_connection"


def record_connection(client: dict | None, transport: str) -> None:
    """Remember the last time an MCP client said hello, so Settings can show "Claude connected"."""
    from ..db.base import session_scope
    from ..db.models import AppSetting

    name = str((client or {}).get("name") or "an MCP client")[:80]
    version = str((client or {}).get("version") or "")[:40]
    value = {"client": name, "version": version, "transport": transport, "at": utcnow().isoformat()}
    try:
        with session_scope() as db:
            row = db.get(AppSetting, CONNECTION_KEY)
            if row is None:
                db.add(AppSetting(key=CONNECTION_KEY, value=value))
            else:
                row.value = value
    except Exception:
        import logging

        logging.getLogger(__name__).debug("Couldn't record the MCP connection", exc_info=True)


def last_connection(db: Session) -> dict | None:
    from ..db.models import AppSetting

    row = db.get(AppSetting, CONNECTION_KEY)
    return dict(row.value) if row is not None and isinstance(row.value, dict) else None
