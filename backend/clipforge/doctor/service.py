"""Clip Doctor's work: finding stuck Shorts, reading them, making the new version, comparing old and new.

Two kinds of Shorts come here. One that was made in CLIPFORGE is cut again from its full source video, with the same
look. One that was made elsewhere is a finished picture: it is fetched (or handed over as a file), listened to, and
only cut again; nothing is put on top of what is already in it.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import statistics
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import (
    Checkup,
    Clip,
    Job,
    MediaAsset,
    OutputPackage,
    Project,
    Publication,
    Render,
    SocialAccount,
    Source,
)
from ..ingestion.urls import detect
from ..jobs import queue
from ..platforms import google, youtube, zernio
from ..platforms.http import PlatformError
from ..services import app_settings
from ..storage import asset_present
from . import curve as cv
from . import diagnose as dx

log = logging.getLogger(__name__)

#: YouTube takes a while to count: the last days are never complete.
COUNTING_DAYS = 2
COMPARE_DAYS = 7
ENOUGH_DAYS = 3
GRAPHS_PER_LOOK = 30
LONGEST_S = 180.0


class DoctorError(ValueError):
    def __init__(self, message: str, code: str = "invalid", status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


# ------------------------------------------------------------------ finding them
def channels(db: Session) -> list[SocialAccount]:
    return list(db.execute(select(SocialAccount).where(SocialAccount.platform == "youtube", SocialAccount.status == "connected",
                                                       zernio.direct()).order_by(SocialAccount.connected_at)).scalars())


def _auth(db: Session, checkup: Checkup) -> youtube.Auth | None:
    account = db.get(SocialAccount, checkup.account_id) if checkup.account_id else None
    if account is None or account.status != "connected" or zernio.is_via(account):
        return None
    return youtube.Auth(access_token=google.access_token(db, account))


def is_short(item: dict) -> bool:
    """A public video of up to 3 minutes that isn't wider than it is tall (YouTube has no "is a Short" field)."""
    length = youtube.parse_duration((item.get("contentDetails") or {}).get("duration")) or 0
    if not 0 < length <= LONGEST_S or (item.get("status") or {}).get("privacyStatus", "public") != "public":
        return False
    if (item.get("snippet") or {}).get("liveBroadcastContent", "none") not in ("none", None):
        return False
    player = item.get("player") or {}
    wide, tall = (float(player.get(k) or 0) for k in ("embedWidth", "embedHeight"))
    return not (wide and tall and wide > tall * 1.05)


def is_stuck(views: float, usual: float, cfg: app_settings.DoctorSettings) -> bool:
    """Far below what this channel usually gets, or few views in absolute terms (unless that is good for the channel)."""
    return views < cfg.stuck_share * usual or (views < cfg.stuck_views and views <= 1.5 * usual)


def scan(db: Session, *, now: datetime | None = None) -> dict:
    """Looks through the connected channels. Reads only: a list, numbers, and the retention reports of stuck Shorts."""
    cfg = app_settings.get_section(db, "doctor")
    now = now or utcnow()
    out = {"channels": 0, "shorts": 0, "stuck": 0, "new": 0, "graphs": 0, "usual_views": None, "problems": []}
    for account in channels(db):
        try:
            auth = youtube.Auth(access_token=google.access_token(db, account))
            ids, calls = youtube.uploads(auth)
            google.record_quota(db, "channels.list")
            for _ in range(calls):
                google.record_quota(db, "playlistItems.list")
            items = youtube.details(auth, ids)
            for _ in range(0, len(ids), 50):
                google.record_quota(db, "videos.list")
        except PlatformError as exc:
            out["problems"].append(str(exc)[:200])
            continue
        out["channels"] += 1
        old_enough = []
        for item in items:
            posted = _time((item.get("snippet") or {}).get("publishedAt"))
            views = (item.get("statistics") or {}).get("viewCount")
            if is_short(item) and posted and views is not None:
                out["shorts"] += 1
                if posted <= now - timedelta(days=cfg.min_days):
                    old_enough.append((item, posted, float(views)))
        if not old_enough:
            continue
        usual = float(statistics.median(v for _, _, v in old_enough))
        out["usual_views"] = usual
        for item, posted, views in sorted(old_enough, key=lambda x: x[1], reverse=True):
            row = _row(db, "youtube", item["id"])
            if not is_stuck(views, usual, cfg):
                if row is not None:  # it moved by itself since: the numbers say so
                    row.numbers = {**row.numbers, **_numbers(item, usual, now), "stuck": False}
                continue
            out["stuck"] += 1
            if row is None:
                if _is_a_remake(db, item["id"]):
                    continue
                row = Checkup(platform="youtube", external_id=item["id"], state="found")
                db.add(row)
                out["new"] += 1
            snippet = item.get("snippet") or {}
            row.account_id, row.url = account.id, f"https://www.youtube.com/shorts/{item['id']}"
            row.title, row.posted_at = (snippet.get("title") or "")[:300], posted
            row.duration_s = float(youtube.parse_duration(item["contentDetails"]["duration"]) or 0)
            row.numbers = {**(row.numbers or {}), **_numbers(item, usual, now), "stuck": True}
            db.flush()
            if out["graphs"] < GRAPHS_PER_LOOK and _graph_due(row, now):
                out["graphs"] += 1
                _read_graph(auth, row, now)
            if row.state == "found" and row.curve:
                read_home(db, row)
    db.flush()
    return out


