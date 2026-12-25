"""MCP over stdio: one JSON-RPC message per line on stdin, answers on stdout (logs go to stderr).

Claude Desktop / Claude Code start this on the computer CLIPFORGE runs on. The tools act as the
installation's owner (the Windows app's single person, or the first owner account of a server).
"""

from __future__ import annotations

import logging
import sys
import uuid
from typing import TextIO

from .. import licensing
from .protocol import Session

log = logging.getLogger(__name__)


def owner_id() -> uuid.UUID:
    from sqlalchemy import select

    from ..config import get_settings
    from ..db.base import session_scope
    from ..db.models import User
    from ..services import auth

    if not licensing.allowed():
        raise RuntimeError("This copy of CLIPFORGE needs a licence key for this PC: open CLIPFORGE to add it.")
    with session_scope() as db:
        if get_settings().local_mode:
            return auth.local_owner(db).id
        user = db.execute(select(User).where(User.role == "owner", User.is_active.is_(True))
                          .order_by(User.created_at).limit(1)).scalar_one_or_none()
        if user is None:
            raise RuntimeError("CLIPFORGE has no owner account yet: create it in the web app first.")
        return user.id


def serve(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    cached: list[uuid.UUID] = []

    def user_id() -> uuid.UUID:
        if not cached:
            cached.append(owner_id())
        return cached[0]

    from . import tokens

    session = Session(user_id, on_connect=lambda client: tokens.record_connection(client, "stdio"))
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        answer = session.handle_text(line)
        if answer is not None:
            stdout.write(answer + "\n")
            stdout.flush()
    return 0


def main() -> int:
    # stdout carries the protocol only: every log line goes to stderr.
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s")
    for handler in logging.getLogger().handlers:
        if getattr(handler, "stream", None) is sys.stdout:
            handler.stream = sys.stderr
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        from ..db.base import session_scope

        with session_scope() as db:
            from sqlalchemy import text

            db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - say plainly why Claude can't reach CLIPFORGE
        print(f"CLIPFORGE's database isn't reachable ({exc.__class__.__name__}). Start CLIPFORGE first, then "
              "reconnect it in Claude.", file=sys.stderr)
        return 1
    return serve()
