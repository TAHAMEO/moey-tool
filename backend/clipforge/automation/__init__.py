"""Full automation (the "Autopilot"): find what's trending, make Shorts from it, publish them across
the owner's accounts and learn what works — on a schedule, explainably.

One run (:func:`run`):

1. **Trends** (``trends.py``): official APIs only — YouTube's trending chart and searches for the
   niche topics.
2. **Topics** (``topics.py``): what many trending items are about, weighted by growth, matched to the
   owner's niche and to what worked on their own posts (``learn.py``).
3. **Sources** (``sources.py``): the owner's own videos first (transcripts, their YouTube channel),
   then — if switched on — Creative Commons BY videos (credited), creators who allow clipping, and the
   trending videos and Shorts themselves (credited; each Short waits for the owner's OK).
4. **Projects**: each picked video becomes a normal project (same editing, skills and quality
   checks) with the topic as its focus.
5. **Publishing** (``distribute.py``): finished Shorts go to the account that fits each best, at its
   best free hour, within daily limits — different Shorts per account. Without auto-publish they
   wait for approval; licensed videos only auto-publish when the owner allows it separately, and
   Shorts from other creators' trending videos always wait for the owner's OK.
6. **Learning**: topic weights and best hours from the owner's own analytics feed the next run.

Every run is stored (``AutomationRun``) with its trends, topics, picks, reasons and what it skipped.
Pause / emergency stop and the per-platform switches apply as everywhere else.
"""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from ..db.base import session_scope, utcnow
from ..db.models import AutomationPick, AutomationRun, Project, SocialAccount, Source, User
from ..services import app_settings, control

log = logging.getLogger(__name__)


def due(db) -> bool:
    """Is a scheduled run due (switched on, not paused, interval passed)?"""
    cfg = app_settings.get_section(db, "automation")
    if not cfg.enabled or control.is_paused(db):
        return False
    last = db.execute(select(AutomationRun).where(AutomationRun.status.in_(("done", "running")), AutomationRun.trigger != "new_video")
                      .order_by(AutomationRun.started_at.desc())).scalars().first()
    return last is None or last.started_at <= utcnow() - timedelta(hours=cfg.run_every_hours) + timedelta(minutes=5)


