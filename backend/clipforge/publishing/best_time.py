"""When to post (0.8.4): the hours at which posts did best, per platform and weekday.

Three sources, the owner's own results first:

1. what this account's own Shorts showed (automation/learn.py: the local hours with the most views);
2. published studies, as local time, best first: Buffer's (1.8 million YouTube videos, Shorts listed apart; 9.6 million
   Instagram posts; 7.1 million TikTok posts; 14 million Facebook posts), all read in 2026;
3. 12:00, 18:00 and 21:00, when the owner switches the studies off (Settings → Publishing → Best times).

These are averages of other people's accounts, not a rule of a platform: neither YouTube nor Instagram publishes a "best
hour", and what a clip shows matters more than its minute. The answers say so.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import OutputPackage, SocialAccount
from ..ingestion.urls import display_name
from ..services import app_settings
from . import schedule

SIMPLE = (12, 18, 21)
MIN_GAP = timedelta(minutes=55)
#: Monday … Sunday, each day's three best hours, best first.
STUDIES: dict[str, tuple[tuple[int, int, int], ...]] = {
    "youtube": ((20, 17, 18), (20, 21, 19), (19, 20, 21), (19, 20, 21), (16, 18, 19), (19, 11, 18), (19, 20, 17)),
    "instagram": ((19, 18, 20), (19, 15, 17), (12, 18, 8), (9, 8, 7), (22, 21, 6), (21, 22, 20), (21, 22, 20)),
    "tiktok": ((13, 11, 8), (6, 22, 7), (22, 6, 21), (13, 22, 6), (18, 22, 20), (17, 16, 15), (9, 13, 12)),
    "facebook": ((21, 22, 19), (8, 19, 7), (8, 9, 18), (9, 8, 10), (8, 7, 6), (22, 6, 21), (10, 9, 8)),
}
#: The strongest slots of the whole week: (weekday, hour), best first.
TOP = {"youtube": ((4, 16), (4, 18), (4, 19)), "instagram": ((3, 9), (2, 12), (2, 18)),
       "tiktok": ((6, 9), (0, 13), (5, 17)), "facebook": ((3, 9), (2, 8), (6, 10))}
SOURCE = {"youtube": "Buffer's study of 1.8 million YouTube videos", "instagram": "Buffer's study of 9.6 million Instagram posts",
          "tiktok": "Buffer's study of 7.1 million TikTok posts", "facebook": "Buffer's study of 14 million Facebook posts"}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def learned_hours(db: Session, account_id, learned: dict | None = None) -> list[int]:
    from ..automation import learn

    learned = learn.load(db) if learned is None else learned
    return [int(h) for h in (learned.get("hours") or {}).get(str(account_id)) or [] if 0 <= int(h) <= 23][:3]


def hours(db: Session, platform: str, day: date, *, account_id=None, learned: dict | None = None) -> tuple[int, ...]:
    """This day's hours (local), best first."""
    own = learned_hours(db, account_id, learned) if account_id else []
    if own:
        return tuple(own)
    if not app_settings.get_section(db, "publishing").best_times or platform not in STUDIES:
        return SIMPLE
    return STUDIES[platform][day.weekday()]


def next_slot(db: Session, package: OutputPackage, *, learned: dict | None = None, after: datetime | None = None,
              days: int = 14, soonest: bool = True, gap: timedelta = MIN_GAP) -> datetime | None:
    """The next free good time for this package's account: ``soonest``, or the day's best hour first."""
    tz = schedule.zone(db)
    start = max(after or utcnow(), utcnow()) + timedelta(minutes=20)
    limit = schedule.daily_limit(db, package.platform)
    taken = [t for (t,) in db.execute(select(OutputPackage.scheduled_at).where(
        OutputPackage.account_id == package.account_id, OutputPackage.platform == package.platform,
        OutputPackage.status == "scheduled", OutputPackage.id != package.id, OutputPackage.scheduled_at.is_not(None))).all()]
    day = start.astimezone(tz).date()
    for _ in range(days):
        good = hours(db, package.platform, day, account_id=package.account_id, learned=learned)
        for hour in sorted(good) if soonest else good:
            when = datetime.combine(day, time(hour, 7), tz).astimezone(UTC)
            if when < start or any(abs(when - t) < gap for t in taken):
                continue
            if schedule.day_load(db, package.platform, when, tz, exclude=package.id, account_id=package.account_id) >= limit:
                break
            return when
        day += timedelta(days=1)
    return None


