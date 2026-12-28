"""Publishing to YouTube and Instagram (Parts 14–16).

Rules enforced here:

* **No duplicates.** A publication's idempotency key is the platform, the
  account and the SHA-256 of the exact rendered file. A second request for the
  same key returns the existing publication instead of uploading again.
* **Crash-safe.** Every irreversible step is persisted before the next one:
  the YouTube resumable session URI before any bytes are sent, the returned
  video id before captions/thumbnail, the Instagram container id before
  polling and the media id before verification. A retry resumes from there.
* **Honest status.** ``published`` is set only after the platform confirms it
  (YouTube upload/processing status, Instagram permalink lookup).
* **Policy and limits.** Emergency stop, disabled integrations, per-day caps
  and platform quotas are checked before any upload.
* **Exact times.** A package with ``scheduled_at`` goes live at that minute —
  through YouTube's own scheduler (``publishAt``) or by publishing at the time
  (see :mod:`clipforge.publishing.schedule`).
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select

from ..db.base import session_scope, utcnow
from ..db.models import (
    CaptionTrack,
    Clip,
    MediaAsset,
    OutputPackage,
    Project,
    Publication,
    Render,
    SocialAccount,
)
from ..ingestion.urls import display_name
from ..platforms import google, instagram, youtube, zernio
from ..platforms.http import PlatformError, sign_in_refused
from ..platforms.names import VIA_ONLY
from ..services import app_settings, control, covers
from ..storage import get_storage, sha256_file

log = logging.getLogger(__name__)

#: YouTube's per-channel upload limit is counted over a rolling day: check again after this long.
UPLOAD_LIMIT_RETRY = timedelta(hours=4)


class PublishError(Exception):
    def __init__(self, message: str, *, code: str, retryable: bool = False, reschedule_at: datetime | None = None):
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.reschedule_at = reschedule_at


@dataclass
class Prepared:
    package_id: uuid.UUID
    platform: str
    account_id: uuid.UUID
    video_path: Path
    video_sha: str
    publication_id: uuid.UUID
    duplicate: bool
    #: The minute the post must go live (``None``: as soon as it is ready).
    publish_at: datetime | None = None
    #: True when YouTube's scheduler makes it public at ``publish_at``.
    youtube_scheduler: bool = False
    #: 0.9.0: somebody paid for something in this clip (services/adverts.py): the platform is told
    paid: bool = False


def idempotency_key(platform: str, account_id: uuid.UUID, video_sha: str) -> str:
    return hashlib.sha256(f"{platform}:{account_id}:{video_sha}".encode()).hexdigest()


def _when(value: datetime | None) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if value else "now"


def account_name(platform: str) -> str:
    """What the owner connects to publish on a platform, in their words."""
    return {"youtube": "YouTube channel", "instagram": "Instagram professional account",
            "facebook": "Facebook Page"}.get(platform, f"{display_name(platform)} account")


def mark_needs_reconnect(account_id: uuid.UUID) -> None:
    """The platform refused this account's sign-in: show "reconnect" everywhere (Settings, the dashboard)
    instead of "connected" while every post fails. Reconnecting the account clears it."""
    with session_scope() as db:
        account = db.get(SocialAccount, account_id)
        if account is not None and account.status == "connected":
            account.status = "reauth_required"
            log.info("%s account %s: the platform refused its sign-in; marked for reconnecting", account.platform,
                     account_id)


def account_for(db, package: OutputPackage) -> SocialAccount | None:
    """The account a package goes out on: the one chosen for it, else the platform's default account,
    else the first connected one."""
    from ..services import brands

    chosen = package.account_id
    if not chosen:  # 0.9.0: a client's clips go out on the client's accounts, or not at all
        decided, chosen = brands.account(db, package)
        if decided and not chosen:
            return None
    if chosen:
        account = db.get(SocialAccount, chosen)
        return account if account is not None and account.status == "connected" else None
    accounts = db.execute(select(SocialAccount).where(SocialAccount.platform == package.platform,
                                                      SocialAccount.status == "connected")
                          .order_by(SocialAccount.connected_at)).scalars().all()
    return next((a for a in accounts if (a.meta or {}).get("default")), accounts[0] if accounts else None)


def prepare(package_id: uuid.UUID) -> Prepared:
    from . import schedule

    with session_scope() as db:
        package = db.get(OutputPackage, package_id)
        if package is None:
            raise PublishError("The publishing package no longer exists.", code="missing")
        now = utcnow()
        publishing = app_settings.get_section(db, "publishing")
        scheduled = package.status == "scheduled"
        when = package.scheduled_at if scheduled else None
        if not control.integration_enabled(db, f"publish:{package.platform}"):
            if scheduled and not app_settings.get_section(db, "control").emergency_stop:
                raise PublishError("Publishing is on hold. This post keeps its time and goes out when publishing "
                                   "resumes, unless it is too late by then.", code="on_hold")
            raise PublishError("Publishing is blocked (emergency stop or integration disabled in Settings).", code="blocked")
        if publishing.policy == "draft_only":
            raise PublishError("Publishing policy is draft-only.", code="draft_only")
        if scheduled:
            begin = schedule.start_at(package, now)
            if begin > now + timedelta(seconds=30):
                raise PublishError(f"Scheduled for {_when(when)}.", code="scheduled", reschedule_at=begin)
            if when is not None and schedule.mode(package, now) == "held" \
                    and now > when + timedelta(minutes=publishing.late_grace_minutes):
                raise PublishError(f"Its time ({_when(when)}) passed while CLIPFORGE was not running or publishing was "
                                   "on hold. Pick a new time or publish it now.", code="missed")
        account = account_for(db, package)
        if account is None:
            raise PublishError(f"Connect your {account_name(package.platform)} in Settings → Connections before "
                               "publishing.", code="not_connected")
        render = db.get(Render, package.render_id)
        if render is not None and render.status == "expired":
            raise PublishError("This clip's files were removed by storage clean-up. Re-render it (My Videos → Adjust) "
                               "before publishing.", code="render_expired")
        if render is None or render.status != "done" or not render.quality_report.get("passed"):
            raise PublishError("This clip has not passed its quality checks, so it won't be published.", code="qc_failed")
        if package.platform == "instagram" and not render.captions_burned:
            raise PublishError("Instagram Reels need burned-in captions; re-render this clip with captions on.",
                               code="captions_required")
        asset = db.get(MediaAsset, render.video_asset_id)
        path = get_storage().local_path(asset.storage_key)
        if not asset.sha256:
            asset.sha256 = sha256_file(path)
        key = idempotency_key(package.platform, account.id, asset.sha256)
        publication = db.execute(select(Publication).where(Publication.idempotency_key == key)).scalar_one_or_none()
        if publication is not None and publication.status in schedule.SENT:
            return Prepared(package.id, package.platform, account.id, path, asset.sha256, publication.id, duplicate=True)
        uploaded = publication is not None and bool((publication.upload_state or {}).get("video_id"))
        # Posts with an owner-chosen time were checked against the daily limit when they were scheduled;
        # forced posts skip CLIPFORGE's own daily limit (platform limits below still apply).
        if when is None and not uploaded and not package.force:
            limit = schedule.daily_limit(db, package.platform)
            if schedule.day_load(db, package.platform, now, schedule.zone(db), exclude=package.id,
                                 account_id=package.account_id) >= limit:
                raise PublishError(f"Daily {package.platform} publishing limit ({limit}) reached; it goes out tomorrow.",
                                   code="daily_limit", reschedule_at=schedule.next_local_midnight(db))
        # A forced post tries as long as the upload itself fits; the other steps resume after the reset.
        margin = 0 if package.force else 500
        if package.platform == "youtube" and not uploaded and not zernio.is_via(account) \
                and not google.can_upload(db, margin=margin):
            raise PublishError("YouTube API quota for today is nearly used up; it uploads after the quota resets.",
                               code="quota", reschedule_at=google.next_quota_reset())
        if publication is None:
            publication = Publication(package_id=package.id, account_id=account.id, platform=package.platform,
                                      idempotency_key=key, status="pending",
                                      request_snapshot={"title": package.title, "caption": package.caption[:500],
                                                        "privacy": package.privacy, "video_sha256": asset.sha256})
            db.add(publication)
            db.flush()
        publication.attempts += 1
        if publication.status in ("failed", "cancelled") and publication.external_id:
            publication.status = "processing"  # the video exists already: carry on from there
        return Prepared(package.id, package.platform, account.id, path, asset.sha256, publication.id, duplicate=False,
                        paid=_paid(db, package), publish_at=when, youtube_scheduler=not zernio.is_via(account)
                        and schedule.uses_youtube_scheduler(package, when, now))


def _paid(db, package) -> bool:
    from ..services import adverts

    clip = db.get(Clip, package.clip_id)
    return adverts.paid(clip, db.get(Project, clip.project_id) if clip is not None else None)


def _caption_track(db, package, spoken: str) -> str:
    """The language of the .srt that goes with the video: 0.9.0 captions may be translated."""
    render = db.get(Render, package.render_id) if package.render_id else None
    return ((render.edit_decisions or {}).get("caption_language") if render is not None else "") or spoken


def _package_language(db, package, configured: str) -> str:
    """ISO code for YouTube's language fields: the configured caption language, or (when it is
    "auto") the language the speech engine detected for this clip's source."""
    from ..handlers.media_jobs import spoken_language

    clip = db.get(Clip, package.clip_id)
    return spoken_language(clip.source_id, configured) if clip is not None else "auto"


