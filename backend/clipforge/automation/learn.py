"""Learning what works — from the owner's own published Shorts, explainably.

From the views each automated Short had at 24 hours or later (as reported by the platforms):

* **topic weights**: a topic whose Shorts got more views than the owner's usual ones is preferred
  next time. The weight is the median ratio, shrunk towards 1 for few posts (``n / (n + 3)``) and
  kept between 0.5 and 2 — one lucky post can't take over;
* **best hours per account**: the local hours whose posts did best (at least 2 posts per hour).

Nothing is changed in the code: the result is data (``AppSetting automation:learned``) that the next
run reads, shown on the Autopilot page with the numbers behind it.
"""

from __future__ import annotations

import statistics
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import AppSetting, Clip, MetricSnapshot, OutputPackage, Project, Publication
from ..publishing import schedule

KEY = "automation:learned"
MIN_AGE_HOURS = 24


def load(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


def _views(db: Session, publication: Publication) -> float | None:
    snap = db.execute(select(MetricSnapshot).where(MetricSnapshot.publication_id == publication.id,
                                                   MetricSnapshot.age_hours >= MIN_AGE_HOURS)
                      .order_by(MetricSnapshot.collected_at.desc())).scalars().first()
    if snap is None:
        return None
    metrics = snap.metrics or {}
    value = metrics.get("views", metrics.get("plays", metrics.get("video_views")))
    return float(value) if isinstance(value, int | float) else None


def update(db: Session) -> dict:
    tz = schedule.zone(db)
    rows = db.execute(select(Publication, OutputPackage, Project).join(OutputPackage, OutputPackage.id == Publication.package_id)
                      .join(Clip, Clip.id == OutputPackage.clip_id).join(Project, Project.id == Clip.project_id)
                      .where(Publication.status == "published")).all()
    by_topic: dict[str, list[float]] = defaultdict(list)
    by_hour: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    every: list[float] = []
    for publication, _package, project in rows:
        views = _views(db, publication)
        if views is None:
            continue
        every.append(views)
        topic = ((project.request or {}).get("automation") or {}).get("topic")
        if topic:
            by_topic[topic].append(views)
        if publication.account_id and publication.published_at:
            by_hour[str(publication.account_id)][publication.published_at.astimezone(tz).hour].append(views)
    baseline = statistics.median(every) if every else 0.0
    topics = {}
    for topic, values in by_topic.items():
        if baseline <= 0:
            break
        ratio = statistics.median(values) / baseline
        n = len(values)
        topics[topic] = round(max(0.5, min(2.0, 1 + (ratio - 1) * n / (n + 3))), 3)
    hours = {}
    for account, per_hour in by_hour.items():
        good = [(statistics.median(v), h) for h, v in per_hour.items() if len(v) >= 2]
        if good:
            hours[account] = [h for _m, h in sorted(good, reverse=True)[:3]]
    learned = {"topics": topics, "hours": hours, "posts": len(every), "baseline_views": baseline,
               "updated_at": utcnow().isoformat()}
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=learned))
    else:
        row.value = learned
    return learned
