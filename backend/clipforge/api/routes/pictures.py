"""Pictures page (0.8.6): words on a photo, in professional looks."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...db.base import get_db
from ...media import picture_text
from ...security.audit import audit
from ...services import pictures
from ..deps import Principal, client_ip, editor, viewer

router = APIRouter(prefix="/pictures", tags=["pictures"])


class NewPictures(BaseModel):
    asset_id: uuid.UUID
    text: str = Field(..., min_length=1, max_length=picture_text.MAX_LETTERS + 160)
    small: str = Field("", max_length=120)
    styles: list[str] = Field(default_factory=list, max_length=8)
    shape: str = Field("keep", max_length=8)
    font: str = Field("", max_length=40)
    colour: str = Field("", max_length=7)
    size: float = Field(1.0, ge=0.6, le=1.4)


@router.get("")
def choices(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """The looks, shapes and fonts to choose from, and the pictures made last."""
    from ...vendor.autoclip import captions as vcaptions

    return {
        "styles": [{"key": k, "name": name, "description": note} for k, (name, note) in picture_text.STYLES.items()],
        "shapes": [{"key": k, "name": note, "size": list(size) if size else None} for k, (note, size) in picture_text.SHAPES.items()],
        "fonts": [{"key": k, "family": family, "own": k.startswith(vcaptions.OWN)}
                  for k, (family, _file, _note) in sorted(vcaptions.load_own_fonts().items(), key=lambda f: not f[0].startswith(vcaptions.OWN))],
        "latest": pictures.latest(db),
    }


@router.post("")
def make(body: NewPictures, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    # Sync on purpose: it runs in the threadpool, a few seconds per picture.
    try:
        made = pictures.make(db, body.asset_id, body.text, small=body.small, styles=body.styles, shape=body.shape, font=body.font, colour=body.colour, size=body.size)
    except pictures.PictureError as exc:
        raise HTTPException(400, {"code": "picture", "message": str(exc)}) from exc
    audit(db, "picture.make", user_id=principal.id, target_type="media_asset", target_id=body.asset_id, details={"made": len(made)}, ip=client_ip(request))
    return {"pictures": made}


@router.delete("/{picture_id}")
def delete(picture_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(editor)) -> dict:
    if not pictures.remove(db, picture_id):
        raise HTTPException(404, {"code": "not_found", "message": "Picture not found."})
    return {"ok": True}