def _update(publication_id: uuid.UUID, **fields: Any) -> None:
    with session_scope() as db:
        publication = db.get(Publication, publication_id)
        for key, value in fields.items():
            setattr(publication, key, value)


# ------------------------------------------------------------------- YouTube
def publish_youtube(prep: Prepared, *, on_progress=None, cancelled=None, verify_timeout_s: float = 300) -> dict:
    from . import schedule

    with session_scope() as db:
        package = db.get(OutputPackage, prep.package_id)
        account = db.get(SocialAccount, prep.account_id)
        publishing = app_settings.get_section(db, "publishing")
        clips_cfg = app_settings.get_section(db, "clips")
        publication = db.get(Publication, prep.publication_id)
        state = dict(publication.upload_state or {})
        verification: dict[str, Any] = dict(publication.verification or {})
        token = google.access_token(db, account)
        language = _package_language(db, package, clips_cfg.languages[0])
        snippet = {"title": package.title[:100] or "Untitled", "description": package.description[:5000],
                   "tags": package.tags[:30], "categoryId": publishing.youtube_category_id}
        if language != "auto":
            snippet.update(defaultLanguage=language, defaultAudioLanguage=language)
        status: dict[str, Any] = {"privacyStatus": package.privacy or publishing.default_privacy,
                                  "selfDeclaredMadeForKids": publishing.made_for_kids, "embeddable": True}
        if prep.youtube_scheduler and prep.publish_at:
            # YouTube's scheduler: private now, public at publishAt — even if this computer is off then.
            status.update(privacyStatus="private", publishAt=prep.publish_at.isoformat().replace("+00:00", "Z"))
        elif prep.publish_at and prep.publish_at > utcnow():
            status["privacyStatus"] = "private"  # held: uploaded early, made public/unlisted at the exact minute
        srt_key = db.get(MediaAsset, package.subtitle_asset_id).storage_key if package.subtitle_asset_id else None
        thumb_key = db.get(MediaAsset, package.thumbnail_asset_id).storage_key if package.thumbnail_asset_id else None
        track_language = _caption_track(db, package, language)
        captions_enabled = publishing.upload_youtube_captions and track_language != "auto"
        playlist = publishing.youtube_playlist_id
    auth = youtube.Auth(access_token=token)
    video_id = state.get("video_id")
    if not video_id:
        size = prep.video_path.stat().st_size
        progress = None
        if state.get("session_uri"):
            progress = youtube.UploadProgress(state["session_uri"], size)
            try:
                youtube.query_upload(auth, progress)
            except PlatformError as exc:
                if exc.reason != "session_expired":
                    raise
                progress = None  # expired before any video was created: start over safely
        if progress is None:
            session_uri = youtube.start_upload(auth, size, snippet, status, paid=prep.paid)
            with session_scope() as db:
                google.record_quota(db, "videos.insert")
            state = {"session_uri": session_uri, "confirmed": 0,
                     "applied_status": {"privacyStatus": status["privacyStatus"], "publishAt": status.get("publishAt")},
                     "snippet_digest": schedule.snippet_digest(package)}
            _update(prep.publication_id, status="uploading", upload_state=state)
            progress = youtube.UploadProgress(session_uri, size)

        def _saved(p: youtube.UploadProgress) -> None:
            _update(prep.publication_id, upload_state={**state, "session_uri": p.session_uri, "confirmed": p.confirmed,
                                                       "video_id": p.video_id})
            if on_progress:
                on_progress(p.confirmed / max(1, p.total))

        youtube.upload_chunks(auth, progress, prep.video_path, on_progress=_saved, cancelled=cancelled)
        video_id = progress.video_id
        state = {**state, "session_uri": progress.session_uri, "confirmed": progress.total, "video_id": video_id}
        _update(prep.publication_id, status="processing", external_id=video_id,
                external_url=f"https://www.youtube.com/shorts/{video_id}", upload_state=state)
    verification["video_id"] = video_id
    # Each finished step is recorded, so a retry or a later run never repeats it (or spends quota on it again).
    if captions_enabled and srt_key and not verification.get("captions_verified"):
        srt_text = get_storage().local_path(srt_key).read_text(encoding="utf-8")
        digest = hashlib.sha256(srt_text.encode()).hexdigest()
        with session_scope() as db:
            track = db.execute(select(CaptionTrack).where(CaptionTrack.publication_id == prep.publication_id,
                                                          CaptionTrack.language == track_language)).scalar_one_or_none()
            needs_upload = track is None or track.content_sha256 != digest or track.status not in ("serving", "uploaded")
        if needs_upload:
            try:
                inserted = youtube.insert_caption(auth, video_id, track_language, f"{track_language.upper()} (CLIPFORGE)", srt_text)
                with session_scope() as db:
                    google.record_quota(db, "captions.insert")
                    if track is None:
                        db.add(CaptionTrack(publication_id=prep.publication_id, language=track_language,
                                            external_id=inserted["id"], content_sha256=digest, status="uploaded"))
                    else:
                        row = db.get(CaptionTrack, track.id)
                        row.external_id, row.content_sha256, row.status = inserted["id"], digest, "uploaded"
            except PlatformError as exc:
                verification["captions_error"] = str(exc)[:300]
        try:
            tracks = youtube.captions_list(auth, video_id)
            with session_scope() as db:
                google.record_quota(db, "captions.list")
                for row in db.execute(select(CaptionTrack).where(CaptionTrack.publication_id == prep.publication_id)).scalars():
                    match = next((t for t in tracks if t.get("id") == row.external_id), None)
                    if match is not None:
                        row.status = (match.get("snippet") or {}).get("status", "serving")
                        row.verified_at = utcnow()
                        verification["captions_verified"] = True
                verification["captions"] = [{"id": t.get("id"), "language": (t.get("snippet") or {}).get("language"),
                                             "status": (t.get("snippet") or {}).get("status")} for t in tracks]
        except PlatformError as exc:
            verification["captions_verify_error"] = str(exc)[:300]
        _update(prep.publication_id, verification=verification)
    if playlist and verification.get("playlist") != playlist:
        try:
            youtube.add_to_playlist(auth, playlist, video_id)
            with session_scope() as db:
                google.record_quota(db, "playlistItems.insert")
            verification["playlist"] = playlist
        except PlatformError as exc:
            verification["playlist_error"] = str(exc)[:300]
        _update(prep.publication_id, verification=verification)
    # Only a confirmed upload/processing status counts.
    import time

    deadline = time.monotonic() + verify_timeout_s
    item = None
    while True:
        item = youtube.video_status(auth, video_id)
        upload_status = ((item or {}).get("status") or {}).get("uploadStatus")
        processing = ((item or {}).get("processingDetails") or {}).get("processingStatus")
        if item is None or upload_status in ("failed", "rejected", "deleted"):
            reason = ((item or {}).get("status") or {}).get("rejectionReason") or ((item or {}).get("status") or {}).get("failureReason")
            _update(prep.publication_id, status="failed", last_error=f"YouTube {upload_status or 'deleted'}: {reason}",
                    verification=verification)
            raise PublishError(f"YouTube marked the upload as {upload_status or 'deleted'} ({reason}).", code="youtube_rejected")
        if upload_status in ("processed", "uploaded") and processing in (None, "succeeded"):
            break
        if time.monotonic() > deadline:
            verification["note"] = "Still processing on YouTube; verification will be retried."
            _update(prep.publication_id, status="processing", verification=verification)
            raise PublishError("Uploaded; waiting for YouTube processing to finish.", code="processing", retryable=True)
        time.sleep(10)
    verification.update({"upload_status": upload_status, "processing": processing})
    # 0.10.0: only now. YouTube keeps a thumbnail for a Short when it is sent after processing has finished; sent earlier it may be lost.
    if thumb_key and not verification.get("thumbnail_set"):
        try:
            youtube.set_thumbnail(auth, video_id, get_storage().local_path(thumb_key))
            with session_scope() as db:
                google.record_quota(db, "thumbnails.set")
            verification["thumbnail_set"] = True
            verification.pop("thumbnail_error", None)
        except PlatformError as exc:  # custom thumbnails need a verified channel
            verification["thumbnail_error"] = str(exc)[:300]
        _update(prep.publication_id, verification=verification)
    _update(prep.publication_id, verification=verification)
    url = f"https://www.youtube.com/shorts/{video_id}"
    with session_scope() as db:
        package = db.get(OutputPackage, prep.package_id)
        waits = package.status == "scheduled" and package.scheduled_at is not None
        if waits:
            # From here the schedule logic owns the video: it keeps YouTube's publishAt in step with the
            # package (moved, cancelled, on hold) and confirms it once YouTube reports it public.
            publication = db.get(Publication, prep.publication_id)
            remote_at = schedule._parse_ts((item.get("status") or {}).get("publishAt"))
            publication.status = "scheduled" if remote_at else "held"
            publication.scheduled_at = remote_at
            publication.upload_state = {**(publication.upload_state or {}),
                                        "applied_status": {"privacyStatus": (item.get("status") or {}).get("privacyStatus"),
                                                           "publishAt": (item.get("status") or {}).get("publishAt")}}
    if waits:
        outcome = schedule.sync_youtube(prep.publication_id)
        if outcome.get("state") == "held" and outcome.get("reason") == "early":
            # Uploaded ahead of a held post's time: make it live at the exact minute.
            slot, _target = _wait_for_slot(prep.package_id, cancelled)
            if slot in ("due", "cancelled"):
                outcome = schedule.sync_youtube(prep.publication_id)
        if outcome.get("state") == "cancelled":
            raise PublishError("The schedule was cancelled; the video stays private on YouTube.", code="unscheduled")
        if outcome.get("state") == "published":
            with session_scope() as db:
                publication = db.get(Publication, prep.publication_id)
                return {"platform": "youtube", "video_id": video_id, "url": url, "verification": publication.verification}
        with session_scope() as db:
            publication = db.get(Publication, prep.publication_id)
            package = db.get(OutputPackage, prep.package_id)
            at = publication.scheduled_at or package.scheduled_at
        if outcome.get("state") == "missed":
            raise PublishError(f"Its time ({_when(at)}) passed while publishing was on hold. Pick a new time or publish "
                               "it now.", code="missed")
        return {"platform": "youtube", "video_id": video_id, "url": url, "scheduled_at": at.isoformat() if at else None,
                "youtube_scheduler": outcome.get("state") == "scheduled", "verification": verification}
    remote = (item or {}).get("status") or {}
    wanted = package.privacy or publishing.default_privacy
    if remote.get("privacyStatus") != wanted or remote.get("publishAt"):
        # "Publish now" on a video that waited for its time (or was uploaded private): make it live.
        youtube.update_status(auth, video_id, remote, {"privacyStatus": wanted, "publishAt": None})
        with session_scope() as db:
            google.record_quota(db, "videos.update")
        remote = {**remote, "privacyStatus": wanted}
    verification["privacy"] = remote.get("privacyStatus")
    _finish(prep.publication_id, external_id=video_id, url=url, verification=verification)
    return {"platform": "youtube", "video_id": video_id, "url": url, "verification": verification}


