"""(0.8) My Videos' list: each video's summary (source, clip count, cover, latest run) is right, and the whole
list takes the same few queries for 3 videos as for 15 (it was four per video, and the page asks for 200 every
8 seconds)."""
import datetime as dt
import uuid

from sqlalchemy import event

from clipforge.db.base import get_engine, session_scope, utcnow
from clipforge.db.models import Clip, Job, MediaAsset, Project, Render, Source


def _video(db, title: str, *, ranks=(2, 1, 3), runs=1, failed=False, source=True, age_h=0) -> dict:
    """A video with clips (the given ranks, each with a thumbnail) and ``runs`` workflow runs, the last one
    failed when ``failed``. Returns what its summary should say."""
    source_row = None
    if source:
        source_row = Source(platform="youtube", source_type="video", external_id=uuid.uuid4().hex,
                            normalized_url=f"https://www.youtube.com/watch?v={title[:4]}",
                            source_metadata={"title": f"{title} (on YouTube)"}, access_status="public")
        db.add(source_row)
        db.flush()
    when = utcnow() - dt.timedelta(hours=age_h)
    project = Project(source_id=source_row.id if source_row else None, title=title, request={}, status="ready",
                      status_label="Ready", created_at=when, updated_at=when)
    db.add(project)
    db.flush()
    thumbs = {}
    for rank in ranks:
        clip = Clip(project_id=project.id, source_id=project.source_id, rank=rank, start_s=rank * 10.0,
                    end_s=rank * 10.0 + 20, title=f"{title} clip {rank}")
        db.add(clip)
        db.flush()
        thumb = MediaAsset(kind="thumbnail", storage_key=f"t/{uuid.uuid4().hex}.jpg", project_id=project.id)
        db.add(thumb)
        db.flush()
        db.add(Render(clip_id=clip.id, aspect="9:16", status="done", thumbnail_asset_id=thumb.id))
        db.add(Render(clip_id=clip.id, aspect="1:1", status="done"))  # no thumbnail: never the cover
        thumbs[rank] = thumb.id
    latest = None
    for n in range(runs):
        last = n == runs - 1
        latest = Job(type="workflow.video", project_id=project.id, status="failed" if last and failed else "completed",
                     status_label="Done", created_at=when + dt.timedelta(minutes=n),
                     error={"code": "acquire", "message": "The video couldn't be read."} if last and failed else None)
        db.add(latest)
        db.flush()
        # A step of the run and another kind of job of the same video, both newer: neither is "the run".
        db.add(Job(type="video.transcribe", project_id=project.id, parent_id=latest.id, status="completed",
                   created_at=when + dt.timedelta(minutes=n, seconds=30)))
        db.add(Job(type="publish.package", project_id=project.id, status="completed",
                   created_at=when + dt.timedelta(minutes=n, seconds=40)))
    db.flush()
    return {"id": str(project.id), "clips": len(ranks),
            "thumbnail_url": f"/api/media/{thumbs[min(ranks)]}" if ranks else None,
            "source_title": f"{title} (on YouTube)" if source else None,
            "job_id": str(latest.id) if latest else None, "failed": failed}


def _listed(owner_client) -> tuple[list[dict], int]:
    statements = []

    def count(conn, cursor, statement, *args):
        statements.append(statement)

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", count)
    try:
        response = owner_client.get("/api/projects?limit=200")
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert response.status_code == 200, response.text
    return response.json(), len(statements)


def test_each_video_in_the_list_has_its_own_source_clips_cover_and_latest_run(owner_client):
    with session_scope() as db:
        expected = [
            _video(db, "Pricing talk", ranks=(2, 1, 3), runs=3, age_h=0),
            _video(db, "Hiring Q&A", ranks=(4, 5), runs=1, failed=True, age_h=1),
            _video(db, "Uploaded file", ranks=(), runs=0, source=False, age_h=2),
        ]
    listed, _ = _listed(owner_client)
    by_id = {p["id"]: p for p in listed}
    for want in expected:
        got = by_id[want["id"]]
        assert got["clips"] == want["clips"]
        assert got["thumbnail_url"] == want["thumbnail_url"]  # the best-ranked clip's thumbnail
        assert (got["source"] or {}).get("title") == want["source_title"]
        assert (got["job"] or {}).get("id") == want["job_id"]  # the latest top-level run, not a step or a post
    hiring = by_id[expected[1]["id"]]
    assert hiring["job"]["status"] == "failed" and hiring["job"]["fix"]["action"]["label"] == "Open Brain Chat"
    assert by_id[expected[2]["id"]]["source"] is None and by_id[expected[2]["id"]]["job"] is None
    # Newest first, as before; and a video's own page says the same as its row.
    assert [p["id"] for p in listed][:3] == [e["id"] for e in expected]
    one = owner_client.get(f"/api/projects/{expected[0]['id']}").json()
    for key in ("thumbnail_url", "source", "status", "title"):
        assert one[key] == by_id[expected[0]["id"]][key]
    assert len(one["clips"]) == by_id[expected[0]["id"]]["clips"]  # there the clips themselves
    assert one["job"]["id"] == by_id[expected[0]["id"]]["job"]["id"]


def test_the_list_takes_the_same_queries_for_3_videos_as_for_15(owner_client):
    with session_scope() as db:
        for i in range(3):
            _video(db, f"Talk {i}", runs=2, failed=i == 1, age_h=i)
    few, few_queries = _listed(owner_client)
    with session_scope() as db:
        for i in range(3, 15):
            _video(db, f"Talk {i}", runs=2, failed=i % 4 == 0, age_h=i)
    many, many_queries = _listed(owner_client)
    assert (len(few), len(many)) == (3, 15)
    assert many_queries == few_queries, (few_queries, many_queries)
