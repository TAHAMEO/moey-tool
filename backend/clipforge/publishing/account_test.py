"""Test a connected account before trusting it with real posts (Settings → Accounts → "Test").

Two kinds of test, both in plain words, step by step:

* **Quick check** — reads the account only: the sign-in still works and the platform still lets
  CLIPFORGE post for it. Nothing is uploaded. Costs 1 YouTube quota unit.
* **Test upload** — sends one short test video (6 seconds of a test picture) the same way a Short is
  sent, but it is never posted where anyone else can see it:

  - YouTube: uploaded as **private**, checked, then deleted again (one of the day's 100 uploads and
    about 50 quota units — refused when none are left).
  - Instagram: uploaded and processed in a Reel container that is never published (Instagram
    discards it after 24 hours).
  - Facebook: uploaded to a Reel that is never finished, so it is never posted; then deleted.
  - TikTok: sent to the account's TikTok inbox as a draft — only its owner sees it there (delete it in
    the app). TikTok has no way to upload without that.

The result says what worked, what failed and what to do about it; nothing here changes a post.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from ..db.base import session_scope
from ..db.models import SocialAccount
from ..platforms import facebook, google, instagram, tiktok, youtube, zernio
from ..platforms.http import PlatformError, sign_in_refused
from ..platforms.names import PUBLISH, VIA_ONLY

log = logging.getLogger(__name__)

PLATFORMS = PUBLISH
TEST_SECONDS = 6
CAPTION = "CLIPFORGE test upload: checking the connection. It is not posted."
#: YouTube quota a test upload spends besides the upload itself: one status check and the delete.
YOUTUBE_TEST_COST = google.QUOTA_COST["videos.list"] + google.QUOTA_COST["videos.delete"]
POLL_S = 5.0  # how often processing is checked (tests make it shorter)

#: What "Test upload" does on each platform (shown before the owner starts it).
UPLOAD_EXPLAINED = {
    "youtube": (f"Uploads a {TEST_SECONDS}-second test video as private, checks it arrived, then deletes it. Uses "
                f"one of the day's 100 YouTube uploads and about {YOUTUBE_TEST_COST:,} of its 10,000 quota units."),
    "instagram": f"Uploads a {TEST_SECONDS}-second test video to Instagram and lets it process, but never publishes it.",
    "facebook": f"Uploads a {TEST_SECONDS}-second test video to your Page as a Reel that is never finished, so it is "
                "never posted, then deletes it.",
    "tiktok": f"Sends a {TEST_SECONDS}-second test video to your TikTok inbox as a draft. Only you see it there; "
              "delete it in the TikTok app afterwards.",
    **{p: f"Sends a {TEST_SECONDS}-second test video to Zernio and asks for the platform's rules. Nothing is posted." for p in VIA_ONLY},
}


class _Steps:
    """The test's steps, as the owner reads them."""

    def __init__(self, on_step: Callable[[str], None] | None) -> None:
        self.items: list[dict] = []
        self.on_step = on_step

    def ok(self, label: str, detail: str = "") -> None:
        self.items.append({"label": label, "ok": True, "detail": detail})
        if self.on_step:
            self.on_step(label)

    def failed(self, label: str, detail: str) -> None:
        self.items.append({"label": label, "ok": False, "detail": detail})


class _Stop(Exception):
    """A test step failed: the message is what the owner should know (and do)."""

    def __init__(self, step: str, message: str, *, reconnect: bool = False) -> None:
        super().__init__(message)
        self.step, self.reconnect = step, reconnect


