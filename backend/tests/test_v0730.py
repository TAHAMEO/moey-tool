"""0.7.30: pause stops a long step at once (and the workflow's steps with it), resume carries on, cancel ends it."""

from __future__ import annotations

import itertools
import time

from sqlalchemy import select

from clipforge.db.base import session_scope
from clipforge.db.models import Job
from clipforge.jobs import queue
from clipforge.jobs.registry import handler
from clipforge.jobs.worker import Worker

RUNS: dict[str, int] = {}


class DownloadStopped(Exception):
    """What a download or an encode raises when its ``cancelled`` callback says stop."""


@handler("test.long_download", queue="media")
def _long(ctx):
    RUNS["start"] = RUNS.get("start", 0) + 1
    done = int(ctx.checkpoint.get("done", 0))
    for n in range(done, 60):
        if ctx.cancelled():  # like yt-dlp's progress hook
            raise DownloadStopped("Download cancelled.")
        ctx.save_checkpoint(done=n + 1)
        time.sleep(0.05)
    return {"done": 60}


def _job(job_id):
    with session_scope() as db:
        job = db.get(Job, job_id)
        db.expunge(job)
        return job




def test_pause_stops_a_running_step_at_once_and_resume_carries_on():
    RUNS.clear()
    with session_scope() as db:
        job_id = queue.enqueue(db, "test.long_download", {}, queue="media").id
    assert queue.claim("w1", ["media"], lease_seconds=60).id == job_id
    with session_scope() as db:
        queue.pause(db, job_id)
    flags = queue.heartbeat(job_id, "w1", 60)
    assert flags["pause"] and not flags["cancel"]
    # the step's own "cancelled" error while paused is a pause, not a failure
    from clipforge.jobs.registry import JobContext

    worker = Worker(["media"], worker_id="w1")
    ctx = JobContext(job_id=job_id, type="test.long_download", payload={}, attempt=1, checkpoint={}, resume_value=None,
                     project_id=None, user_id=None, worker_id="w1")
    ctx.flags.update(flags)
    assert ctx.cancelled()
    assert worker._stopped_by_user(_job(job_id), ctx, DownloadStopped("Download cancelled."))
    job = _job(job_id)
    assert job.status == "paused" and not (job.checkpoint or {}).get("pause_requested")
    with session_scope() as db:
        queue.unpause(db, job_id)
    assert _job(job_id).status == "queued"


def test_pausing_a_workflow_pauses_its_steps_and_resume_restarts_them():
    with session_scope() as db:
        parent = queue.enqueue(db, "test.long_download", {}, queue="default")
        parent.status = "waiting"
        child = queue.enqueue(db, "test.long_download", {}, queue="media")
        child.parent_id = parent.id
        parent_id, child_id = parent.id, child.id
    with session_scope() as db:
        queue.pause(db, parent_id)
    assert _job(child_id).status == "paused"  # queued step: paused straight away
    with session_scope() as db:
        queue.unpause(db, parent_id)
    assert _job(child_id).status == "queued"
    with session_scope() as db:
        queue.cancel(db, parent_id)
    with session_scope() as db:
        statuses = {j.status for j in db.execute(select(Job).where(Job.parent_id == parent_id)).scalars()}
    assert statuses == {"cancelled"}


def test_cancel_mid_step_is_cancelled_not_failed():
    with session_scope() as db:
        job_id = queue.enqueue(db, "test.long_download", {}, queue="media").id
    assert queue.claim("w2", ["media"], lease_seconds=60).id == job_id
    with session_scope() as db:
        queue.cancel(db, job_id)
    from clipforge.jobs.registry import JobContext

    ctx = JobContext(job_id=job_id, type="test.long_download", payload={}, attempt=1, checkpoint={}, resume_value=None,
                     project_id=None, user_id=None, worker_id="w2")
    ctx.flags.update(queue.heartbeat(job_id, "w2", 60))
    assert Worker(["media"], worker_id="w2")._stopped_by_user(_job(job_id), ctx, DownloadStopped("x"))
    assert _job(job_id).status == "cancelled"
    with session_scope() as db:
        assert queue.retry(db, job_id).status == "queued"  # "Start again"


