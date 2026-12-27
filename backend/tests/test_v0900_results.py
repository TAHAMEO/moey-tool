"""0.9.0: parts, summary, trailer, one clip out of several videos, the whole recording, failed takes."""

from __future__ import annotations

import itertools
import json
import subprocess
import uuid

import pytest

from clipforge.db.models import Clip, Job, MediaAsset, OutputPackage, Project, Source, Transcript
from clipforge.handlers import result_jobs
from clipforge.jobs.registry import JobContext
from clipforge.media import ffmpeg_tools, longcut, render, retakes
from clipforge.services import clip_edits, results
from clipforge.storage import get_storage


def say(text: str, start: float = 0.0) -> list[dict]:
    out, t = [], start
    for w in text.split():
        if w.startswith("<"):
            t += float(w[1:-1])
            continue
        out.append({"text": w, "start": round(t, 2), "end": round(t + 0.28, 2)})
        t += 0.34 + (0.3 if w[-1] in ".?!।" else 0)
    return out


# ------------------------------------------------------------------ failed takes
@pytest.mark.parametrize(("text", "gone"), [
    ("I think we should <0.6> I think we should start with the money first.", ["I think we should"]),
    ("So the main reason is that com- <0.5> the main reason is that companies hire friends.", ["the main reason is that com-"]),
    ("The biggest mistake is hiring your old friends. <0.9> The biggest mistake is hiring your friends. And that is why.", ["The biggest mistake is hiring your old friends."]),
    ("This part is fine. The price was five hundred. <0.6> Sorry, let me start again. <0.5> The price was six hundred dollars.", ["The price was five hundred. Sorry, let me start again."]),
    ("यह ठीक है और सब को पता है। हमें पैसे बचाने हैं। <0.4> फिर से बोलता हूँ, <0.4> हमें पैसे पहले बचाने चाहिए और फिर खर्च।", ["हमें पैसे बचाने हैं। फिर से बोलता हूँ,"]),
    ("We will fight on the beaches, we will fight on the landing grounds, we will fight in the fields.", []),
    ("Never give up. Never give up. That is it.", []), ("no no no no no no no no it is fine", []),
    ("I had to start over from zero. I scratch that itch every day.", [])])
def test_a_failed_try_is_found_and_a_meant_repeat_stays(text, gone):
    assert [t["text"] for t in retakes.find(say(text))] == gone


def test_the_cut_leaves_only_the_good_take():
    words = say("Welcome to the show today my friends. I think we should <0.8> I think we should start with the money first. That is all for now.")
    plan = render.plan_edits(0.0, words[-1]["end"] + 0.3, [], words, remove_silences=False, remove_fillers=False, remove_retakes=True)
    heard = " ".join(w.text for w in render.remap_words(words, plan.keep))
    assert heard.count("I think we should") == 1 and heard.endswith("That is all for now.") and any("failed take" in n for n in plan.notes)
    off = render.plan_edits(0.0, words[-1]["end"] + 0.3, [], words, remove_silences=False, remove_fillers=False)
    assert len(off.keep) == 1


# ------------------------------------------------------------------ parts
TALK = ("When I started my company I had no money at all. I slept in my car for three months. Then a man called Omar gave me ten thousand dollars. "
        "The biggest mistake I made was hiring my friends. I lost forty thousand dollars in one year. Nobody told me the truth about the business. "
        "So what did I do? I hired people who disagreed with me. The key is that they were not afraid. Sales went up nine times in two years. "
        "Moving on to the health part. I was tired every single day of my life. My doctor said I would not see fifty. That scared me more than any bill. "
        "Do you want to know what changed everything? I stopped eating after six in the evening. I walked for an hour every morning. I lost thirty kilos and slept like a child. "
        "Let's talk about family now. My son asked me why I was never at home. I had no answer for him. That is why I sold the company last spring. Today I am the happiest man I know. ")


@pytest.mark.parametrize(("count", "seconds"), [(3, None), (None, 25.0), (6, None)])
def test_parts_cover_everything_in_order_and_end_with_a_sentence(count, seconds):
    words = say(TALK)
    parts = results.cut_parts(words, words[-1]["end"] + 1.0, count=count, seconds=seconds)
    assert len(parts) == (count or round((words[-1]["end"] + 0.6) / 25.0))
    assert all(a[1] == b[0] for a, b in itertools.pairwise(parts)) and parts[0][0] <= words[0]["start"] and parts[-1][1] >= words[-1]["end"]
    for a, b in parts[:-1]:
        last = [w["text"] for w in words if w["end"] <= b][-1]
        assert last[-1] in ".!" , last  # never after a question: its answer belongs to it
        assert 5.0 <= b - a <= results.CLIP_MAX_S


