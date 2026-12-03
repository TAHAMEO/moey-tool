"""What's trending — read from official APIs only (metadata: titles, tags, view counts; never media).

* YouTube: the ``mostPopular`` chart for the region (1 quota unit) and, for each niche topic, the most
  viewed recent videos (``search.list``, 100 units — skipped when the day's quota is needed for
  uploads). With the "trending videos" source on, also the most viewed Shorts of the last 7 days
  (YouTube's API has no Shorts chart; one ``search.list`` for short videos tagged #shorts).
* Pinterest: the Trends API's growing keywords for the region (needs a connected Pinterest account).
* TikTok and Instagram give apps no trending feed (TikTok's Research API is for approved academic
  research; Instagram Login has no hashtag search), so they are not scanned — the run says so.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.base import utcnow
from ..db.models import AutomationRun, SocialAccount, TrendSignal
from ..media import textutils as tu
from ..platforms import google, youtube
from ..platforms.http import PlatformError

log = logging.getLogger(__name__)

#: search.list costs 100 units; keep this much of the day's 10,000 for uploads (1,600 each).
QUOTA_RESERVE = 3_500
#: Hashtags that say nothing about what a video is about (they'd become fake "topics").
GENERIC_TAGS = {"shorts", "short", "youtubeshorts", "ytshorts", "shortsvideo", "shortvideo", "shortsfeed", "viral",
                "viralvideo", "viralshorts", "trending", "trend", "fyp", "foryou", "foryoupage", "explore", "explorepage",
                "subscribe", "reels", "reel", "tiktok", "video", "videos", "new", "official", "youtube", "funny shorts"}
#: YouTube's category for music videos.
MUSIC_CATEGORY = "10"


@dataclass
class Signal:
    platform: str
    kind: str                      # video | keyword
    external_id: str
    title: str
    url: str | None = None
    channel: str | None = None
    channel_id: str | None = None
    views: float | None = None
    likes: float | None = None
    comments: float | None = None
    velocity: float | None = None  # views per hour (videos) or week-on-week growth % (keywords)
    keywords: list[str] = field(default_factory=list)
    license: str | None = None     # youtube | creativeCommon
    published_at: datetime | None = None
    duration_s: float | None = None
    category: str | None = None    # YouTube category id ("10" = music)
    age_restricted: bool = False   # YouTube shows it only to signed-in adults (can't be downloaded)


def youtube_auth(db: Session) -> youtube.Auth | None:
    account = db.execute(select(SocialAccount).where(SocialAccount.platform == "youtube",
                                                     SocialAccount.status == "connected")).scalars().first()
    if account is not None:
        try:
            return youtube.Auth(access_token=google.access_token(db, account))
        except PlatformError as exc:
            log.warning("Connected YouTube account unusable for trends: %s", exc)
    key = get_settings().youtube_api_key
    return youtube.Auth(api_key=key.get_secret_value()) if key is not None else None


def _keywords(title: str, tags: list[str] | None) -> list[str]:
    words = [t.lower().strip("#") for t in (tags or []) if 2 < len(t) <= 40][:12]
    words += [k for k in tu.keywords(title, top_k=4) if k not in words]
    words += [h.lower().strip("#") for h in re.findall(r"#\w{3,30}", title)]
    return list(dict.fromkeys(w for w in words if w and w not in GENERIC_TAGS))[:16]


def _video_signal(item: dict, *, snippet: dict | None = None) -> Signal:
    snippet = snippet or item.get("snippet") or {}
    stats = item.get("statistics") or {}
    published = snippet.get("publishedAt")
    when = datetime.fromisoformat(published) if published else None
    views = float(stats["viewCount"]) if stats.get("viewCount") else None
    hours = max(1.0, (utcnow() - when).total_seconds() / 3600) if when else None
    duration = (item.get("contentDetails") or {}).get("duration")
    return Signal(
        platform="youtube", kind="video", external_id=item["id"] if isinstance(item.get("id"), str) else item["id"]["videoId"],
        title=snippet.get("title", ""), url=None, channel=snippet.get("channelTitle"), channel_id=snippet.get("channelId"),
        views=views, likes=float(stats["likeCount"]) if stats.get("likeCount") else None,
        comments=float(stats["commentCount"]) if stats.get("commentCount") else None,
        velocity=round(views / hours, 2) if views is not None and hours else None,
        keywords=_keywords(snippet.get("title", ""), snippet.get("tags")),
        license=(item.get("status") or {}).get("license"), published_at=when,
        duration_s=youtube.parse_duration(duration) if duration else None,
        category=snippet.get("categoryId") or (item.get("snippet") or {}).get("categoryId"),
        age_restricted=((item.get("contentDetails") or {}).get("contentRating") or {}).get("ytRating") == "ytAgeRestricted")


def youtube_trending(db: Session, auth: youtube.Auth, region: str, *, max_results: int = 25) -> list[Signal]:
    data = youtube._get(auth, "videos", {"part": "snippet,statistics,contentDetails,status", "chart": "mostPopular",
                                         "regionCode": region, "maxResults": max_results})
    google.record_quota(db, "videos.list")
    out = []
    for item in data.get("items", []):
        signal = _video_signal(item)
        signal.url = f"https://www.youtube.com/watch?v={signal.external_id}"
        out.append(signal)
    return out


def upload_reserve(db: Session) -> int:
    """Quota kept for uploads: at least QUOTA_RESERVE, more when more Shorts wait to go out today."""
    from ..publishing import schedule

    return max(QUOTA_RESERVE, schedule.youtube_uploads_waiting(db) * google.UPLOAD_COST)


def youtube_search(db: Session, auth: youtube.Auth, query: str, region: str, *, days: int = 7,
                   creative_commons: bool = False, channel_id: str | None = None, max_results: int = 10,
                   duration: str | None = None) -> list[Signal]:
    """Most viewed recent videos for a query (``search.list`` + one ``videos.list`` for their numbers,
    tags and category). ``duration``: YouTube's ``videoDuration`` filter (``short`` = under 4 minutes)."""
    if google.quota_remaining(db) < upload_reserve(db) + google.QUOTA_COST["search.list"]:
        raise PlatformError("youtube", "Saving today's YouTube quota for uploads; searches resume tomorrow.",
                            reason="quota_reserve")
    params = {"part": "snippet", "q": query, "type": "video", "order": "viewCount", "regionCode": region,
              "maxResults": max_results,
              "publishedAfter": (utcnow() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if creative_commons:
        params["videoLicense"] = "creativeCommon"
    if channel_id:
        params["channelId"] = channel_id
    if duration:
        params["videoDuration"] = duration
    found = youtube._get(auth, "search", params)
    google.record_quota(db, "search.list")
    snippets = {item["id"]["videoId"]: item.get("snippet") or {} for item in found.get("items", [])
                if (item.get("id") or {}).get("videoId")}
    if not snippets:
        return []
    details = youtube.statistics(auth, list(snippets), parts="snippet,statistics,contentDetails,status")
    google.record_quota(db, "videos.list")
    out = []
    for video_id, snippet in snippets.items():
        item = {**details.get(video_id, {}), "id": video_id}
        # The video's own snippet has its tags and category; search results only have a short one.
        signal = _video_signal(item, snippet={**snippet, **(item.get("snippet") or {})})
        signal.url = f"https://www.youtube.com/watch?v={video_id}"
        out.append(signal)
    return out


def pinterest_keywords(db: Session, region: str) -> list[Signal]:
    from ..platforms import pinterest

    account = db.execute(select(SocialAccount).where(SocialAccount.platform == "pinterest",
                                                     SocialAccount.status == "connected")).scalars().first()
    if account is None:
        raise PlatformError("pinterest", "Connect a Pinterest account to read Pinterest trends.", reason="not_connected")
    rows = pinterest.trends(pinterest.access_token(db, account), region)
    return [Signal(platform="pinterest", kind="keyword", external_id=row["keyword"][:200], title=row["keyword"],
                   velocity=float(row.get("pct_growth_wow") or 0.0), keywords=[row["keyword"].lower()]) for row in rows]


def scan(db: Session, cfg) -> tuple[list[Signal], list[str]]:
    """Trending signals for the configured platforms, stored for the Autopilot page; plus notes on
    what could not be read and why."""
    signals: list[Signal] = []
    notes: list[str] = []
    wants_videos = "trending_videos" in cfg.sources
    if "youtube" in cfg.scan_platforms:
        auth = youtube_auth(db)
        if auth is None:
            notes.append("YouTube trends skipped: connect your YouTube channel or add a YouTube API key.")
        else:
            try:
                # The chart costs 1 unit at any size; the trending-videos source looks at more of it.
                signals += youtube_trending(db, auth, cfg.region, max_results=50 if wants_videos else 25)
            except PlatformError as exc:
                notes.append(f"YouTube trending chart unavailable: {exc}")
            searching = True
            for topic in cfg.topics[:3]:
                try:
                    signals += youtube_search(db, auth, topic, cfg.region)
                except PlatformError as exc:
                    notes.append(f"YouTube search for “{topic}” skipped: {exc}")
                    searching = False
                    break
            if wants_videos and searching:
                # YouTube has no Shorts chart: the most viewed short videos tagged #shorts this week
                # (with a niche: one niche topic per run, in turn).
                query = f"{_turn(db, cfg.topics)} #shorts" if cfg.topics else "#shorts"
                try:
                    signals += youtube_search(db, auth, query, cfg.region, days=7, duration="short", max_results=25)
                except PlatformError as exc:
                    notes.append(f"Trending Shorts search skipped: {exc}")
    if "pinterest" in cfg.scan_platforms:
        try:
            signals += pinterest_keywords(db, cfg.region)
        except PlatformError as exc:
            notes.append(f"Pinterest trends unavailable: {exc}")
    notes.append("TikTok and Instagram give apps no trending feed, so they aren't scanned (their trends show up on "
                 "YouTube and Pinterest too).")
    # The same video can be in the chart and in a search: count it once.
    seen: set[tuple[str, str, str]] = set()
    signals = [s for s in signals if (s.platform, s.kind, s.external_id) not in seen
               and not seen.add((s.platform, s.kind, s.external_id))]
    store(db, signals, cfg.region)
    return signals, notes


def _turn(db: Session, topics: list[str]) -> str:
    """One niche topic per run, in turn."""
    runs = db.scalar(select(func.count()).select_from(AutomationRun)) or 1
    return topics[(runs - 1) % len(topics)]


def store(db: Session, signals: list[Signal], region: str) -> None:
    now = utcnow()
    for s in signals:
        row = db.execute(select(TrendSignal).where(TrendSignal.platform == s.platform, TrendSignal.kind == s.kind,
                                                   TrendSignal.external_id == s.external_id)).scalar_one_or_none()
        if row is None:
            row = TrendSignal(platform=s.platform, kind=s.kind, external_id=s.external_id, first_seen_at=now)
            db.add(row)
        row.title, row.url, row.channel, row.region = s.title[:2000], s.url, s.channel, region
        row.views, row.likes, row.comments, row.velocity = s.views, s.likes, s.comments, s.velocity
        row.keywords, row.license, row.published_at, row.scanned_at = s.keywords, s.license, s.published_at, now
    db.flush()


def weight(signal: Signal) -> float:
    """How strongly a signal says "trending now": log of views per hour (or of keyword growth)."""
    return math.log1p(max(0.0, signal.velocity or 0.0))