def test_words_behind_redraw_only_their_stretches_and_copy_the_rest(tmp_path):
    import subprocess

    from clipforge.media import behind_text, hardware

    src = tmp_path / "short.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=360x640:r=30:d=12",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=12:sample_rate=48000",
                    *hardware.cpu_args("short"), "-g", "60", "-c:a", "aac", "-shortest", str(src)], check=True, timeout=120)
    keys = behind_text.keyframes(src)
    assert keys[:3] == [0.0, 2.0, 4.0]
    assert behind_text.windows([(2.5, "A"), (3.0, "B"), (8.05, "C")], keys, 12.0) == [(2.0, 6.0), (8.0, 10.0)]
    out = tmp_path / "out.mp4"
    done = behind_text.apply(src, [(2.5, "WORD"), (8.05, "AGAIN")], out, tmp_path / "w",
                             encode=[*hardware.cpu_args("short"), "-r", "30", "-g", "60"])
    assert done["redrawn_s"] == 6.0
    assert behind_text._frames(out) == behind_text._frames(src) == 360

    def frame(path, t):
        return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "rawvideo",
                               "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout

    assert frame(out, 1.0) == frame(src, 1.0) and frame(out, 11.0) == frame(src, 11.0)  # copied untouched
    assert frame(out, 3.0) != frame(src, 3.0)  # the word is drawn
    assert subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "null", "-"], check=False, capture_output=True,
                          text=True).stderr == ""


def test_new_caption_animations_and_styles():
    from clipforge import styles
    from clipforge.vendor.autoclip import captions
    from clipforge.vendor.autoclip.transcript import Word

    words = [Word(t, i * 0.4, i * 0.4 + 0.35) for i, t in enumerate(["this", "is", "the", "money", "moment"])]
    for key, mark in (("bounce", "\\fscx135"), ("typewriter", "\\t("), ("hollow", "\\1a&HFF&"), ("one_word", "")):
        import tempfile
        from pathlib import Path

        path = Path(tempfile.mkdtemp()) / "c.ass"
        captions.write_ass(path, words, captions.get_style(key), width=1080, height=1920)
        body = path.read_text()
        assert body.count("Dialogue:") >= 5 and mark in body
    for key in ("punch_word", "typewriter_story", "hollow_pop"):
        assert styles.resolve(key, [], text="x", duration_s=30, scores={}).spec.caption_style in captions.PRESETS


# --- 0.7.40 --------------------------------------------------------------------------------------

def test_overlay_text_moves_off_the_face():
    from clipforge.media import render

    # face from 0.30 to 0.55 of the height; the hook wanted 0.42 (on the face)
    y = render.free_text_y(0.42, 0.05, [(0.30, 0.55)], top=0.1, bottom=0.66)
    assert not (0.30 - 0.05 < y < 0.55 + 0.05)
    assert render.free_text_y(0.42, 0.05, [], top=0.1, bottom=0.66) == 0.42


def test_length_modes():
    from clipforge.services.app_settings import ClipSettings, length_request

    auto = length_request(ClipSettings(), ["youtube"])
    assert auto == {"min_seconds": 20.0, "max_seconds": 179.0, "length_mode": "auto"}
    assert length_request(ClipSettings(), ["youtube", "instagram"])["max_seconds"] == 90.0
    thirty = length_request(ClipSettings(length_mode="30"))
    assert thirty["target_seconds"] == 30 and thirty["min_seconds"] <= 30 <= thirty["max_seconds"]
    assert length_request(ClipSettings(), min_s=10, max_s=25)["length_mode"] == "custom"


