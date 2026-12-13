"""“What happened today”: one page for any day — what was posted, what didn't work and why (in plain
words, with what to do about it and a button for it), the videos added and Shorts made, what is
coming up and what Full automation did. For today it also lists what needs the owner right now
(an account to reconnect, Shorts waiting for an OK, posts that missed their time, publishing
stopped, the worker not running, the disk nearly full).

A day runs from midnight to midnight in the viewer's time zone (the browser's; else the one in
Settings → Publishing). Everything comes from what CLIPFORGE recorded: publications, failed jobs
(kept until their project is deleted), renders and automation runs — nothing is estimated.
"""

from __future__ import annotations

import shutil
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.base import utcnow
from ..db.models import (
    AutomationPick,
    AutomationRun,
    Clip,
    Job,
    MetricSnapshot,
    OutputPackage,
    Project,
    Publication,
    Render,
    SocialAccount,
    WorkerHeartbeat,
)
from ..ingestion.urls import display_name
from ..jobs import queue
from ..security.redact import scrub

ACCOUNTS = "/settings#connections"
#: Render states that mean a Short was made (it may have been re-made or cleaned up since).
RENDERED = ("done", "superseded", "expired")
#: Background housekeeping (never reported as "didn't work": it retries by itself or is reported elsewhere).
ROUTINE_PREFIXES = ("maintenance.", "analytics.", "learning.", "folders.", "memory.", "account.test",
                    "tools.check_updates")
JOB_NAMES = {"workflow.video": "Making Shorts", "workflow.publish": "Posting", "media.render": "Re-making a Short",
             "batch.ingest_file": "Taking in a video from a watched folder", "ai.pull_model": "Downloading an AI model",
             "live.process": "Clipping a live stream", "tools.update_downloader": "Updating the downloader"}
LOW_DISK_BYTES = 2 * 1024**3


@dataclass(frozen=True)
class Fix:
    """What to do about a failure, in plain words; ``href`` "project" means the video's own page."""

    what: str
    label: str | None = None
    href: str | None = None
    #: "Retry" (re-run the job) makes sense, after the fix.
    retry: bool = False


TRY_AGAIN = Fix("Press Retry. If it fails again, download an error report (Settings → Your data) to get help.",
                retry=True)

#: A post that didn't go out (the codes of publishing/service.py and social_publish.py).
POST_FIXES: dict[str, Fix] = {
    "reauth": Fix("Reconnect the account in Settings → Accounts, then press Retry.", "Reconnect", ACCOUNTS, True),
    "not_connected": Fix("Connect the account in Settings → Accounts, then press Retry.", "Open Accounts", ACCOUNTS,
                         True),
    "blocked": Fix("Publishing is stopped (emergency stop, or this platform is switched off). Clear it on the "
                   "Dashboard, then press Retry.", "Open Dashboard", "/dashboard", True),
    "missed": Fix("Pick a new time, or publish it now.", "Open Schedule", "/schedule"),
    "render_expired": Fix("Open the video, re-make the clip (Adjust), then publish it again.", "Open the video", "project"),
    "qc_failed": Fix("Open the video to see which check failed. Adjust or re-make the clip, then publish it again.",
                     "Open the video", "project"),
    "captions_required": Fix("Turn captions on for this clip, re-make it, then publish it again.", "Open the video",
                             "project"),
    "youtube_rejected": Fix("YouTube refused the video. YouTube Studio shows why (for example a copyright claim)."),
    "account_type": Fix("Switch the Instagram account to Business or Creator in the Instagram app, reconnect it, then "
                        "press Retry.", "Open Accounts", ACCOUNTS, True),
    "too_long": Fix("Make the clip shorter (Adjust in My Videos), then publish it again.", "Open the video", "project"),
    "tiktok_privacy": Fix("Pick a privacy this TikTok account allows in Settings → Publishing, then press Retry.",
                          "Open Publishing settings", "/settings#publishing", True),
    "no_board": Fix("Pick a Pinterest board in Settings → Accounts, then press Retry.", "Open Accounts", ACCOUNTS, True),
    "missing": Fix("The clip was deleted, so there is nothing to post."),
    "platform": Fix("The platform said no (the reason is above). Press Retry later. If it keeps failing, press "
                    "Test on the account in Settings → Accounts.", "Open Accounts", ACCOUNTS, True),
}

