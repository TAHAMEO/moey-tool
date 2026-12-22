"""Where Full automation finds videos for a trending topic:

* ``own_videos``: the owner's own sources already in CLIPFORGE (uploads, Google Drive, their own
  channel's videos), searched through their transcripts, and the newest uploads on the connected
  YouTube channel (by title and description);
* ``creative_commons``: YouTube videos licensed Creative Commons BY (the license is checked on the
  video itself, not just the search filter); every Short made from one credits the creator;
* ``permission_channels``: creators who allow clipping — YouTube channels whose owners gave
  permission (listed by the owner on the Full automation page);
* ``trending_videos``: the trending YouTube videos and Shorts themselves, by any creator. Every Short
  made from one credits the creator and waits for the owner's OK before it is posted (the publish
  gate holds it: reposting someone else's video can bring a Content ID claim or a copyright strike).
  A trending video from a creator who allows clipping counts as ``permission``; one licensed CC BY
  as ``cc_by``.

A source is not used again for the same topic within ``reuse_after_days`` (another creator's video:
not at all within that time).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import AutomationPick, Project, SocialAccount, Source, Transcript
from ..platforms import google, youtube, zernio
from ..platforms.http import PlatformError
from ..storage import get_storage
from . import trends
from .topics import Topic, mentions

log = logging.getLogger(__name__)

RIGHTS_ORDER = {"owned": 0, "permission": 1, "cc_by": 2, "third_party": 3}
#: Preference by rights: your own videos are original (what platforms reward) and need no credit.
RIGHTS_WEIGHT = {"owned": 1.5, "permission": 1.2, "cc_by": 1.0, "third_party": 1.0}


@dataclass
class Candidate:
    source_key: str               # platform:external_id
    url: str | None
    title: str
    topic: str
    rights: str                   # owned | permission | cc_by | third_party
    score: float
    reason: str
    source_id: str | None = None  # an existing Source row
    credit: str = ""              # attribution for videos by other creators
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"source": self.source_key, "url": self.url, "title": self.title, "topic": self.topic,
                "rights": self.rights, "score": round(self.score, 3), "reason": self.reason, "credit": self.credit}


def _owned(source: Source) -> bool:
    return source.platform in ("upload", "gdrive") or bool((source.access_detail or {}).get("owned"))


def _transcript_text(db: Session, source_id) -> str:
    row = db.execute(select(Transcript).where(Transcript.source_id == source_id, Transcript.status == "completed")
                     .order_by(Transcript.created_at.desc())).scalars().first()
    if row is None:
        return ""
    if row.storage_key:
        try:
            path = get_storage().local_path(row.storage_key)
            words = json.loads(path.read_text(encoding="utf-8")).get("words", [])
            return " ".join(w.get("text", "") for w in words)
        except (OSError, ValueError):
            pass
    return row.text_preview or ""


def own_sources(db: Session, topics: list[Topic], *, limit: int = 100) -> list[Candidate]:
    """The owner's videos already in CLIPFORGE whose transcript talks about a topic."""
    out = []
    rows = db.execute(select(Source).order_by(Source.created_at.desc()).limit(limit)).scalars().all()
    for source in rows:
        if not _owned(source):
            continue
        text = _transcript_text(db, source.id)
        title = (source.source_metadata or {}).get("title") or source.external_id or "your video"
        lower = text.lower()
        for topic in topics:
            if not mentions(topic.name, f"{title} {text}"):
                continue
            hits = lower.count(topic.name.split()[0]) or 1
            out.append(Candidate(source_key=f"{source.platform}:{source.external_id}", url=source.normalized_url,
                                 title=str(title)[:200], topic=topic.name, rights="owned",
                                 score=topic.score * min(3.0, 1.0 + 0.2 * hits),
                                 reason=f"your video talks about “{topic.name}” ({hits} mention(s))",
                                 source_id=str(source.id)))
    return out