def _row(db: Session, platform: str, external_id: str) -> Checkup | None:
    return db.execute(select(Checkup).where(Checkup.platform == platform, Checkup.external_id == external_id)).scalar_one_or_none()


def _is_a_remake(db: Session, video_id: str) -> bool:
    """A new version made here is compared with the old one; it doesn't become a patient itself."""
    clip = db.execute(select(Clip).join(OutputPackage, OutputPackage.clip_id == Clip.id).join(Publication, Publication.package_id == OutputPackage.id)
                      .where(Publication.external_id == video_id)).scalars().first()
    return clip is not None and bool((clip.features or {}).get("doctor"))


def _numbers(item: dict, usual: float, now: datetime) -> dict:
    stats = item.get("statistics") or {}
    out = {"usual_views": usual, "checked_at": now.isoformat()}
    for theirs, ours in (("viewCount", "views"), ("likeCount", "likes"), ("commentCount", "comments")):
        if stats.get(theirs) is not None:
            out[ours] = float(stats[theirs])
    return out


def _time(value: str | None) -> datetime | None:
    try:
        out = datetime.fromisoformat(value or "")
    except ValueError:
        return None
    return out if out.tzinfo else out.replace(tzinfo=UTC)


def _graph_due(row: Checkup, now: datetime) -> bool:
    asked = _time((row.numbers or {}).get("graph_at"))
    return row.state != "dismissed" and (asked is None or asked < now - timedelta(days=7 if row.curve else 1))


def _read_graph(auth: youtube.Auth, row: Checkup, now: datetime) -> None:
    start = (row.posted_at or now - timedelta(days=365)).astimezone(UTC).date().isoformat()
    note = {"graph_at": now.isoformat(), "graph_problem": None}
    try:
        points = youtube.retention_curve(auth, row.external_id, start, now.astimezone(UTC).date().isoformat())
        if points:
            row.curve = [list(p) for p in points]
        else:
            note["graph_problem"] = "none"  # too few views, or too fresh
    except PlatformError as exc:
        note["graph_problem"] = str(exc)[:200]
    row.numbers = {**(row.numbers or {}), **note}


# ------------------------------------------------------------------ reading one
def home(db: Session, checkup: Checkup) -> tuple[Clip, Render, OutputPackage] | None:
    """The clip it was made as, when it was made here and its source video is still stored."""
    if checkup.platform != "youtube":
        return None
    row = db.execute(select(Clip, Render, OutputPackage).join(OutputPackage, OutputPackage.clip_id == Clip.id)
                     .join(Publication, Publication.package_id == OutputPackage.id).join(Render, Render.id == OutputPackage.render_id)
                     .where(Publication.external_id == checkup.external_id)).first()
    if row is None or not (row[1].edit_decisions or {}).get("kept_intervals"):
        return None
    stored = db.execute(select(MediaAsset).where(MediaAsset.source_id == row[0].source_id, MediaAsset.kind == "mezzanine")).scalars()
    return (row[0], row[1], row[2]) if any(asset_present(a) for a in stored) else None