def test_selection_without_a_preferred_length_in_auto():
    from clipforge.media import highlights

    req = highlights.SelectionRequest(count=3, min_s=20, max_s=179, length_free=True)
    assert req.length_free


def test_podcast_drift_fills_still_stretches():
    from clipforge.visual import motion

    words = [{"text": f"w{i}", "start": i * 0.4, "end": i * 0.4 + 0.3} for i in range(60)]
    inputs = motion.MotionInputs(duration=24.0, words=words, cuts=[8.0, 16.0], roles=[], existing_changes=[], blocked=[])
    effects, report = motion.plan(inputs, intensity="subtle", pacing=False, role_effects=False, drift=True)
    assert report["drifts"] == 3 and all(e.kind == "push_in" and e.scale > 1.0 for e in effects)
    assert motion.plan(inputs, pacing=False, role_effects=False)[0] == []


def test_explainer_cards_and_focus_moments():
    from clipforge.media import behind_text, explainer
    from clipforge.vendor.autoclip.transcript import Word

    text = ["so", "we", "talked", "a", "lot", "that", "day", "and", "then", "the", "money", "came", "in", "and", "we", "were", "happy", "and", "it", "took", "a", "long", "time", "but", "the", "idea", "was", "simple", "and", "the", "family", "loved", "it", "in", "the", "end"]
    words = [Word(t, i * 0.5, i * 0.5 + 0.4) for i, t in enumerate(text)]
    cards = explainer.plan_cards(words, 30.0)
    assert 1 <= len(cards) <= explainer.MAX_PER_CLIP
    assert all(b.at - a.at >= explainer.SPACING_S for a, b in itertools.pairwise(cards))
    parts, label = explainer.card_parts(cards, [5 + n for n in range(len(cards))], "[v]", out_w=1080, out_h=1920)
    assert label.startswith("[xo") and any("boxblur" in p for p in parts)
    focus = behind_text.pick_focus(words, {"money": 0.9, "family": 0.95}, 30.0)
    assert focus and all(b - a > 2 for a, b in focus)
    graph = behind_text._graph("a.ass", 1080, 1920, "", focus=[(4.0, 7.0, 0.5)])
    assert "gblur=sigma=14" in graph and "crop=iw:" in graph


def test_clip_adjust_is_kept_and_applied(monkeypatch):
    from clipforge.api.routes.projects import ClipAdjust

    a = ClipAdjust(edit_style="podcast_cinema", camera_moves="podcast", explainer_cards="on")
    assert a.model_dump(exclude_none=True) == {"edit_style": "podcast_cinema", "camera_moves": "podcast",
                                               "explainer_cards": "on"}
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ClipAdjust(camera_moves="crazy")


