"""Public channel pages (0.9.0): the owner's own new uploads for Autopilot, and which videos of other channels did far
better than usual. Only the public list of a channel is read (titles, lengths, views); no video is downloaded here."""

from __future__ import annotations

import logging
import re
import statistics
from typing import Any

from sqlalchemy.orm import Session

from ..db.base import session_scope, utcnow
from ..db.models import AppSetting

log = logging.getLogger(__name__)
OWN, OTHERS = "channels:own", "channels:others"
STRONG = 2.5          # times the channel's usual views
SEEN_KEPT = 400


class ChannelError(ValueError):
    pass


def page(link: str) -> str:
    """The channel's address without a tab: from a link, an @handle or a channel ID."""
    link = (link or "").strip()
    if re.fullmatch(r"UC[\w-]{22}", link):
        return f"https://www.youtube.com/channel/{link}"
    if re.fullmatch(r"@[\w.\-·]{2,60}", link):
        return f"https://www.youtube.com/{link}"
    m = re.match(r"(?:https?://)?(?:www\.|m\.)?youtube\.com/(@[^/?#\s]+|channel/UC[\w-]{22}|c/[^/?#\s]+|user/[^/?#\s]+)", link)
    if not m:
        raise ChannelError("That is not a YouTube channel. Paste its link (youtube.com/@name), its @name, or its channel ID.")
    return f"https://www.youtube.com/{m.group(1)}"


def listed(link: str, *, tab: str = "videos", most: int = 40) -> list[dict[str, Any]]:
    """The newest videos of a channel's tab: id, title, seconds, views, live. One light request, no download."""
    import yt_dlp

    from ..ingestion.public_download import _Log, deno_path, explain

    runtime = deno_path()
    options = {"extract_flat": "in_playlist", "playlistend": most, "skip_download": True, "quiet": True, "noprogress": True, "logger": _Log(), "socket_timeout": 20,
               "retries": 2, "extractor_retries": 1, "cookiefile": None, "usenetrc": False, "geo_bypass": False, "cachedir": False, "remote_components": [],
               "allowed_extractors": ["youtube.*"], "js_runtimes": {"deno": {"path": runtime}} if runtime else {"deno": {}}}
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(f"{page(link)}/{tab}", download=False) or {}
    except (yt_dlp.utils.DownloadError, yt_dlp.utils.ExtractorError) as exc:
        if re.search(r"does not have a .* tab|no videos|not found", str(exc), re.IGNORECASE):
            return []
        raise ChannelError(str(explain(str(exc)))) from exc
    channel = info.get("channel") or info.get("uploader") or info.get("title") or link
    return [{"id": e["id"], "title": str(e.get("title") or "")[:200], "seconds": e.get("duration"), "views": e.get("view_count"), "live": e.get("live_status"),
             "url": f"https://www.youtube.com/{'shorts/' + e['id'] if tab == 'shorts' else 'watch?v=' + e['id']}", "channel": channel, "channel_id": info.get("channel_id")}
            for e in info.get("entries") or [] if e and e.get("id")]


def _saved(db: Session, key: str) -> dict:
    row = db.get(AppSetting, key)
    return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


def _save(db: Session, key: str, value: dict) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value


# ------------------------------------------------------------------ the owner's own channel
def own_channel(db: Session, cfg) -> str:
    """The channel to watch: the one written in the settings, else the connected YouTube channel."""
    from sqlalchemy import select

    from ..db.models import SocialAccount

    if cfg.own_channel.strip():
        return page(cfg.own_channel)
    for a in db.execute(select(SocialAccount).where(SocialAccount.platform == "youtube", SocialAccount.status == "connected").order_by(SocialAccount.connected_at)).scalars():
        known = (a.meta or {}).get("platform_id") or a.external_account_id
        if re.fullmatch(r"UC[\w-]{22}", str(known or "")):
            return page(str(known))
    raise ChannelError("Write the link of your channel (Autopilot → My new videos), or connect your YouTube channel.")


def new_uploads(db: Session, cfg, *, lister=None) -> tuple[list[dict], str]:
    """Videos that are new on the owner's channel since the last look. The first look only remembers what is there, so
    switching this on never starts a pile of old videos."""
    channel = own_channel(db, cfg)
    rows = (lister or listed)(channel, most=15)
    state = _saved(db, OWN)
    first = state.get("channel") != channel
    seen = [] if first else list(state.get("seen") or [])
    ready = [r for r in rows if r.get("live") not in ("is_upcoming", "is_live", "post_live")]  # not yet a finished video: looked at again later
    fresh = [] if first else [r for r in ready if r["id"] not in seen and float(r.get("seconds") or 0) >= cfg.new_uploads_min_minutes * 60]
    seen = [*dict.fromkeys([*(r["id"] for r in ready), *seen])][:SEEN_KEPT]
    _save(db, OWN, {"channel": channel, "seen": seen, "looked_at": utcnow().isoformat(), "name": rows[0]["channel"] if rows else state.get("name")})
    note = f"Watching {rows[0]['channel'] if rows else channel}: new videos from now on become clips by themselves." if first else ""
    return list(reversed(fresh)), note  # oldest first


