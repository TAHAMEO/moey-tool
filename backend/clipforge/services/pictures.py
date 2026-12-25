"""Pictures with words on them (0.8.6): made from an uploaded photo, kept, and listed for the Pictures page."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.models import MediaAsset
from ..storage import get_storage, sha256_file

TYPES = {".png", ".jpg", ".jpeg", ".webp"}
#: So many finished pictures are kept; older ones go when new ones are made.
KEEP = 200


class PictureError(ValueError):
    pass


def readable(path: Path) -> bool:
    """A picture Pillow can open, of a size that fits in memory (at most 50 megapixels)."""
    from PIL import Image

    try:
        with Image.open(path) as im:
            if im.format not in ("PNG", "JPEG", "WEBP", "GIF", "MPO") or im.width * im.height > 50_000_000:
                return False
            im.load()
            return True
    except Exception:  # noqa: BLE001 - whatever is wrong with it, it is not a usable picture
        return False


def is_picture(asset: MediaAsset | None) -> bool:
    return bool(asset is not None and Path(str((asset.info or {}).get("filename") or asset.storage_key)).suffix.lower() in TYPES)


def make(db: Session, asset_id: uuid.UUID, text: str, *, small: str = "", styles: list[str] | None = None, shape: str = "keep", font: str = "",
         colour: str = "", size: float = 1.0, most: int = 4) -> list[dict[str, Any]]:
    """Put the words on an uploaded picture; every finished picture is stored and described."""
    from ..media import picture_text

    asset = db.get(MediaAsset, asset_id)
    if asset is None or asset.kind != "upload" or not is_picture(asset) or not get_storage().exists(asset.storage_key):
        raise PictureError("That picture isn't here any more. Add it again.")
    try:
        made = picture_text.make(get_storage().local_path(asset.storage_key), text, small=small, styles=styles, shape=shape, font=font, colour=colour,
                                 size=size, most=most)
    except ValueError as exc:
        raise PictureError(str(exc)) from exc
    except OSError as exc:
        raise PictureError("That picture can't be read. Save it as PNG or JPG and add it again.") from exc
    if not made:
        raise PictureError("The words don't fit on this picture. Try fewer words, or another shape.")
    out = []
    asked = {"text": text, "small": small, "shape": shape, "font": font, "colour": colour, "size": size}
    with tempfile.TemporaryDirectory(dir=get_settings().work_dir, prefix="picture-") as tmp:
        for one in made:
            name = f"{uuid.uuid4()}.jpg"
            file = Path(tmp) / name
            one.image.save(file, "JPEG", quality=94, subsampling=0, optimize=True)
            sha, key = sha256_file(file), f"pictures/{name}"
            width, height = one.image.size
            bytes_ = get_storage().put_file(file, key, move=True)
            row = MediaAsset(kind="picture", storage_key=key, mime="image/jpeg", size_bytes=bytes_, sha256=sha,
                             info={"filename": f"{_file_name(text)}-{one.style}.jpg", "style": one.style, "name": one.name, "width": width, "height": height,
                                   "from": str(asset_id), **asked})
            db.add(row)
            db.flush()
            out.append(describe(row))
    _tidy(db)
    return out


def describe(row: MediaAsset) -> dict[str, Any]:
    info = row.info or {}
    return {"id": str(row.id), "url": f"/api/media/{row.id}", "style": info.get("style"), "name": info.get("name"), "width": info.get("width"),
            "height": info.get("height"), "text": info.get("text"), "small": info.get("small"), "from": info.get("from"),
            "created_at": row.created_at.isoformat() if row.created_at else None}


def latest(db: Session, limit: int = 40) -> list[dict[str, Any]]:
    return [describe(r) for r in db.execute(select(MediaAsset).where(MediaAsset.kind == "picture").order_by(MediaAsset.created_at.desc()).limit(limit)).scalars()]


def remove(db: Session, picture_id: uuid.UUID) -> bool:
    row = db.get(MediaAsset, picture_id)
    if row is None or row.kind != "picture":
        return False
    get_storage().delete(row.storage_key)
    db.delete(row)
    return True


def _tidy(db: Session) -> None:
    for row in db.execute(select(MediaAsset).where(MediaAsset.kind == "picture").order_by(MediaAsset.created_at.desc()).offset(KEEP)).scalars().all():
        remove(db, row.id)


def _file_name(text: str) -> str:
    import re
    import unicodedata

    plain = unicodedata.normalize("NFKD", text.split("\n")[0]).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40] or "picture"
