"""A look of its own for each client or channel (0.9.0): colours, font, logo, template, music, names, the text under the post,
and the accounts it may go out on. Chosen for a video ("brand" of the project) or for one clip."""

from __future__ import annotations

import re
import uuid

from sqlalchemy.orm import Session

from ..db.models import Clip, OutputPackage, Project
from . import app_settings


def kits(db: Session) -> list:
    return list(app_settings.get_section(db, "brand").kits)


def find(db: Session, key: str | None):
    return next((k for k in kits(db) if k.id == key), None) if key else None


def of(db: Session, project: Project | None, clip: Clip | None = None):
    """The kit a clip is made with, or None for the owner's own look."""
    own = ((clip.features or {}).get("adjust") or {}).get("brand") if clip is not None else None
    if own == "none":
        return None
    request = (project.request if project is not None else None) or {}
    return find(db, own or request.get("brand") or (request.get("adjust") or {}).get("brand"))


def look(db: Session, kit):
    """The settings "brand" with the kit's own values in them."""
    brand = app_settings.get_section(db, "brand")
    if kit is None:
        return brand
    return brand.model_copy(update={"accent_color": kit.accent_color or brand.accent_color, "channel_name": kit.channel_name or kit.name,
                                    "watermark_library_item_id": kit.watermark_library_item_id, "watermark_position": kit.watermark_position})


def clip_settings(kit) -> dict:
    """What the kit says about the picture and the sound, as clip settings."""
    if kit is None:
        return {}
    out = {"caption_font": kit.caption_font, "caption_text_color": kit.caption_text_color, "caption_highlight_color": kit.caption_highlight_color,
           "template": kit.template, "edit_style": kit.edit_style, "music": kit.music, "caption_language": kit.caption_language}
    return {k: v for k, v in out.items() if v}


def names(db: Session, kit) -> list[str]:
    return list(dict.fromkeys([*app_settings.get_section(db, "words").names, *(kit.names if kit is not None else [])]))


def account(db: Session, package: OutputPackage) -> tuple[bool, uuid.UUID | None]:
    """(does the client's look decide it, the account). A client with accounts of its own never goes out on anybody else's."""
    clip = db.get(Clip, package.clip_id)
    kit = of(db, db.get(Project, clip.project_id) if clip is not None else None, clip)
    if kit is None or not kit.accounts:
        return False, None
    chosen = kit.accounts.get(package.platform)
    try:
        return True, uuid.UUID(str(chosen)) if chosen else None
    except ValueError:
        return True, None


def said_in(db: Session, text: str):
    """The client named in an order: "make 5 clips for Nova Coffee"."""
    low = f" {re.sub(r'[^\w]+', ' ', text.lower())} "
    found = [k for k in kits(db) if len(k.name.strip()) >= 3 and f" {re.sub(r'[^\w]+', ' ', k.name.lower()).strip()} " in low]
    return max(found, key=lambda k: len(k.name), default=None)


def new_id(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or uuid.uuid4().hex[:8]
    n, key = 2, base
    while key in taken or key == "none":
        key, n = f"{base}-{n}", n + 1
    return key