def read_home(db: Session, checkup: Checkup) -> bool:
    """A Short made here: its words are known already, so it is read at once."""
    from ..handlers.media_jobs import load_words

    found = home(db, checkup)
    if found is None:
        return False
    clip, render, _ = found
    try:
        words = load_words(clip.source_id)
    except (OSError, ValueError, KeyError):
        words = []
    kept = [(float(a), float(b)) for a, b in render.edit_decisions["kept_intervals"]]
    on_clip = dx.on_clip(words, kept)
    if not on_clip:
        return False
    checkup.clip_id, checkup.project_id = clip.id, clip.project_id
    checkup.duration_s = round(sum(b - a for a, b in kept), 2)
    _settle(checkup, on_clip)
    return True


def _settle(checkup: Checkup, words: list[dict]) -> None:
    finding = dx.look(words, checkup.curve, checkup.duration_s, seconds=checkup.seconds)
    cure = dx.repair(finding)
    if finding.verdict == "cut" and not cure.changes:
        finding.verdict = "same"  # people left, but not because of the words: no new version is made out to be a better one
    checkup.finding, checkup.cure = finding.to_dict(), cure.to_dict()
    checkup.state, checkup.error = "read", None


def read(db: Session, checkup: Checkup, *, user_id: uuid.UUID | None = None, asset_id: uuid.UUID | None = None) -> Job | None:
    """Find out why people left. Returns the job when the Short has to be fetched and listened to first."""
    auth = _auth(db, checkup)
    if auth is not None and not checkup.curve:
        _read_graph(auth, checkup, utcnow())
    if asset_id is None and read_home(db, checkup):
        return None
    project = db.get(Project, checkup.project_id) if checkup.project_id else None
    if asset_id is None and project is not None and (project.request or {}).get("doctor") == str(checkup.id):
        if project.status == "ready" and listened(db, project.id):
            return None
        busy = db.execute(select(Job).where(Job.project_id == project.id, Job.parent_id.is_(None),
                                            Job.status.in_(("queued", "running", "waiting")))).scalars().first()
        if busy is not None:
            return busy
    source = _file_source(db, asset_id, user_id) if asset_id else _link_source(db, checkup, user_id)
    clips = app_settings.get_section(db, "clips")
    project = Project(user_id=user_id, source_id=source.id, title=checkup.title or "Posted Short", instruction="Clip Doctor",
                      request={"doctor": str(checkup.id), "count": 1, "aspects": ["9:16"], "platforms": ["youtube"], "burn_captions": False,
                               "languages": clips.languages, "placeholder_title": not checkup.title},
                      status="queued", status_label="Checking link")
    db.add(project)
    db.flush()
    checkup.project_id, checkup.state, checkup.error = project.id, "reading", None
    return queue.enqueue(db, "workflow.video", {"project_id": str(project.id), "source_id": str(source.id)}, project_id=project.id,
                         user_id=user_id, dedupe_key=f"project:{project.id}", status_label="Checking link", max_attempts=4)


def _link_source(db: Session, checkup: Checkup, user_id) -> Source:
    if checkup.platform == "upload":
        source = db.execute(select(Source).where(Source.platform == "upload", Source.external_id == checkup.external_id)).scalar_one_or_none()
        if source is None:
            raise DoctorError("The file isn't stored any more. Add it again.", "no_file", 409)
        return source
    link = detect(checkup.url or f"https://www.youtube.com/shorts/{checkup.external_id}")
    source = db.execute(select(Source).where(Source.platform == link.platform, Source.external_id == link.external_id)).scalar_one_or_none()
    if source is None:
        source = Source(original_url=link.original_url, normalized_url=link.normalized_url, platform=link.platform, source_type=link.source_type,
                        external_id=link.external_id, owner_user_id=user_id, source_metadata={"title": checkup.title} if checkup.title else {})
        db.add(source)
        db.flush()
    return source


def _file_source(db: Session, asset_id: uuid.UUID, user_id) -> Source:
    asset = db.get(MediaAsset, asset_id)
    if asset is None:
        raise DoctorError("Uploaded file not found.", "no_file", 404)
    key = asset.sha256 or str(asset.id)
    source = db.execute(select(Source).where(Source.platform == "upload", Source.external_id == key)).scalar_one_or_none()
    if source is None:
        source = Source(platform="upload", source_type="file", external_id=key, owner_user_id=user_id, media_asset_id=asset.id,
                        media_status="available", access_status="FULL_MEDIA_ACCESS", content_sha256=asset.sha256,
                        source_metadata={"filename": asset.info.get("filename")})
        db.add(source)
        db.flush()
        asset.source_id = source.id
    return source