def run(*, trigger: str = "schedule", user_id: uuid.UUID | None = None) -> dict[str, Any]:
    from ..ingestion import resolver
    from . import learn, sources, topics, trends

    with session_scope() as db:
        cfg = app_settings.get_section(db, "automation")
        if trigger == "schedule" and not due(db):
            return {"status": "skipped", "reason": "not due"}
        if control.is_paused(db):
            return {"status": "skipped", "reason": "CLIPFORGE is paused"}
        row = AutomationRun(trigger=trigger, status="running", summary={})
        db.add(row)
        db.flush()
        run_id = row.id
    summary: dict[str, Any] = {"notes": []}
    try:
        with session_scope() as db:
            learned = learn.update(db)
            summary["learned"] = {"topics": learned.get("topics", {}), "hours": learned.get("hours", {}),
                                  "posts": learned.get("posts", 0)}
            signals, notes = trends.scan(db, cfg)
            summary["notes"] += notes
            summary["signals"] = {p: sum(1 for s in signals if s.platform == p) for p in {s.platform for s in signals}}
            ranked = topics.rank(signals, cfg.topics, learned.get("topics"))
            summary["topics"] = [t.to_dict() for t in ranked]
            if not ranked:
                summary["notes"].append("No trending topic matched your niche this time.")
            candidates: list[sources.Candidate] = []
            if ranked and "own_videos" in cfg.sources:
                candidates += sources.own_sources(db, ranked)
            auth = trends.youtube_auth(db) if ranked else None
            if auth is not None:
                if "own_videos" in cfg.sources:
                    try:
                        candidates += sources.channel_uploads(db, auth, ranked)
                    except Exception as exc:  # noqa: BLE001 - one source failing must not stop the run
                        summary["notes"].append(f"Your YouTube uploads couldn't be listed: {exc}"[:300])
                if "creative_commons" in cfg.sources:
                    candidates += sources.licensed(db, auth, ranked, cfg.region)
                if "permission_channels" in cfg.sources and cfg.permission_channels:
                    candidates += sources.permission(db, auth, ranked, cfg.permission_channels, cfg.region)
            if "trending_videos" in cfg.sources and "youtube" not in cfg.scan_platforms:
                summary["notes"].append("Trending videos come from YouTube: switch on YouTube under “Read trends from”.")
            if "trending_videos" in cfg.sources:
                own = set(db.execute(select(SocialAccount.external_account_id).where(
                    SocialAccount.platform == "youtube", SocialAccount.status == "connected")).scalars())
                found, skipped = sources.trending(signals, ranked, niche=bool(cfg.topics),
                                                  permission_channels=cfg.permission_channels,
                                                  min_seconds=cfg.trending_min_seconds, skip_music=cfg.skip_music,
                                                  own_channels=own)
                candidates += found
                summary["notes"] += skipped
            if not resolver.public_downloads_enabled(db) and any(c.rights != "owned" for c in candidates):
                # Other creators' videos are fetched like any public video: without downloads they can't be cut.
                candidates = [c for c in candidates if c.rights == "owned"]
                summary["notes"].append("Other creators' videos need “Download public videos” on (Settings → Sources); "
                                        "only your own videos were used.")
            trending_on = "trending_videos" in cfg.sources
            picks = sources.choose(candidates, cfg.videos_per_run, used=sources.recently_used(db, cfg.reuse_after_days),
                                   busy=sources.busy_sources(db), prefer_trending=trending_on and cfg.prefer_trending)
            if trending_on and picks and not any(p.meta.get("trending") for p in picks):
                summary["notes"].append("No trending video could be used this time (see the notes above), so your own "
                                        "videos were used.")
            summary["candidates"] = len(candidates)
            summary["picks"] = [p.to_dict() for p in picks]
            if candidates and not picks:
                summary["notes"].append(f"Every matching video was used in the last {cfg.reuse_after_days} days or is "
                                        "still being made.")
            elif (ranked or "trending_videos" in cfg.sources) and not picks:
                summary["notes"].append("No video matched the trending topics this time.")
        started = []
        for pick in picks:
            project_id = _start(pick, cfg, run_id, user_id)
            if project_id:
                started.append(project_id)
        summary["projects"] = started
        status = "done"
    except Exception as exc:
        log.exception("Full automation run failed")
        with session_scope() as db:
            row = db.get(AutomationRun, run_id)
            row.status, row.error, row.summary, row.finished_at = "failed", str(exc)[:2000], summary, utcnow()
        return {"status": "failed", "error": str(exc), "run_id": str(run_id)}
    with session_scope() as db:
        row = db.get(AutomationRun, run_id)
        row.status, row.summary, row.finished_at = status, summary, utcnow()
    return {"status": status, "run_id": str(run_id), **summary}


def new_uploads_due(db) -> bool:
    return app_settings.get_section(db, "automation").new_uploads and not control.is_paused(db)


def own_channel(*, user_id: uuid.UUID | None = None, lister=None) -> dict[str, Any]:
    """0.9.0: looks at the owner's own channel; each new long video becomes a project. Runs every half hour, also when
    the search for trends is off."""
    from ..ingestion import resolver
    from ..services import channels
    from .sources import Candidate

    with session_scope() as db:
        cfg = app_settings.get_section(db, "automation")
        if not new_uploads_due(db):
            return {"status": "skipped", "reason": "off or paused"}
        if not resolver.public_downloads_enabled(db):
            return {"status": "failed", "error": "New videos can only be fetched with “Download public videos” on (Settings → Sources)."}
    try:
        with session_scope() as db:
            fresh, note = channels.new_uploads(db, cfg, lister=lister)
            if not fresh:
                return {"status": "done", "new": 0, "note": note}
            row = AutomationRun(trigger="new_video", status="running", summary={})
            db.add(row)
            db.flush()
            run_id = row.id
    except channels.ChannelError as exc:
        return {"status": "failed", "error": str(exc)}
    started, picks, notes = [], [], []
    for video in fresh:
        pick = Candidate(source_key=f"youtube:{video['id']}", url=video["url"], title=video["title"], topic="new video", rights="owned", score=1.0,
                         reason="a new video on your channel", meta={"focus": False, "own_channel": True, "channel": video.get("channel"), "channel_id": video.get("channel_id")})
        try:
            project_id = _start(pick, cfg, run_id, user_id)
        except Exception as exc:
            log.exception("The new video %s could not be started", video["id"])
            project_id = None
            notes.append(f"“{video['title']}” could not be started: {exc}"[:300])
        if project_id is None:
            with session_scope() as db:
                channels.forget(db, video["id"])
            continue
        started.append(project_id)
        picks.append(pick.to_dict())
    with session_scope() as db:
        row = db.get(AutomationRun, run_id)
        row.status, row.finished_at = "done" if started or not fresh else "failed", utcnow()
        row.summary = {"projects": started, "picks": picks, "notes": [f"{len(started)} new video(s) on your channel.", *notes]}
    return {"status": "done", "new": len(started), "projects": started}


