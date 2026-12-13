"""The job card's controls through the API and chat (0.8.0, part B): Stop all, "In line: #N",
Details, Open folder, the refusals of Change…, and "stop / pause / resume this video" or "make 6 clips
instead" typed in chat. The work itself is covered in test_job_control.py and test_job_change_e2e.py.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import Clip, Job, JobEvent, MediaAsset, OutputPackage, Project
from clipforge.jobs import queue
from clipforge.storage import get_storage


def _video(db, *, status="waiting", waiting="children", conversation_id=None, title="Talk", request=None) -> Job:
    project = Project(title=title, status="running", conversation_id=conversation_id,
                      request=request or {"count": 3, "min_seconds": 15, "max_seconds": 59})
    db.add(project)
    db.flush()
    job = queue.enqueue(db, "workflow.video", {"project_id": str(project.id)}, project_id=project.id)
    job.status = status
    if status == "waiting":
        job.checkpoint = {"waiting": {"type": waiting, "wait_group": "render", "label": "Rendering"}}
    db.flush()
    return job


def _step(db, parent: Job, job_type: str, *, status: str = "queued", key: str | None = None) -> Job:
    child = queue.ensure_child(db, parent.id, key or job_type, job_type, {}, queue="media", wait_group="render")
    child.status = status
    if status != "queued":
        child.started_at = utcnow() - timedelta(seconds=30)
    if status == "completed":
        child.finished_at = child.started_at + timedelta(seconds=12)
    db.flush()
    return child


# ------------------------------------------------------------------ Stop all
def test_stop_all_stops_running_work_but_not_posts_waiting_for_their_time(owner_client):
    with session_scope() as db:
        working = _video(db)
        step = _step(db, working, "media.render", status="queued")
        approval = _video(db, waiting="approval")
        later_post = queue.enqueue(db, "workflow.publish", {"package_id": str(uuid.uuid4())},
                                   run_after=utcnow() + timedelta(hours=2))
        housekeeping = queue.enqueue(db, "maintenance.cleanup", {})
        ids = {"working": working.id, "step": step.id, "approval": approval.id, "post": later_post.id,
               "housekeeping": housekeeping.id}

    listed = owner_client.get("/api/jobs?active=true").json()
    assert {j["id"] for j in listed} >= {str(ids["working"])}
    assert str(ids["post"]) not in {j["id"] for j in listed} and str(ids["housekeeping"]) not in {j["id"] for j in listed}

    answer = owner_client.post("/api/jobs/stop-all")
    assert answer.status_code == 200, answer.text
    assert answer.json()["stopped"] == 1 and answer.json()["ids"] == [str(ids["working"])]
    with session_scope() as db:
        assert db.get(Job, ids["working"]).status == "cancelled"
        assert db.get(Job, ids["working"]).status_label == "Stopped"
        assert db.get(Job, ids["step"]).status == "cancelled"  # its steps stop with it
        assert db.get(Job, ids["approval"]).status == "waiting"  # its clips stay ready to approve
        assert db.get(Job, ids["post"]).status == "queued"
        assert db.get(Job, ids["housekeeping"]).status == "queued"


def test_stop_keeps_the_download_only_when_asked(owner_client):
    with session_scope() as db:
        job = _video(db)
        download = _step(db, job, "source.download", status="running")
        job_id, download_id = job.id, download.id
    answer = owner_client.post(f"/api/jobs/{job_id}/cancel", json={"keep_partial": True})
    assert answer.status_code == 200, answer.text
    with session_scope() as db:
        running = db.get(Job, download_id)
        # A running step is told to stop (it stops at its next check, within about a second) and
        # is told to keep what it downloaded.
        assert running.cancel_requested is True
        assert running.checkpoint.get("keep_partial") is True
        assert db.get(Job, job_id).status == "cancelled"


# ------------------------------------------------------------------ In line
def test_a_second_video_is_in_line_behind_the_first(owner_client):
    with session_scope() as db:
        first = _video(db, title="First")
        _step(db, first, "media.render", status="running")
        second = _video(db, title="Second")
        _step(db, second, "media.prepare", status="queued")
        third = _video(db, title="Third")
        _step(db, third, "media.prepare", status="queued")
        ids = [first.id, second.id, third.id]
    cards = {j["id"]: j for j in owner_client.get("/api/jobs?active=true").json()}
    assert cards[str(ids[0])]["in_line"] is None  # its work runs
    assert cards[str(ids[1])]["in_line"] == 2
    assert cards[str(ids[2])]["in_line"] == 3
    assert cards[str(ids[1])]["title"] == "Second"
    # The first one is stopped: everyone moves up.
    owner_client.post(f"/api/jobs/{ids[0]}/cancel", json={})
    with session_scope() as db:
        for step in db.query(Job).filter(Job.parent_id == ids[0]):
            step.status = "cancelled"  # what the worker does within a second
    cards = {j["id"]: j for j in owner_client.get("/api/jobs?active=true").json()}
    assert cards[str(ids[1])]["in_line"] is None and cards[str(ids[2])]["in_line"] == 2


# ------------------------------------------------------------------ Details
def test_details_show_each_step_its_log_and_the_files(owner_client):
    with session_scope() as db:
        job = _video(db)
        prepare = _step(db, job, "media.prepare", status="completed")
        _step(db, job, "media.render", status="running", key="render-a")
        _step(db, job, "media.render", status="queued", key="render-b")
        db.add(JobEvent(job_id=prepare.id, message="Prepared 76s of media", stage="prepare"))
        db.add(JobEvent(job_id=job.id, message="Selected 2 clip(s)", stage="select"))
        db.add(MediaAsset(project_id=job.project_id, kind="clip", storage_key="x/1.mp4", size_bytes=3_000_000))
        db.add(MediaAsset(project_id=job.project_id, kind="clip", storage_key="x/2.mp4", size_bytes=2_000_000))
        db.add(MediaAsset(project_id=job.project_id, kind="subtitle", storage_key="x/1.srt", size_bytes=1_000))
        job_id = job.id
    details = owner_client.get(f"/api/jobs/{job_id}/details").json()
    labels = [s["label"] for s in details["steps"]]
    assert labels == ["Prepare", "Render clip 1", "Render clip 2"]
    assert details["steps"][0]["seconds"] == 12.0 and details["steps"][0]["status"] == "completed"
    assert details["steps"][2]["seconds"] is None  # not started
    messages = {e["message"]: e["step"] for e in details["events"]}
    assert messages["Prepared 76s of media"] == "Prepare" and messages["Selected 2 clip(s)"] is None
    files = {f["label"]: f for f in details["files"]}
    assert files["Shorts"]["count"] == 2 and files["Shorts"]["bytes"] == 5_000_000
    assert details["total_bytes"] == 5_001_000
    assert details["can_open_folder"] is False  # only in the Windows app


def test_open_folder_works_only_in_the_windows_app(owner_client, monkeypatch):
    from clipforge.api.routes import jobs as routes
    from clipforge.config import get_settings

    with session_scope() as db:
        job = _video(db)
        job_id, project_id = job.id, job.project_id
    answer = owner_client.post(f"/api/jobs/{job_id}/open-folder")
    assert answer.status_code == 409 and answer.json()["error"]["code"] == "not_local"

    local = get_settings().model_copy(update={"local_mode": True})
    monkeypatch.setattr(routes, "get_settings", lambda: local)
    opened = []
    monkeypatch.setattr(routes, "_open_in_file_manager", opened.append)
    answer = owner_client.post(f"/api/jobs/{job_id}/open-folder")
    assert answer.status_code == 404 and answer.json()["error"]["code"] == "no_folder"  # nothing made yet

    folder = get_storage().path_for_write(f"projects/{project_id}/clips/a/clip01.mp4")
    folder.parent.mkdir(parents=True, exist_ok=True)
    folder.write_bytes(b"x")
    assert owner_client.get(f"/api/jobs/{job_id}/details").json()["can_open_folder"] is True
    answer = owner_client.post(f"/api/jobs/{job_id}/open-folder")
    assert answer.status_code == 200, answer.text
    assert opened == [get_storage().local_path(f"projects/{project_id}/clips")]


# ------------------------------------------------------------------ Change…
def test_change_refuses_what_it_cannot_do(owner_client):
    with session_scope() as db:
        other = queue.enqueue(db, "maintenance.cleanup", {})
        running = _video(db, status="running")
        done = _video(db, status="completed")
        clip = Clip(project_id=done.project_id, rank=1, start_s=0, end_s=20, status="rendered")
        db.add(clip)
        db.flush()
        posted = _video(db, status="completed")
        posted_clip = Clip(project_id=posted.project_id, rank=1, start_s=0, end_s=20, status="rendered")
        db.add(posted_clip)
        db.flush()
        db.add(OutputPackage(clip_id=posted_clip.id, platform="youtube", status="published"))
        ids = {"other": other.id, "running": running.id, "done": done.id, "posted": posted.id}

    def change(job_id, **body):
        return owner_client.post(f"/api/jobs/{job_id}/change", json=body)

    assert change(uuid.uuid4(), count=6).status_code == 404
    assert change(ids["other"], count=6).json()["error"]["code"] == "not_a_video"
    busy = change(ids["running"], count=6)
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "busy"
    assert change(ids["posted"], count=6).json()["error"]["code"] == "published"
    for body, code in (({"count": 0}, "count"), ({"count": 31}, "count"), ({"min_seconds": 2}, "length"),
                       ({"min_seconds": 60, "max_seconds": 30}, "length"), ({"count": 3}, "unchanged"),
                       ({"language": "not a language"}, "language")):
        answer = change(ids["done"], **body)
        assert answer.status_code in (400, 422), (body, answer.text)
        if answer.status_code == 400:
            assert answer.json()["error"]["code"] == code, (body, answer.text)

    first = change(ids["done"], count=6)
    assert first.status_code == 200, first.text
    assert first.json()["replaced"] is True and first.json()["runs_again"]
    again = change(ids["done"], count=8)
    assert again.status_code == 409 and again.json()["error"]["code"] == "replaced"  # change the newer run
    with session_scope() as db:
        old = db.get(Job, ids["done"])
        new = db.get(Job, uuid.UUID(first.json()["job"]["id"]))
        assert old.checkpoint["replaced_by"] == str(new.id) and old.status == "completed"
        assert new.payload["change"] == {"reselect": True, "rerender": False, "transcribe": False,
                                         "force_transcribe": False, "previous_job_id": str(old.id)}
        assert db.get(Project, new.project_id).request["count"] == 6
    summary = owner_client.get(f"/api/jobs/{ids['done']}?events=false").json()
    assert summary["replaced_by"] == first.json()["job"]["id"]  # the old card follows the new run
    assert owner_client.post(f"/api/jobs/{ids['done']}/retry").status_code in (400, 409)


def test_change_before_the_clips_exist_updates_the_running_video(owner_client):
    with session_scope() as db:
        job = _video(db)  # downloading or preparing: no clips yet
        _step(db, job, "media.prepare", status="running")
        job_id = job.id
    answer = owner_client.post(f"/api/jobs/{job_id}/change", json={"count": 6, "burn_captions": False})
    assert answer.status_code == 200, answer.text
    assert answer.json()["replaced"] is False and answer.json()["job"]["id"] == str(job_id)
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job.status == "waiting" and not (job.checkpoint or {}).get("replaced_by")
        request = db.get(Project, job.project_id).request
        assert request["count"] == 6 and request["burn_captions"] is False


def test_change_cancels_a_run_that_is_still_rendering(owner_client):
    with session_scope() as db:
        job = _video(db)
        db.add(Clip(project_id=job.project_id, rank=1, start_s=0, end_s=20, status="selected"))
        render = _step(db, job, "media.render", status="queued")
        job_id, render_id = job.id, render.id
    answer = owner_client.post(f"/api/jobs/{job_id}/change", json={"burn_captions": False})
    assert answer.status_code == 200, answer.text
    assert answer.json()["replaced"] is True
    with session_scope() as db:
        assert db.get(Job, job_id).status == "cancelled"
        assert db.get(Job, render_id).status == "cancelled"
        new = db.get(Job, uuid.UUID(answer.json()["job"]["id"]))
        assert new.status == "queued" and new.payload["change"]["rerender"] is True
        assert new.payload["change"]["reselect"] is False


# ------------------------------------------------------------------ chat
@pytest.fixture
def chat(owner_client):
    conv = owner_client.post("/api/chat/conversations", json={}).json()["id"]

    def say(text: str) -> dict:
        answer = owner_client.post(f"/api/chat/conversations/{conv}/messages", json={"text": text})
        assert answer.status_code == 200, answer.text
        return answer.json()

    say.conversation = uuid.UUID(conv)
    return say


def test_stop_this_video_in_chat_asks_first(chat):
    with session_scope() as db:
        job = _video(db, conversation_id=chat.conversation)
        job_id = job.id
    reply = chat("stop this video")
    card = reply["meta"]["cards"][0]
    assert card["type"] == "job_action" and card["action"] == "stop" and card["job_id"] == str(job_id)
    assert card["title"] == "Talk"
    with session_scope() as db:
        assert db.get(Job, job_id).status == "waiting"  # nothing stopped until Stop is pressed


def test_pause_and_resume_this_video_in_chat(chat):
    with session_scope() as db:
        job = _video(db, conversation_id=chat.conversation)
        _step(db, job, "media.render", status="queued")
        job_id = job.id
    chat("pause this video")
    with session_scope() as db:
        assert db.get(Job, job_id).status == "paused"
    chat("resume this video")
    with session_scope() as db:
        assert db.get(Job, job_id).status == "waiting"


def test_make_six_clips_instead_in_chat_shows_what_is_reused(chat):
    with session_scope() as db:
        job = _video(db, status="completed", conversation_id=chat.conversation)
        db.add(Clip(project_id=job.project_id, rank=1, start_s=0, end_s=20, status="rendered"))
        job_id = job.id
    reply = chat("make 6 clips instead")
    card = reply["meta"]["cards"][0]
    assert card["type"] == "job_action" and card["action"] == "change" and card["job_id"] == str(job_id)
    assert card["changes"] == {"count": 6}
    assert "the transcript" in card["reuses"] and "choosing the clips" in card["runs_again"]
    with session_scope() as db:
        assert not (db.get(Job, job_id).checkpoint or {}).get("replaced_by")  # asked, not done


def test_chat_job_commands_without_a_video(chat):
    reply = chat("stop this video")
    assert all(card.get("type") != "job_action" for card in reply["meta"].get("cards") or [])
    assert reply["content"]


def test_chat_phrases_for_the_video_in_this_chat():
    from clipforge.brain import intents

    for text, action in (("stop this video", "stop"), ("Please stop the download", "stop"),
                         ("can you pause this video?", "pause"), ("resume this video", "resume"),
                         ("pause the render", "pause"), ("continue this video", "resume")):
        parsed = intents.parse(text)
        assert (parsed.intent, parsed.job_action) == ("job_control", action), (text, parsed.intent, parsed.job_action)
    for text in ("make 6 clips instead", "I want 6 clips instead", "6 clips instead please"):
        parsed = intents.parse(text)
        assert (parsed.intent, parsed.job_action, parsed.count) == ("job_control", "change", 6), text
    # Asking about it, or saying not to, changes nothing; "everything" is the emergency stop.
    assert intents.parse("should I stop this video?").intent != "job_control"
    assert intents.parse("don't stop the video").intent != "job_control"
    assert intents.parse("stop everything").intent == "control"
    # A new link is new work, even with "stop" in the message: the chat is never blocked by running work.
    assert intents.parse("stop this video and make clips from https://youtu.be/dQw4w9WgXcQ").intent == "process_source"


def test_the_stream_moves_videos_up_the_line_when_one_finishes(owner_client, monkeypatch):
    import json

    from clipforge.api.routes import jobs as routes

    monkeypatch.setattr(routes, "STREAM_TICK_S", 0.1)
    monkeypatch.setattr(routes, "STREAM_MAX_S", 5.0)
    with session_scope() as db:
        first = _video(db, title="First")
        running = _step(db, first, "media.render", status="running")
        second = _video(db, title="Second")
        _step(db, second, "media.prepare", status="queued")
        third = _video(db, title="Third")
        _step(db, third, "media.prepare", status="queued")
        running_id, third_id = running.id, str(third.id)
    seen: list[int | None] = []
    with owner_client.stream("GET", "/api/jobs/stream") as response:
        for line in response.iter_lines():
            if not line.startswith("data: "):
                continue
            batch = {job["id"]: job for job in json.loads(line[len("data: "):])}
            if third_id in batch:
                seen.append(batch[third_id]["in_line"])
            if len(seen) == 1:
                queue.complete(running_id, {})  # the first video's render finished; its own row is all that changed
            elif len(seen) > 1:
                break
    # Third in line at first, then second: sent again although nothing about the third video changed.
    assert seen[:2] == [3, 2], seen
