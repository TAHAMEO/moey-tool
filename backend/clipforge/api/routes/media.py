"""Authenticated media delivery (Range requests supported for video seeking)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ...db.base import get_db
from ...db.models import Clip, MediaAsset, OutputPackage
from ...publishing import by_hand
from ...storage import StorageError, get_storage
from ..deps import Principal, viewer

router = APIRouter(tags=["media"])

#: 0.7.40: "proxy" and "mezzanine" too: the source video plays above the timeline on the video page.
SERVABLE = {"clip", "thumbnail", "subtitle", "transcript", "upload", "library", "proxy", "mezzanine", "picture"}


@router.get("/media/{asset_id}")
def media(asset_id: uuid.UUID, download: bool = False, package: uuid.UUID | None = None,
          db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)):
    asset = db.get(MediaAsset, asset_id)
    if asset is None or asset.kind not in SERVABLE or (asset.info or {}).get("deleted"):
        raise HTTPException(404, {"code": "not_found", "message": "File not found."})
    try:
        path = get_storage().local_path(asset.storage_key)
    except StorageError as exc:
        raise HTTPException(404, {"code": "not_found", "message": "File is no longer stored."}) from exc
    headers = {"Cache-Control": "private, max-age=3600", "Content-Security-Policy": "default-src 'none'; sandbox"}
    name = path.name
    if download and package is not None and (row := db.get(OutputPackage, package)) is not None:
        clip = db.get(Clip, row.clip_id)
        name = by_hand.filename(row.title or clip.title, clip.rank)  # what the owner looks for in Downloads
    elif asset.kind == "picture":
        name = (asset.info or {}).get("filename") or name
    return FileResponse(path, media_type=asset.mime, filename=name if download else None,
                        content_disposition_type="attachment" if download else "inline", headers=headers)