#: How often a post that is ready early re-reads its package while it waits for the minute.
SLOT_POLL_S = 5.0


def _wait_for_slot(package_id: uuid.UUID, cancelled=None) -> tuple[str, datetime | None]:
    """Wait for a prepared post's minute; follows the package if the owner moves or cancels it meanwhile.

    Returns ``("due", time)``, ``("cancelled", None)`` or ``("later", new time)`` (moved more than the
    preparation lead into the future: the job stops and starts again closer to the new time).
    """
    import time

    from . import schedule

    while True:
        with session_scope() as db:
            package = db.get(OutputPackage, package_id)
            status = package.status if package is not None else "missing"
            target = package.scheduled_at if status == "scheduled" else None
        if status == "approved":  # the owner chose "publish now" while it waited
            return "due", utcnow()
        if target is None:
            return "cancelled", None
        left = (target - utcnow()).total_seconds()
        if left <= 0:
            return "due", target
        if left > (schedule.PREP_LEAD + timedelta(minutes=2)).total_seconds():
            return "later", target
        if cancelled and cancelled():
            raise PublishError("Publishing cancelled.", code="cancelled")
        time.sleep(min(SLOT_POLL_S, left))


def confirm_published(publication_id: uuid.UUID, *, item: dict | None = None, live_since: datetime | None = None,
                      now: datetime | None = None) -> None:
    """YouTube reports a waiting video as live: record it as published (used by the schedule logic)."""
    with session_scope() as db:
        publication = db.get(Publication, publication_id)
        verification = dict(publication.verification or {})
        status = (item or {}).get("status") or {}
        verification.update({"privacy": status.get("privacyStatus"), "upload_status": status.get("uploadStatus"),
                             "confirmed_live_at": utcnow().isoformat()})
        if publication.scheduled_at and not live_since:
            live_since = publication.scheduled_at
        external_id = publication.external_id
        url = publication.external_url or f"https://www.youtube.com/shorts/{external_id}"
    now = now or utcnow()
    _finish(publication_id, external_id=external_id, url=url, verification=verification,
            published_at=min(live_since, now) if live_since else now)