def listened(db: Session, project_id: uuid.UUID) -> bool:
    """Called when the words of a fetched Short are there (handlers/video_workflow.py)."""
    from ..handlers.media_jobs import load_words

    project = db.get(Project, project_id)
    checkup = db.get(Checkup, uuid.UUID((project.request or {}).get("doctor")))
    if checkup is None:
        return False
    stored = next((a for a in db.execute(select(MediaAsset).where(MediaAsset.source_id == project.source_id, MediaAsset.kind == "mezzanine")).scalars()
                   if asset_present(a)), None)
    if stored is None:
        return False
    checkup.duration_s = float(stored.duration_s or checkup.duration_s)
    if not checkup.title:
        checkup.title = project.title
    words = dx.on_clip(load_words(project.source_id), [(0.0, checkup.duration_s + 0.01)])
    checkup.project_id = project.id
    if checkup.duration_s > LONGEST_S + 1:
        checkup.state, checkup.error = "failed", "This video is longer than 3 minutes. Clip Doctor is for Shorts; paste the link in Create to make clips from it."
        return True
    if not words:
        checkup.state, checkup.error = "failed", "Nobody speaks in this Short, so I can only show where people left, not cut it again by its words."
        return True
    _settle(checkup, words)
    return True


# ------------------------------------------------------------------ without a connected channel
def add(db: Session, *, url: str | None = None, asset_id: uuid.UUID | None = None, seconds: list[float] | None = None,
        curve: list | None = None, user_id: uuid.UUID | None = None) -> Checkup:
    """A Short by its link or its file, with the seconds or the report the owner has from YouTube Studio."""
    if asset_id is not None:
        source = _file_source(db, asset_id, user_id)
        platform, external_id, link = "upload", source.external_id, None
        title = re.sub(r"\.\w{2,4}$", "", str((source.source_metadata or {}).get("filename") or ""))
    else:
        found = detect((url or "").strip())
        if not found.valid:
            raise DoctorError(found.error or "Paste the link of your Short.", "link", 422)
        if found.platform != "youtube":
            raise DoctorError("Links work for YouTube. For a Short from another place, add its video file.", "platform", 422)
        platform, external_id, link, title = "youtube", found.external_id, f"https://www.youtube.com/shorts/{found.external_id}", ""
    row = _row(db, platform, external_id)
    if row is None:
        row = Checkup(platform=platform, external_id=external_id, url=link, title=title[:300], state="found", numbers={}, curve=[], seconds=[],
                      finding={}, cure={}, result={})
        db.add(row)
    elif row.state == "dismissed":
        row.state = "read" if row.finding else "found"
    tell(row, seconds=seconds, curve=curve)
    db.flush()
    return row


def tell(row: Checkup, *, seconds: list[float] | None = None, curve: list | None = None) -> None:
    """Where people left, from the owner: seconds, or YouTube Studio's own report."""
    if seconds is not None:
        row.seconds = sorted({round(float(s), 2) for s in seconds if 0 <= float(s) <= LONGEST_S})[:3]
    if curve:
        row.curve = curve
    if (seconds is not None or curve) and row.finding.get("lines"):
        words = _words_again(row)
        _settle(row, words)


def _words_again(row: Checkup) -> list[dict]:
    """The words from the lines already read, spread evenly inside each (good enough to find the line at a second)."""
    out = []
    for x in row.finding["lines"]:
        parts = x["text"].split()
        step, stride = (x["end"] - x["start"]) / len(parts), (x["b"] - x["a"]) / len(parts)
        out += [{"text": w, "start": x["start"] + k * step, "end": x["start"] + (k + 0.95) * step, "a": x["a"] + k * stride, "b": x["a"] + (k + 0.95) * stride}
                for k, w in enumerate(parts)]
    return out