def channel_uploads(db: Session, auth: youtube.Auth, topics: list[Topic], *, max_items: int = 50) -> list[Candidate]:
    """The newest videos on the owner's connected YouTube channel that are about a topic."""
    account = db.execute(select(SocialAccount).where(SocialAccount.platform == "youtube",
                                                     SocialAccount.status == "connected", zernio.direct())).scalars().first()
    if account is None or not auth.access_token:
        return []
    channel = youtube.my_channel(auth)
    google.record_quota(db, "channels.list")
    uploads = ((channel or {}).get("contentDetails") or {}).get("relatedPlaylists", {}).get("uploads")
    if not uploads:
        return []
    data = youtube._get(auth, "playlistItems", {"part": "snippet", "playlistId": uploads, "maxResults": max_items})
    google.record_quota(db, "playlistItems.list")
    out = []
    for item in data.get("items", []):
        snippet = item.get("snippet") or {}
        video_id = (snippet.get("resourceId") or {}).get("videoId")
        if not video_id:
            continue
        text = f"{snippet.get('title', '')} {snippet.get('description', '')}"
        for topic in topics:
            if mentions(topic.name, text):
                out.append(Candidate(source_key=f"youtube:{video_id}", url=f"https://www.youtube.com/watch?v={video_id}",
                                     title=snippet.get("title", "")[:200], topic=topic.name, rights="owned",
                                     score=topic.score * 1.2, reason=f"your YouTube video is about “{topic.name}”"))
    return out


def licensed(db: Session, auth: youtube.Auth, topics: list[Topic], region: str, *, max_topics: int = 2) -> list[Candidate]:
    """Creative Commons BY videos about the top topics (license verified on each video)."""
    out = []
    for topic in topics[:max_topics]:
        try:
            found = trends.youtube_search(db, auth, topic.name, region, days=120, creative_commons=True)
        except PlatformError as exc:
            log.info("Creative Commons search stopped: %s", exc)
            break
        for s in found:
            if s.license != "creativeCommon" or (s.duration_s or 0) < 60:
                continue  # the license must be on the video itself; Shorts need a longer source
            credit = f"Original video: “{s.title}” by {s.channel} ({s.url}), licensed CC BY."
            out.append(Candidate(source_key=f"youtube:{s.external_id}", url=s.url, title=s.title[:200], topic=topic.name,
                                 rights="cc_by", score=topic.score * (1.0 + trends.weight(s) / 20),
                                 reason=f"Creative Commons video about “{topic.name}” ({(s.views or 0):,.0f} views)",
                                 credit=credit, meta={"channel": s.channel, "license": "CC BY"}))
    return out


def permission(db: Session, auth: youtube.Auth, topics: list[Topic], channels: list[str], region: str) -> list[Candidate]:
    """Videos about the top topics from channels whose owners gave written permission."""
    out = []
    for channel_id in channels[:5]:
        for topic in topics[:2]:
            try:
                found = trends.youtube_search(db, auth, topic.name, region, days=365, channel_id=channel_id, max_results=5)
            except PlatformError as exc:
                log.info("Permission-channel search stopped: %s", exc)
                return out
            for s in found:
                if (s.duration_s or 0) < 60:
                    continue
                out.append(Candidate(source_key=f"youtube:{s.external_id}", url=s.url, title=s.title[:200],
                                     topic=topic.name, rights="permission", score=topic.score * 1.1,
                                     reason=f"from {s.channel} (you have their permission) about “{topic.name}”",
                                     credit=f"Original video: “{s.title}” by {s.channel} ({s.url}), used with permission.",
                                     meta={"channel": s.channel}))
    return out