# ------------------------------------------------------------------ Instagram
IG_POLL_INTERVAL_S = 10.0


def publish_instagram(prep: Prepared, *, cancelled=None, poll_interval_s: float | None = None) -> dict:
    from . import schedule

    poll_interval_s = IG_POLL_INTERVAL_S if poll_interval_s is None else poll_interval_s
    with session_scope() as db:
        package = db.get(OutputPackage, prep.package_id)
        account = db.get(SocialAccount, prep.account_id)
        publishing = app_settings.get_section(db, "publishing")
        publication = db.get(Publication, prep.publication_id)
        state = dict(publication.upload_state or {})
        if str((account.meta or {}).get("account_type") or "BUSINESS").upper() not in ("BUSINESS", "MEDIA_CREATOR"):
            raise PublishError("Instagram publishing needs a Business or Creator (professional) account.", code="account_type")
        token = instagram.access_token(db, account)
        render = db.get(Render, package.render_id)
        video_asset = db.get(MediaAsset, render.video_asset_id)
        thumb = db.get(MediaAsset, render.thumbnail_asset_id) if render.thumbnail_asset_id else None
        thumb_offset = int(float((thumb.info or {}).get("frame_time", 0)) * 1000) if thumb else None
        public_url = get_storage().public_url(video_asset.storage_key)
        ig_user = account.external_account_id
        designed = covers.for_post(db, package)
        cover_url = get_storage().public_url(db.get(MediaAsset, package.cover_asset_id).storage_key) if designed is not None and public_url and package.cover_asset_id else None
    caption = (package.caption or "")[:2200]
    media_id = state.get("media_id")
    video_path = prep.video_path
    if not media_id and designed is not None and not public_url and (state.get("container_id") is None or state.get("cover_inside")):
        # Instagram fetches a cover only from a public address: the thumbnail travels inside the video instead.
        video_path, cover_s, inside = covers.to_send(prep.package_id, prep.video_path, (thumb_offset or 0) / 1000)
        thumb_offset = int(cover_s * 1000) if inside else thumb_offset
    if not media_id:
        for _attempt in range(2):
            container_id = state.get("container_id")
            if not container_id:
                try:
                    limit = instagram.publishing_limit(token, ig_user)
                    if limit and limit.get("quota_usage", 0) >= (limit.get("config") or {}).get("quota_total", 50):
                        raise PublishError("Instagram's 24-hour publishing limit is reached; it goes out tomorrow.",
                                           code="ig_limit", reschedule_at=utcnow() + timedelta(hours=24))
                except PlatformError as exc:
                    log.warning("Could not read Instagram publishing limit: %s", exc)
                container = instagram.create_reel_container(token, ig_user, caption=caption,
                                                            share_to_feed=publishing.instagram_share_to_feed,
                                                            thumb_offset_ms=thumb_offset, cover_url=cover_url, video_url=public_url)
                container_id = container["id"]
                state = {"container_id": container_id, "upload_uri": container.get("uri"),
                         "method": "video_url" if public_url else "resumable", "cover_inside": video_path != prep.video_path}
                _update(prep.publication_id, status="uploading", upload_state=state)
            if state.get("method") == "resumable" and not state.get("uploaded"):
                instagram.upload_resumable(token, state["upload_uri"], video_path)
                state["uploaded"] = True
                _update(prep.publication_id, upload_state=state)
            try:
                instagram.wait_for_container(token, container_id, interval_s=poll_interval_s, cancelled=cancelled)
                break
            except PlatformError as exc:
                if exc.reason != "EXPIRED" or _attempt:
                    raise
                state = {}  # prepared for an earlier time and expired (24 h): prepare it again
        if prep.publish_at:
            # Ready ahead of time: publish at the exact minute (Instagram's API has no scheduling of its own).
            _update(prep.publication_id, status="ready")
            slot, target = _wait_for_slot(prep.package_id, cancelled)
            if slot == "cancelled":
                _update(prep.publication_id, status="cancelled")
                raise PublishError("The schedule was cancelled before the Reel went out.", code="unscheduled")
            if slot == "later":
                with session_scope() as db:
                    begin = schedule.start_at(db.get(OutputPackage, prep.package_id))
                raise PublishError(f"Moved to {_when(target)}.", code="scheduled", reschedule_at=begin)
            with session_scope() as db:
                if not schedule.publishing_allowed(db, "instagram"):
                    raise PublishError("Publishing was put on hold before the Reel went out; it keeps its time.",
                                       code="on_hold")
        media_id = _publish_reel(prep, token, ig_user, state, caption)
        state["media_id"] = media_id
        _update(prep.publication_id, status="processing", external_id=media_id, upload_state=state)
    info = instagram.media_info(token, media_id)
    if not info.get("permalink"):
        raise PublishError("Instagram has not confirmed the Reel yet.", code="processing", retryable=True)
    verification = {"media_id": media_id, "permalink": info["permalink"], "media_product_type": info.get("media_product_type"),
                    "timestamp": info.get("timestamp"), "thumbnail": "designed" if cover_url or video_path != prep.video_path else "frame"}
    _finish(prep.publication_id, external_id=media_id, url=info["permalink"], verification=verification)
    return {"platform": "instagram", "media_id": media_id, "url": info["permalink"], "verification": verification}