def curve_from_csv(data: bytes) -> list[list[float]]:
    """YouTube Studio → Analytics → audience retention, exported: a position column and a share column, in per cent."""
    text = data.decode("utf-8-sig", errors="replace")
    top = next((x for x in text.splitlines()[:20] if "position" in x.lower()), "")
    rows = list(csv.reader(io.StringIO(text), delimiter=max(",;\t", key=top.count)))
    head = next((i for i, r in enumerate(rows[:20]) if any("position" in c.lower() for c in r)), None)
    if head is None:
        raise DoctorError("I don't find the video position in this file. In YouTube Studio open the Short, Analytics, and export the audience retention.", "csv", 422)
    names = [c.lower() for c in rows[head]]
    where = next(i for i, c in enumerate(names) if "position" in c)
    share = next((i for i, c in enumerate(names) if "absolute" in c), None)
    share = share if share is not None else next((i for i, c in enumerate(names) if "retention" in c and "relative" not in c and i != where), None)
    if share is None:
        raise DoctorError("I don't find the audience retention in this file.", "csv", 422)
    out = []
    for r in rows[head + 1:]:
        try:
            out.append([float(r[where].strip(" %").replace(",", ".")), float(r[share].strip(" %").replace(",", "."))])
        except (ValueError, IndexError):
            continue
    if len(out) < 5:
        raise DoctorError("There are too few rows in this file.", "csv", 422)
    far, high = max(p for p, _ in out), max(v for _, v in out)
    return [[p / 100 if far > 1.5 else p, v / 100 if high > 5 else v, None] for p, v in out]


# ------------------------------------------------------------------ the new version
def make(db: Session, checkup: Checkup, *, order: list[int] | None = None, captions: bool | None = None, user_id: uuid.UUID | None = None) -> tuple[Clip, Job]:
    """The new cut, as a new clip beside the old one. ``order``: the lines the owner wants, in the order they want."""
    from ..services import clip_edits

    ls = [dx.Line(**x) for x in (checkup.finding or {}).get("lines") or []]
    if checkup.state != "read" or not ls:
        raise DoctorError("Let me read this Short first.", "not_read", 409)
    order = list(checkup.cure.get("order") or []) if order is None else order
    if not order or any(not 0 <= i < len(ls) for i in order):
        raise DoctorError("Keep at least one line.", "order", 422)
    pieces = dx.pieces(ls, order)
    if sum(b - a for a, b in pieces) < 3:
        raise DoctorError("Keep at least 3 seconds.", "order", 422)
    adjusted = order != list(checkup.cure.get("order") or [])
    checkup.cure = {**checkup.cure, "order": order, "after_s": round(sum(b - a for a, b in pieces), 1), "by_hand": adjusted or bool(checkup.cure.get("by_hand"))}
    clip = db.get(Clip, checkup.new_clip_id) if checkup.new_clip_id else None
    if clip is not None and _posted(db, clip) is not None:
        raise DoctorError("The new version is posted already.", "posted", 409)
    old = home(db, checkup) if checkup.clip_id else None
    if clip is None:
        project = db.get(Project, old[0].project_id if old else checkup.project_id)
        features: dict = {"manual": True, "doctor": str(checkup.id), "platforms": ["youtube"]}
        if old:
            features |= {k: old[0].features[k] for k in ("adjust", "auto_look") if (old[0].features or {}).get(k)}
        else:
            features["as_it_is"] = True
        rank = 1 + max((c.rank for c in db.execute(select(Clip).where(Clip.project_id == project.id)).scalars()), default=0)
        clip = Clip(project_id=project.id, source_id=project.source_id, rank=rank, start_s=pieces[0][0], end_s=pieces[0][1],
                    title=(old[2].title if old else checkup.title or "").replace("#shorts", "").strip()[:300], hook=ls[order[0]].text[:200], transcript_text="",
                    scores={}, total_score=0.0, reasons=["made again by Clip Doctor"], features=features, scoring_method="doctor", status="selected")
        db.add(clip)
        db.flush()
        checkup.new_clip_id = clip.id
    clip.hook = ls[order[0]].text[:200]
    wanted = captions if captions is not None else (old[1].captions_burned if old else False)
    try:
        job = clip_edits.edit_clip(db, clip, pieces=pieces, burn_captions=wanted, force_render=True)
    except clip_edits.EditError as exc:
        raise DoctorError(str(exc), exc.code, exc.status) from exc
    checkup.result = {}
    return clip, job