def trending(signals: list[trends.Signal], topics: list[Topic], *, niche: bool, permission_channels: list[str],
             min_seconds: float = 60, skip_music: bool = True,
             own_channels: set[str] | None = None) -> tuple[list[Candidate], list[str]]:
    """The trending YouTube videos and Shorts themselves (from the scan), best first: how fast they
    grow, and how hot their topic is. With a niche, only videos inside it. Returns the candidates
    and what was skipped and why. A trending video on one of ``own_channels`` is the owner's own."""
    out: list[Candidate] = []
    skipped = {"music": 0, "short": 0, "niche": 0, "age": 0}
    allowed = {c.strip() for c in permission_channels if c.strip()}
    own_channels = own_channels or set()
    for s in signals:
        if s.platform != "youtube" or s.kind != "video" or not s.url:
            continue
        if s.age_restricted:
            skipped["age"] += 1
            continue
        if skip_music and s.category == trends.MUSIC_CATEGORY:
            skipped["music"] += 1
            continue
        if (s.duration_s or 0) < min_seconds:
            skipped["short"] += 1
            continue
        text = f"{s.title} {' '.join(s.keywords)}"
        matched = [t for t in topics if mentions(t.name, text)]
        if niche and not matched:
            skipped["niche"] += 1
            continue
        topic = max(matched, key=lambda t: t.score) if matched else None
        hot = trends.weight(s)
        channel = s.channel or "its creator"
        # The rights (shown next to the reason) say how it may be used; the credit goes in every description.
        if s.channel_id and s.channel_id in own_channels:
            rights, credit = "owned", ""
        elif s.license == "creativeCommon":
            rights, credit = "cc_by", f"Original video: “{s.title}” by {channel} ({s.url}), licensed CC BY."
        elif s.channel_id and s.channel_id in allowed:
            rights, credit = "permission", f"Original video: “{s.title}” by {channel} ({s.url}), used with permission."
        else:
            rights, credit = "third_party", f"Original video: “{s.title}” by {channel} ({s.url})."
        speed = f"{s.velocity:,.0f} views/hour" if s.velocity else f"{(s.views or 0):,.0f} views"
        out.append(Candidate(
            source_key=f"youtube:{s.external_id}", url=s.url, title=s.title[:200],
            topic=topic.name if topic else (s.keywords[0] if s.keywords else "trending"),
            rights=rights,
            # On a trending topic: as hot as the topic, more for a fast-growing video. Otherwise: the video alone.
            score=topic.score * (1.0 + hot / 20) if topic else hot,
            reason=f"trending on YouTube ({speed}) by {channel}" + (f"; about “{topic.name}”" if topic else ""),
            credit=credit,
            meta={"channel": channel, "channel_id": s.channel_id, "trending": True, "focus": topic is not None}))
    notes = []
    if skipped["music"]:
        notes.append(f"Skipped {skipped['music']} trending music video(s): labels block or claim clips of them "
                     "(setting: skip music videos).")
    if skipped["short"]:
        notes.append(f"Skipped {skipped['short']} trending video(s) shorter than {min_seconds:.0f} s: a Short cut from "
                     "them would just be a copy (setting: shortest trending video).")
    if skipped["niche"]:
        notes.append(f"Skipped {skipped['niche']} trending video(s) outside your niche.")
    if skipped["age"]:
        notes.append(f"Skipped {skipped['age']} age-restricted trending video(s): YouTube shows them only to signed-in "
                     "adults, and CLIPFORGE doesn't sign in to download them.")
    return out, notes


def recently_used(db: Session, days: int) -> set[tuple[str, str]]:
    since = utcnow() - timedelta(days=days)
    return {(p.source_key, p.topic) for p in db.execute(select(AutomationPick).where(AutomationPick.created_at >= since))
            .scalars()}


def busy_sources(db: Session) -> set[str]:
    """Sources with a project still being made (don't start the same one twice)."""
    rows = db.execute(select(Source.platform, Source.external_id).join(Project, Project.source_id == Source.id)
                      .where(Project.status.in_(("queued", "running", "waiting")))).all()
    return {f"{platform}:{external_id}" for platform, external_id in rows}


def choose(candidates: list[Candidate], count: int, *, used: set[tuple[str, str]], busy: set[str],
           prefer_trending: bool = False) -> list[Candidate]:
    """The best ``count`` candidates: one per source, your own videos preferred (x1.5; permission x1.2),
    no recent repeats (another creator's video: not again for any topic). With ``prefer_trending``,
    trending videos come first (best first) and the rest only fill the places left over."""
    ranked = sorted(candidates, key=lambda c: (not (prefer_trending and c.meta.get("trending")),
                                               -c.score * RIGHTS_WEIGHT[c.rights], RIGHTS_ORDER[c.rights]))
    picked: list[Candidate] = []
    seen_sources: set[str] = set()
    used_sources = {key for key, _ in used}
    for c in ranked:
        if c.source_key in seen_sources or c.source_key in busy or (c.source_key, c.topic) in used:
            continue
        if c.rights != "owned" and c.source_key in used_sources:
            continue  # Shorts from the same video of someone else's, for another topic, would be near-copies
        picked.append(c)
        seen_sources.add(c.source_key)
        if len(picked) >= count:
            break
    return picked
