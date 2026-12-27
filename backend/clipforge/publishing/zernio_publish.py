"""Posting through Zernio (0.8.1, platforms/zernio.py): the same rules as every other platform.

* Every step is saved on the Publication first, so a restarted job carries on instead of posting twice: the
  uploaded files, then the exact request (with a key Zernio answers only once), then the post's id. When the
  answer to "post this" got lost, CLIPFORGE looks for the post before it sends anything again.
* A scheduled post is uploaded a few minutes early and sent at its minute, so moving, cancelling, holding and
  the emergency stop work until then.
* Published means the platform has it: Zernio reports the platform's own link.
"""

from __future__ import annotations

import logging
import subprocess
import time
from datetime import timedelta
from pathlib import Path

from ..db.base import session_scope, utcnow
from ..db.models import MediaAsset, OutputPackage, SocialAccount
from ..platforms import zernio
from ..platforms.http import PlatformError
from ..platforms.names import TEXT_MAX, VIA_ONLY, fit_text
from ..services import app_settings
from ..storage import get_storage
from . import schedule
from .service import Prepared, PublishError, _finish, _package_language, _update
from .social_publish import INBOX_NOTE, _context, _hold_until_due

#: Bluesky takes videos up to 50 MB and 3 minutes
BLUESKY_BYTES = 49_000_000

log = logging.getLogger(__name__)

POLL_S = 6.0
WAIT_S = 900.0
#: Uploaded files are used within this time, else sent again (Zernio doesn't keep unused files for ever).
MEDIA_HOURS = 20


def _details(prep: Prepared) -> dict:
    ctx = _context(prep)
    with session_scope() as db:
        package = db.get(OutputPackage, prep.package_id)
        publishing = ctx["publishing"]
        language = _package_language(db, package, app_settings.get_section(db, "clips").languages[0]) \
            if prep.platform in ("youtube", "bluesky") else "auto"
        storage = get_storage()

        def local(asset_id):
            asset = db.get(MediaAsset, asset_id) if asset_id else None
            return storage.local_path(asset.storage_key) if asset is not None else None

        ctx.update(privacy=package.privacy or publishing.default_privacy, tags=[t for t in package.tags or [] if t][:30],
                   language=language, remote=zernio.remote_id(db.get(SocialAccount, prep.account_id)),
                   thumb_path=local(package.thumbnail_asset_id) if prep.platform == "youtube" else None,
                   srt_path=local(package.subtitle_asset_id) if prep.platform == "youtube" and language != "auto"
                   and publishing.upload_youtube_captions else None)
    return ctx


def tiktok_draft(publishing) -> bool:
    """A draft for the TikTok inbox, or posted directly? TikTok wants the owner to have seen a video before an
    app posts it, so with automatic publishing (nobody looked at it) it always goes to the inbox."""
    return publishing.tiktok_mode != "direct" or publishing.policy == "auto_publish"


def options(platform: str, ctx: dict, media: dict) -> dict:
    """The platform's own choices, from Settings → Publishing and the clip's details."""
    publishing = ctx["publishing"]
    if platform == "youtube":
        out = {"title": ctx["title"][:100] or "Untitled", "visibility": ctx["privacy"],
               "madeForKids": publishing.made_for_kids, "categoryId": publishing.youtube_category_id}
        if ctx["tags"]:
            out["tags"] = ctx["tags"]
        if publishing.youtube_playlist_id:
            out["playlistId"] = publishing.youtube_playlist_id
        if media.get("thumbnail"):
            out["thumbnailUrl"] = media["thumbnail"]
        if ctx["language"] != "auto":
            out.update(defaultLanguage=ctx["language"], defaultAudioLanguage=ctx["language"])
        return out
    if platform == "instagram":
        return {"shareToFeed": publishing.instagram_share_to_feed, "thumbOffset": int(ctx["cover_s"] * 1000)}
    if platform in VIA_ONLY:
        lang = ctx["language"] if platform == "bluesky" and ctx["language"] != "auto" else ""
        return {"langs": [lang]} if lang else {}
    if platform == "facebook":
        return {"contentType": "reel", **({"title": ctx["title"][:100]} if ctx["title"] else {})}
    if tiktok_draft(publishing):
        return {"draft": True}
    if publishing.tiktok_privacy != "PUBLIC_TO_EVERYONE":
        raise PublishError("Through Zernio, TikTok posts directly only for everyone. In Settings → Publishing choose "
                           "“Everyone” or “Draft in my TikTok inbox”.", code="tiktok_privacy")
    return {"privacyLevel": "PUBLIC_TO_EVERYONE", "allowComment": publishing.tiktok_allow_comments,
            "allowDuet": publishing.tiktok_allow_duet, "allowStitch": publishing.tiktok_allow_stitch,
            "videoCoverTimestampMs": int(ctx["cover_s"] * 1000),
            # the owner approved this very clip, and chose direct posting (its text says so)
            "contentPreviewConfirmed": True, "expressConsentGiven": True}