def _posted(db: Session, clip: Clip) -> Publication | None:
    return db.execute(select(Publication).join(OutputPackage, OutputPackage.id == Publication.package_id)
                      .where(OutputPackage.clip_id == clip.id, OutputPackage.platform == "youtube", Publication.status == "published")).scalars().first()


# ------------------------------------------------------------------ old against new
def compare(db: Session, checkup: Checkup, *, now: datetime | None = None) -> dict | None:
    """Views of both over the same number of first days, and how many stayed. Numbers only from YouTube."""
    now = now or utcnow()
    clip = db.get(Clip, checkup.new_clip_id) if checkup.new_clip_id else None
    posted = _posted(db, clip) if clip is not None else None
    if posted is None or posted.published_at is None:
        return None
    link = detect(posted.external_url or "")
    new_id = posted.external_id or (link.external_id if link.valid and link.platform == "youtube" else None)
    result = {"new_url": posted.external_url or (f"https://www.youtube.com/shorts/{new_id}" if new_id else None), "posted_at": posted.published_at.isoformat(), "checked_at": now.isoformat()}
    auth = _auth(db, checkup)
    if new_id is None or auth is None or checkup.posted_at is None:
        checkup.result = {**result, "state": "no_numbers"}
        return checkup.result
    last = now.astimezone(UTC).date() - timedelta(days=COUNTING_DAYS)
    born_old, born_new = checkup.posted_at.astimezone(UTC).date(), posted.published_at.astimezone(UTC).date()
    days = min(COMPARE_DAYS, (last - born_new).days + 1)
    if days < ENOUGH_DAYS:
        checkup.result = {**result, "state": "early", "days": max(0, days), "ready_on": (born_new + timedelta(days=ENOUGH_DAYS - 1 + COUNTING_DAYS)).isoformat()}
        return checkup.result
    try:
        old = _first_days(auth, checkup.external_id, born_old, days)
        new = _first_days(auth, new_id, born_new, days)
    except PlatformError as exc:
        checkup.result = {**result, "state": "no_numbers", "problem": str(exc)[:200]}
        return checkup.result
    better = new["views"] > old["views"]
    checkup.result = {**result, "state": "done", "days": days, "old": old, "new": new, "better": better,
                      "times": round(new["views"] / old["views"], 1) if old["views"] else None}
    return checkup.result


def _first_days(auth: youtube.Auth, video_id: str, born: date, days: int) -> dict:
    end = born + timedelta(days=days - 1)
    per_day = dict(youtube.views_by_day(auth, video_id, born.isoformat(), end.isoformat()))
    series = [per_day.get((born + timedelta(days=k)).isoformat(), 0.0) for k in range(days)]
    out: dict = {"views": sum(series), "days": series, "average_share": None, "still_at_3s": None}
    report = youtube.analytics_report(auth, video_id, born.isoformat(), end.isoformat(), ["averageViewPercentage"])
    row = (report.get("rows") or [[]])[0]
    if len(row) > 1 and isinstance(row[1], int | float):
        out["average_share"] = float(row[1])
    return out


def compare_due(db: Session, *, now: datetime | None = None) -> int:
    done = 0
    for row in db.execute(select(Checkup).where(Checkup.new_clip_id.is_not(None), Checkup.state != "dismissed")).scalars().all():
        if (row.result or {}).get("state") == "done" and (row.result or {}).get("days", 0) >= COMPARE_DAYS:
            continue
        done += compare(db, row, now=now) is not None
    return done


def hide_old(db: Session, checkup: Checkup) -> None:
    """The old one becomes private on YouTube: only when the owner asks, and only once the new one is out."""
    clip = db.get(Clip, checkup.new_clip_id) if checkup.new_clip_id else None
    if clip is None or _posted(db, clip) is None:
        raise DoctorError("Post the new version first.", "not_posted", 409)
    auth = _auth(db, checkup)
    if auth is None:
        raise DoctorError("Connect your YouTube channel first.", "not_connected", 409)
    item = youtube.statistics(auth, [checkup.external_id], parts="status").get(checkup.external_id)
    if item is None:
        raise DoctorError("I don't find the old Short on YouTube any more.", "gone", 404)
    youtube.update_status(auth, checkup.external_id, item.get("status") or {}, {"privacyStatus": "private"})
    google.record_quota(db, "videos.update")
    checkup.numbers = {**checkup.numbers, "hidden_at": utcnow().isoformat()}


