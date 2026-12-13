"""Change… on a video's card: another clip count, clip length, captions, B-roll or language, or
Transcribe again (0.8: a new transcript with the current speech model), without starting over
("3 clips → 6 clips" is one click).

What is already done is kept: the download, the prepared media, the transcript and the analysis are
reused, and so are the clips that are still chosen, with their videos. Only what the change needs runs
again: choosing the clips and rendering the new ones (other captions or B-roll: every clip is rendered
again; another language: the speech is recognised again first). Used by the job card
(``POST /api/jobs/{id}/change``) and by Brain Chat ("make 6 clips instead").
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db.models import Clip, Job, JobEvent, OutputPackage, Project
from ..jobs import queue
from ..media import speech

#: Packages in these states are out of CLIPFORGE's hands (or about to be): their clips are not changed.
LOCKED_PACKAGES = ("approved", "scheduled", "publishing", "published", "in_inbox")
COUNT_RANGE = (1, 30)
SECONDS_RANGE = (5.0, 900.0)


class ChangeError(ValueError):
    def __init__(self, message: str, *, code: str, status: int = 409):
        super().__init__(message)
        self.code, self.status = code, status


@dataclass
class Plan:
    request: dict[str, Any]
    changed: dict[str, Any]
    reselect: bool = False
    rerender: bool = False
    transcribe: bool = False
    #: Re-transcribe: a new transcript even when a saved one would do.
    force_transcribe: bool = False
    reuses: list[str] = field(default_factory=list)
    runs_again: list[str] = field(default_factory=list)


def _clean(changes: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if changes.get("count") is not None:
        count = int(changes["count"])
        if not COUNT_RANGE[0] <= count <= COUNT_RANGE[1]:
            raise ChangeError(f"Choose between {COUNT_RANGE[0]} and {COUNT_RANGE[1]} clips.", code="count", status=400)
        out["count"] = count
    for key in ("min_seconds", "max_seconds"):
        if changes.get(key) is not None:
            value = float(changes[key])
            if not SECONDS_RANGE[0] <= value <= SECONDS_RANGE[1]:
                raise ChangeError(f"A clip can be {SECONDS_RANGE[0]:.0f} to {SECONDS_RANGE[1]:.0f} seconds long.",
                                  code="length", status=400)
            out[key] = value
    for key in ("burn_captions", "broll"):
        if changes.get(key) is not None:
            out[key] = bool(changes[key])
    if changes.get("retranscribe"):
        out["retranscribe"] = True
    if changes.get("language") is not None:
        language = speech.normalize_language(str(changes["language"]))
        if not re.fullmatch(r"auto|[a-z]{2,3}", language or ""):
            raise ChangeError("Unknown language.", code="language", status=400)
        out["language"] = language
    return out


def plan(project: Project, changes: dict[str, Any], *, has_clips: bool, rendered: int) -> Plan:
    """What the change does to ``project.request``, and which steps run again."""
    wanted = _clean(changes)
    retranscribe = bool(wanted.pop("retranscribe", False))
    request = dict(project.request or {})
    current_language = speech.request_language(request)
    visual = dict(request.get("visual") or {})
    before = {"count": int(request.get("count", 5)), "min_seconds": float(request.get("min_seconds", 15)),
              "max_seconds": float(request.get("max_seconds", 59)), "burn_captions": request.get("burn_captions"),
              "broll": visual.get("broll"), "language": current_language}
    changed = {k: v for k, v in wanted.items() if before.get(k) != v}
    low = changed.get("min_seconds", before["min_seconds"])
    high = changed.get("max_seconds", before["max_seconds"])
    if low > high:
        raise ChangeError("The shortest clip length is longer than the longest.", code="length", status=400)
    if not changed and not retranscribe:
        raise ChangeError("Nothing to change: those are the settings this video already has.", code="unchanged",
                          status=400)
    for key in ("count", "min_seconds", "max_seconds", "burn_captions"):
        if key in changed:
            request[key] = changed[key]
    if "broll" in changed:
        request["visual"] = {**visual, "broll": changed["broll"]}
    if "language" in changed:
        request["languages"] = [changed["language"], *[x for x in (request.get("languages") or [])[1:]
                                                        if x != changed["language"]]]
    result = Plan(request=request, changed={**changed, **({"retranscribe": True} if retranscribe else {})})
    result.transcribe = "language" in changed or retranscribe
    result.force_transcribe = retranscribe
    result.reselect = bool({"count", "min_seconds", "max_seconds"} & changed.keys()) or result.transcribe
    result.rerender = bool({"burn_captions", "broll"} & changed.keys()) or result.transcribe
    result.reuses = ["the download", "the prepared video"]
    if not result.transcribe:
        result.reuses += ["the transcript", "the analysis"]
    else:
        result.reuses += ["the analysis"]
        result.runs_again.append("recognising the speech again with the current speech model" if retranscribe
                                 and "language" not in changed else "recognising the speech in the new language")
    if has_clips:
        if result.reselect:
            result.runs_again.append("choosing the clips")
        if result.rerender:
            result.runs_again.append(f"rendering every clip ({rendered} made so far)" if rendered else "rendering the clips")
        else:
            result.reuses.append("the clips that are still chosen, with their videos")
            result.runs_again.append("rendering only the new clips")
    return result


def _locked(db: Session, project_id: uuid.UUID) -> int:
    return db.execute(select(func.count()).select_from(OutputPackage).join(Clip, Clip.id == OutputPackage.clip_id)
                      .where(Clip.project_id == project_id, OutputPackage.status.in_(LOCKED_PACKAGES))).scalar_one()


def apply(db: Session, job_id: uuid.UUID, changes: dict[str, Any], *, user_id: uuid.UUID | None = None) -> dict:
    """Make the change. Returns ``{"job", "replaced", "reuses", "runs_again", "changed"}``: ``job`` is the
    run that now makes the clips (``replaced``: a new run, which the old run's card follows)."""
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one_or_none()
    if job is None:
        raise ChangeError("Job not found.", code="not_found", status=404)
    if job.type != "workflow.video" or job.project_id is None or job.parent_id is not None:
        raise ChangeError("Only a video's clips can be changed this way.", code="not_a_video", status=400)
    replaced_by = (job.checkpoint or {}).get("replaced_by")
    if replaced_by:
        raise ChangeError("This run was already changed; change the newer run instead.", code="replaced")
    if job.status == "running":
        raise ChangeError("This video is finishing a step right now; try Change… again in a few seconds.",
                          code="busy")
    project = db.execute(select(Project).where(Project.id == job.project_id).with_for_update()).scalar_one()
    if _locked(db, project.id):
        raise ChangeError("Some of this video's clips are approved, scheduled or posted, so its clips can't be "
                          "changed here any more. Edit a single clip in My Videos instead.", code="published")
    clips = list(db.execute(select(Clip).where(Clip.project_id == project.id)).scalars())
    rendered = sum(1 for c in clips if c.status == "rendered")
    result = plan(project, changes, has_clips=bool(clips), rendered=rendered)
    transcribing = db.execute(select(Job.id).where(Job.parent_id == job.id, Job.type == "media.transcribe")).first()
    if result.force_transcribe and not transcribing and not clips:
        raise ChangeError("This video hasn't been transcribed yet, so there's nothing to transcribe again.",
                          code="not_yet")
    project.request = result.request
    summary = ", ".join(_describe(k, v) for k, v in result.changed.items())
    if job.status in queue.ACTIVE and not clips and not (result.transcribe and transcribing):
        # Not at the clips yet: the running work picks the new settings up when it gets there.
        db.add(JobEvent(job_id=job.id, message=f"Changed: {summary}", stage="change"))
        return {"job": queue.job_summary(job), "replaced": False, "changed": result.changed,
                "reuses": ["everything done so far"], "runs_again": ["nothing: the new settings apply when it gets there"]}
    if job.status in queue.ACTIVE:
        queue.cancel(db, job.id, f"Changed: {summary}")
    payload = {**(job.payload or {}), "change": {
        "reselect": result.reselect, "rerender": result.rerender, "transcribe": result.transcribe,
        "force_transcribe": result.force_transcribe, "previous_job_id": str(job.id)}}
    new_job = queue.enqueue(db, "workflow.video", payload, queue="default", project_id=project.id,
                            user_id=user_id or job.user_id, dedupe_key=f"project:{project.id}",
                            status_label="Changing the clips", max_attempts=job.max_attempts)
    job.checkpoint = {**(job.checkpoint or {}), "replaced_by": str(new_job.id)}
    db.add(JobEvent(job_id=job.id, message=f"Changed ({summary}): continued as a new run", stage="change",
                    data={"replaced_by": str(new_job.id)}))
    project.status, project.status_label = "running", "Changing the clips"
    return {"job": queue.job_summary(new_job), "replaced": True, "changed": result.changed,
            "reuses": result.reuses, "runs_again": result.runs_again}


def _describe(key: str, value: Any) -> str:
    if key == "count":
        return f"{value} clip{'s' if value != 1 else ''}"
    if key == "min_seconds":
        return f"at least {value:g} s"
    if key == "max_seconds":
        return f"at most {value:g} s"
    if key == "burn_captions":
        return "captions on" if value else "captions off"
    if key == "broll":
        return "B-roll on" if value else "B-roll off"
    if key == "language":
        return f"language {value}"
    if key == "retranscribe":
        return "transcribe again"
    return f"{key} {value}"