def explain(exc: PlatformError) -> tuple[str, bool]:
    """A platform error in plain words, and whether reconnecting the account is the fix."""
    reason = str(exc.reason or "")
    text = str(exc)
    if sign_in_refused(exc) or "reconnect" in text.lower() or "invalid_grant" in text:
        return "The sign-in no longer works. Reconnect the account (Settings → Accounts).", True
    if reason == "uploadLimitExceeded":
        return ("YouTube's own daily upload limit for this channel is reached (it is not a problem with the "
                "connection). Try again tomorrow."), False
    if reason in ("quotaExceeded", "dailyLimitExceeded", "quota", "4", "17", "32", "613") or "spam" in reason \
            or "too many" in text.lower():
        return f"{exc.platform.title()} is limiting requests right now. Try again later. ({text[:200]})", False
    if reason in ("insufficientPermissions", "permission", "forbidden", "scope_not_authorized") or exc.status == 403:
        return (f"{exc.platform.title()} refused: this connection is missing a permission CLIPFORGE needs. "
                f"Reconnect the account and allow everything it asks for. ({text[:200]})"), True
    if exc.retryable:
        return f"{exc.platform.title()} could not be reached or answered with an error; try again in a minute. ({text[:200]})", False
    return text[:300], False


def make_test_video(folder: Path) -> Path:
    """A small vertical MP4 like a Short (1080x1920, 30 fps, H.264/AAC) showing a test picture."""
    from ..media import ffmpeg_tools

    out = folder / "clipforge-test-upload.mp4"
    ffmpeg_tools.run(["-f", "lavfi", "-i", f"testsrc2=size=1080x1920:rate=30:duration={TEST_SECONDS}",
                      "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={TEST_SECONDS}",
                      "-af", "volume=0.08", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
                      "-profile:v", "high", "-g", "60", "-c:a", "aac", "-b:a", "96k", "-ac", "2", "-shortest",
                      "-movflags", "+faststart", str(out)], duration_s=TEST_SECONDS)
    return out


def _account(account_id: uuid.UUID) -> tuple[str, str, dict, str]:
    with session_scope() as db:
        account = db.get(SocialAccount, account_id)
        if account is None:
            raise _Stop("Find the account", "This account is not connected any more.")
        return account.platform, account.external_account_id, dict(account.meta or {}), account.display_name or ""


def _token(account_id: uuid.UUID, platform: str) -> str:
    """A working access token (refreshed if needed); a lost sign-in marks the account for reconnecting."""
    client = {"youtube": google, "instagram": instagram, "facebook": facebook, "tiktok": tiktok}[platform]
    error: PlatformError | None = None
    with session_scope() as db:  # committed even when the token is refused (the account shows "reconnect")
        account = db.get(SocialAccount, account_id)
        try:
            return client.access_token(db, account)
        except PlatformError as exc:
            error = exc
        except Exception as exc:  # noqa: BLE001 - e.g. the stored tokens can't be read
            error = PlatformError(platform, f"The stored sign-in could not be read ({exc}). Reconnect the account.",
                                  reason="reauth")
    message, _ = explain(error)
    raise _Stop("Sign in", message, reconnect=True)


def _mark_connected(account_id: uuid.UUID) -> None:
    with session_scope() as db:
        account = db.get(SocialAccount, account_id)
        if account is not None and account.status == "reauth_required":
            account.status = "connected"


