"""The licence of this copy: its state, this PC's request code, and adding a licence file.

These answer before anyone is signed in (without a licence nothing else does). Adding one needs no session:
only a file the seller signed for this very PC is ever kept (clipforge/licensing).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ... import licensing
from ...config import get_settings
from ...licensing.licence import MAX_CHARS

router = APIRouter(prefix="/licence", tags=["licence"])


class NewLicence(BaseModel):
    licence: str = Field(min_length=1, max_length=MAX_CHARS)


def _state() -> dict:
    state = licensing.status()
    if not get_settings().local_mode:
        state.pop("customer", None)  # a server answers anyone who reaches it
    return state


@router.get("")
def state() -> dict:
    return _state()


@router.post("")
def add(body: NewLicence) -> dict:
    if not licensing.required():
        raise HTTPException(409, {"code": "not_needed", "message": "This copy of CLIPFORGE doesn't need a licence."})
    try:
        licensing.install(body.licence)
    except licensing.LicenceError as exc:
        raise HTTPException(400, {"code": f"licence_{exc.code}", "message": str(exc)}) from exc
    return _state()
