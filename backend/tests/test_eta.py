"""0.7.0: the time bar — how long a video project still needs (jobs/eta.py)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Job, MediaAsset, Project, Source
from clipforge.jobs import eta


@pytest.fixture(autouse=True)
def _fresh_cache():
    eta._cache.clear()
    yield
    eta._cache.clear()


def _project(db, seconds: float = 600.0, count: int = 3) -> tuple[Project, Source]:
    key = uuid.uuid4().hex[:12]
    source = Source(platform="upload", source_type="file", external_id=key, original_url=f"upload://{key}",
                    normalized_url=f"upload://{key}")
    db.add(source)
    db.flush()
    db.add(MediaAsset(kind="mezzanine", storage_key=f"sources/{source.id}/mezzanine.mp4", source_id=source.id,
                      mime="video/mp4", size_bytes=1, duration_s=seconds, width=1920, height=1080, info={}))
    project = Project(title="Talk", source_id=source.id, request={"count": count, "min_seconds": 20, "max_seconds": 40},
                      status="processing")
    db.add(project)
    db.flush()
    return project, source


def _workflow(db, project, stage: str, minutes_ago: float = 5) -> Job:
    now = datetime.now(UTC)
    job = Job(type="workflow.video", status="waiting", stage=stage, project_id=project.id,
              started_at=now - timedelta(minutes=minutes_ago),
              checkpoint={"waiting": {"type": "children", "wait_group": stage}})
    db.add(job)
    db.flush()
    return job


def _child(db, parent, job_type, status, *, source=None, clip=None, progress=0.0, took=None, started_ago=None):
    now = datetime.now(UTC)
    payload = {"source_id": str(source.id)} if source is not None else {"clip_id": str(clip.id)}
    job = Job(type=job_type, status=status, parent_id=parent.id if parent else None, payload=payload, progress=progress,
              queue="media")
    if took is not None:
        job.started_at, job.finished_at = now - timedelta(seconds=took + 60), now - timedelta(seconds=60)
    if started_ago is not None:
        job.started_at = now - timedelta(seconds=started_ago)
    db.add(job)
    db.flush()
    return job


def test_without_history_it_uses_starting_figures_and_a_wide_range():
    with session_scope() as db:
        project, source = _project(db, seconds=600)
        wf = _workflow(db, project, "transcribe")
        _child(db, wf, "media.prepare", "completed", source=source, took=100)
        _child(db, wf, "media.transcribe", "queued", source=source)
        _child(db, wf, "media.analyze", "queued", source=source)
        result = eta.estimate(db, wf)
    assert result is not None and result["remaining_s"] > 0 and not result["learned"]
    assert [s["state"] for s in result["steps"]] == ["done", "done", "running", "todo", "todo", "todo"]
    factor = eta._cores_factor()
    speech = (eta.DEFAULT_RATE["media.transcribe"] + eta.DEFAULT_RATE["media.analyze"]) * 600 * factor
    assert result["steps"][2]["seconds"] == pytest.approx(speech, rel=0.01)
    assert result["low_s"] < result["remaining_s"] < result["high_s"]
    assert result["high_s"] / result["remaining_s"] == pytest.approx(1.35, abs=0.01)


def test_history_of_this_pc_takes_over():
    with session_scope() as db:
        # Three earlier projects: speech took 0.1 s per second of video here.
        for _ in range(3):
            _, old_source = _project(db, seconds=1000)
            _child(db, None, "media.transcribe", "completed", source=old_source, took=100)
        project, source = _project(db, seconds=600)
        wf = _workflow(db, project, "transcribe")
        _child(db, wf, "media.transcribe", "queued", source=source)
        per_second, samples = eta.rate(db, "media.transcribe")
    assert samples == 3 and per_second == pytest.approx(0.1, rel=0.01)


def test_a_running_step_follows_its_own_pace():
    with session_scope() as db:
        project, source = _project(db, seconds=600)
        wf = _workflow(db, project, "transcribe")
        # Half done after 100 s: about 100 s more, whatever history says.
        _child(db, wf, "media.transcribe", "running", source=source, progress=0.5, started_ago=100)
        _child(db, wf, "media.analyze", "completed", source=source, took=30)
        result = eta.estimate(db, wf)
    assert result["steps"][2]["seconds"] == pytest.approx(100, rel=0.05)


def test_rendering_counts_the_clips_still_to_render():
    with session_scope() as db:
        project, source = _project(db, seconds=600)
        wf = _workflow(db, project, "render")
        clips = []
        for rank in range(3):
            clip = Clip(project_id=project.id, source_id=source.id, rank=rank + 1, start_s=0, end_s=30)
            db.add(clip)
            db.flush()
            clips.append(clip)
        _child(db, wf, "media.render", "completed", clip=clips[0], took=30)
        _child(db, wf, "media.render", "running", clip=clips[1], progress=0.5, started_ago=15)
        _child(db, wf, "media.render", "queued", clip=clips[2])
        result = eta.estimate(db, wf)
    render = result["steps"][4]
    assert render["state"] == "running" and result["clips"] == 3
    # One clip half done (~15 s left at its own pace) + one 30 s clip at the learned/default rate.
    assert 15 < render["seconds"] < 15 + 30 * eta.DEFAULT_RATE["media.render"] * eta._cores_factor() + 1


def test_no_estimate_while_waiting_for_approval_or_without_a_length():
    with session_scope() as db:
        project, _ = _project(db)
        wf = _workflow(db, project, "publish_gate")
        wf.checkpoint = {"waiting": {"type": "approval"}}
        assert eta.estimate(db, wf) is None
        bare = Project(title="No source yet", request={}, status="processing")
        db.add(bare)
        db.flush()
        assert eta.estimate(db, _workflow(db, bare, "acquire")) is None


def test_the_jobs_api_carries_the_estimate(owner_client):
    with session_scope() as db:
        project, source = _project(db)
        wf = _workflow(db, project, "prepare")
        _child(db, wf, "media.prepare", "running", source=source, progress=0.2, started_ago=20)
        job_id = str(wf.id)
    body = owner_client.get(f"/api/jobs/{job_id}").json()
    assert body["eta"]["remaining_s"] > 0 and body["eta"]["steps"][1]["state"] == "running"
    listed = owner_client.get("/api/jobs?active=true").json()
    assert next(j for j in listed if j["id"] == job_id)["eta"]["source_s"] == 600


def test_publishing_counts_as_done_not_as_starting_over():
    """0.7 check: the "publish" stage used to fall back to Download, so the bar started over at the end."""
    with session_scope() as db:
        project, source = _project(db)
        workflow = _workflow(db, project, "publish")
        workflow.status = "running"
        workflow.checkpoint = {}
        _child(db, workflow, "media.prepare", "completed", source=source, took=60)
        result = eta.estimate(db, workflow)
    assert result is not None
    assert result["remaining_s"] == 0
    assert all(step["state"] == "done" for step in result["steps"])
    assert result["at"] > 0


def test_an_unknown_stage_gives_no_bar_rather_than_a_wrong_one():
    with session_scope() as db:
        project, _source = _project(db)
        workflow = _workflow(db, project, "something_new")
        assert eta.estimate(db, workflow) is None


def test_titles_history_ends_where_publishing_begins():
    """An auto-published project's finish time includes the uploads: they are not "Titles"."""
    from clipforge.db.models import JobEvent

    now = datetime.now(UTC)
    with session_scope() as db:
        for _ in range(2):
            project, _source = _project(db)
            workflow = Job(type="workflow.video", status="completed", stage="publish", project_id=project.id,
                           started_at=now - timedelta(minutes=30), finished_at=now - timedelta(minutes=1))
            db.add(workflow)
            db.flush()
            render = Job(type="media.render", status="completed", parent_id=workflow.id, queue="media",
                         payload={}, started_at=now - timedelta(minutes=12), finished_at=now - timedelta(minutes=11))
            db.add(render)
            # titles took 20 s, then 10 minutes of uploads
            db.add(JobEvent(job_id=workflow.id, message="Publishing", stage="publish",
                            created_at=now - timedelta(minutes=11) + timedelta(seconds=20)))
            db.flush()
        span = eta._fixed_history(db, "package")
    assert span is not None and span < 60