# ------------------------------------------------------------------ quick check
def _check(platform: str, token: str, external_id: str, meta: dict, steps: _Steps) -> None:
    if platform == "youtube":
        with session_scope() as db:
            google.record_quota(db, "channels.list")
            left, uploads = google.quota_remaining(db), google.calls_left(db, "videos.insert")
        channel = youtube.my_channel(youtube.Auth(access_token=token))
        if not channel:
            raise _Stop("Read the channel", "This Google account has no YouTube channel. Create one on YouTube first.")
        steps.ok("Read the channel", (channel.get("snippet") or {}).get("title") or channel.get("id", ""))
        steps.ok("YouTube quota left today", f"{uploads:,} uploads and {max(0, left):,} units (one Short uses one upload and about "
                 f"{google.UPLOAD_COST:,} units)")
    elif platform == "instagram":
        info = instagram.me(token)
        kind = info.get("account_type") or meta.get("account_type")
        kind = str(kind).upper() if kind else None
        steps.ok("Read the account", "@" + str(info.get("username") or meta.get("username") or external_id))
        if kind not in (None, "BUSINESS", "MEDIA_CREATOR"):
            raise _Stop("Account type", "Instagram only lets apps post for Business or Creator (professional) "
                        "accounts. Switch the account to professional in the Instagram app (it's free).")
        try:
            limit = instagram.publishing_limit(token, external_id)
            total = (limit.get("config") or {}).get("quota_total", 50)
            steps.ok("Posting limit", f"{limit.get('quota_usage', 0)} of {total} posts used in the last 24 hours")
        except PlatformError as exc:
            steps.ok("Posting limit", f"not readable right now ({str(exc)[:120]})")
    elif platform == "facebook":
        page = facebook.page_info(token, external_id)
        steps.ok("Read the Page", page.get("name") or external_id)
    elif platform == "tiktok":
        info = tiktok.creator_info(token)
        options = [o.replace("_", " ").lower() for o in info.get("privacy_level_options") or []]
        steps.ok("Read the account", "@" + str(info.get("creator_username") or meta.get("username") or external_id))
        detail = f"videos up to {info['max_video_post_duration_sec']} s" if info.get("max_video_post_duration_sec") else ""
        if options:
            detail += ("; " if detail else "") + "who can see posts: " + ", ".join(options)
        steps.ok("Posting allowed", detail)


# ------------------------------------------------------------------ test upload
def _upload(account_id: uuid.UUID, platform: str, token: str, external_id: str, path: Path, steps: _Steps,
            cancelled) -> dict:
    if platform == "youtube":
        return _upload_youtube(token, path, steps, cancelled)
    if platform == "instagram":
        container = instagram.create_reel_container(token, external_id, caption=CAPTION, share_to_feed=False)
        instagram.upload_resumable(token, container["uri"], path)
        steps.ok("Upload the test video", f"{path.stat().st_size / 1e6:.1f} MB")
        instagram.wait_for_container(token, container["id"], interval_s=POLL_S, cancelled=cancelled)
        steps.ok("Instagram processed it", "ready to publish — and left unpublished (it expires by itself)")
        return {"left_behind": None}
    if platform == "facebook":
        started = facebook.start_reel(token, external_id)
        facebook.upload_reel(token, started["video_id"], path, upload_url=started.get("upload_url"))
        steps.ok("Upload the test video", f"{path.stat().st_size / 1e6:.1f} MB to the Page; never finished, so never posted")
        removed = False
        try:
            removed = facebook.delete_video(token, started["video_id"])
        except PlatformError as exc:
            log.info("Could not delete the Facebook test upload: %s", exc)
        steps.ok("Clean up", "deleted" if removed else "Facebook keeps the unfinished upload hidden; it was never posted")
        return {"left_behind": None}
    if platform == "tiktok":
        init = tiktok.init_upload(token, path.stat().st_size, mode="draft")
        tiktok.upload(init["upload_url"], path, chunk_size=init["chunk_size"], chunks=init["chunks"], cancelled=cancelled)
        steps.ok("Upload the test video", f"{path.stat().st_size / 1e6:.1f} MB")
        tiktok.wait(token, init["publish_id"], mode="draft", interval_s=POLL_S, cancelled=cancelled)
        steps.ok("TikTok received it", "it is in your TikTok inbox as a draft (only you see it)")
        return {"left_behind": "A draft is waiting in your TikTok inbox: open TikTok and delete it."}
    raise _Stop("Test upload", f"{platform} can't be tested.")