def test_timeline_clip_auto_and_adjust_through_the_api(owner_client, tmp_path, monkeypatch):
    import uuid

    from sqlalchemy import select

    from clipforge.db.models import Clip, Job, Project
    from clipforge.handlers import media_jobs
    from tests.test_assistant import _project_with_clips

    made = _project_with_clips(tmp_path, n=1)
    pid = made["project_id"]
    text = ("Here is the thing. Money is not the goal. The goal is time with your family. "
            "I learned that the hard way after ten years of work. ") * 15
    words = [{"text": t, "start": i * 0.4, "end": i * 0.4 + 0.35} for i, t in enumerate(text.split())]
    monkeypatch.setattr(media_jobs, "load_words", lambda _sid: words)
    monkeypatch.setattr(media_jobs, "load_analysis", lambda _sid: {})
    # the project page offers the source video to play above the timeline
    detail = owner_client.get(f"/api/projects/{pid}").json()
    assert detail["source_video"]["url"].startswith("/api/media/")
    played = owner_client.get(detail["source_video"]["url"], headers={"Range": "bytes=0-9"})
    assert played.status_code == 206 and len(played.content) == 10
    said = owner_client.get(f"/api/projects/{pid}/transcript").json()["words"]
    assert said[0] == [0.0, 0.35, "Here"] and len(said) == len(words)
    # a marked stretch becomes a clip, made like the others
    r = owner_client.post(f"/api/projects/{pid}/clips", json={"start_s": 50.0, "end_s": 80.0})
    assert r.status_code == 200, r.text
    with session_scope() as db:
        clip = db.get(Clip, uuid.UUID(r.json()["clip_id"]))
        assert (clip.start_s, clip.end_s, clip.rank, clip.features["manual"]) == (50.0, 80.0, 2, True)
        assert "goal" in clip.transcript_text.lower()
        assert db.get(Job, uuid.UUID(r.json()["render_job_id"])).type == "media.render"
    assert owner_client.post(f"/api/projects/{pid}/clips", json={"start_s": 5.0, "end_s": 6.0}).status_code == 400
    # Auto finds a new moment that isn't a clip yet
    r = owner_client.post(f"/api/projects/{pid}/clips/auto", json={"start_s": 85.0, "end_s": 170.0})
    assert r.status_code == 200, r.text
    new = r.json()["clips"][0]
    assert 85.0 <= new["start_s"] < new["end_s"] <= 170.0
    # one clip gets its own style and camera, and is made again
    r = owner_client.patch(f"/api/clips/{made['clip_ids'][0]}",
                           json={"adjust": {"edit_style": "podcast_cinema", "camera_moves": "podcast"}})
    assert r.status_code == 200 and r.json()["render_job_id"]
    with session_scope() as db:
        clip = db.get(Clip, uuid.UUID(made["clip_ids"][0]))
        assert clip.features["adjust"] == {"edit_style": "podcast_cinema", "camera_moves": "podcast"}
        job = db.execute(select(Job).where(Job.id == uuid.UUID(r.json()["render_job_id"]))).scalar_one()
        assert job.payload["clip_id"] == made["clip_ids"][0]
        assert db.get(Project, uuid.UUID(pid)) is not None
    assert owner_client.patch(f"/api/clips/{made['clip_ids'][0]}", json={"adjust": {"edit_style": "nope"}}).status_code == 400
    detail = owner_client.get(f"/api/projects/{pid}").json()
    assert next(c for c in detail["clips"] if c["id"] == made["clip_ids"][0])["adjust"]["camera_moves"] == "podcast"


# --- 0.7.50 --------------------------------------------------------------------------------------

def test_plan_then_review_improves_the_edit():
    from clipforge import styles
    from clipforge.shorts import production_plan as pplan

    text = ["so", "I", "was", "walking", "home", "that", "day", "and", "it", "was", "raining.", "I", "thought", "about", "my", "father", "for", "a", "long", "time.", "we", "never", "really", "talked", "much.", "I", "remember", "the", "old", "house", "and", "the", "kitchen", "and", "the", "radio.", "and", "that's", "why", "I", "call", "him", "every", "sunday", "now."]
    words = [{"text": t, "start": i * 0.62, "end": i * 0.62 + 0.5} for i, t in enumerate(text)]
    spec = styles.resolve("signature", [], text="").spec
    plan = pplan.make(words, 0.0, words[-1]["end"], style="signature", style_spec=spec,
                      power={"father": 0.9, "sunday": 0.85, "raining": 0.8})
    assert plan.kind in ("story", "general") and any(b.kind == "payoff" for b in plan.beats)
    assert any("opening line" in r for r in plan.risks) and any("slow speech" in r for r in plan.risks)
    reviewed = pplan.review(plan)
    assert reviewed.decisions["text_hook"] and reviewed.decisions["explainer_cards"]
    assert any(n.startswith("hook:") for n in reviewed.review) and any(n.startswith("pace:") for n in reviewed.review)
    assert reviewed.to_dict()["decisions"]["style"] == "signature"


