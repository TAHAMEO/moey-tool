"""Licences for copies of CLIPFORGE that are sold: checked on this PC, without the internet.

:func:`allowed` is asked by the API (api/app.py), the workers (jobs/worker.py) and the Claude connection
(mcp_server/stdio.py). A copy built without the seller's public keys (keys.py) needs no licence.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import date
from pathlib import Path

from . import keys
from .licence import Licence, LicenceError, check, read
from .pc import request_code, this_pc

__all__ = ["Licence", "LicenceError", "allowed", "current", "install", "licence_file", "request_code", "required", "status"]

log = logging.getLogger("clipforge.licensing")
#: How long an answer is reused: the date moves on, and another process may have installed a licence.
REUSE_S = 30.0
_lock = threading.Lock()
_last: tuple[float, Licence | LicenceError] | None = None


def required() -> bool:
    return bool(keys.ED25519_PUBLIC or keys.ML_DSA_65_PUBLIC)


def licence_file() -> Path:
    from ..config import get_settings

    return get_settings().data_dir / "licence" / "clipforge.licence"


def _verify(text: str) -> Licence:
    licence = read(text, keys.ED25519_PUBLIC, keys.ML_DSA_65_PUBLIC)
    check(licence, this_pc(), date.today())
    return licence


def current() -> Licence:
    """This PC's licence; raises :class:`LicenceError` when there is none that counts."""
    global _last
    with _lock:
        if _last is None or time.monotonic() - _last[0] > REUSE_S:
            try:
                answer: Licence | LicenceError = _verify(licence_file().read_text(encoding="utf-8"))
            except FileNotFoundError:
                answer = LicenceError("missing", "This copy of CLIPFORGE needs a licence key for this PC.")
            except (OSError, UnicodeDecodeError):
                answer = LicenceError("damaged", "The licence file on this PC can't be read. Add it again.")
            except LicenceError as exc:
                answer = exc
            _last = (time.monotonic(), answer)
        found = _last[1]
    if isinstance(found, LicenceError):
        raise LicenceError(found.code, str(found))
    return found


def allowed() -> bool:
    if not required():
        return True
    try:
        current()
        return True
    except LicenceError:
        return False


def install(text: str) -> Licence:
    """Keep a licence that counts on this PC. One that doesn't is refused and the present one stays."""
    global _last
    licence = _verify(text)
    path = licence_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    with _lock:
        _last = None
    log.info("Licence %s (PC %d of %d) installed", licence.number, licence.seat, licence.seats)
    return licence


def status() -> dict:
    if not required():
        return {"required": False, "ok": True}
    answer: dict = {"required": True, "request_code": request_code()}
    try:
        licence = current()
    except LicenceError as exc:
        return {**answer, "ok": False, "code": exc.code, "message": str(exc)}
    return {**answer, "ok": True, "number": licence.number, "customer": licence.customer, "pc": licence.seat, "pcs": licence.seats,
            "expires": licence.expires.isoformat() if licence.expires else None}