#: How long before a lost "publish" request a post it made may carry as its time (clocks differ a little).
SENT_SLACK = timedelta(minutes=5)


def platform_time(value: str | None) -> datetime | None:
    """A platform's timestamp (``2026-11-18T12:00:00+0000``; UTC when it has no offset)."""
    try:
        parsed = datetime.fromisoformat(value) if value else None
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed is not None and parsed.tzinfo is None else parsed


def _publish_reel(prep: Prepared, token: str, ig_user: str, state: dict, caption: str) -> str:
    """Publish the container, once. When an earlier try's answer was lost the Reel may already be
    live, and publishing again would post it twice: look first (``_sent_reel``)."""
    if state.get("publish_sent_at"):
        found = _sent_reel(token, ig_user, state, caption)
        if found:
            log.info("Instagram: the Reel of publication %s went out on an earlier try (%s)", prep.publication_id, found)
            return found
    state["publish_sent_at"] = utcnow().isoformat()
    _update(prep.publication_id, upload_state=state)
    return instagram.publish_container(token, ig_user, state["container_id"])


def _sent_reel(token: str, ig_user: str, state: dict, caption: str) -> str | None:
    """The Reel an earlier, unanswered publish made, or None when it made none (the container is
    still unpublished, so publishing it now can't make a second one)."""
    if instagram.container_status(token, state["container_id"]).get("status_code") != "PUBLISHED":
        return None
    since = datetime.fromisoformat(state["publish_sent_at"]) - SENT_SLACK
    for item in instagram.recent_media(token, ig_user):
        posted = platform_time(item.get("timestamp"))
        if posted is not None and posted >= since and (item.get("caption") or "").strip() == caption.strip():
            return str(item["id"])
    raise PublishError("Instagram says this Reel went out, but it isn't among the account's latest posts yet; "
                       "CLIPFORGE looks again shortly.", code="unconfirmed", retryable=True)