def test_colour_correction_only_what_is_needed(tmp_path):
    import subprocess

    from clipforge.media import grading

    dark = tmp_path / "dark.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=10:d=3",
                    "-vf", "eq=brightness=-0.3:saturation=0.4,colorchannelmixer=rr=1.15", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(dark)], check=True, timeout=60)
    stats = grading.analyze(dark, 0, 3, samples=3)
    fix = grading.correction(stats)
    assert any(r.startswith("exposure") for r in fix.reasons) and any(r.startswith("white balance") for r in fix.reasons)
    good = grading.Stats(p2=4, p50=128, p98=246, dark_share=0.05, cast_r=1.0, cast_b=1.0, saturation=0.3, sharpness=500)
    assert grading.correction(good).filters == []
    assert grading.look("cinematic", 0.5).filters and grading.look("none").filters == []
    out = tmp_path / "graded.mp4"
    chain = grading.combine(fix, grading.look("film", 0.6), grading.manual(exposure=0.2, temperature=-0.3)).chain()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(dark), "-vf", chain, "-c:v", "libx264", str(out)],
                   check=True, timeout=60)
    after = grading.analyze(out, 0, 3, samples=3)
    assert after.p50 > stats.p50 + 10


def test_lut_files_are_checked(tmp_path):
    from clipforge.media import grading

    cube = tmp_path / "a.cube"
    rows = [f"{r / 1:.1f} {g / 1:.1f} {b / 1:.1f}" for b in range(2) for g in range(2) for r in range(2)]
    cube.write_text("TITLE \"x\"\nLUT_3D_SIZE 2\n" + "\n".join(rows) + "\n")
    assert grading.valid_cube(cube)
    cube.write_text("LUT_3D_SIZE 2\n0 0 0\n")
    assert not grading.valid_cube(cube)


def test_pexels_stock_broll_search_pick_and_cache(tmp_path):
    import httpx

    from clipforge.visual import stock

    calls = []

    def handler(request):
        calls.append(request)
        assert request.headers["Authorization"] == "KEY"
        return httpx.Response(200, json={"videos": [
            {"id": 7, "duration": 12, "url": "https://www.pexels.com/video/7/", "user": {"name": "Ann"},
             "video_files": [{"id": 1, "file_type": "video/mp4", "width": 2160, "height": 3840, "link": "https://videos.pexels.com/a"},
                             {"id": 2, "file_type": "video/mp4", "width": 1080, "height": 1920, "link": "https://videos.pexels.com/b"},
                             {"id": 3, "file_type": "video/mp4", "width": 1920, "height": 1080, "link": "https://videos.pexels.com/c"}]},
            {"id": 8, "duration": 90, "video_files": []}]})

    got = []
    src = stock.PexelsSource("KEY", tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)),
                             download=lambda url, dest: (got.append(url), dest.write_bytes(b"x")))
    clips = src.search("coffee", limit=2)
    assert [c.id for c in clips] == ["pexels:7"] and got == ["https://videos.pexels.com/b"]  # the 1080 x 1920 file
    assert "pexels" in clips[0].tags and (tmp_path / "pexels-7-2.json").exists()
    src.search("coffee", limit=2)
    assert len(got) == 1  # cached
    assert stock.queries("We roasted coffee beans in the mountains every morning")
    assert stock.fetch_for_clip("coffee mountains", "KEY", tmp_path, source=src)


def test_stock_key_is_saved_encrypted(owner_client):
    assert owner_client.get("/api/settings/stock-key").json()["set"] is False
    r = owner_client.put("/api/settings/stock-key", json={"api_key": "abcdef1234567890"})
    assert r.status_code == 200 and r.json()["set"] and "abcdef1234567890" not in r.text
    from clipforge.api.routes.settings import stock_key
    from clipforge.db.base import session_scope

    with session_scope() as db:
        assert stock_key(db) == "abcdef1234567890"
    assert owner_client.put("/api/settings/stock-key", json={"api_key": ""}).json() == {"set": False}