def request_body(platform: str, ctx: dict, media: dict, reference: str) -> dict:
    video = {"type": "video", "url": media["video"]}
    if media.get("subtitles"):
        video["subtitles"] = [{"url": media["subtitles"], "language": ctx["language"]}]
    text = ctx["description"][:5000] if platform == "youtube" else fit_text(ctx["caption"], TEXT_MAX[platform])
    return {"content": text or ctx["title"] or "New video", "mediaItems": [video], "publishNow": True,
            "externalId": reference,
            "platforms": [{"platform": platform, "accountId": ctx["remote"],
                           "platformOptions": options(platform, ctx, media)}]}


def _light(path: Path) -> Path:
    """Bluesky takes videos up to 50 MB: a bigger one is made smaller first, with the same picture size when it can."""
    if path.stat().st_size <= BLUESKY_BYTES:
        return path
    out = path.with_name(f"{path.stem}-bluesky.mp4")
    if out.is_file() and 0 < out.stat().st_size <= BLUESKY_BYTES:
        return out
    seconds = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True, timeout=60).stdout)
    if seconds > 180:
        raise PublishError("Bluesky takes videos up to 3 minutes; this one is longer.", code="too_long")
    rate = int(BLUESKY_BYTES * 8 * 0.93 / seconds) - 128_000
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-c:v", "libx264", "-preset", "fast", "-b:v", str(rate), "-maxrate", str(int(rate * 1.2)), "-bufsize", str(rate * 2),
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)], check=True, capture_output=True, timeout=1800)
    return out


def _upload(prep: Prepared, ctx: dict, state: dict, cancelled) -> dict:
    media = dict(state.get("media") or {})
    at = zernio.parse_time(media.get("at"))
    if media.get("video") and at and at > utcnow() - timedelta(hours=MEDIA_HOURS):
        return media
    _update(prep.publication_id, status="uploading")
    video = _light(ctx["video_path"]) if prep.platform == "bluesky" else ctx["video_path"]
    media = {"video": zernio.upload(video, "video/mp4", cancelled=cancelled), "at": utcnow().isoformat()}
    for name, path, kind in (("thumbnail", ctx["thumb_path"], "image/jpeg"), ("subtitles", ctx["srt_path"], "application/x-subrip")):
        if path is None:
            continue
        try:
            media[name] = zernio.upload(path, kind)
        except PlatformError as exc:  # the Short itself matters more
            log.warning("Zernio: the %s was not sent: %s", name, exc)
    return media


def _destination(post: dict) -> dict:
    return next(iter(post.get("platforms") or []), {}) or {}