#: A video that couldn't be made into Shorts (the steps of handlers/video_workflow.py).
VIDEO_FIXES: dict[str, Fix] = {
    "acquire": Fix("Check that the link opens in your browser and the video is public. If links that worked before "
                   "fail now, update the downloader (Settings → Sources). Or download the video and attach the file "
                   "in Brain Chat.", "Open Brain Chat", "/", True),
    "prepare": Fix("The video file couldn't be used (the reason is above). Try another copy of the video, or one with "
                   "sound.", "Open Brain Chat", "/"),
    "transcribe": Fix("Press Retry. If no speech model is installed yet, CLIPFORGE downloads it then (this needs "
                      "the internet).", retry=True),
    "no_highlights": Fix("CLIPFORGE picks moments from what people say. Try a longer video with more talking, or ask "
                         "for fewer Shorts.", "Open Brain Chat", "/"),
    "render": TRY_AGAIN,
    "live": Fix("Check that the stream is still live and public, then start it again in Brain Chat.", "Open Brain Chat",
                "/"),
}

SOURCES = "/settings#sources"
#: The yt-dlp updater (handlers/tools_jobs.py: "update_" + services/updates.py's codes).
TOOL_FIXES: dict[str, Fix] = {
    "update_offline": Fix("Check that this PC is online, then press Update the downloader again.", "Open Sources",
                          SOURCES),
    "update_verify": Fix("The file from PyPI didn't match its published checksum, so it wasn't used. Try again "
                         "later.", "Open Sources", SOURCES),
    "update_unpack": Fix("The file from PyPI wasn't a normal yt-dlp package, so it wasn't used. Try again later.",
                         "Open Sources", SOURCES),
    "update_import": Fix("This yt-dlp doesn't start on this PC, so CLIPFORGE keeps the one it has. Try again when "
                         "the next yt-dlp is out.", "Open Sources", SOURCES),
    "update_python": Fix("This yt-dlp needs a newer CLIPFORGE: install the newest CLIPFORGE (Settings → Advanced "
                         "shows it).", "Open Advanced", "/settings#advanced"),
}
MODEL_FIX = Fix("Check that Ollama is open and this PC is online, then press Download again in AI Connections.",
                "Open AI Connections", "/connections")


def fix_for_job(job: Job) -> dict[str, Any] | None:
    """What to do about a failed job, for its card's *What to do* (the same advice as this report)."""
    if job.status != "failed":
        return None
    code = str((job.error or {}).get("code") or "failed")
    if job.type == "workflow.video":
        fix = VIDEO_FIXES.get(code, TRY_AGAIN)
    elif job.type == "workflow.publish":
        fix = POST_FIXES.get(code, TRY_AGAIN)
    elif job.type == "tools.update_downloader":
        fix = TOOL_FIXES.get(code)
    elif job.type == "ai.pull_model":
        fix = MODEL_FIX
    else:
        return None
    return _fix(fix, job.project_id) if fix is not None else None


# ------------------------------------------------------------------ days
def zone_for(db: Session, tz: str | None) -> ZoneInfo:
    """The viewer's time zone (an IANA name from the browser), else the one in Settings → Publishing."""
    from ..publishing import schedule

    for name in (tz, None):
        try:
            return ZoneInfo(name) if name else schedule.zone(db)
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            continue
    return ZoneInfo("UTC")