def test_parts_that_cannot_be_made_say_why():
    words = say(TALK)
    with pytest.raises(results.ResultError, match="shorter than 8"):
        results.cut_parts(words, 100.0, count=30)
    long = [{"text": "word.", "start": i * 10.0, "end": i * 10.0 + 1} for i in range(200)]
    with pytest.raises(results.ResultError, match="At least|at least"):
        results.cut_parts(long, 2000.0, count=3)
    with pytest.raises(results.ResultError, match="too short"):
        results.cut_parts(words[:20], 8.0, seconds=60)


def test_one_endless_sentence_is_still_cut_between_words():
    words = [{"text": f"w{i}", "start": i * 0.5, "end": i * 0.5 + 0.4} for i in range(400)]
    parts = results.cut_parts(words, 200.0, count=4)
    assert len(parts) == 4 and all(not any(w["start"] < b < w["end"] for w in words) for _, b in parts)


def test_labels_follow_the_language():
    assert [results.part_label(2, 5, x) for x in ("en", "hi", "ur", "auto")] == ["Part 2 of 5", "भाग 2 / 5", "حصہ 2 / 5", "Part 2 of 5"]


# ------------------------------------------------------------------ summary and trailer
def test_a_summary_takes_something_from_every_subject_in_order():
    words = say(TALK)
    out = results.choose_summary(words, {}, 30.0)
    length = sum(b - a for a, b in out.stretches)
    assert 18 <= length <= 34 and out.stretches == sorted(out.stretches)
    third = words[-1]["end"] / 3
    assert {int(a // third) for a, _ in out.stretches} == {0, 1, 2}
    for a, b in out.stretches:
        said = [w["text"] for w in words if a <= (w["start"] + w["end"]) / 2 < b]
        assert said[-1][-1] in ".!" and said[0][0].isupper(), said


def test_a_trailer_asks_and_never_answers():
    words = say(TALK)
    out = results.choose_trailer(words, {}, 18.0)
    text = [" ".join(w["text"] for w in words if a <= (w["start"] + w["end"]) / 2 < b) for a, b in out.stretches]
    assert text[-1].endswith("?") and 8 <= sum(b - a for a, b in out.stretches) <= 21
    assert "stopped eating" not in " ".join(text) and "hired people who disagreed" not in " ".join(text), text
    with pytest.raises(results.ResultError):
        results.choose_trailer(say("Hello there. Bye."), {}, 20.0)


# ------------------------------------------------------------------ with real files
def _video(db, tmp_path, name: str, size: str, words: list[dict], seconds: float, hz: int) -> Project:
    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex, media_status="available", source_metadata={"title": name})
    db.add(source)
    db.flush()
    base = f"sources/{source.id}"
    path = get_storage().path_for_write(f"{base}/mezzanine.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=25:d={seconds}", "-f", "lavfi", "-i", f"sine=frequency={hz}:d={seconds}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    get_storage().path_for_write(f"{base}/words.json").write_text(json.dumps({"words": words}))
    w, h = map(int, size.split("x"))
    db.add(Transcript(source_id=source.id, origin="asr", engine="test", status="completed", word_level=True, language="en", storage_key=f"{base}/words.json"))
    db.add(MediaAsset(kind="mezzanine", storage_key=f"{base}/mezzanine.mp4", source_id=source.id, mime="video/mp4", size_bytes=path.stat().st_size, width=w, height=h, duration_s=seconds))
    project = Project(source_id=source.id, title=name, request={"platforms": ["youtube"]}, status="ready")
    db.add(project)
    db.flush()
    db.commit()
    return project


def _run(job: Job) -> dict:
    return result_jobs.result_job(JobContext(job_id=job.id, type=job.type, payload=dict(job.payload), attempt=1, checkpoint={}, resume_value=None, project_id=job.project_id, user_id=None))


def test_two_videos_become_one_with_its_own_words(owner_client, db, tmp_path):
    one = _video(db, tmp_path, "one", "640x360", say("The first video says something good here today."), 6.0, 300)
    two = _video(db, tmp_path, "two", "360x640", say("Another video says a different thing now."), 6.0, 600)
    r = owner_client.post("/api/mix", json={"title": "Both", "items": [{"project_id": str(one.id), "start_s": 0, "end_s": 3}, {"project_id": str(two.id), "start_s": 0.5, "end_s": 3.0}]})
    assert r.status_code == 200, r.text
    db.expire_all()
    job = db.get(Job, uuid.UUID(r.json()["job_id"]))
    made = _run(job)
    db.expire_all()
    project = db.get(Project, uuid.UUID(r.json()["project_id"]))
    clip = db.get(Clip, uuid.UUID(made["clips"][0]))
    assert project.status == "ready" and project.title == "Both" and clip.source_id == project.source_id
    source = db.get(Source, project.source_id)
    assert source.platform == "assembled" and [round(p["seconds"], 1) for p in source.source_metadata["parts"]] == [3.0, 2.5]
    mez = next(a for a in db.query(MediaAsset).filter_by(source_id=source.id, kind="mezzanine"))
    info = ffmpeg_tools.probe(get_storage().local_path(mez.storage_key))
    assert (info.width, info.height) == (640, 360) and abs(info.duration_s - 5.5) < 0.12
    view = owner_client.get(f"/api/projects/{project.id}/transcript").json()["words"]
    assert view[0][2] == "The" and any(w[2] == "different" and 3.0 < w[0] < 5.5 for w in view)
    assert clip.features["result"]["kind"] == "mix" and "different" in clip.transcript_text
    assert db.query(Job).filter_by(type="media.render", project_id=project.id).count() == 1
    assert owner_client.post("/api/mix", json={"items": [{"project_id": str(one.id), "start_s": 0, "end_s": 3}]}).status_code == 400
    assert owner_client.post("/api/mix", json={"items": [{"start_s": 0, "end_s": 3}]}).status_code == 422
    # deleting it also deletes the video made for it, and leaves the two it was made from alone
    file, gone, sources = get_storage().local_path(mez.storage_key), source.id, (one.source_id, two.source_id)
    assert file.exists() and owner_client.delete(f"/api/projects/{project.id}").status_code == 200
    db.expire_all()
    assert db.get(Source, gone) is None and not file.exists() and all(db.get(Source, s) for s in sources)


def test_far_apart_passages_are_put_together_first(db, tmp_path, monkeypatch):
    project = _video(db, tmp_path, "long", "320x180", say(TALK), 95.0, 300)
    monkeypatch.setattr(results, "NEAR_S", 20.0)
    job = results.ask(db, project, "summary", {"seconds": 20.0})
    db.commit()
    made = _run(job)
    db.expire_all()
    clip = db.get(Clip, uuid.UUID(made["clips"][0]))
    assert clip.project_id == project.id and clip.source_id != project.source_id and clip.end_s <= 26
    assert len(clip.editorial["segments"]) >= 1 and clip.transcript_text and clip.features["result"]["kind"] == "summary"


def test_parts_are_labelled_and_go_out_one_a_day(owner_client, db, tmp_path):
    from datetime import UTC, datetime, timedelta

    project = _video(db, tmp_path, "talk", "320x180", say(TALK), 95.0, 300)
    start = (datetime.now(UTC) + timedelta(days=1)).replace(second=0, microsecond=0)
    r = owner_client.post(f"/api/projects/{project.id}/results", json={"kind": "parts", "count": 3, "post_from": start.isoformat()})
    assert r.status_code == 200, r.text
    assert owner_client.post(f"/api/projects/{project.id}/results", json={"kind": "parts", "count": 3}).status_code == 409, "twice at once"
    db.expire_all()
    made = _run(db.get(Job, uuid.UUID(r.json()["job_id"])))
    db.expire_all()
    clips = [db.get(Clip, uuid.UUID(c)) for c in made["clips"]]
    assert [c.features["adjust"]["label"] for c in clips] == ["Part 1 of 3", "Part 2 of 3", "Part 3 of 3"]
    package = OutputPackage(clip_id=clips[1].id, platform="youtube", title="x", status="ready", privacy="private")
    db.add(package)
    db.flush()
    result_jobs.after_render(db, clips[1])
    assert package.status == "scheduled" and package.scheduled_at == start + timedelta(days=1)


def test_the_parts_of_a_video_are_one_series(db, tmp_path):
    from clipforge.handlers.media_jobs import series_look

    def clip(group, look=None):
        c = Clip(project_id=project.id, source_id=project.source_id, rank=1, start_s=0.0, end_s=5.0, status="rendered",
                 features={"result": {"kind": "part", **({"group": group} if group else {})}, **({"auto_look": look} if look else {})})
        db.add(c)
        db.commit()
        return c

    words = say("one two three four five six seven eight.")
    project = _video(db, tmp_path, "a.mp4", "320x240", words, 5.0, 300)
    clip("other", {"style": "y", "at": "2026-01-01"})
    first, second, alone = clip("g", {"style": "x", "template": "t", "at": "2026-01-02"}), clip("g"), clip("")
    assert series_look(db, second)["style"] == "x" and series_look(db, first) == {} and series_look(db, alone) == {}


def test_a_whole_recording_may_be_longer_than_a_short(db, tmp_path):
    project = _video(db, tmp_path, "talk", "320x180", say(TALK), 95.0, 300)
    clip, _ = results.put_clip(db, project, project.source_id, [(0.0, 90.0)], kind="whole", most_s=results.WHOLE_MAX_S)
    assert clip_edits.longest(clip) == results.WHOLE_MAX_S
    clip.features = {}
    assert clip_edits.longest(clip) == 180.0


def test_a_long_edit_is_made_in_parts_and_joined_without_a_seam(tmp_path, monkeypatch):
    src = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=24", "-f", "lavfi", "-i", "sine=frequency=300:d=24", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True)
    monkeypatch.setattr(longcut, "LONG_S", 10.0)
    words = [{"text": f"w{i}", "start": i * 0.6, "end": i * 0.6 + 0.4} for i in range(39)]
    plan = render.EditPlan(clip_start=0.0, clip_end=24.0, keep=[(0.0, 9.0), (10.0, 24.0)], aspect="16:9", hook_text="Hello", fps=25.0)
    plan.beeps, plan.names, plan.label = [(12.0, 12.5)], [{"name": "Late", "at": 15.0}], "Part 1 of 2"
    monkeypatch.setattr(longcut, "PART_S", 6.0)
    assert [round(sum(b - a for a, b in g), 1) for g in longcut.groups(plan.keep, words, 6.0)] and len(longcut.groups(plan.keep, words, 6.0)) >= 3
    monkeypatch.setattr(longcut, "groups", lambda keep, w, part_s=6.0, real=longcut.groups: real(keep, w, 6.0))
    seen = []
    made = longcut.render_long(src, plan, words, tmp_path / "out.mp4", tmp_path / "work", has_video=True, on_progress=seen.append)
    info = ffmpeg_tools.probe(tmp_path / "out.mp4")
    assert abs(info.duration_s - 23.0) < 0.15 and (info.width, info.height) == (1920, 1080) and made["parts"] >= 3
    assert seen == sorted(seen) and seen[-1] == 1.0
    starts = [w["start"] for w in made["words"]]
    assert starts == sorted(starts) and starts[-1] > 20 and len(starts) >= 36
    assert [round(n["at"], 1) for n in made["names"]] == [15.0]
    quality = render.quality_check(tmp_path / "out.mp4", expected_duration=plan.output_duration, aspect="16:9", loudness_target=-14.0, expected_fps=25.0, dark_by_design=False, expect_audio=True)
    assert quality["passed"], [c for c in quality["checks"] if not c["ok"]]


def test_a_list_card_stays_inside_one_sentence():
    from types import SimpleNamespace as W

    from clipforge.media import scenes

    def card(text):
        return scenes.scene_for([W(text=t, start=i * 0.3, end=i * 0.3 + 0.25) for i, t in enumerate(text.split())])[0]

    assert card("shut up. First round, singing and dancing competition").kind != "list"
    assert card("we have breads, pies and ham").kind == "list"


def test_far_apart_sentences_are_put_together_first():
    assert results.far_apart([(5.0, 15.0), (100.0, 110.0)]) and not results.far_apart([(5.0, 15.0), (40.0, 50.0)])
    assert not results.far_apart([(0.0, 60.0), (70.0, 130.0)]), "nearly everything between them is used"


def test_the_assistant_knows_the_new_results():
    from clipforge.brain import knows

    def about(text):
        found = knows.find(text)
        return found[0].topic.key if found else None

    assert about("पूरी वीडियो को पार्ट्स में कैसे बनाऊँ") == "parts"
    assert about("do clips ko ek kaise karu") == about("दो क्लिप्स को एक कैसे करूँ") == "join"
    assert about("where is my video") == "where_clips"
    assert about("how do i delete a post") == "delete" and about("who can delete videos") == "who_delete"
    assert about("tell me what you think about old trains") != "trailer"