def _upload_youtube(token: str, path: Path, steps: _Steps, cancelled) -> dict:
    with session_scope() as db:
        left, uploads = google.quota_remaining(db), google.calls_left(db, "videos.insert")
    if left < YOUTUBE_TEST_COST or uploads < 1:
        raise _Stop("YouTube quota", f"Only {uploads:,} uploads and {max(0, left):,} YouTube quota units are left today; a "
                    f"test upload needs one and about {YOUTUBE_TEST_COST:,}. Try again after the daily reset (midnight Pacific time), or use "
                    "Quick check, which needs 1.")
    auth = youtube.Auth(access_token=token)
    session = youtube.start_upload(auth, path.stat().st_size,
                                   {"title": "CLIPFORGE test upload (deleted again)", "description": CAPTION,
                                    "categoryId": "22"},
                                   {"privacyStatus": "private", "selfDeclaredMadeForKids": False})
    with session_scope() as db:
        google.record_quota(db, "videos.insert")
    progress = youtube.upload_chunks(auth, youtube.UploadProgress(session, path.stat().st_size), path, cancelled=cancelled)
    video_id = progress.video_id
    steps.ok("Upload the test video", "as private: nobody else can see it")
    try:  # whatever happens now, the test video is deleted again below
        with session_scope() as db:
            google.record_quota(db, "videos.list")
        item = youtube.video_status(auth, video_id) or {}
        steps.ok("YouTube received it", f"upload status: {(item.get('status') or {}).get('uploadStatus') or 'received'}")
    except PlatformError as exc:
        steps.ok("YouTube received it", f"(its status could not be read: {str(exc)[:120]})")
    try:
        youtube.delete_video(auth, video_id)
        with session_scope() as db:
            google.record_quota(db, "videos.delete")
        steps.ok("Delete it again", "removed from the channel")
        return {"left_behind": None}
    except PlatformError as exc:
        steps.failed("Delete it again", f"YouTube refused ({str(exc)[:160]})")
        return {"left_behind": f"The private test video could not be deleted: delete it in YouTube Studio "
                               f"(https://studio.youtube.com/video/{video_id}/edit)."}


# ------------------------------------------------------------------ entry point
def run(account_id: uuid.UUID, mode: str = "check", *, on_step: Callable[[str], None] | None = None,
        cancelled: Callable[[], bool] | None = None) -> dict:
    """Run a quick check (``mode="check"``) or a test upload (``"upload"``). Never raises for a
    platform problem: the result says what happened, in plain words. The outcome is kept on the
    account (``meta["last_test"]``): Settings shows when it was last tested, and the first-run guide
    ticks "Press Test" once a test passed."""
    result = _run(account_id, mode, on_step=on_step, cancelled=cancelled)
    remember(account_id, result)
    return result


def remember(account_id: uuid.UUID, result: dict) -> None:
    """Keep the latest test's outcome on the account (never fails the test itself)."""
    from ..db.base import utcnow

    try:
        with session_scope() as db:
            account = db.get(SocialAccount, account_id)
            if account is None:
                return
            account.meta = {**(account.meta or {}),  # a new dict: the JSON column doesn't see in-place changes
                            "last_test": {"ok": bool(result.get("ok")), "mode": result.get("mode"),
                                          "at": utcnow().isoformat(), "summary": str(result.get("summary") or "")[:300]}}
    except Exception:  # bookkeeping only: never fail the test itself
        log.warning("Could not save the account test result", exc_info=True)


ZERNIO_EXPLAINED = ("sends a few seconds of test video to Zernio and asks whether it fits the platform's rules. No post is "
                    "made.")