# ------------------------------------------------------------------ for the page
def view(db: Session, row: Checkup, *, full: bool = False) -> dict:
    state, error = row.state, row.error
    project = db.get(Project, row.project_id) if row.project_id else None
    label = None
    if state == "reading" and project is not None:
        label = project.status_label
        if project.status in ("failed", "unavailable", "access_required", "cancelled"):
            state = "failed"
            told = (project.errors[-1].get("message") if project.errors else None) or " ".join(project.limitations or []) or project.status_label
            error = f"{told} You can add the video file of this Short here instead."
    graph = cv.clean(row.curve or [], row.duration_s)
    leaks = (row.finding or {}).get("leaks") or [x.to_dict() for x in cv.leaks(graph)]
    new = _new_version(db, row)
    out = {"id": str(row.id), "platform": row.platform, "url": row.url, "title": row.title, "posted_at": row.posted_at,
           "duration_s": row.duration_s, "state": state, "error": error, "working": label, "numbers": row.numbers, "seconds": row.seconds,
           "made_here": row.clip_id is not None, "has_graph": bool(graph), "leaks": leaks, "verdict": (row.finding or {}).get("verdict"),
           "result": row.result or None, "new": new, "created_at": row.created_at}
    if full:
        finding = row.finding or {}
        out["old_video_url"] = _old_video(db, row)
        out |= {"graph": cv.thin(graph), "basis": finding.get("basis"), "still_at_3s": finding.get("still_at_3s"), "still_at_end": finding.get("still_at_end"),
                "strongest": finding.get("strongest"), "cure": row.cure or None,
                "lines": [{k: x[k] for k in ("i", "text", "start", "end", "lost", "flags", "loved")} for x in finding.get("lines") or []]}
    return out


def _old_video(db: Session, row: Checkup) -> str | None:
    """The Short as it was posted, to watch next to the new version: our own render, or the file that was fetched."""
    found = home(db, row) if row.clip_id else None
    if found is not None:
        return f"/api/media/{found[1].video_asset_id}" if found[1].video_asset_id else None
    project = db.get(Project, row.project_id) if row.project_id else None
    if project is None or project.source_id is None:
        return None
    best = next((a for a in db.execute(select(MediaAsset).where(MediaAsset.source_id == project.source_id, MediaAsset.kind == "mezzanine")).scalars()
                 if asset_present(a)), None)  # the light copy has no sound
    return f"/api/media/{best.id}" if best else None


def _new_version(db: Session, row: Checkup) -> dict | None:
    clip = db.get(Clip, row.new_clip_id) if row.new_clip_id else None
    if clip is None:
        return None
    render = db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done").order_by(Render.created_at.desc())).scalars().first()
    package = db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id, OutputPackage.platform == "youtube")).scalars().first()
    posted = _posted(db, clip)
    job = None if render and package else db.execute(select(Job).where(Job.project_id == clip.project_id, Job.type == "media.render", Job.payload["clip_id"].astext == str(clip.id))
                                         .order_by(Job.created_at.desc())).scalars().first()
    failed = job is not None and job.status == "failed"
    sending = package is not None and posted is None and package.status in ("approved", "publishing", "scheduled")
    problem = None
    if failed:
        problem = str((job.error or {}).get("message") or "Making the video failed.")
    elif package is not None and posted is None and package.status in ("failed", "missed"):
        last = db.execute(select(Publication).where(Publication.package_id == package.id).order_by(Publication.created_at.desc())).scalars().first()
        problem = (last.last_error if last else None) or "Posting didn't work."
    return {"clip_id": str(clip.id), "project_id": str(clip.project_id), "state": "posted" if posted else "failed" if failed else "making" if render is None or (package is None and job is not None and job.status in ("queued", "running")) else "posting" if sending else "ready",
            "progress": round(float(job.progress or 0), 3) if job else None, "problem": problem,
            "video_url": f"/api/media/{render.video_asset_id}" if render else None, "captions": bool(render.captions_burned) if render else False,
            "package_id": str(package.id) if package else None, "title": package.title if package else clip.title,
            "description": package.description if package else "", "privacy": package.privacy if package else None,
            "posted_at": posted.published_at if posted else None, "posted_url": posted.external_url if posted else None}
