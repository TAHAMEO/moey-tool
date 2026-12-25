"""Several accounts per platform, each getting DIFFERENT Shorts.

For each finished Short and each platform, the account is the one whose topics (Settings → Full
automation → accounts) fit the Short best; ties go to the account with the fewest posts coming up,
so a project's Shorts spread across accounts instead of the same Short going to every account (which
platforms treat as duplicate content). Each post gets the account's next free slot: its best hours
(learned from its own analytics, else the platform's studied hours for that weekday), at least 3 hours apart, within
the platform's daily limit for that account.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import Clip, OutputPackage, SocialAccount
from ..publishing import best_time, schedule
from .topics import mentions

log = logging.getLogger(__name__)

MIN_GAP = timedelta(hours=3)


def accounts(db: Session, platform: str) -> list[SocialAccount]:
    """Connected accounts of a platform that take part in Full automation."""
    rows = db.execute(select(SocialAccount).where(SocialAccount.platform == platform, SocialAccount.status == "connected")
                      .order_by(SocialAccount.connected_at)).scalars().all()
    return [a for a in rows if ((a.meta or {}).get("automation") or {}).get("enabled", True)]


def fit(account: SocialAccount, text: str) -> int:
    topics = ((account.meta or {}).get("automation") or {}).get("topics") or []
    return sum(1 for t in topics if mentions(t, text))


def upcoming(db: Session, account: SocialAccount) -> int:
    return db.execute(select(func.count()).select_from(OutputPackage).where(
        OutputPackage.account_id == account.id, OutputPackage.status == "scheduled",
        OutputPackage.scheduled_at >= utcnow())).scalar_one()


def next_slot(db: Session, package: OutputPackage, learned: dict | None = None, *, after: datetime | None = None,
              days: int = 14) -> datetime | None:
    """The first free good time for this package's account (publishing/best_time.py: the account's own best hours
    when they are known, else the studied hours of its platform and weekday)."""
    return best_time.next_slot(db, package, learned=learned, after=after, days=days, gap=MIN_GAP)


def assign(db: Session, project_id: uuid.UUID, package_ids: list[str], learned: dict | None = None) -> tuple[dict, list[str]]:
    """Give each approved package an account and a time. Returns ({package_id: iso time}, notes)."""
    learned = learned or {}
    times: dict[str, str] = {}
    notes: list[str] = []
    packages = [db.get(OutputPackage, uuid.UUID(pid)) for pid in package_ids]
    clips = {p.clip_id: db.get(Clip, p.clip_id) for p in packages if p is not None}
    order = sorted((p for p in packages if p is not None), key=lambda p: (clips[p.clip_id].rank, p.platform))
    given: dict[uuid.UUID, int] = {}
    for package in order:
        clip = clips[package.clip_id]
        candidates = accounts(db, package.platform)
        if not candidates:
            notes.append(f"No {package.platform} account takes part in Full automation; clip {clip.rank} waits.")
            continue
        text = f"{clip.title or ''} {clip.transcript_text or ''}"
        best = max(candidates, key=lambda a: (fit(a, text), -(upcoming(db, a) + given.get(a.id, 0)), -a.connected_at.timestamp()))
        package.account_id = best.id
        when = next_slot(db, package, learned)
        if when is None:
            notes.append(f"{best.display_name} has no free posting slot in the next two weeks; clip {clip.rank} waits.")
            continue
        try:
            with db.begin_nested():
                times[str(package.id)] = schedule.apply(db, package, when).isoformat()
            given[best.id] = given.get(best.id, 0) + 1
        except schedule.ScheduleError as exc:
            notes.append(f"Clip {clip.rank} ({package.platform}) not scheduled: {exc}")
    return times, notes
