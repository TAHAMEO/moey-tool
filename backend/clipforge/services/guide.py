"""The first-run guide ("Get started"): the five steps from a fresh install to the first post.

Each step is detected from what really happened (a video was added, a Short was rendered, an
account is connected, a Test passed, a post went out), never from which buttons were clicked, so
the guide stays right however the owner got there (Brain Chat, My Videos, Full automation…).
A step that is under way or has a problem says so, with the next thing to do.

Hiding the guide and finishing it are remembered per person, in an ``app_settings`` row named
``guide:<user id>`` (not a settings section: it is never listed with the settings). Someone who
had already done every step before this guide existed never sees it.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.base import utcnow
from ..db.models import (
    AppSetting,
    Clip,
    Job,
    OutputPackage,
    Project,
    ProviderConnection,
    Publication,
    Render,
    SocialAccount,
    WorkerHeartbeat,
)
from ..ingestion.urls import display_name
from ..jobs import queue
from .daily_report import cut, sentence

#: Where CLIPFORGE posts (the accounts a Test can check).
PUBLISH_PLATFORMS = ("youtube", "instagram", "tiktok", "facebook")
#: Render states that mean a Short was made (it may have been re-made or cleaned up since).
RENDERED = ("done", "superseded", "expired")
#: The optional rating step: how many 👍/👎 teach CLIPFORGE enough to notice a taste.
RATE_GOAL = 10

ACCOUNTS = "/settings#connections"


def _key(user_id: uuid.UUID) -> str:
    return f"guide:{user_id}"


def _state(db: Session, user_id: uuid.UUID) -> tuple[AppSetting | None, dict[str, Any]]:
    row = db.get(AppSetting, _key(user_id))
    return row, (dict(row.value) if row is not None and isinstance(row.value, dict) else {})


def _save(db: Session, user_id: uuid.UUID, row: AppSetting | None, state: dict[str, Any], *,
          keep_existing: bool = False) -> dict[str, Any]:
    """Store this person's guide state and return what is stored.

    The very first save can race: the menu and the page ask for the guide at the same moment, and both find
    nothing stored. The insert never fails on that: with ``keep_existing`` the other request's state is kept
    (and returned), otherwise it is replaced.
    """
    if row is not None:
        row.value = dict(state)  # a new object: JSON columns don't notice in-place changes
        row.updated_by = user_id
        db.flush()
        return dict(state)
    from sqlalchemy.dialects.postgresql import insert

    stmt = insert(AppSetting).values(key=_key(user_id), value=dict(state), updated_by=user_id)
    if keep_existing:
        stmt = stmt.on_conflict_do_nothing(index_elements=["key"])
    else:
        stmt = stmt.on_conflict_do_update(index_elements=["key"], set_={
            "value": stmt.excluded.value, "updated_by": user_id, "updated_at": utcnow()})
    db.execute(stmt)
    stored = db.execute(select(AppSetting.value).where(AppSetting.key == _key(user_id))).scalar_one()
    return dict(stored) if isinstance(stored, dict) else dict(state)


def _step(key: str, title: str, detail: str, *, done: bool = False, state: str | None = None,
          action: dict[str, str] | None = None, progress: dict[str, int] | None = None) -> dict[str, Any]:
    """``state``: done | todo | working (under way) | problem (needs the owner)."""
    return {"key": key, "title": title, "detail": detail, "done": done, "state": state or ("done" if done else "todo"),
            "action": action, "progress": progress}


def _quote(text: str | None, limit: int = 60) -> str:
    text = (text or "").strip() or "Untitled"
    return f"“{text[:limit]}{'…' if len(text) > limit else ''}”"


def _waiting_for_approval(db: Session) -> list[Job]:
    rows = db.execute(select(Job).where(Job.type == "workflow.video", Job.status == "waiting")
                      .order_by(Job.created_at.desc()).limit(20)).scalars().all()
    return [j for j in rows if ((j.checkpoint or {}).get("waiting") or {}).get("type") == "approval"]


def _speech_engines(db: Session) -> list[str] | None:
    """What the running media workers can recognise speech with; None when no media worker reported."""
    since = utcnow() - timedelta(seconds=90)
    workers = [w for w in db.execute(select(WorkerHeartbeat).where(WorkerHeartbeat.seen_at >= since)).scalars()
               if "media" in (w.queues or "").split(",")]
    if not workers:
        return None
    return sorted({e for w in workers for e in (w.capabilities or {}).get("transcription", [])})


# ------------------------------------------------------------------ the steps
def _video_step(db: Session) -> dict[str, Any]:
    latest = db.execute(select(Project).order_by(Project.created_at.desc()).limit(1)).scalars().first()
    if latest is not None:
        return _step("video", "Add a video", f"Added: {_quote(latest.title)}.", done=True)
    return _step("video", "Add a video",
                 "Paste a YouTube link, or attach a video file, in Brain Chat. Then say what you want, "
                 "for example “Make 3 Shorts from this”.",
                 action={"label": "Open Brain Chat", "href": "/"})


def _shorts_step(db: Session) -> dict[str, Any]:
    made = db.execute(select(func.count(func.distinct(Render.clip_id))).where(Render.status.in_(RENDERED))).scalar_one()
    if made:
        return _step("shorts", "Make Shorts", f"{made} Short{'s' if made != 1 else ''} made so far.", done=True,
                     action={"label": "See them in My Videos", "href": "/videos"})
    working = db.execute(select(Job).where(Job.type == "workflow.video", Job.status.in_(queue.ACTIVE),
                                           Job.parent_id.is_(None))
                         .order_by(Job.created_at.desc()).limit(1)).scalars().first()
    if working is not None and working.project_id:
        project = db.get(Project, working.project_id)
        return _step("shorts", "Make Shorts",
                     f"Working on {_quote(project.title if project else None)}: {working.status_label}. "
                     "The first video takes a few minutes.",
                     state="working", action={"label": "Follow it", "href": f"/videos/{working.project_id}"})
    latest = db.execute(select(Project).order_by(Project.created_at.desc()).limit(1)).scalars().first()
    if latest is not None and latest.status == "failed":
        error = (latest.errors or [{}])[-1] if latest.errors else {}
        reason = cut(error.get("message") or latest.status_label or "it failed", 220)
        return _step("shorts", "Make Shorts",
                     f"Your last video could not be made: {sentence(reason)} Try another video, or press Retry on it.",
                     state="problem", action={"label": "Open the video", "href": f"/videos/{latest.id}"})
    return _step("shorts", "Make Shorts",
                 "After you add a video, CLIPFORGE finds the best moments and makes vertical Shorts with "
                 "captions by itself.")


def _accounts(db: Session) -> list[SocialAccount]:
    return list(db.execute(select(SocialAccount).where(SocialAccount.platform.in_(PUBLISH_PLATFORMS))
                           .order_by(SocialAccount.connected_at)).scalars())


def _account_label(account: SocialAccount) -> str:
    name = (account.display_name or "").strip()
    return f"{display_name(account.platform)} ({name})" if name and name.lower() != account.platform else \
        display_name(account.platform)


def _connect_step(accounts: list[SocialAccount]) -> dict[str, Any]:
    working = [a for a in accounts if a.status == "connected"]
    if working:
        names = ", ".join(_account_label(a) for a in working[:3]) + (" and more" if len(working) > 3 else "")
        title = "Connect YouTube" if any(a.platform == "youtube" for a in working) else "Connect an account"
        return _step("connect", title, f"Connected: {names}.", done=True)
    if accounts:
        return _step("connect", "Connect YouTube",
                     f"{_account_label(accounts[0])} needs reconnecting: it stopped accepting CLIPFORGE's sign-in.",
                     state="problem", action={"label": "Reconnect", "href": ACCOUNTS})
    return _step("connect", "Connect YouTube",
                 "Settings → Accounts → Connect all: one sign-in for YouTube, Instagram, TikTok and Facebook, "
                 "without keys (two accounts are free). Or connect one with your own app.",
                 action={"label": "Connect an account", "href": ACCOUNTS})


def _last_test(account: SocialAccount) -> dict[str, Any] | None:
    test = (account.meta or {}).get("last_test")
    return test if isinstance(test, dict) and test.get("at") else None


def _test_step(accounts: list[SocialAccount], posted: bool) -> dict[str, Any]:
    tests = sorted(((a, t) for a in accounts if (t := _last_test(a))), key=lambda pair: str(pair[1]["at"]))
    passed = [(a, t) for a, t in tests if t.get("ok")]
    if passed:
        account, _test = passed[-1]
        return _step("test", "Press Test", f"The test passed: CLIPFORGE can post to {display_name(account.platform)}.",
                     done=True)
    if posted:
        return _step("test", "Press Test", "Posting works: a Short already went out.", done=True)
    if tests:
        account, test = tests[-1]
        summary = cut(str(test.get("summary") or "it did not pass").removeprefix("Not working: "), 220)
        return _step("test", "Press Test", f"The last test of {display_name(account.platform)} said: {sentence(summary)}",
                     state="problem", action={"label": "Open Accounts", "href": ACCOUNTS})
    if not any(a.status == "connected" for a in accounts):
        return _step("test", "Press Test", "Connect an account first. Then press Test next to it to check it works.")
    return _step("test", "Press Test",
                 "Settings → Accounts → Test. Start with Quick check (nothing is uploaded), then Test upload "
                 "(a private test video that is never posted).",
                 action={"label": "Test the account", "href": ACCOUNTS})


def _publish_step(db: Session, privacy: str) -> dict[str, Any]:
    first = db.execute(select(Publication).where(Publication.status == "published")
                       .order_by(Publication.published_at).limit(1)).scalars().first()
    if first is not None:
        package = db.get(OutputPackage, first.package_id)
        title = package.title if package is not None else None
        return _step("publish", "Publish your first Short",
                     f"First post: {_quote(title)} on {display_name(first.platform)}.", done=True)
    inbox = db.execute(select(OutputPackage).where(OutputPackage.status == "in_inbox")
                       .order_by(OutputPackage.updated_at.desc()).limit(1)).scalars().first()
    if inbox is not None:  # sent as a draft: the owner posts it from the TikTok app
        return _step("publish", "Publish your first Short",
                     f"{_quote(inbox.title)} is in your TikTok inbox: open TikTok to finish posting it.",
                     state="working")
    waiting = _waiting_for_approval(db)
    if waiting:
        return _step("publish", "Publish your first Short",
                     "Your Shorts are waiting for your OK. Open the video, pick the Shorts you like and press Approve.",
                     action={"label": "Review the Shorts", "href": f"/videos/{waiting[0].project_id}"})
    scheduled = db.execute(select(OutputPackage).where(OutputPackage.status == "scheduled")
                           .order_by(OutputPackage.scheduled_at.asc().nulls_last()).limit(1)).scalars().first()
    if scheduled is not None:
        return _step("publish", "Publish your first Short",
                     f"{_quote(scheduled.title)} is scheduled for {display_name(scheduled.platform)}.",
                     state="working", action={"label": "See upcoming posts", "href": "/schedule"})
    failed = db.execute(select(OutputPackage).where(OutputPackage.status.in_(("failed", "missed")))
                        .order_by(OutputPackage.updated_at.desc()).limit(1)).scalars().first()
    if failed is not None:
        return _step("publish", "Publish your first Short",
                     f"{_quote(failed.title)} did not go out to {display_name(failed.platform)}. The report says why "
                     "and what to do.",
                     state="problem", action={"label": "See what happened", "href": "/today"})
    note = {"private": " On YouTube, new posts are private (only you can see them) until you change it in "
                       "Settings → Publishing.",
            "unlisted": " On YouTube, new posts are unlisted (only people with the link can see them) until you "
                        "change it in Settings → Publishing."}.get(privacy, "")
    return _step("publish", "Publish your first Short",
                 "Open a finished Short in My Videos and press Publish, or say “publish clip 1” in Brain Chat." + note,
                 action={"label": "Open My Videos", "href": "/videos"})


def _extras(db: Session) -> list[dict[str, Any]]:
    ai = db.execute(select(ProviderConnection).where(ProviderConnection.enabled.is_(True))
                    .order_by(ProviderConnection.created_at).limit(1)).scalars().first()
    rated = db.execute(select(func.count()).select_from(Clip).where(Clip.rating.is_not(None))).scalar_one()
    return [
        _step("ai", "Turn on AI (optional)", f"AI is on: {ai.name}." if ai else
              "Better titles, smarter picks and answers in Brain Chat. Local AI is free and runs on this PC.",
              done=ai is not None, action=None if ai else {"label": "Open AI Connections", "href": "/connections"}),
        _step("rate", f"Rate {RATE_GOAL} clips with 👍 or 👎 (optional)",
              (f"{min(rated, RATE_GOAL)} of {RATE_GOAL} rated. " if rated < RATE_GOAL else f"{rated} clips rated. ")
              + "Press 👍 or 👎 under each clip in My Videos. CLIPFORGE learns what you like.",
              done=rated >= RATE_GOAL, action=None if rated >= RATE_GOAL else {"label": "Open My Videos", "href": "/videos"},
              progress={"value": min(rated, RATE_GOAL), "goal": RATE_GOAL}),
    ]


# ------------------------------------------------------------------ the guide
def build(db: Session, user_id: uuid.UUID, *, admin: bool = False) -> dict[str, Any]:
    """The guide for this person; records when it was first finished."""
    from . import app_settings

    accounts = _accounts(db)
    posted = db.execute(select(Publication.id).where(Publication.status == "published").limit(1)).first() is not None
    privacy = app_settings.get_section(db, "publishing").default_privacy
    steps = [_video_step(db), _shorts_step(db), _connect_step(accounts), _test_step(accounts, posted),
             _publish_step(db, privacy)]
    notes: list[str] = []
    engines = _speech_engines(db)
    if engines == []:  # media workers run, but none can recognise speech yet
        if get_settings().auto_download_speech_model:
            notes.append("The first video takes longer: CLIPFORGE downloads its speech model once (about 1.6 GB).")
        elif admin:
            steps.insert(0, _step("speech", "Install the speech-recognition model",
                                  "On the server: docker compose exec worker clipforge download-models --vosk"))
        else:
            notes.append("No speech-recognition model is installed yet: ask an admin to install one.")

    done = sum(1 for s in steps if s["done"])
    finished = done == len(steps)
    row, state = _state(db, user_id)
    now = utcnow().isoformat()
    if row is None:
        state = {"seen_at": now}
        if finished:  # everything was done before the guide existed: never show it
            state.update(finished_at=now, hidden_at=now)
        state = _save(db, user_id, row, state, keep_existing=True)
    elif finished and not state.get("finished_at"):
        state["finished_at"] = now
        state = _save(db, user_id, row, state)
    next_step = next((s for s in steps if not s["done"]), None)
    return {"steps": steps, "extras": _extras(db), "notes": notes, "done": done, "total": len(steps),
            "finished": finished, "hidden": bool(state.get("hidden_at")), "finished_at": state.get("finished_at"),
            "next": next_step["key"] if next_step else None}


def set_hidden(db: Session, user_id: uuid.UUID, hidden: bool) -> None:
    row, state = _state(db, user_id)
    if hidden:
        state["hidden_at"] = utcnow().isoformat()
    else:
        state.pop("hidden_at", None)
    _save(db, user_id, row, state)
