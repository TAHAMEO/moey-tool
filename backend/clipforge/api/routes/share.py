"""Settings → Use from another PC (0.8.0): the switch and code of clipforge/share.py. Windows app only."""

from __future__ import annotations

import socket

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ... import share
from ...config import get_settings
from ...security.audit import audit
from ..deps import Principal, admin, client_ip, get_db

router = APIRouter(prefix="/share", tags=["share"])


class ShareChange(BaseModel):
    enabled: bool
    new_code: bool = False


def _view(state: dict) -> dict:
    on = bool(state.get("enabled"))
    return {"available": get_settings().local_mode, "enabled": on, "code": state.get("code") if on else None,
            "addresses": [f"http://{a}:{share.PORT}" for a in share.addresses()] if on else [], "computer": socket.gethostname()}


@router.get("")
def get_share(_: Principal = Depends(admin)) -> dict:
    return _view(share.load(get_settings().data_dir))


@router.put("")
def put_share(body: ShareChange, request: Request, db: Session = Depends(get_db, scope="function"),
              principal: Principal = Depends(admin)) -> dict:
    if not get_settings().local_mode:
        raise HTTPException(400, {"code": "server", "message": "This is a server installation: open its own address instead."})
    state = share.save(get_settings().data_dir, enabled=body.enabled, new_code=body.new_code)
    audit(db, "share.change", user_id=principal.id, details={"enabled": body.enabled, "new_code": body.new_code}, ip=client_ip(request))
    return _view(state)