def forget(db: Session, video_id: str) -> None:
    """A new video that could not be started is new again at the next look."""
    state = _saved(db, OWN)
    _save(db, OWN, {**state, "seen": [s for s in state.get("seen") or [] if s != video_id]})


def own_state(db: Session) -> dict:
    state = _saved(db, OWN)
    return {k: state.get(k) for k in ("channel", "name", "looked_at")}


# ------------------------------------------------------------------ what works for others
def _kind(title: str) -> list[str]:
    low = title.lower()
    return [name for name, pattern in (
        ("a question", r"\?|^(why|how|what|who|when|is|are|can|do|does|kya|kyun|kaise)\b|क्यों|कैसे|क्या|کیوں|کیسے|کیا"), ("a number", r"\d"), ("“how to”", r"\bhow (to|i|we)\b|कैसे|کیسے"),
        ("“I …”: an own story", r"^(i|my|we)\b"), ("a warning or a mistake", r"\b(never|don'?t|stop|mistakes?|wrong|worst|avoid|warning)\b|गलती|غلطی"),
        ("a secret or the truth", r"\b(secrets?|truth|nobody|no one|hidden|real reason|exposed)\b|राज़|सच|راز|سچ"), ("a comparison", r"\bvs\.?\b|\bversus\b|\bbetter than\b"),
        ("money", r"[$€£₹]|\b(money|dollars?|rich|income|salary|profit)\b|पैसा|پیسہ"), ("CAPITALS", r"")) if (pattern and re.search(pattern, low)) or (name == "CAPITALS" and sum(w.isupper() and len(w) > 2 for w in title.split()) >= 2)]


def compare(rows: list[dict]) -> tuple[list[dict], float | None]:
    """(the videos that did far better than the channel's usual, the usual views). A channel too small to say: none."""
    counted = [r for r in rows if isinstance(r.get("views"), int | float) and r["views"] >= 0]
    if len(counted) < 8:
        return [], None
    usual = statistics.median(r["views"] for r in counted)
    if usual < 50:
        return [], usual
    strong = [{**r, "times": round(r["views"] / usual, 1), "why": _kind(r["title"])} for r in counted if r["views"] >= STRONG * usual]
    return sorted(strong, key=lambda r: -r["times"]), usual


def shared(strong: list[dict], every: list[dict]) -> list[str]:
    """What the strong ones have in common and the rest doesn't, in plain words; only clear differences."""
    out = []
    ids = {r["id"] for r in strong}
    rest = [r for r in every if r["id"] not in ids]
    if len(strong) < 4 or len(rest) < 8:
        return out
    for name in dict.fromkeys(k for r in strong for k in r["why"]):
        a = sum(name in r["why"] for r in strong) / len(strong)
        b = sum(name in _kind(r["title"]) for r in rest) / len(rest)
        if a >= 0.3 and a >= b + 0.15:
            out.append(f"{a:.0%} of the strong ones have {name} in the title (the others: {b:.0%}).")
    lengths, others = [r["seconds"] for r in strong if r.get("seconds")], [r["seconds"] for r in rest if r.get("seconds")]
    if len(lengths) >= 4 and len(others) >= 8:
        a, b = statistics.median(lengths), statistics.median(others)
        if a < 0.75 * b or a > 1.33 * b:
            show = lambda s: f"{s:.0f} seconds" if s < 120 else f"{s / 60:.0f} minutes"
            out.append(f"They are {'shorter' if a < b else 'longer'} than the others: {show(a)} instead of {show(b)}.")
    words = [len(r["title"].split()) for r in strong]
    before = [len(r["title"].split()) for r in rest]
    if abs(statistics.mean(words) - statistics.mean(before)) >= 2:
        out.append(f"Their titles are {'shorter' if statistics.mean(words) < statistics.mean(before) else 'longer'}: about {statistics.mean(words):.0f} words instead of {statistics.mean(before):.0f}.")
    return out


def look(links: list[str], *, progress=lambda *a: None, lister=None) -> dict:
    """The report about up to six channels; kept, so the page shows it again."""
    found, strong, every = [], {"videos": [], "shorts": []}, {"videos": [], "shorts": []}
    for n, link in enumerate(links[:6]):
        progress(0.05 + 0.9 * n / max(1, len(links)), "Looking at the channels")
        row: dict[str, Any] = {"link": link}
        try:
            for tab in ("videos", "shorts"):
                rows = (lister or listed)(link, tab=tab, most=50)
                better, usual = compare(rows)
                row.update({"name": rows[0]["channel"] if rows else row.get("name", link), f"usual_{tab}": usual, f"counted_{tab}": len(rows)})
                strong[tab] += better
                every[tab] += rows
        except ChannelError as exc:
            row["error"] = str(exc)
        found.append(row)
    report = {"channels": found, "made_at": utcnow().isoformat(),
              **{tab: {"strong": sorted(strong[tab], key=lambda r: -r["times"])[:24], "shared": shared(strong[tab], every[tab])} for tab in ("videos", "shorts")}}
    with session_scope() as db:
        _save(db, OTHERS, {"links": links[:6], "report": report})
    return report


def others(db: Session) -> dict:
    return _saved(db, OTHERS)
