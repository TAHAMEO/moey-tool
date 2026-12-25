"""What goes to the owner's phone, and what comes back (0.8.4).

One quiet thread in the worker: it asks for the owner's new messages, answers them through Brain Chat (the same assistant,
the same rules and safety stops), and sends the news the owner chose in Settings → Phone messages. Without a connected
phone it only looks at its settings once in a while.
"""

from __future__ import annotations

import logging
import re
import tempfile
import threading
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from ..brain import companion
from ..db.base import session_scope, utcnow
from ..db.models import Clip, Conversation, MediaAsset, Render, User
from ..platforms.http import PlatformError
from ..platforms.zernio import parse_time
from ..services import app_settings, daily_report
from ..storage import get_storage
from . import store, telegram, whatsapp

log = logging.getLogger(__name__)
CHANNELS = {"whatsapp": whatsapp, "telegram": telegram}
MAX_CLIPS = 3
LOCK = "clipforge:messenger"
_KIND = {"ready": "shorts_ready", "done": "shorts_ready", "posted": "posted", "problem": "problems"}


def _name() -> str:
    with session_scope() as db:
        return companion.name(db)


def hello() -> str:
    return (f"Hi! I'm {_name()}, your CLIPFORGE assistant. I'll write here when Shorts are ready, posted or need you. "
            "You can also write to me, in English, Hindi or Hinglish: send a video link, or ask “what are you doing?”.")