def _zernio(remote: str, platform: str, account_id: uuid.UUID, mode: str, steps: _Steps, cancelled) -> dict:
    """An account connected through Zernio: the sign-in, the account's state there and (for a test upload) the
    video's way to Zernio and the platform's rules for it. No post is made."""
    step = "Sign in"
    folder: Path | None = None
    try:
        found = next((a for a in zernio.sync_accounts() if a["id"] == str(account_id)), None)
        steps.ok("Sign in", "the Zernio sign-in works")
        step = "Read the account"
        if found is None or found["status"] != "connected":
            raise _Stop(step, f"{platform.title()} signed this account out. Connect it again.", reconnect=True)
        steps.ok(step, found["display_name"])
        if mode == "upload":
            step = "Upload the test video"
            folder = Path(tempfile.mkdtemp(prefix="cf-account-test-"))
            path = make_test_video(folder)
            url = zernio.upload(path, "video/mp4", cancelled=cancelled)
            steps.ok(step, f"{path.stat().st_size / 1e6:.1f} MB to Zernio; no post was made")
            step = "Rules of the platform"
            issues = zernio.validate({"content": CAPTION, "mediaItems": [{"type": "video", "url": url}],
                                      "platforms": [{"platform": platform, "accountId": remote}]})
            if issues:
                raise _Stop(step, issues[0])
            steps.ok(step, "a video like this can be posted")
    except PlatformError as exc:
        if exc.reason == "zernio_reauth":
            raise _Stop(step, str(exc), reconnect=True) from exc
        message, reconnect = explain(exc)
        raise _Stop(step, message, reconnect=reconnect) from exc
    finally:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)
    summary = ("Working: CLIPFORGE can post to this account." if mode == "check" else
               "Working: the test video reached Zernio and fits the platform's rules. Nothing was posted.")
    return {"ok": True, "platform": platform, "mode": mode, "steps": steps.items, "reconnect": False, "summary": summary,
            "left_behind": None}


def _run(account_id: uuid.UUID, mode: str, *, on_step: Callable[[str], None] | None,
         cancelled: Callable[[], bool] | None) -> dict:
    steps = _Steps(on_step)
    platform = "account"
    left_behind = None
    folder: Path | None = None
    try:
        platform, external_id, meta, _name = _account(account_id)
        if platform not in PLATFORMS:
            raise _Stop("Test", "Only accounts CLIPFORGE posts to can be tested.")
        if external_id.startswith(zernio.PREFIX):
            return _zernio(external_id.removeprefix(zernio.PREFIX), platform, account_id, mode, steps, cancelled)
        token = _token(account_id, platform)
        steps.ok("Sign in", "the saved sign-in works")
        current = {"youtube": "Read the channel", "facebook": "Read the Page"}.get(platform, "Read the account")
        try:
            _check(platform, token, external_id, meta, steps)
            if mode == "upload":
                current = "Upload the test video"
                folder = Path(tempfile.mkdtemp(prefix="cf-account-test-"))
                path = make_test_video(folder)
                left_behind = _upload(account_id, platform, token, external_id, path, steps, cancelled)["left_behind"]
        except PlatformError as exc:
            message, reconnect = explain(exc)
            if sign_in_refused(exc):  # the account list and the dashboard say "reconnect" too
                from .service import mark_needs_reconnect

                mark_needs_reconnect(account_id)
            raise _Stop(current, message, reconnect=reconnect) from exc
        _mark_connected(account_id)
    except _Stop as stop:
        steps.failed(stop.step, str(stop))
        return {"ok": False, "platform": platform, "mode": mode, "steps": steps.items, "reconnect": stop.reconnect,
                "summary": f"Not working: {stop}", "left_behind": left_behind}
    except Exception as exc:
        log.exception("Account test failed")
        steps.failed("Test", f"Something went wrong on this PC: {str(exc)[:200]}")
        return {"ok": False, "platform": platform, "mode": mode, "steps": steps.items, "reconnect": False,
                "summary": "The test could not finish (see the last step).", "left_behind": left_behind}
    finally:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)
    summary = ("Working: CLIPFORGE can post to this account." if mode == "check" else
               "Working: the test video went through the same way a Short does, and nothing was posted.")
    return {"ok": True, "platform": platform, "mode": mode, "steps": steps.items, "reconnect": False,
            "summary": summary, "left_behind": left_behind}
