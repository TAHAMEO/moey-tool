"""Paid adverts inside a clip (0.9.0): the client's banner, badge or short film on the picture, at a time and place of the
owner's choice, always with a note that it is one, and a list of where each ran and what it brought.

The files come from the Library, where the owner has confirmed the rights. YouTube is told about the paid promotion when the
clip is uploaded; Instagram and TikTok ask for it in their own apps.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Clip, LibraryItem, MediaAsset, OutputPackage, Project

KINDS = ("advert", "logo", "broll")
PLACES = ("banner", "badge", "full")
PICTURES = (".png", ".jpg", ".jpeg", ".webp")


def resolve(db: Session, wanted: list[dict]) -> tuple[list[dict], list[str]]:
    """The files for ``wanted`` ({item_id, at, seconds, place, note}), and why one is left out."""
    from ..storage import asset_present, get_storage

    out, gone = [], []
    for ad in wanted or []:
        item = db.get(LibraryItem, uuid.UUID(str(ad["item_id"])))
        asset = db.get(MediaAsset, item.asset_id) if item is not None and item.asset_id else None
        if item is None or not item.rights_confirmed or item.kind not in KINDS or asset is None or not asset_present(asset):
            gone.append("an advert was left out: its file isn't in the Library any more")
            continue
        path = get_storage().local_path(asset.storage_key)
        out.append({"path": str(path), "item_id": str(item.id), "title": item.title, "at": float(ad.get("at") or 0.0), "seconds": float(ad.get("seconds") or 5.0),
                    "place": ad.get("place") or "banner", "note": "Ad" if ad.get("note") is None else str(ad["note"]).strip() or "Ad",
                    "picture": path.suffix.lower() in PICTURES})
    return out, gone


def paid(clip: Clip | None, project: Project | None = None) -> bool:
    """Whether somebody paid for something in this clip."""
    own = ((clip.features or {}).get("adjust") or {}) if clip is not None else {}
    request = ((project.request or {}).get("adjust") or {}) if project is not None else {}
    said = own.get("paid_promotion", request.get("paid_promotion"))
    return bool(said) if said is not None else bool(own.get("adverts") or (request.get("adverts") if "adverts" not in own else None))


def ran(db: Session) -> list[dict]:
    """For each advert: the clips it is in, where they were posted and how often they were seen."""
    from ..db.models import MetricSnapshot, Publication

    found: dict[str, dict] = {}
    projects = {p.id: p for p in db.execute(select(Project)).scalars()}
    for clip in db.execute(select(Clip).order_by(Clip.created_at.desc()).limit(3000)).scalars():
        own = (clip.features or {}).get("adjust") or {}
        project = projects.get(clip.project_id)
        ads = own.get("adverts") if "adverts" in own else ((project.request or {}).get("adjust") or {}).get("adverts") if project is not None else None
        for ad in ads or []:
            row = found.setdefault(str(ad.get("item_id")), {"clips": [], "views": 0, "posts": 0})
            posts = []
            for package in db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id)).scalars():
                for post in db.execute(select(Publication).where(Publication.package_id == package.id, Publication.published_at.isnot(None))).scalars():
                    last = db.execute(select(MetricSnapshot).where(MetricSnapshot.publication_id == post.id)
                                      .order_by(MetricSnapshot.collected_at.desc()).limit(1)).scalars().first()
                    views = int((last.metrics or {}).get("views") or 0) if last is not None else None
                    posts.append({"platform": package.platform, "url": post.external_url, "at": post.published_at.isoformat(), "views": views})
                    row["views"] += views or 0
                    row["posts"] += 1
            row["clips"].append({"clip_id": str(clip.id), "project_id": str(clip.project_id), "title": clip.title or (project.title if project else ""),
                                 "at": ad.get("at"), "seconds": ad.get("seconds"), "place": ad.get("place"), "status": clip.status, "posts": posts})
    out = []
    for key, row in found.items():
        try:
            item = db.get(LibraryItem, uuid.UUID(key))
        except ValueError:
            continue
        out.append({"item_id": key, "title": item.title if item else "(removed from the Library)", **row})
    return sorted(out, key=lambda r: -r["views"])
