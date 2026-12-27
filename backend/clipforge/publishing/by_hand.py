"""Post a finished Short by hand (0.8.1): no account, key or API needed.

CLIPFORGE copies the text, hands over the video file and opens the platform's own upload page; the owner posts
it there and says so. The post then counts like any other (daily limits, "already published"), marked as
posted by hand, and CLIPFORGE never sends the same clip again. For phones, a QR code opens a page with the
video and the text, served by the small door of clipforge/share.py for half an hour."""

from __future__ import annotations

import re
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import Clip, MediaAsset, OutputPackage, Publication, Render
from ..jobs import queue
from ..storage import StorageError, get_storage
from . import schedule

UPLOAD_PAGES = {
    "youtube": "https://www.youtube.com/upload",
    "instagram": "https://www.instagram.com/",
    "tiktok": "https://www.tiktok.com/tiktokstudio/upload",
    "facebook": "https://www.facebook.com/reels/create",
    "linkedin": "https://www.linkedin.com/feed/?shareActive=true",
    "threads": "https://www.threads.com/",
    "bluesky": "https://bsky.app/",
}
#: Links to a post, so the owner can keep one with it (nothing else is opened from CLIPFORGE).
LINKS = {"youtube": ("youtube.com", "youtu.be"), "instagram": ("instagram.com",), "tiktok": ("tiktok.com",),
         "facebook": ("facebook.com", "fb.watch"), "linkedin": ("linkedin.com", "lnkd.in"), "threads": ("threads.com", "threads.net"), "bluesky": ("bsky.app",)}
#: The platform may be receiving it right now: posting it by hand too would make two.
BUSY = ("uploading", "processing", "finalizing", "publishing")


class HandError(ValueError):
    def __init__(self, message: str, code: str = "invalid"):
        super().__init__(message)
        self.code = code


def filename(title: str, rank: int | None = None) -> str:
    """A name the owner recognises in Downloads ("My best tip.mp4"), safe on every system."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", title or "")
    name = re.sub(r"#\w+", "", name)
    name = re.sub(r"\s+", " ", name).strip(" .")[:80].rstrip(" .,;:-")
    if not name or re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name):
        name = f"Short {rank}" if rank else "Short"
    return f"{name}.mp4"


def text(package: OutputPackage) -> str:
    """What to paste under the video."""
    if package.platform == "youtube":
        return package.description or ""
    caption = (package.caption or "").strip()
    missing = [h for h in package.hashtags or [] if h and h.lower() not in caption.lower()]
    return f"{caption}\n\n{' '.join(missing)}".strip() if missing else caption


def video(db: Session, package: OutputPackage) -> MediaAsset:
    render = db.get(Render, package.render_id) if package.render_id else None
    asset = db.get(MediaAsset, render.video_asset_id) if render is not None and render.video_asset_id else None
    if asset is None or (asset.info or {}).get("deleted"):
        raise HandError("The finished video isn't there yet, or was cleaned up. Make the clip again.", "no_video")
    try:
        if not get_storage().local_path(asset.storage_key).is_file():
            raise StorageError("missing")
    except StorageError as exc:
        raise HandError("The finished video is no longer stored. Make the clip again.", "no_video") from exc
    return asset


def details(db: Session, package: OutputPackage) -> dict:
    from ..services import covers

    asset = video(db, package)
    clip = db.get(Clip, package.clip_id)
    cover = covers.of(db, clip)  # 0.10.0: posting by hand, the thumbnail is chosen in the app
    return {"platform": package.platform, "title": package.title if package.platform == "youtube" else "",
            "text": text(package), "upload_page": UPLOAD_PAGES.get(package.platform),
            "video_url": f"/api/media/{asset.id}?download=true&package={package.id}",
            "cover_url": f"/api/media/{cover.id}?download=true" if cover is not None else None,
            "filename": filename(package.title or clip.title, clip.rank)}


def mark_posted(db: Session, package: OutputPackage, *, url: str | None = None) -> Publication:
    """The owner posted it themselves: stop everything planned for it and record the post."""
    if package.status in schedule.SENT:
        raise HandError(schedule.already_sent(package.status), "published")
    url = _link(package.platform, url)
    rows = db.execute(select(Publication).where(Publication.package_id == package.id)).scalars().all()
    if any(p.status in BUSY for p in rows) and schedule.active_jobs(db, package.id):
        raise HandError("CLIPFORGE is sending this one right now. Wait until it's done, or cancel it first.", "busy")
    if package.status in ("scheduled", "missed"):
        schedule.unschedule(db, package, reason="Posted by hand")
    for job in schedule.active_jobs(db, package.id):
        queue.cancel(db, job.id, "Posted by hand")
    row = Publication(package_id=package.id, account_id=None, platform=package.platform, status="published",
                      idempotency_key=f"hand-{secrets.token_hex(24)}", external_url=url, published_at=utcnow(),
                      verification={"by_hand": True})
    db.add(row)
    package.status = "published"
    package.scheduled_at = None
    package.force = False
    db.flush()
    schedule.refresh_project_status(db, db.get(Clip, package.clip_id).project_id)
    return row


def undo(db: Session, package: OutputPackage) -> None:
    """"I posted it" was a mistake: the clip can be published again."""
    rows = [p for p in db.execute(select(Publication).where(Publication.package_id == package.id)).scalars()
            if (p.verification or {}).get("by_hand")]
    if not rows:
        raise HandError("This one wasn't marked as posted by hand.", "not_by_hand")
    for row in rows:
        db.delete(row)
    package.status = "ready"
    db.flush()
    schedule.refresh_project_status(db, db.get(Clip, package.clip_id).project_id)


def _link(platform: str, url: str | None) -> str | None:
    from urllib.parse import urlsplit

    url = (url or "").strip()
    if not url:
        return None
    try:
        parts = urlsplit(url if "://" in url else f"https://{url}")
        host = (parts.hostname or "").lower()
    except ValueError:
        host = ""
        parts = None
    if parts is None or parts.scheme != "https" or not any(host == h or host.endswith(f".{h}") for h in LINKS.get(platform, ())):
        raise HandError(f"That isn't a {platform.title()} link. Leave it empty if you don't have it.", "link")
    return parts.geturl()[:1000]


def phone_link(db: Session, package: OutputPackage, data_dir) -> dict:
    from .. import share

    info = details(db, package)
    path = get_storage().local_path(video(db, package).storage_key)
    return share.add_phone_link(data_dir, video=path, filename=info["filename"], title=info["title"], text=info["text"],
                                platform=package.platform, page=info["upload_page"])