def _finish(publication_id: uuid.UUID, *, external_id: str, url: str | None, verification: dict,
            published_at: datetime | None = None, collect: bool = True, status: str = "published") -> None:
    """Record what the platform confirmed: ``published``, or ``in_inbox`` for a TikTok draft the
    creator still has to post from the app (``published_at`` is then when it reached the inbox)."""
    from . import schedule

    with session_scope() as db:
        publication = db.get(Publication, publication_id)
        if publication.status == schedule.IN_INBOX and status == "published":
            publication.published_at = None  # the creator posted it now, not when it reached the inbox
        publication.status = status
        publication.external_id = external_id
        publication.external_url = url
        publication.published_at = publication.published_at or published_at or utcnow()
        publication.verification = verification
        publication.last_error = None
        package = db.get(OutputPackage, publication.package_id)
        package.status = status
        clip = db.get(Clip, package.clip_id)
        project = db.get(Project, clip.project_id)
        collect = collect and status == "published"  # nothing to measure in an inbox
        offsets = app_settings.get_section(db, "analytics").collection_offsets_hours if collect else []
        from ..jobs import queue

        for hours in offsets:
            queue.enqueue(db, "analytics.collect", {"publication_id": str(publication.id), "offset_hours": hours},
                          run_after=publication.published_at + timedelta(hours=hours), project_id=project.id,
                          dedupe_key=f"analytics:{publication.id}:{hours}", priority=180, max_attempts=4)
        schedule.refresh_project_status(db, project.id)
        if status == "published":
            log.info("Published %s %s -> %s", publication.platform, package.id, url)
        else:
            log.info("Sent %s %s to the creator's inbox (%s)", publication.platform, package.id, external_id)