# ------------------------------------------------------------------ videos small enough for a message
def small_copy(source: Path, folder: Path, max_mb: float) -> Path | None:
    """The clip itself when it fits, else a 720p copy for the message only (what gets posted is never touched)."""
    from ..media import ffmpeg_tools

    if source.stat().st_size <= max_mb * 1e6:
        return source
    length = float(ffmpeg_tools.probe(source).duration_s or 0)
    if not 0 < length <= 600:
        return None
    rate = int(min(6000, (max_mb - 1.0) * 8000 / length - 128))
    if rate < 350:
        return None
    out = folder / f"{source.stem}-phone.mp4"
    ffmpeg_tools.run(["-i", str(source), "-vf", "scale='if(gt(iw,ih),-2,720)':'if(gt(iw,ih),720,-2)'", "-c:v", "libx264", "-preset", "veryfast",
                      "-b:v", f"{rate}k", "-maxrate", f"{int(rate * 1.15)}k", "-bufsize", f"{rate * 2}k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                      "-movflags", "+faststart", str(out)], duration_s=length)
    return out if out.exists() and out.stat().st_size <= (max_mb + 0.4) * 1e6 else None


def _clips(project_id: str) -> list[tuple[str, Path]]:
    with session_scope() as db:
        rows = db.execute(select(Clip, Render).join(Render, Render.clip_id == Clip.id)
                          .where(Clip.project_id == uuid.UUID(project_id), Render.status == "done", Render.video_asset_id.is_not(None))
                          .order_by(Clip.rank, Render.created_at.desc())).all()
        out, seen = [], set()
        for clip, render in rows:
            asset = db.get(MediaAsset, render.video_asset_id)
            if clip.id in seen or asset is None:
                continue
            seen.add(clip.id)
            path = Path(get_storage().local_path(asset.storage_key))
            if path.exists():
                out.append((f"Clip {clip.rank}: {clip.title or 'untitled'}", path))
        return out[:MAX_CLIPS]


# ------------------------------------------------------------------ in
def _conversation(channel: str, user_id: uuid.UUID) -> uuid.UUID:
    title = "On WhatsApp" if channel == "whatsapp" else "On Telegram"
    with session_scope() as db:
        row = db.execute(select(Conversation).where(Conversation.user_id == user_id, Conversation.title == title)
                         .order_by(Conversation.updated_at.desc())).scalars().first()
        if row is None:
            row = Conversation(user_id=user_id, title=title)
            db.add(row)
            db.flush()
        return row.id


def _answer(channel: str, state: dict, text: str) -> str:
    from ..brain.chat import handle_message

    user_id = uuid.UUID(state["user_id"])
    with session_scope() as db:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            return "The CLIPFORGE account this phone was connected with is gone. Connect the phone again in Settings."
        db.expunge(user)
        zone = daily_report.zone_for(db, None).key
    text = companion.without_name(text, _names())
    return handle_message(_conversation(channel, user_id), user, text or "hello", timezone=zone)["content"]


def _names() -> list[str]:
    with session_scope() as db:
        return companion.names(db)


def receive(channel: str, state: dict, *, two_way: bool) -> int:
    """Read and answer the owner's new messages. Returns how many there were."""
    module = CHANNELS[channel]
    seen = list(state.get("seen") or [])
    first = channel == "whatsapp" and "seen" not in state
    fresh = [m for m in module.incoming(state) if m["id"] not in seen]
    if not fresh and not first:
        return 0
    # Remembered before answering: a crash loses one answer, but never carries an order out twice.
    seen = [*seen, *(m["id"] for m in fresh)][-60:]
    last = max((m["at"] for m in fresh), default=None)
    state.update(store.change(channel, {"seen": seen, **({"last_in": last} if last else {})}) or {})
    if first or any(m.get("hello") for m in fresh):
        module.send(state, hello())  # the first message is only the "yes, this is my phone"
        return len(fresh)
    for m in fresh:
        if not two_way:
            continue
        if not m["text"].strip():
            module.send(state, "I can read text and links here. Send me a link to the video, or attach the file in CLIPFORGE.")
            continue
        try:
            reply = _answer(channel, state, m["text"][:4000])
        except Exception:
            log.exception("A message from the phone could not be answered")
            reply = "Something went wrong while I was working on that. Have a look at CLIPFORGE on your computer."
        module.send(state, reply, key=f"clipforge-re-{m['id']}"[:100])
    return len(fresh)


# ------------------------------------------------------------------ out
def deliver(channel: str, state: dict, prefs: app_settings.MessengerSettings) -> int:
    """Send what is new since the last time. Returns how many messages went out."""
    module, now = CHANNELS[channel], utcnow()
    since = parse_time(state.get("since")) or now
    told = list(state.get("told") or [])
    with session_scope() as db:
        news = [n for n in companion.news(db, since) if n["id"] not in told]
        zone = daily_report.zone_for(db, None)
        local = now.astimezone(zone)
        daily = None
        if prefs.daily_hour >= 0 and local.hour >= prefs.daily_hour and state.get("daily") != local.date().isoformat() \
                and (parse_time(state.get("connected_at")) or now) < now - timedelta(hours=1):
            daily = daily_report.build(db, zone=zone)["headline"] + "\n\n" + companion.tasks_text(companion.tasks(db, zone))
    wanted = [n for n in news if getattr(prefs, _KIND.get(n["kind"], "problems"))]
    if not news and not daily:
        return 0
    if channel == "whatsapp" and (wanted or daily) and not whatsapp.can_write(state):
        whatsapp.ask_again(state)  # it stays new until the owner answered
        return 0
    sent = 0
    for n in wanted:
        clips = _clips(n["project_id"]) if n["kind"] == "ready" and prefs.send_videos and n.get("project_id") else []
        module.send(state, n["text"] + (" Write “post them at the best time”, or name the clips you want." if n["kind"] == "ready" else "")
                    + (f"\n{n['href']}" if str(n.get("href") or "").startswith("https://") else ""), key=f"clipforge-news-{n['id']}"[:120])
        sent += 1
        told.append(n["id"])
        store.change(channel, {"told": told[-80:]})
        with tempfile.TemporaryDirectory(prefix="clipforge-phone-") as folder:
            for i, (title, path) in enumerate(clips):
                try:
                    small = small_copy(path, Path(folder), module.MAX_VIDEO_MB)
                    if small is not None:
                        module.send(state, title, video=small, key=f"clipforge-news-{n['id']}-{i}"[:120])
                        sent += 1
                except PlatformError:
                    raise
                except Exception as exc:  # noqa: BLE001 - the words arrived; the clip is in the app
                    log.warning("A clip could not be sent to the phone: %s", exc)
    if daily:
        module.send(state, daily)
        sent += 1
        store.change(channel, {"daily": local.date().isoformat()})
    told += [n["id"] for n in news if n["id"] not in told]
    newest = max([parse_time(n["at"]) for n in news], default=since)
    store.change(channel, {"told": told[-80:], "since": max(since, newest).isoformat(), "problem": None})
    return sent


def tick(channel: str) -> int:
    """One look at one phone. Returns how much happened (0: quiet)."""
    state = store.load().get(channel)
    if not state:
        return 0
    with session_scope() as db:
        prefs = app_settings.get_section(db, "messenger")
    try:
        if channel == "whatsapp":
            expires = parse_time(state.get("expires_at"))
            if state.get("status") != "active" or (expires and expires < utcnow() + timedelta(hours=1)):
                state = whatsapp.check() or {}
                if state.get("status") == "expired":
                    whatsapp.ask_again(state)
                    return 0
        elif state.get("status") == "pending":
            telegram.incoming(state)  # the one-time code
            if state.get("status") == "active":
                state = store.change(channel, {"connected_at": utcnow().isoformat(), "since": utcnow().isoformat()})
                telegram.send(state, hello())
                return 1
            return 0
        if state.get("status") != "active":
            return 0
        if not state.get("connected_at"):
            state = store.change(channel, {"connected_at": utcnow().isoformat()})
        done = receive(channel, state, two_way=prefs.two_way)
        done += deliver(channel, store.load().get(channel) or state, prefs)
        if state.get("problem"):
            store.change(channel, {"problem": None})
        return done
    except PlatformError as exc:
        log.info("%s: %s", channel, exc)
        if exc.reason != "closed":
            store.change(channel, {"problem": str(exc)[:300]})
        return 0


def _locked() -> bool:
    """Only one worker talks to the phone."""
    from ..services import redis_client

    client, me = redis_client.get_redis(), _ME
    if client is None:  # the Windows app runs without Redis, with one worker
        return True
    return bool(client.set(LOCK, me, nx=True, ex=90)) or (client.get(LOCK) in (me, me.encode()) and bool(client.expire(LOCK, 90)))


_ME = uuid.uuid4().hex


def run(stop: threading.Event) -> None:
    """The worker's messenger thread: every few seconds while the owner is writing, else calmly."""
    active_until = utcnow()
    while not stop.is_set():
        pause = 20.0
        try:
            state = store.load()
            if state and _locked():
                happened = sum(tick(c) for c in CHANNELS if c in state)
                if happened:
                    active_until = utcnow() + timedelta(minutes=5)
                pending = any(s.get("status") == "pending" for s in state.values())
                pause = 4.0 if pending or utcnow() < active_until else 15.0
        except Exception as exc:  # noqa: BLE001 - a phone must never stop the work
            log.warning("Messages to the phone wait: %s", exc.__class__.__name__)
            pause = 45.0
        stop.wait(pause)


def status() -> dict:
    """For the page: what is connected, without keys and with most of the number hidden."""
    state = store.load()
    wa, tg = state.get("whatsapp"), state.get("telegram")
    out: dict = {"whatsapp": None, "telegram": None, "whatsapp_ready": whatsapp.may_use()}
    if wa:
        phone = wa.get("phone") or ""
        until = whatsapp.open_until(wa)
        number = re.sub(r"\D", "", wa.get("number") or "")
        out["whatsapp"] = {"phone": f"{phone[:3]}••••{phone[-3:]}", "status": wa.get("status"), "open": whatsapp.can_write(wa),
                           "open_until": until.isoformat() if until else None, "problem": wa.get("problem"),
                           "chat": f"https://wa.me/{number}?text=Hi" if number else None}
    if tg:
        out["telegram"] = {"bot": tg.get("bot"), "status": tg.get("status"), "link": telegram.link(tg), "problem": tg.get("problem")}
    return out


