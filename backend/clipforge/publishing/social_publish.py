"""Publishing to TikTok and Facebook Pages — the same lifecycle as YouTube and Instagram
(``service.py``): every step's result is saved on the Publication (``upload_state``) so a retried
job resumes instead of posting twice; a scheduled post waits for its minute before it goes live; the
result is verified with the platform before the package counts as published.

* TikTok: creator info (privacy options, max duration) -> chunked upload -> status until posted
  (direct) or delivered to the creator's TikTok inbox (draft: they finish posting in the app). A
  draft counts as ``in_inbox``, not published, until TikTok says the creator posted it
  (``check_tiktok_inbox``).
* Facebook: Reel upload to the Page -> finish with ``PUBLISHED`` -> status until live -> permalink.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import select

from ..db.base import session_scope, utcnow
from ..db.models import Clip, MediaAsset, OutputPackage, Project, Publication, Render, SocialAccount, Source
from ..platforms import facebook, tiktok
from ..platforms.http import PlatformError
from ..services import app_settings, covers
from . import schedule
from .service import (
    Prepared,
    PublishError,
    _finish,
    _update,
    _wait_for_slot,
    _when,
)

log = logging.getLogger(__name__)
POLL_S = 10.0
INBOX_NOTE = "In your TikTok inbox: open TikTok to finish posting."
#: How long CLIPFORGE keeps asking TikTok whether a draft in the inbox was posted.
INBOX_CHECK_DAYS = 7
PIN_CHECKS = 4  # reads of a new Pin before its job tries again later


def _context(prep: Prepared) -> dict:
    ctx = _read(prep)
    if prep.platform in ("tiktok", "instagram") and not ctx["publication"].get("post_id"):
        # Both take a moment of the video as its cover: the designed thumbnail travels inside the video.
        video, ctx["cover_s"], ctx["designed"] = covers.to_send(prep.package_id, prep.video_path, ctx["cover_s"])
        if ctx["designed"]:
            ctx.update(video_path=video, duration=ctx["duration"] + covers.TAIL_S)
    return ctx


def _read(prep: Prepared) -> dict:
    with session_scope() as db:
        package = db.get(OutputPackage, prep.package_id)
        account = db.get(SocialAccount, prep.account_id)
        render = db.get(Render, package.render_id)
        thumb = db.get(MediaAsset, render.thumbnail_asset_id) if render and render.thumbnail_asset_id else None
        video = db.get(MediaAsset, render.video_asset_id) if render else None
        clip = db.get(Clip, package.clip_id)
        project = db.get(Project, clip.project_id)
        source = db.get(Source, project.source_id) if project.source_id else None
        hashtags = [h for h in (package.hashtags or []) if h]
        caption = (package.caption or package.description or package.title or "").strip()
        if hashtags and not all(h in caption for h in hashtags):
            caption = (caption + "\n\n" + " ".join(hashtags)).strip()
        return {
            "publication": db.get(Publication, prep.publication_id).upload_state or {},
            "publishing": app_settings.get_section(db, "publishing"),
            "account_meta": dict(account.meta or {}), "external_id": account.external_account_id,
            "title": package.title or clip.title or "", "caption": caption,
            "description": package.description or package.caption or "",
            "cover_s": float((thumb.info or {}).get("frame_time", 0)) if thumb else 0.0,
            "duration": float(video.duration_s or 0.0) if video else 0.0,
            "video_path": prep.video_path, "designed": False, "cover_path": covers.for_post(db, package),
            "source_url": source.normalized_url if source and (source.normalized_url or "").startswith("http") else None,
        }


def _token(prep: Prepared, client) -> str:
    with session_scope() as db:
        return client.access_token(db, db.get(SocialAccount, prep.account_id))


def _hold_until_due(prep: Prepared, platform: str, cancelled=None) -> None:
    """A scheduled post goes live at its minute: wait for it (the job starts a few minutes early)."""
    if not prep.publish_at:
        return
    _update(prep.publication_id, status="ready")
    slot, target = _wait_for_slot(prep.package_id, cancelled)
    if slot == "cancelled":
        _update(prep.publication_id, status="cancelled")
        raise PublishError("The schedule was cancelled before the post went out.", code="unscheduled")
    if slot == "later":
        with session_scope() as db:
            begin = schedule.start_at(db.get(OutputPackage, prep.package_id))
        raise PublishError(f"Moved to {_when(target)}.", code="scheduled", reschedule_at=begin)
    with session_scope() as db:
        if not schedule.publishing_allowed(db, platform):
            raise PublishError("Publishing was put on hold before the post went out; it keeps its time.", code="on_hold")


# ------------------------------------------------------------------ TikTok
def publish_tiktok(prep: Prepared, *, cancelled=None, poll_interval_s: float | None = None) -> dict:
    ctx = _context(prep)
    publishing = ctx["publishing"]
    state = dict(ctx["publication"])
    mode = state.get("mode") or publishing.tiktok_mode
    token = _token(prep, tiktok)
    if not state.get("publish_id"):
        info = tiktok.creator_info(token)
        limit = info.get("max_video_post_duration_sec")
        if limit and not ctx["duration"]:
            from ..media import ffmpeg_tools

            ctx["duration"] = ffmpeg_tools.probe(prep.video_path).duration_s
        if limit and ctx["duration"] > float(limit) + 0.5:
            raise PublishError(f"This TikTok account can post videos up to {limit} s; this clip is "
                               f"{ctx['duration']:.0f} s.", code="too_long")
        privacy = publishing.tiktok_privacy
        options = info.get("privacy_level_options") or []
        if mode == "direct" and options and privacy not in options:
            raise PublishError(f"This TikTok account can't post as {privacy.replace('_', ' ').lower()}; it allows "
                               f"{', '.join(o.replace('_', ' ').lower() for o in options)}. Change it in Settings → "
                               "Publishing.", code="tiktok_privacy")
        _hold_until_due(prep, "tiktok", cancelled)  # TikTok has no scheduling of its own: post at the minute
        init = tiktok.init_upload(token, ctx["video_path"].stat().st_size, mode=mode, caption=ctx["caption"],
                                  privacy=privacy,
                                  disable_comment=not publishing.tiktok_allow_comments or bool(info.get("comment_disabled")),
                                  disable_duet=not publishing.tiktok_allow_duet or bool(info.get("duet_disabled")),
                                  disable_stitch=not publishing.tiktok_allow_stitch or bool(info.get("stitch_disabled")),
                                  cover_ms=int(ctx["cover_s"] * 1000), paid=prep.paid and privacy != "SELF_ONLY")
        state = {**init, "mode": mode, "uploaded_chunks": 0, "username": info.get("creator_username")}
        _update(prep.publication_id, status="uploading", upload_state=state)
    if state["uploaded_chunks"] < state["chunks"]:
        def saved(done: int, _total: int) -> None:
            state["uploaded_chunks"] = done
            _update(prep.publication_id, upload_state=state)

        tiktok.upload(state["upload_url"], ctx["video_path"], chunk_size=state["chunk_size"], chunks=state["chunks"],
                      start_chunk=state["uploaded_chunks"], on_chunk=saved, cancelled=cancelled)
        _update(prep.publication_id, status="processing", external_id=state["publish_id"])
    info = tiktok.wait(token, state["publish_id"], mode=mode, cancelled=cancelled,
                       interval_s=POLL_S if poll_interval_s is None else poll_interval_s)
    username = state.get("username") or ctx["account_meta"].get("username")
    if info.get("status") != "PUBLISH_COMPLETE":  # a draft TikTok put in the inbox: not posted yet
        verification = {"publish_id": state["publish_id"], "status": info.get("status"), "draft": True,
                        "note": INBOX_NOTE}
        _finish(prep.publication_id, external_id=state["publish_id"], url=None, verification=verification,
                status=schedule.IN_INBOX)
        return {"platform": "tiktok", "status": schedule.IN_INBOX, "url": None, "verification": verification}
    url, verification, posts = _tiktok_posted(info, state["publish_id"], username, mode=mode,
                                              privacy=publishing.tiktok_privacy)
    _finish(prep.publication_id, external_id=posts[0] if posts else state["publish_id"], url=url,
            verification=verification, collect=bool(posts))
    return {"platform": "tiktok", "status": "published", "url": url, "verification": verification}


def _tiktok_posted(info: dict, publish_id: str, username: str | None, *, mode: str,
                   privacy: str | None) -> tuple[str, dict, list[str]]:
    """Link and verification for a TikTok post that went out (directly, or from the inbox)."""
    posts = [str(p) for p in (info.get("publicaly_available_post_id") or info.get("publicly_available_post_id") or [])]
    verification: dict = {"publish_id": publish_id, "status": info.get("status")}
    if mode == "draft":
        verification["from_inbox"] = True  # the creator finished it in the TikTok app
    elif privacy:
        verification["privacy"] = privacy
    if posts:
        verification["post_id"] = posts[0]
        return tiktok.video_url(username, posts[0]), verification, posts
    # TikTok gives no post id for a post that isn't public (as an unaudited app's direct posts aren't).
    verification["note"] = (
        "Posted from your TikTok inbox. TikTok gives no link to it, so its numbers aren't collected."
        if mode == "draft" else "Posted privately (only you can see it) — TikTok hides an unaudited app's posts.")
    return (f"https://www.tiktok.com/@{username}" if username else "https://www.tiktok.com/"), verification, posts


def check_tiktok_inbox(*, now: datetime | None = None) -> dict:
    """Drafts in creators' TikTok inboxes: once TikTok says one was posted, it counts as published
    (and its numbers are collected). Asked for up to ``INBOX_CHECK_DAYS`` after it reached the inbox."""
    now = now or utcnow()
    stats = {"checked": 0, "posted": 0, "errors": 0}
    with session_scope() as db:
        waiting = db.execute(select(Publication.id, Publication.account_id, Publication.upload_state)
                             .where(Publication.platform == "tiktok", Publication.status == schedule.IN_INBOX,
                                    Publication.published_at >= now - timedelta(days=INBOX_CHECK_DAYS))).all()
    for publication_id, account_id, state in waiting:
        publish_id = (state or {}).get("publish_id")
        if account_id is None or not publish_id:
            continue
        try:
            with session_scope() as db:
                account = db.get(SocialAccount, account_id)
                if account is None:
                    continue
                token = tiktok.access_token(db, account)
                username = (state or {}).get("username") or (account.meta or {}).get("username")
            info = tiktok.status(token, publish_id)
        except PlatformError as exc:
            stats["errors"] += 1
            log.info("TikTok: could not check draft %s in the inbox: %s", publish_id, exc)
            continue
        stats["checked"] += 1
        if info.get("status") != "PUBLISH_COMPLETE":
            continue  # still in the inbox
        url, verification, posts = _tiktok_posted(info, publish_id, username, mode="draft", privacy=None)
        _finish(publication_id, external_id=posts[0] if posts else publish_id, url=url, verification=verification,
                published_at=now, collect=bool(posts))
        stats["posted"] += 1
    return stats


# ------------------------------------------------------------------ Facebook
def publish_facebook(prep: Prepared, *, cancelled=None, poll_interval_s: float | None = None) -> dict:
    ctx = _context(prep)
    state = dict(ctx["publication"])
    page_id = ctx["external_id"]
    token = _token(prep, facebook)
    if not state.get("video_id"):
        _hold_until_due(prep, "facebook", cancelled)
        started = facebook.start_reel(token, page_id)
        state = {**started, "uploaded": False, "finished": False}
        _update(prep.publication_id, status="uploading", upload_state=state)
    if not state.get("uploaded"):
        facebook.upload_reel(token, state["video_id"], prep.video_path, upload_url=state.get("upload_url"))
        state["uploaded"] = True
        _update(prep.publication_id, upload_state=state)
    if not state.get("finished"):
        facebook.finish_reel(token, page_id, state["video_id"], description=ctx["caption"], title=ctx["title"] or None)
        state["finished"] = True
        _update(prep.publication_id, status="processing", external_id=state["video_id"], upload_state=state)
    info = facebook.wait_published(token, state["video_id"], cancelled=cancelled,
                                   interval_s=POLL_S if poll_interval_s is None else poll_interval_s)
    url = facebook.permalink(info, state["video_id"])
    verification = {"video_id": state["video_id"], "page_id": page_id, "status": info.get("status"), "permalink": url}
    if ctx["cover_path"] is not None:
        try:
            facebook.set_thumbnail(token, state["video_id"], ctx["cover_path"])
            verification["thumbnail_set"] = True
        except PlatformError as exc:  # the Reel is out; its own frame stays the cover
            verification["thumbnail_error"] = str(exc)[:300]
    _finish(prep.publication_id, external_id=state["video_id"], url=url, verification=verification)
    return {"platform": "facebook", "url": url, "verification": verification}


PUBLISHERS = {"tiktok": publish_tiktok, "facebook": publish_facebook}


def quota_retry(platform: str, exc: PlatformError) -> PublishError:
    """A platform's posting limit: try again later instead of failing."""
    hours = 24 if platform == "tiktok" and "spam" in str(exc.reason) else 1
    return PublishError(f"{platform.title()} is limiting posts right now; it goes out later.", code="quota",
                        reschedule_at=utcnow() + timedelta(hours=hours))