def bounds(day: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    """Midnight to midnight of ``day`` in ``zone``, in UTC (a day with a clock change is 23 or 25 hours)."""
    following = day + timedelta(days=1)
    start = datetime(day.year, day.month, day.day, tzinfo=zone)
    end = datetime(following.year, following.month, following.day, tzinfo=zone)
    return start.astimezone(UTC), end.astimezone(UTC)


def day_label(day: date, today: date) -> str:
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return f"{day:%A} {day.day} {day:%B}" + (f" {day.year}" if day.year != today.year else "")


def _plural(n: int, word: str, plural: str | None = None) -> str:
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def cut(text: str, limit: int) -> str:
    """At most `limit` characters, ending on a whole word with "…" when it had to be shortened."""
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    head = text[:limit - 1]
    space = head.rfind(" ")
    if space > limit // 2:
        head = head[:space]
    return head.rstrip(" ,;:(-") + "…"


def sentence(text: str) -> str:
    """`text` ending like a sentence (a full stop unless it already ends in one, "…", "!" or "?")."""
    return text if text.endswith((".", "…", "!", "?")) else f"{text}."


def _href(fix: Fix, project_id: uuid.UUID | None) -> str | None:
    if fix.href == "project":
        return f"/videos/{project_id}" if project_id else "/videos"
    return fix.href


def _fix(fix: Fix, project_id: uuid.UUID | None) -> dict[str, Any]:
    href = _href(fix, project_id)
    return {"what": fix.what, "action": {"label": fix.label, "href": href} if fix.label and href else None}


# ------------------------------------------------------------------ sections
def _views(db: Session, publication_id: uuid.UUID) -> float | None:
    snap = db.execute(select(MetricSnapshot).where(MetricSnapshot.publication_id == publication_id)
                      .order_by(MetricSnapshot.collected_at.desc()).limit(1)).scalars().first()
    value = (snap.metrics or {}).get("views") if snap is not None else None
    return float(value) if isinstance(value, int | float) else None


def _posted(db: Session, start: datetime, end: datetime) -> list[dict[str, Any]]:
    rows = db.execute(select(Publication, OutputPackage, Clip)
                      .join(OutputPackage, OutputPackage.id == Publication.package_id)
                      .join(Clip, Clip.id == OutputPackage.clip_id)
                      .where(Publication.status.in_(("published", "in_inbox")), Publication.published_at >= start,
                             Publication.published_at < end)
                      .order_by(Publication.published_at)).all()
    items = []
    for publication, package, clip in rows:
        account = db.get(SocialAccount, publication.account_id) if publication.account_id else None
        note = tag = None
        if publication.status == "in_inbox":  # sent, but the creator still posts it from the TikTok app
            note, tag = "In your TikTok inbox: open TikTok to finish posting.", "draft in your TikTok inbox"
        elif publication.platform == "youtube" and package.privacy == "private":
            note, tag = "Private: only you can see it. Change new posts in Settings → Publishing.", "private"
        elif publication.platform == "youtube" and package.privacy == "unlisted":
            note, tag = "Unlisted: only people with the link can see it.", "unlisted"
        items.append({"title": package.title or clip.title or "Untitled", "status": publication.status,
                      "platform": publication.platform,
                      "platform_name": display_name(publication.platform),
                      "account": (account.display_name or None) if account else None,
                      "url": publication.external_url, "at": publication.published_at, "note": note, "tag": tag,
                      "views": _views(db, publication.id), "project_id": str(clip.project_id)})
    return items


def _failed(db: Session, start: datetime, end: datetime) -> list[dict[str, Any]]:
    jobs = db.execute(select(Job).where(Job.status == "failed", Job.finished_at >= start, Job.finished_at < end,
                                        or_(Job.type == "workflow.publish", Job.parent_id.is_(None)))
                      .order_by(Job.finished_at.desc())).scalars().all()
    items: list[dict[str, Any]] = []
    seen_packages: dict[str, dict[str, Any]] = {}
    seen_videos: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for job in jobs:
        if job.type.startswith(ROUTINE_PREFIXES):
            continue
        error = job.error or {}
        code = str(error.get("code") or "failed")
        why = sentence(cut(scrub(error.get("message")) or job.status_label or "It failed.", 400))
        if job.type == "workflow.publish":
            package_id = str((job.payload or {}).get("package_id") or "")
            if package_id in seen_packages:  # the same post failed more than once today: show the latest
                seen_packages[package_id]["times"] += 1
                continue
            package = db.get(OutputPackage, uuid.UUID(package_id)) if package_id else None
            clip = db.get(Clip, package.clip_id) if package is not None else None
            project_id = clip.project_id if clip is not None else job.project_id
            fix = POST_FIXES.get(code, TRY_AGAIN)
            # Fixed since: it went out (or is on its way) after all.
            resolved = package is None or package.status in ("published", "in_inbox", "scheduled", "approved") \
                or bool(_active_publish(db, package_id))
            item = {"kind": "post", "title": (package.title if package else None) or (clip.title if clip else None)
                    or "A post", "platform": package.platform if package else None,
                    "platform_name": display_name(package.platform) if package else None, "at": job.finished_at,
                    "why": why, "code": code, "fix": _fix(fix, project_id), "times": 1, "resolved": resolved,
                    "retry_job_id": str(job.id) if fix.retry and not resolved and package is not None else None,
                    "project_id": str(project_id) if project_id else None}
            seen_packages[package_id] = item
            items.append(item)
            continue
        project = db.get(Project, job.project_id) if job.project_id else None
        fix = VIDEO_FIXES.get(code, TRY_AGAIN) if job.type == "workflow.video" else TRY_AGAIN
        resolved = project is not None and project.status not in ("failed", "cancelled")
        name = JOB_NAMES.get(job.type, "A background task")
        kind = "video" if job.type == "workflow.video" else "other"
        title = project.title if project is not None else name
        # The same video failing the same way again (tried more than once): one line, the latest attempt.
        key = (kind, title, code, why)
        if key in seen_videos:
            latest = seen_videos[key]
            latest["times"] += 1
            if resolved:  # an earlier attempt worked after all
                latest.update(resolved=True, retry_job_id=None)
            continue
        item = {"kind": kind, "title": title, "platform": None, "platform_name": None,
                "at": job.finished_at, "why": why, "code": code, "fix": _fix(fix, job.project_id),
                "times": 1, "resolved": resolved, "task": name,
                "retry_job_id": str(job.id) if fix.retry and not resolved else None,
                "project_id": str(job.project_id) if job.project_id else None}
        seen_videos[key] = item
        items.append(item)
    items.sort(key=lambda i: i["at"])
    return items


def _active_publish(db: Session, package_id: str) -> Job | None:
    return db.execute(select(Job).where(Job.type == "workflow.publish", Job.status.in_(queue.ACTIVE),
                                        Job.payload["package_id"].astext == package_id).limit(1)).scalars().first()


def _videos(db: Session, start: datetime, end: datetime) -> list[dict[str, Any]]:
    """Videos added on the day and the Shorts made from each (a re-made Short counts once)."""
    made = {row[0]: (row[1], row[2]) for row in db.execute(
        select(Clip.project_id, func.count(func.distinct(Render.clip_id)), func.max(Render.updated_at))
        .join(Clip, Clip.id == Render.clip_id)
        .where(Render.status.in_(RENDERED), Render.created_at >= start, Render.created_at < end)
        .group_by(Clip.project_id)).all()}
    added = {p.id: p for p in db.execute(select(Project).where(Project.created_at >= start, Project.created_at < end))
             .scalars()}
    items = []
    for project_id in set(made) | set(added):
        project = added.get(project_id) or db.get(Project, project_id)
        if project is None:
            continue
        shorts, last = made.get(project_id, (0, None))
        items.append({"project_id": str(project.id), "title": project.title, "added": project_id in added,
                      "shorts": int(shorts), "status": project.status, "status_label": project.status_label,
                      "at": last or project.created_at})
    items.sort(key=lambda i: i["at"])
    return items


def _upcoming(db: Session, now: datetime) -> list[dict[str, Any]]:
    rows = db.execute(select(OutputPackage, Clip).join(Clip, Clip.id == OutputPackage.clip_id)
                      .where(OutputPackage.status == "scheduled", OutputPackage.scheduled_at >= now,
                             OutputPackage.scheduled_at < now + timedelta(hours=24))
                      .order_by(OutputPackage.scheduled_at).limit(10)).all()
    return [{"title": package.title or clip.title or "Untitled", "platform": package.platform,
             "platform_name": display_name(package.platform), "at": package.scheduled_at,
             "project_id": str(clip.project_id)} for package, clip in rows]


RIGHTS = {"owned": "your own video", "cc_by": "Creative Commons (credited)", "permission": "creator allows clipping"}


def _automation(db: Session, start: datetime, end: datetime) -> dict[str, Any]:
    from . import app_settings

    enabled = app_settings.get_section(db, "automation").enabled
    runs = db.execute(select(AutomationRun).where(AutomationRun.started_at >= start, AutomationRun.started_at < end)
                      .order_by(AutomationRun.started_at)).scalars().all()
    picks = db.execute(select(AutomationPick).where(AutomationPick.run_id.in_([r.id for r in runs]))
                       .order_by(AutomationPick.created_at)).scalars().all() if runs else []
    notes: list[str] = []
    for run in runs:
        for note in (run.summary or {}).get("notes") or []:
            if isinstance(note, str) and note not in notes:
                notes.append(note)
    picked = []
    for pick in picks:
        project = db.get(Project, pick.project_id) if pick.project_id else None
        picked.append({"title": project.title if project else pick.source_key, "topic": pick.topic,
                       "rights": RIGHTS.get(pick.rights, "another creator's video (waits for your OK)"),
                       "project_id": str(pick.project_id) if pick.project_id else None})
    return {"enabled": enabled, "runs": len(runs), "picked": picked, "notes": notes[:6],
            "failed": [{"at": r.started_at, "why": sentence(cut(scrub(r.error) or "It failed.", 300))}
                       for r in runs if r.status == "failed"]}


def _needs_you(db: Session, now: datetime) -> list[dict[str, Any]]:
    """What needs the owner right now, most urgent first."""
    from . import app_settings, control

    items: list[dict[str, Any]] = []
    controls = app_settings.get_section(db, "control")
    if controls.emergency_stop:
        items.append({"kind": "stopped", "title": "Emergency stop is on",
                      "detail": "Nothing is made or posted until you clear it.",
                      "action": {"label": "Open Dashboard", "href": "/dashboard"}})
    elif controls.paused:
        items.append({"kind": "paused", "title": "Automation is paused", "detail": "New work waits until you resume it.",
                      "action": {"label": "Open Dashboard", "href": "/dashboard"}})
    held = [p for p in app_settings.get_section(db, "publishing").platforms
            if control.integration_disabled_by_owner(db, f"publish:{p}")]
    if held and not controls.emergency_stop:
        items.append({"kind": "on_hold", "title": "Publishing is on hold for " + ", ".join(display_name(p) for p in held),
                      "detail": "Posts keep their times and go out when you resume publishing.",
                      "action": {"label": "Open Automation & safety", "href": "/settings#automation"}})
    since = now - timedelta(seconds=90)
    if db.execute(select(WorkerHeartbeat.worker_id).where(WorkerHeartbeat.seen_at >= since).limit(1)).first() is None:
        detail = ("Nothing is made or posted. Close CLIPFORGE (Start menu → Stop CLIPFORGE) and open it again."
                  if get_settings().local_mode else "Nothing is made or posted. Check that the worker is running.")
        items.append({"kind": "worker", "title": "CLIPFORGE's worker is not running", "detail": detail, "action": None})
    for account in db.execute(select(SocialAccount).where(SocialAccount.status == "reauth_required")
                              .order_by(SocialAccount.connected_at)).scalars():
        name = f" ({account.display_name})" if account.display_name and account.display_name != account.platform else ""
        items.append({"kind": "reconnect", "title": f"Reconnect {display_name(account.platform)}{name}",
                      "detail": "The platform stopped accepting CLIPFORGE's sign-in, so nothing is posted to this "
                                "account until you reconnect it.",
                      "action": {"label": "Reconnect", "href": ACCOUNTS}})
    missed = db.execute(select(func.count()).select_from(OutputPackage).where(OutputPackage.status == "missed")).scalar_one()
    if missed:
        items.append({"kind": "missed", "title": f"{_plural(missed, 'post')} missed {'its' if missed == 1 else 'their'} time",
                      "detail": "Pick a new time, or publish now.", "action": {"label": "Open Schedule", "href": "/schedule"}})
    waiting = db.execute(select(Job).where(Job.type == "workflow.video", Job.status == "waiting")
                         .order_by(Job.created_at).limit(20)).scalars().all()
    for job in [j for j in waiting if ((j.checkpoint or {}).get("waiting") or {}).get("type") == "approval"][:5]:
        project = db.get(Project, job.project_id) if job.project_id else None
        count = len(((job.checkpoint or {}).get("waiting") or {}).get("packages") or [])
        items.append({"kind": "approval", "title": "Shorts waiting for your OK" + (f": “{project.title[:60]}”" if project else ""),
                      "detail": (f"{_plural(count, 'Short')} to review. " if count else "")
                                + "Pick the ones you like and press Approve.",
                      "action": {"label": "Review", "href": f"/videos/{job.project_id}" if job.project_id else "/videos"}})
    try:
        free = shutil.disk_usage(get_settings().data_dir).free
    except OSError:
        free = None
    if free is not None and free < LOW_DISK_BYTES:
        items.append({"kind": "disk", "title": f"The disk is nearly full ({free / 1024**3:.1f} GB free)",
                      "detail": "Making Shorts needs space. Delete videos you don't need, or keep source videos for "
                                "fewer days in Settings → Your data.",
                      "action": {"label": "Open Your data", "href": "/settings#data"}})
    return items


# ------------------------------------------------------------------ the report
def headline(summary: dict[str, int], is_today: bool) -> str:
    parts = []
    if summary["posted"]:
        parts.append(_plural(summary["posted"], "Short") + " posted")
    if summary.get("in_inbox"):
        parts.append(_plural(summary["in_inbox"], "draft") + " sent to your TikTok inbox")
    if summary["failed_posts"]:
        parts.append(_plural(summary["failed_posts"], "post") + " failed")
    if summary["shorts_made"]:
        parts.append(_plural(summary["shorts_made"], "Short") + " made")
    if summary["failed_videos"]:
        parts.append(_plural(summary["failed_videos"], "video") + " could not be made")
    if summary.get("videos_in_progress") and not summary["shorts_made"]:
        parts.append(_plural(summary["videos_in_progress"], "video") + " added")
    if not parts:
        return "Nothing has happened yet today." if is_today else "Nothing happened on this day."
    text = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return text[0].upper() + text[1:] + "."


def build(db: Session, *, day: date | None = None, zone: ZoneInfo, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    today = now.astimezone(zone).date()
    day = day or today
    if day > today:
        raise ValueError("That day hasn't happened yet.")
    start, end = bounds(day, zone)
    is_today = day == today
    posted = _posted(db, start, end)
    failed = _failed(db, start, end)
    videos = _videos(db, start, end)
    needs_you = _needs_you(db, now) if is_today else []
    views = [p["views"] for p in posted if p["views"] is not None]
    summary = {
        "posted": sum(1 for p in posted if p["status"] == "published"),
        "in_inbox": sum(1 for p in posted if p["status"] == "in_inbox"),  # the creator still posts these
        "failed_posts": sum(1 for f in failed if f["kind"] == "post" and not f["resolved"]),
        "failed_videos": sum(1 for f in failed if f["kind"] == "video" and not f["resolved"]),
        "failed": sum(1 for f in failed if not f["resolved"]),
        "shorts_made": sum(v["shorts"] for v in videos),
        "videos_added": sum(1 for v in videos if v["added"]),
        # added, no Shorts yet and not failed: still being made (or waiting for something)
        "videos_in_progress": sum(1 for v in videos if v["added"] and not v["shorts"]
                                  and v["status"] not in ("failed", "cancelled")),
        "needs_you": len(needs_you),
        "views": int(sum(views)) if views else None,
    }
    return {"date": day.isoformat(), "label": day_label(day, today), "timezone": zone.key, "is_today": is_today,
            "start": start, "end": end, "headline": headline(summary, is_today), "summary": summary,
            "needs_you": needs_you, "posted": posted, "failed": failed, "videos": videos,
            "upcoming": _upcoming(db, now) if is_today else [], "automation": _automation(db, start, end)}