def _owner(db) -> uuid.UUID | None:
    user = db.execute(select(User).where(User.role == "owner").order_by(User.created_at)).scalars().first()
    return user.id if user else None


def _start(pick, cfg, run_id: uuid.UUID, user_id: uuid.UUID | None) -> str | None:
    """A normal project for the picked video, focused on its topic, marked as automated."""
    from ..ingestion.urls import detect
    from ..jobs import queue

    with session_scope() as db:
        user_id = user_id or _owner(db)
        publishing = app_settings.get_section(db, "publishing")
        clips = app_settings.get_section(db, "clips")
        source = db.get(Source, uuid.UUID(pick.source_id)) if pick.source_id else None
        if source is None:
            found = detect(pick.url or "")
            if not found.valid:
                return None
            source = db.execute(select(Source).where(Source.platform == found.platform,
                                                     Source.external_id == found.external_id)).scalar_one_or_none()
            if source is None:
                source = Source(original_url=found.original_url, normalized_url=found.normalized_url, platform=found.platform,
                                source_type=found.source_type, external_id=found.external_id, owner_user_id=user_id,
                                source_metadata={"title": pick.title, **{k: v for k, v in pick.meta.items()
                                                                          if k in ("channel", "channel_id", "license")}})
                db.add(source)
                db.flush()
        # Your own videos publish by themselves when you allow it; Creative Commons and creators who
        # allow clipping only with the second switch; other creators' trending videos never — their
        # Shorts always wait for your OK (the publish gate holds them, see video_workflow).
        cleared = pick.rights in ("cc_by", "permission") and cfg.auto_publish and cfg.auto_publish_licensed
        auto = cfg.auto_publish and (pick.rights == "owned" or cleared)
        request = {
            "count": cfg.clips_per_video, "platforms": list(publishing.platforms), "aspects": ["9:16"],
            **app_settings.length_request(clips, list(publishing.platforms)),
            # A trending video on no particular topic: its best moments, whatever they are about.
            "focus": pick.topic if pick.meta.get("focus", True) else None,
            **_adapted_caption(db, clips), "burn_captions": clips.burn_captions, "languages": clips.languages,
            # Always asked to publish: what isn't published by itself waits for your approval (not a draft).
            "publish_requested": True, "auto_publish": auto,
            "automation": {"run_id": str(run_id), "topic": pick.topic, "rights": pick.rights, "reason": pick.reason},
            # Other creators' videos are always credited in every description.
            **({"credit": pick.credit} if pick.rights != "owned" and pick.credit else {}),
            **({"rights_cleared": pick.rights} if cleared or pick.meta.get("own_channel") else {}),
        }
        project = Project(user_id=user_id, source_id=source.id, title=pick.title or "Automated video",
                          instruction="Autopilot: clips from your new video" if pick.reason == "a new video on your channel" else f"Full automation: Shorts about “{pick.topic}”", request=request,
                          status="queued", status_label="Checking link")
        db.add(project)
        db.flush()
        queue.enqueue(db, "workflow.video", {"project_id": str(project.id), "source_id": str(source.id)},
                      project_id=project.id, user_id=user_id, dedupe_key=f"project:{project.id}",
                      status_label="Checking link", max_attempts=4)
        db.add(AutomationPick(run_id=run_id, source_key=pick.source_key, topic=pick.topic, rights=pick.rights,
                              score=pick.score, reason=pick.reason, project_id=project.id))
        return str(project.id)


def _adapted_caption(db, clips) -> dict:
    """The caption style the owner keeps choosing (learning/habits.py), else the saved one; nothing
    when they never chose one (the editing style's own captions are used)."""
    if not getattr(clips, "adapt_to_habits", True):
        return app_settings.caption_request(clips)
    from ..learning import habits

    return app_settings.caption_request(habits.adapt_clip_settings(db, clips))