def plan(db: Session, entries: list[tuple[OutputPackage, int]]) -> dict[str, datetime]:
    """"Post them at the best time": every package at its own platform's next good time, clip by clip."""
    times: dict[str, datetime] = {}
    for package, _rank in sorted(entries, key=lambda e: (e[1], e[0].platform)):
        when = next_slot(db, package, soonest=False)
        if when is None:
            raise schedule.ScheduleError(f"There is no free {display_name(package.platform)} posting time in the next two weeks.")
        times[str(package.id)] = schedule.apply(db, package, when)
        db.flush()
    return times


def upcoming(db: Session, platform: str, zone, *, account_id=None, now: datetime | None = None, count: int = 4) -> list[datetime]:
    now = (now or utcnow()) + timedelta(minutes=20)
    out, day = [], now.astimezone(zone).date()
    while len(out) < count:
        for hour in sorted(hours(db, platform, day, account_id=account_id)):
            when = datetime.combine(day, time(hour), zone)
            if when >= now:
                out.append(when)
        day += timedelta(days=1)
    return out[:count]


def table(db: Session, platform: str, zone, *, now: datetime | None = None) -> dict:
    """For the pages and the assistant: the coming good times, the week, and where it comes from."""
    account = db.execute(select(SocialAccount).where(SocialAccount.platform == platform, SocialAccount.status == "connected")
                         .order_by(SocialAccount.connected_at)).scalars().first()
    own = learned_hours(db, account.id) if account else []
    studied = app_settings.get_section(db, "publishing").best_times and platform in STUDIES
    monday = date(2026, 1, 5)
    return {"platform": platform, "name": display_name(platform), "basis": "yours" if own else "study" if studied else "simple",
            "source": "your own Shorts' views" if own else SOURCE[platform] if studied else "the simple times 12:00, 18:00 and 21:00",
            "next": [w.astimezone(UTC).isoformat() for w in upcoming(db, platform, zone, account_id=account.id if account else None, now=now)],
            "week": [{"day": DAYS[i], "hours": list(hours(db, platform, monday + timedelta(days=i), account_id=account.id if account else None))}
                     for i in range(7)],
            "top": [{"day": DAYS[d], "hour": h} for d, h in TOP[platform]] if studied and not own else []}


def clock(hour: int) -> str:
    return f"{hour % 12 or 12} {'am' if hour < 12 else 'pm'}"


def answer(db: Session, platforms: list[str], zone, *, now: datetime | None = None) -> str:
    parts = []
    for platform in platforms:
        t = table(db, platform, zone, now=now)
        first = datetime.fromisoformat(t["next"][0]).astimezone(zone)
        today = (now or utcnow()).astimezone(zone).date()
        day = "today" if first.date() == today else "tomorrow" if first.date() == today + timedelta(days=1) else DAYS[first.weekday()]
        text = f"**{t['name']}**: next good time is {day} at {clock(first.hour)}."
        if t["top"]:
            text += " Strongest in the week: " + ", ".join(f"{s['day']} {clock(s['hour'])}" for s in t["top"]) + "."
        elif t["basis"] == "yours":
            text += " Your own Shorts did best at " + ", ".join(clock(h) for h in t["week"][0]["hours"]) + "."
        parts.append(text + f" (From {t['source']}.)")
    note = ("These are your local times. They are averages, not a rule: neither platform publishes a best hour, and a strong "
            "first two seconds matters more. As your own posts collect views, I switch to your best hours.")
    return "\n\n".join(parts) + f"\n\n{note}\n\nSay “post them at the best time” and I'll place each clip."