def platform_video(path: Path, package_id: uuid.UUID) -> Path:
    """The file to upload: the render itself, or — for a render above 60 fps — a 60 fps copy
    (Instagram and TikTok refuse more; YouTube plays at most 60). The copy lives in the work folder."""
    from ..config import get_settings
    from ..media import ffmpeg_tools

    try:
        return ffmpeg_tools.limit_frame_rate(path, get_settings().work_dir / "publish" / f"{package_id}_60fps.mp4")
    except ffmpeg_tools.MediaError as exc:
        raise PublishError(f"Could not make the 60 fps upload copy: {exc}", code="transcode", retryable=True) from exc


def publish(package_id: uuid.UUID, *, on_progress=None, cancelled=None) -> dict:
    prep = prepare(package_id)
    if prep.duplicate:
        with session_scope() as db:
            publication = db.get(Publication, prep.publication_id)
            package = db.get(OutputPackage, prep.package_id)
            package.status = publication.status  # published, or still in the creator's TikTok inbox
            return {"platform": prep.platform, "duplicate": True, "status": publication.status,
                    "url": publication.external_url, "external_id": publication.external_id}
    prep.video_path = platform_video(prep.video_path, prep.package_id)
    from . import social_publish, zernio_publish

    with session_scope() as db:
        through_zernio = zernio.is_via(db.get(SocialAccount, prep.account_id))
    try:
        if through_zernio:
            return zernio_publish.publish(prep, cancelled=cancelled)
        if prep.platform == "youtube":
            return publish_youtube(prep, on_progress=on_progress, cancelled=cancelled)
        if prep.platform in social_publish.PUBLISHERS:
            return social_publish.PUBLISHERS[prep.platform](prep, cancelled=cancelled)
        if prep.platform in VIA_ONLY:
            raise PublishError(f"{display_name(prep.platform)} has no free connection here. Open the Short and press “Post it myself”, or switch on the paid way under Settings → Publishing.", code="not_connected")
        if prep.platform != "instagram":  # e.g. Pinterest, removed in 0.7.72: never posted anywhere else
            raise PublishError(f"CLIPFORGE no longer publishes to {prep.platform.title()}.", code="unsupported_platform")
        return publish_instagram(prep, cancelled=cancelled)
    except PlatformError as exc:
        _update(prep.publication_id, last_error=str(exc)[:1000])
        if exc.reason == "zernio_reauth":
            raise PublishError(str(exc), code="reauth") from exc
        if through_zernio and exc.reason == "quota":
            raise PublishError(f"{prep.platform.title()} is limiting posts right now; it goes out later.", code="quota",
                               reschedule_at=utcnow() + timedelta(hours=1)) from exc
        if exc.reason in ("quotaExceeded", "dailyLimitExceeded"):
            with session_scope() as db:
                google.mark_quota_exhausted(db)  # YouTube's count wins: nothing more is tried today
            raise PublishError("YouTube API quota exceeded; it uploads after the daily reset.", code="quota",
                               reschedule_at=google.next_quota_reset()) from exc
        if exc.reason == "uploadLimitExceeded":
            # The channel's own upload limit (YouTube counts it over the last 24 hours): try again later.
            raise PublishError("Your YouTube channel reached its upload limit for now; it tries again in a few hours.",
                               code="upload_limit", reschedule_at=utcnow() + UPLOAD_LIMIT_RETRY) from exc
        if exc.reason == "quota" and prep.platform in social_publish.PUBLISHERS:
            raise social_publish.quota_retry(prep.platform, exc) from exc
        if sign_in_refused(exc):
            mark_needs_reconnect(prep.account_id)
            raise PublishError(f"{prep.platform.title()} access expired; reconnect the account.", code="reauth") from exc
        raise PublishError(str(exc), code="platform", retryable=exc.retryable) from exc