def publish(prep: Prepared, *, cancelled=None, poll_interval_s: float | None = None) -> dict:
    ctx = _details(prep)
    state = dict(ctx["publication"])
    if not state.get("post_id"):
        options(prep.platform, ctx, {})  # a choice that can't work is said before anything is uploaded
        if not state.get("body"):
            state = {"via": zernio.PLATFORM, "try": int(state.get("try") or 0), "media": _upload(prep, ctx, state, cancelled)}
            _update(prep.publication_id, upload_state=state)
            _hold_until_due(prep, prep.platform, cancelled)
            ctx = _details(prep)  # edits saved while it waited are used
            state["reference"] = f"clipforge-{prep.publication_id}-{state['try']}"
            state["body"] = request_body(prep.platform, ctx, state["media"], state["reference"])
            _update(prep.publication_id, status="uploading", upload_state=state)
            post = None
        else:  # an earlier try sent this and never heard back
            post = zernio.find_post(state["reference"])
        if post is None:
            post = _create(prep, state)
        state["post_id"] = post["id"]
        _update(prep.publication_id, status="processing", upload_state=state)
    leg = _wait(prep, state, cancelled, POLL_S if poll_interval_s is None else poll_interval_s)
    draft = bool(((state.get("body") or {}).get("platforms") or [{}])[0].get("platformOptions", {}).get("draft"))
    verification = {"via": zernio.PLATFORM, "post_id": state["post_id"], "status": leg.get("status"),
                    "platform_post_id": leg.get("platformPostId")}
    if draft:
        verification.update(draft=True, note=INBOX_NOTE)
        _finish(prep.publication_id, external_id=state["post_id"], url=None, verification=verification, status=schedule.IN_INBOX)
        return {"platform": prep.platform, "status": schedule.IN_INBOX, "url": None, "verification": verification}
    url = leg.get("platformPostUrl")
    _finish(prep.publication_id, external_id=str(leg.get("platformPostId") or state["post_id"]), url=url,
            verification=verification, collect=False)  # the platform's numbers need a direct connection
    return {"platform": prep.platform, "status": "published", "url": url, "verification": verification}


def _again_next_time(prep: Prepared, state: dict) -> None:
    """Zernio surely did not post it: the next try is a new request (with the clip's text as it is then)."""
    state = {k: v for k, v in state.items() if k not in ("body", "post_id", "reference")}
    state["try"] = int(state.get("try") or 0) + 1
    _update(prep.publication_id, upload_state=state)


def _create(prep: Prepared, state: dict) -> dict:
    try:
        return zernio.create_post(state["body"], state["reference"])
    except PlatformError as exc:
        if exc.reason == "duplicate_content":
            post = zernio.find_post(state["reference"])
            if post is not None:
                return post
            _again_next_time(prep, state)
            raise PublishError("The same video with the same text already went to this account in the last 24 hours. "
                               "Change the text, or wait a day.", code="duplicate") from exc
        if not exc.retryable:  # refused: nothing was posted
            _again_next_time(prep, state)
        raise


def _wait(prep: Prepared, state: dict, cancelled, interval_s: float) -> dict:
    deadline = time.monotonic() + WAIT_S
    while True:
        leg = _destination(zernio.post(state["post_id"]))
        status = leg.get("status")
        if status == "published":
            return leg
        if status in ("failed", "cancelled"):
            detail = leg.get("error") or {}
            message = str(detail.get("message") or f"the post was {status}")[:400]
            _again_next_time(prep, state)
            _update(prep.publication_id, status="failed", last_error=message)
            if (leg.get("hold") or {}).get("reason") == "account_inactive" or "auth" in str(detail.get("category") or "").lower():
                raise PlatformError(prep.platform, message, reason="token")
            raise PublishError(f"{prep.platform.title()} did not take the video: {message}", code="platform")
        if leg.get("hold"):
            raise PublishError("Zernio holds this post until the account is connected again (Settings → Accounts). It goes "
                               "out by itself then.", code="processing", reschedule_at=utcnow() + timedelta(hours=1))
        if leg.get("deferral"):
            at = zernio.parse_time(leg["deferral"].get("estimatedPublishAt")) or utcnow() + timedelta(hours=1)
            raise PublishError(f"{prep.platform.title()} takes no more posts for now; Zernio sends it when its turn comes.",
                               code="quota", reschedule_at=max(at, utcnow() + timedelta(minutes=5)))
        if cancelled and cancelled():
            raise PublishError("Publishing cancelled.", code="cancelled")
        if time.monotonic() > deadline:
            raise PublishError("Sent; waiting for the platform to finish it.", code="processing", retryable=True)
        time.sleep(interval_s)

