"""0.9.0: what was found by watching the clips of 13 real videos, old version and new version side by side."""
from __future__ import annotations

import dataclasses
import subprocess

import numpy as np
import pytest


def _said(*parts):
    """[(text, start, end)] or "a sentence" laid out at three words a second."""
    words, t = [], 0.0
    for p in parts:
        if isinstance(p, tuple):
            words.append({"text": p[0], "start": p[1], "end": p[2]})
            t = p[2] + 0.1
            continue
        for w in p.split():
            words.append({"text": w, "start": round(t, 3), "end": round(t + 0.28, 3)})
            t += 0.33
    return words


# ------------------------------------------------------------------ words
def test_a_word_alone_goes_to_the_sentence_it_belongs_to():
    from clipforge.media import wordcare

    words = _said("That was the show.", ("With", 5.0, 5.3), ("us,", 20.0, 20.3), ("me", 20.4, 20.6), ("tonight.", 20.7, 21.0))
    cared = wordcare.care(words)
    lone = next(w for w in cared if w["text"] == "With")
    assert lone["end"] == 20.0 and lone["start"] >= 19.4
    assert [w["text"] for w in cared] == [w["text"] for w in words]
    assert words[4]["start"] == 5.0  # what was stored isn't touched


def test_a_pause_for_thought_stays_a_pause():
    from clipforge.media import wordcare

    words = _said("I have been thinking about this for", ("years.", 9.0, 9.4), "It works.")
    assert wordcare.care(words) == words
    whole = _said("It is over.", ("Really", 8.0, 8.4), "it is.")
    assert wordcare.care(whole) == whole


def test_a_joke_said_twice_is_no_failed_take():
    from clipforge.media import retakes

    joke = _said("I'm right, you're wrong, shut up. No, I'm right, you're wrong. I'm right, you're wrong.")
    assert not [t for t in retakes.find(joke, 0, 30) if t.get("why") == "begun again" or "shut up" in t["text"]]


# ------------------------------------------------------------------ starts, titles, the opening line
def test_starts_that_say_nothing_are_known():
    from clipforge.media import textutils as tu

    for text in ("Quest?", "Pause.", "Well, okay."):
        assert tu.is_stub(text), text
    for text in ("Why?", "Here is the trick.", "Are you ready?"):
        assert not tu.is_stub(text), text
    for text in ("I'm Mika Burton.", "Hi, my name is Ashley Jenkins", "And this is Rob."):
        assert tu.SELF_INTRO.match(text), text
    for text in ("I'm tired of this.", "This is the biggest mistake people make.", "I'm Mika and I lost everything in one night."):
        assert not tu.SELF_INTRO.match(text), text
    for text in ("Yeah, I would agree with that.", "Me too.", "It's one of the reasons that I went to law school."):
        assert tu.REPLY_START.match(text), text
    assert not tu.REPLY_START.match("I agreed to pay a million dollars.")


def test_where_somebody_is_in_their_list_is_not_the_message():
    from clipforge.media import textutils as tu

    assert tu.strip_discourse("And finally, number three, and potentially most importantly, how trashy is it?") == "how trashy is it?"
    assert tu.strip_discourse("Number two, never skip the warm up.") == "never skip the warm up."
    assert tu.strip_discourse("Finally somebody said it out loud.") == "Finally somebody said it out loud."
    assert tu.strip_discourse("Number three is my favourite.") == "Number three is my favourite."


def test_the_title_is_a_line_that_says_something():
    from clipforge.media import metadata

    title = metadata.local_copy("Quest? Yeah. The light seal costs two hundred dollars to replace. It is made of foam.", "Quest?").youtube_title
    assert title.startswith("The light seal costs two hundred dollars to replace")
    title = metadata.local_copy("I'm Mika Burton. Game Freak is hiring for a brand new Pokemon game. More on that later.", "I'm Mika Burton.").youtube_title
    assert title.startswith("Game Freak is hiring")
    good = metadata.local_copy("Here's what I don't love about the show. It was on forever and nobody stopped it.", "Here's what I don't love about the show.").youtube_title
    assert good.startswith("Here's what I don't love about the show")


def test_the_opening_line_can_stand_alone_or_is_left_out():
    from clipforge.shorts import hook

    assert hook.whole_line("And finally, number three, and potentially most importantly, how trashy is it?") == "HOW TRASHY IS IT?"
    assert hook.whole_line("Why do most people quit?") == "WHY DO MOST PEOPLE QUIT?"
    assert hook.whole_line("Well, it's like, I wanted stars or eclipses, but I would take a totally new one with a bow on it") == ""
    assert hook.whole_line("All right, guys.") == ""
    words = _said("Considering the studio typically develops for one console although they did develop another game in the past.")
    assert hook.make_text_hook(words, 0, words[-1]["end"]) is None


# ------------------------------------------------------------------ the choice of the clip
def test_a_video_where_hardly_anyone_speaks_is_chosen_by_its_pictures():
    from clipforge.media import highlights as h

    words = [{"text": "Excuse", "start": 12.0, "end": 12.3, "conf": 1.0}, {"text": "me?", "start": 122.0, "end": 122.3, "conf": 1.0}]
    sigs = h.SourceSignals(duration=180.0, has_video=True)
    assert h.hardly_spoken(words, sigs)
    talk = [{"text": f"word{i}", "start": i * 0.4, "end": i * 0.4 + 0.3, "conf": 1.0} for i in range(400)]
    assert not h.hardly_spoken(talk, sigs)
    assert not h.hardly_spoken(words, h.SourceSignals(duration=180.0, has_video=False))


def test_a_clip_is_never_longer_than_was_asked_for():
    from clipforge.media import highlights as h

    words = [{"text": "Excuse", "start": 12.0, "end": 12.3, "conf": 1.0}, {"text": "me?", "start": 122.0, "end": 122.3, "conf": 1.0}]
    chosen, _stats = h.select(words, h.SourceSignals(duration=180.0), h.SelectionRequest(count=1, min_s=30, max_s=45, llm_rerank=False))
    assert chosen and all(c.duration <= 45.01 for c in chosen)


# ------------------------------------------------------------------ cards
def _w(*items):
    from types import SimpleNamespace

    return [SimpleNamespace(text=t, start=a, end=b) for t, a, b in items]


def test_the_words_on_a_number_card_belong_to_the_number():
    from clipforge.media import scenes

    words = _w(("streaming", 0.0, 0.4), ("games", 0.4, 0.8), ("for", 0.8, 1.0), ("over", 1.0, 1.2), ("10", 1.2, 1.5), ("years,", 1.5, 1.9),
               ("thought", 1.9, 2.2), ("I'd", 2.2, 2.4), ("take", 2.4, 2.6), ("some", 2.6, 2.8), ("time", 2.8, 3.1))
    scene, _worth = scenes.scene_for(words)
    assert scene.kind == "number" and "THOUGHT" not in scene.text.upper() and "TIME" not in scene.text.upper()


def test_a_number_card_comes_with_its_number():
    from clipforge.media import scenes

    talk = ["we", "looked", "at", "every", "single", "answer", "that", "people", "sent", "and", "it", "turned", "out", "that", "nobody", "was", "ready", "but", "then"]
    words = _w(*[(t, i * 0.3, i * 0.3 + 0.25) for i, t in enumerate(talk)], ("exactly", 6.0, 6.4), ("the", 6.5, 6.6), ("studio", 6.7, 7.2), ("sold", 7.3, 7.6),
               ("40", 7.8, 8.2), ("percent", 8.2, 8.6), ("of", 8.6, 8.7), ("it.", 8.7, 9.0), ("And", 9.4, 9.6), ("then", 9.6, 9.8), ("they", 9.8, 10.0), ("left.", 10.0, 10.4))
    cards = [s for s in scenes.plan(words, 16.0) if s.kind in ("number", "ring")]
    assert cards and all(s.start + s.data["at"] - s.start <= 0.6 + 1e-6 for s in cards), [(s.start, s.data) for s in cards]
    assert all(s.end - s.start >= 1.4 - 1e-6 for s in cards)


def test_all_time_is_no_clock():
    from clipforge.media import scenes

    assert not scenes._icon_for("the most famous scenes of all time")
    assert scenes._icon_for("look at the clock")


# ------------------------------------------------------------------ the picture
@pytest.fixture(scope="module")
def many_shots(tmp_path_factory):
    out = tmp_path_factory.mktemp("shots") / "src.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=26", "-f", "lavfi", "-i", "sine=frequency=330:d=26",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


def _frames(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=54:96:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 96, 54).astype(np.int16)


def test_many_shots_are_made_in_groups_and_look_the_same(many_shots, tmp_path, monkeypatch):
    """63 shots in one pass took 4.4 GB and were stopped by the system: in groups the memory stays flat, and the clip is the same."""
    from clipforge.media import ffmpeg_tools, machine, render

    base, runs, seen = machine.profile(), [], []
    real = ffmpeg_tools.run
    monkeypatch.setattr(ffmpeg_tools, "run", lambda args, **k: (runs.append(sum(a == "-i" for a in args)), real(args, **k))[1])
    made = {}
    for name, size in (("one", 99), ("groups", 4)):
        monkeypatch.setattr(machine, "profile", lambda *a, size=size, **k: dataclasses.replace(base, piece_group=size))
        plan = render.plan_edits(1, 25, [], [], remove_silences=False, aspect="9:16")
        plan.keep = [(1 + i * 1.7, 1 + i * 1.7 + 0.8 + 0.07 * (i % 4)) for i in range(14)]
        runs.clear()
        render.render(many_shots, plan, [], tmp_path / f"{name}.mp4", tmp_path / name, has_video=True, has_audio=True, on_progress=seen.append)
        made[name] = (list(runs), _frames(tmp_path / f"{name}.mp4"))
        assert seen == sorted(seen) and seen[-1] == 1.0
        seen.clear()
    assert max(made["one"][0]) >= 15 and max(made["groups"][0]) <= 4, (made["one"][0], made["groups"][0])
    one, groups = made["one"][1], made["groups"][1]
    assert len(one) == len(groups) and float(np.abs(one - groups).mean()) < 2.0
    assert float(np.abs(one - groups).mean(axis=(1, 2)).max()) < 5.0  # no shot is one frame early or late
    assert not list((tmp_path / "groups").rglob("g0*.mkv"))


def test_a_slide_inside_a_persons_shot_gets_its_own_shot(tmp_path):
    from clipforge.media import render
    from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy

    src = tmp_path / "s.mp4"
    slide = "drawtext=text='Singing and Dancing Shows':fontsize=44:fontcolor=white:x=30:y=160"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0xE0D0C0:s=640x360:r=30:d=3", "-f", "lavfi", "-i", f"color=c=0x101030:s=640x360:r=30:d=4,{slide}",
                    "-filter_complex", "[0][1]xfade=transition=fade:duration=0.4:offset=2.4", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)], check=True)
    plan = render.plan_edits(0, 6.4, [], [], remove_silences=False, aspect="9:16")
    path = CropPath(source_width=640, source_height=360, faces=[(t / 2, 450.0, 90.0) for t in range(5)],
                    segments=[CropSegment(0.0, 6.4, 202, 360, [CropKeyframe(0.0, 349.0, 0.0)], Strategy.TRACK)])
    render._part_from_slides(src, path, plan)
    assert len(path.segments) == 2 and 2.3 < path.segments[1].start_s < 3.2
    person, words = path.segments
    assert person.end_s == words.start_s and person.strategy == Strategy.TRACK and words.strategy == Strategy.GENERAL
    render._protect_offscreen_content(src, path, plan)
    assert words.fit and words.width > 500 and plan.reading == [(words.start_s, words.end_s)]
    still = CropPath(source_width=640, source_height=360, faces=[(0.2, 450.0, 90.0)], segments=[CropSegment(0.0, 2.3, 202, 360, [CropKeyframe(0.0, 349.0, 0.0)], Strategy.TRACK)])
    render._part_from_slides(src, still, plan)
    assert len(still.segments) == 1  # the person only looked away


# ------------------------------------------------------------------ the sound
def test_one_loud_moment_does_not_keep_a_clip_quiet(tmp_path):
    from clipforge.media import render, sound_check

    clip = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=180x320:r=30:d=12", "-f", "lavfi", "-i",
                    "aevalsrc='0.12*sin(2*PI*300*t)*(0.6+0.4*sin(9*t))+0.8*sin(2*PI*500*t)*between(mod(t,3),1,1.03)':d=12:s=48000",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", str(clip)], check=True)
    before = sound_check.integrated(clip)
    assert before < -17
    done = render._reach_loudness(clip, -14.0, tmp_path)
    assert done and abs(sound_check.integrated(clip) + 14.0) < 1.0
    assert render._reach_loudness(clip, -14.0, tmp_path) is None  # loud enough: nothing is done twice
    count = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(clip)], capture_output=True, text=True, check=True).stdout
    assert int(count.strip().strip(",")) == 360


def test_a_silent_clip_stays_as_it_is(tmp_path):
    from clipforge.media import render, sound_check

    clip = tmp_path / "quiet.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=180x320:r=30:d=3", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-t", "3", str(clip)], check=True)
    assert sound_check.integrated(clip) is None and render._reach_loudness(clip, -14.0, tmp_path) is None


def _clip(path, picture, seconds=8):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", picture, "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_a_game_is_no_text_card_and_a_card_is_one(tmp_path):
    """A game with bright things in the middle was replaced by a waveform."""
    from clipforge.media import source_subtitles

    words = ["the", "whole", "idea", "came", "from", "one", "small", "mistake", "we", "made", "while", "testing", "it", "on", "a", "rainy", "day", "in", "the", "old", "office"]
    text = ",".join(f"drawtext=text='{' '.join(words[i:i + 3])}':fontsize=60:fontcolor=white:x=(w-tw)/2:y=(h-th)/2:enable='between(t,{i * .6},{(i + 3) * .6})'"
                    for i in range(0, len(words), 3))
    card = _clip(tmp_path / "card.mp4", f"color=c=0x202030:s=640x360:r=25,{text}", 11)
    assert source_subtitles.detect_text_card(card, 0, 11)
    game = _clip(tmp_path / "game.mp4", f"cellauto=s=640x360:r=25:rule=30,{text}", 11)
    assert not source_subtitles.detect_text_card(game, 0, 11)


def test_a_street_fills_the_screen_and_a_slide_does_not(tmp_path):
    import cv2

    from clipforge.media import render

    rng = np.random.default_rng(3)
    town = cv2.GaussianBlur(rng.integers(0, 255, (360, 2400), np.uint8), (0, 0), 2.2)
    town = cv2.normalize(town, None, 0, 255, cv2.NORM_MINMAX)
    walk = [town[:, i * 190:i * 190 + 640].copy() for i in range(5)]
    assert render._walks(walk)
    for w in walk:  # the numbers around a game stand still
        cv2.putText(w, "TERRORISTS 14  0:59  4 COUNTER", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 255, 3)
        cv2.putText(w, "TERRORISTS 14  0:59  4 COUNTER", (20, 340), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 0, 3)
    assert not render._walks(walk)
    assert not render._walks([walk[0]] * 5) and not render._walks(walk[:2])


def test_a_small_picture_in_a_black_frame_is_shown_large(tmp_path):
    from clipforge.media import render
    from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy

    src = _clip(tmp_path / "s.mp4", "testsrc2=s=320x180:r=25,pad=640:360:160:90:black", 4)
    plan = render.plan_edits(0, 4, [], [], remove_silences=False, aspect="9:16")
    path = CropPath(source_width=640, source_height=360, segments=[CropSegment(0.0, 4.0, 202, 360, [CropKeyframe(0.0, 219.0, 0.0)], Strategy.GENERAL)])
    render._protect_offscreen_content(src, path, plan)
    seg = path.segments[0]
    if seg.fit:
        assert seg.width <= 330 and seg.keyframes[0].x >= 155 and seg.height <= 190


def test_a_video_without_sound_gets_a_silent_track(tmp_path):
    from clipforge.media import ffmpeg_tools

    src = _clip(tmp_path / "mute.mp4", "testsrc2=s=320x180:r=25", 3)
    assert not ffmpeg_tools.probe(src).has_audio
    out = ffmpeg_tools.with_silence(src, tmp_path / "work" / "v.mkv", 3.0)
    info = ffmpeg_tools.probe(out)
    assert info.has_audio and info.has_video and abs(info.duration_s - 3.0) < 0.15


def test_a_clip_without_words_is_called_like_its_video():
    from clipforge.media import metadata

    assert metadata.local_copy("", "", source_title="my_first_parkour_run.mp4").youtube_title.startswith("My first parkour run")
    for name in ("VID_20260114_1200.mp4", "1234567.mov", "", None):
        assert metadata.local_copy("", "", source_title=name).youtube_title.startswith("Watch This")


def test_a_clip_begins_after_the_number_in_the_list():
    from clipforge.media import highlights as h

    talk = "And finally, number three, and potentially most importantly, how trashy is it? " + "Every good reality show needs a winner that nobody expected at all. " * 9
    words = [{**w, "conf": 1.0} for w in _said(talk)]
    chosen, _s = h.select(words, h.SourceSignals(duration=words[-1]["end"]), h.SelectionRequest(count=1, min_s=15, max_s=90, llm_rerank=False, target_s=36))
    first = [c for c in chosen if c.first == 0]
    for c in first:
        assert c.text.startswith("how trashy is it?") and c.start == words[8]["start"]
    from types import SimpleNamespace

    from clipforge.media import textutils as tu

    sents = tu.sentences(words)
    cand = SimpleNamespace(first=0, start=sents[0].start, end=words[-1]["end"], text=talk, hook=sents[0].text, adjusted=[])
    out = h.without_lead(cand, sents, words, h.SelectionRequest(count=1, min_s=15, max_s=90))
    assert out.text.startswith("how trashy") and out.hook == "how trashy is it?" and out.start == words[8]["start"]


def test_one_glimpse_of_a_face_is_nobody_to_follow(tmp_path):
    from clipforge.media import render
    from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy

    src = _clip(tmp_path / "s.mp4", "color=c=0x101030:s=640x360:r=30,drawtext=text='Singing and Dancing Shows':fontsize=44:fontcolor=white:x=30:y=160", 3)
    plan = render.plan_edits(0, 3, [], [], remove_silences=False, aspect="9:16")
    path = CropPath(source_width=640, source_height=360, faces=[(1.2, 500.0, 60.0)], segments=[CropSegment(0.0, 3.0, 202, 360, [CropKeyframe(0.0, 399.0, 0.0)], Strategy.TRACK, subject_width=60.0)])
    render._part_from_slides(src, path, plan)
    render._protect_offscreen_content(src, path, plan)
    assert path.segments[0].fit and path.segments[0].width > 500 and plan.reading


def test_a_silent_clip_is_rendered(tmp_path):
    """"Input contains NaN": perfect silence stopped the whole render."""
    from clipforge.media import ffmpeg_tools, render, sound_check

    src = ffmpeg_tools.with_silence(_clip(tmp_path / "mute.mp4", "testsrc2=s=320x180:r=25", 4), tmp_path / "v.mkv", 4.0)
    assert sound_check.is_silent(src, 0, 4)
    plan = render.plan_edits(0, 4, [], [], remove_silences=False, aspect="9:16")
    plan.voice_cleanup = plan.voice_leveling = True
    render.render(src, plan, [], tmp_path / "out.mp4", tmp_path / "w", has_video=True, has_audio=True)
    import json

    json.loads(json.dumps(ffmpeg_tools.measure_loudness(tmp_path / "out.mp4"), allow_nan=False))  # "-Infinity" was refused by the database
    assert plan.silent_source and abs(ffmpeg_tools.probe(tmp_path / "out.mp4").duration_s - 4.0) < 0.15


def test_thin_captions_get_an_outline_where_the_picture_is_busy(tmp_path):
    from clipforge.media import render
    from clipforge.vendor.autoclip import captions as vcaptions
    from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy

    thin = vcaptions.get_style("smooth")
    for name, picture, firm in (("print", "testsrc2=s=640x360:r=25", True), ("wall", "color=c=0xF0F0F0:s=640x360:r=25", True), ("dark", "color=c=0x15181C:s=640x360:r=25", False)):
        src = _clip(tmp_path / f"{name}.mp4", picture, 4)
        plan = render.plan_edits(0, 4, [], [], remove_silences=False, aspect="9:16")
        path = CropPath(source_width=640, source_height=360, segments=[CropSegment(0.0, 4.0, 202, 360, [CropKeyframe(0.0, 219.0, 0.0)], Strategy.TRACK)])
        assert (render._firmer_captions(src, plan, path, thin).outline_width > 4) is firm, name
    heavy = vcaptions.get_style("kinetic")
    assert render._firmer_captions(src, plan, path, heavy) is heavy


def test_a_stretch_without_words_keeps_its_own_bounds():
    from types import SimpleNamespace

    from clipforge.media import highlights as h

    words = [{"w": "Look.", "start": 40.0, "end": 40.5}, {"w": "Gone.", "start": 90.0, "end": 90.5}]
    for start, end in ((2.0, 32.0), (50.0, 80.0), (100.0, 130.0)):
        assert h.padded_bounds(SimpleNamespace(start=start, end=end), words, 150.0) == (start, end)
    assert h.padded_bounds(SimpleNamespace(start=30.0, end=60.0), words, 150.0) == (29.75, 60.4)


def test_a_crash_in_the_workflow_is_seen_on_the_project():
    from clipforge.db.base import session_scope
    from clipforge.db.models import Project
    from clipforge.jobs import queue

    with session_scope() as db:
        project = Project(title="Game", status="running", status_label="Choosing")
        db.add(project)
        db.flush()
        pid, job_id = project.id, queue.enqueue(db, "workflow.video", {"project_id": str(project.id)}, project_id=project.id).id
    queue.fail(job_id, {"message": "ValueError: max() iterable argument is empty", "code": "exception"}, retryable=False)
    with session_scope() as db:
        project = db.get(Project, pid)
        assert project.status == "failed" and "ValueError" in project.errors[-1]["message"] and len(project.errors) == 1
        queue.retry(db, job_id)
        assert db.get(Project, pid).status == "running"
        queue.cancel(db, job_id) if hasattr(queue, "cancel") else None


def test_people_in_a_row_are_no_facecam():
    from clipforge.visual import split

    def face(cx, cy, area):
        return {"cx": cx, "cy": cy, "area": area}

    stage = [{"t": t, "faces": [face(0.15, 0.20, 0.0055), face(0.33, 0.24, 0.0045), face(0.5, 0.24, 0.0042), face(0.71, 0.28, 0.0045), face(0.85, 0.27, 0.0042)]} for t in range(12)]
    camera = [{"t": t, "faces": [face(0.15, 0.20, 0.004), face(0.4 + 0.03 * (t % 5), 0.5, 0.05)]} for t in range(12)]
    assert not split.picture_in_picture(stage, [(0.0, 12.0)])
    assert split.picture_in_picture(camera, [(0.0, 12.0)])


def test_the_lead_in_stays_out_when_the_clip_is_planned():
    from clipforge.shorts import production_plan as pp

    def said(text):
        return [{"text": w} for w in text.split()]

    assert pp._after_a_list_lead(said("He won. And finally, number three, and potentially most importantly,"))
    assert not pp._after_a_list_lead(said("He won. And finally, number three, we went to"))
    assert not pp._after_a_list_lead(said("He won because the"))


def test_small_talk_is_no_opening_line():
    from clipforge.media import textutils as tu
    from clipforge.shorts import hook

    for talk in ("Did I say that already?", "Can you hear me?", "You know what I mean?", "Does that make sense?"):
        assert hook.whole_line(talk) == "" and tu.is_stub(talk), talk
    assert hook.whole_line("Did I just lose everything?") == "DID I JUST LOSE EVERYTHING?"


def test_of_all_time_is_no_clock():
    from clipforge.media import icons

    def said(text):
        return [type("W", (), {"text": w, "start": 1.0 + n, "end": 1.4 + n})() for n, w in enumerate(text.split())]

    assert not [i for i in icons.plan_icons(said("the most famous scene of all time in film"), 20.0) if i.concept == "time"]
    assert [i.concept for i in icons.plan_icons(said("you have ten minutes left"), 20.0)] == ["time"]


def test_a_meme_keeps_its_length_and_its_letters(tmp_path):
    from clipforge.media import render
    from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy

    word = [{"text": "Hm.", "start": 0.4, "end": 0.7}]
    plan = render.plan_edits(0.0, 7.0, [(1.0, 4.0), (4.5, 6.8)], word, remove_silences=True, aspect="9:16")
    assert plan.keep == [(0.0, 7.0)]
    talk = [{"text": "so", "start": k * 0.5, "end": k * 0.5 + 0.45} for k in range(4)] + [{"text": "so", "start": 5 + k * 0.5, "end": 5.45 + k * 0.5} for k in range(4)]
    assert len(render.plan_edits(0.0, 7.0, [(2.0, 5.0)], talk, remove_silences=True, aspect="9:16").keep) == 2

    letters = "color=c=0x506070:s=640x360:r=25,drawtext=text='A = b x h':fontsize=40:fontcolor=white:x=14:y=150"
    for name, picture, whole in (("formula", letters, True), ("plain", "color=c=0x506070:s=640x360:r=25", False)):
        src = _clip(tmp_path / f"{name}.mp4", picture, 3)
        plan = render.plan_edits(0, 3, [], [], remove_silences=False, aspect="9:16")
        path = CropPath(source_width=640, source_height=360, segments=[CropSegment(0.0, 3.0, 202, 360, [CropKeyframe(0.0, 420.0, 0.0)], Strategy.TRACK, subject_width=150.0)])
        render._keep_letters_beside_a_face(src, path, plan)
        assert path.segments[0].fit is whole and bool(plan.reading) is whole, name


def test_nothing_zooms_on_a_slide():
    from clipforge.media import render
    from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropSegment, Strategy

    plan = render.plan_edits(0, 20, [(8.0, 10.0)], [{"text": "a", "start": k * 0.5, "end": k * 0.5 + 0.4} for k in range(40) if not 7.9 < k * 0.5 < 10.1], remove_silences=True, aspect="9:16")
    seg = CropSegment(0.0, 20.0, 202, 360, [CropKeyframe(0.0, 0.0, 0.0)], Strategy.GENERAL)
    plan.punch_in = True
    pieces = [(plan.keep[0][0], plan.keep[0][1], seg), (plan.keep[1][0], plan.keep[1][1], seg)]
    assert render.punch_flags(plan, pieces) == [False, True]
    plan.reading = [(12.0, 14.0)]
    assert render.punch_flags(plan, pieces) == [False, False]


def test_a_card_never_says_actually():
    from clipforge.media import scenes

    assert not scenes._says_something(scenes.Scene(0, 2, "question", "ACTUALLY"))
    assert scenes._says_something(scenes.Scene(0, 2, "question", "PLAYS POKER"))


def test_a_title_tells_or_asks_something():
    from clipforge.media import metadata

    for line in ("Oh, wow, look at this", "A quarter in, West Ham", "Alright, so let's try and cross here", "I mean, just Beat Saber, like, is incredibly"):
        assert not metadata.says_something(line), line
    for line in ("The video quality is not good", "Kenny's keeping his head perfectly still to be a tripod for this video", "You don't know who Little Mix is?", "यह सबसे अच्छा है"):
        assert metadata.says_something(line), line


def test_subtitles_of_the_video_are_found_and_a_shirt_is_none(tmp_path):
    from clipforge.media import source_subtitles as subs
    from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy

    said = ["We came out to Kansas", "nobody knew anything", "and they built a town", "it is here today", "my family is part", "that is the dream"]
    busy = "testsrc2=s=1280x720:r=25,hue=s=0,eq=brightness=-0.15"
    lines = ",".join(f"drawtext=text='{t}':fontsize=36:fontcolor=white:borderw=3:x=(w-text_w)/2:y=630:enable='between(t,{i},{i + 0.95})'" for i, t in enumerate(said))
    shirts = ",".join(f"drawbox=x={300 + 90 * i}:y={520 - 12 * i}:w=170:h=200:color=white:t=fill:enable='between(t,{i},{i + 0.95})'" for i in range(6))
    with_lines, shirt = _clip(tmp_path / "a.mp4", f"{busy},{lines}", 6), _clip(tmp_path / "b.mp4", f"color=c=0x202428:s=1280x720:r=25,{shirts}", 6)
    assert 0.8 < subs.detect_band(with_lines, 0, 6) < 0.88
    assert subs.detect_band(shirt, 0, 6) is None
    path = CropPath(source_width=1280, source_height=720, segments=[CropSegment(k * 2.0, k * 2.0 + 2.0, 404, 720, [CropKeyframe(k * 2.0, 400.0, 0.0)], Strategy.GENERAL) for k in range(2)])
    assert subs.crop_above(path, 0.85, [(0.0, 2.0)]) == 1 and path.segments[0].height == 720 and path.segments[1].height < 620


def test_a_name_with_a_number_and_a_place_in_the_list_are_no_cards():
    from clipforge.media import scenes

    def said(text):
        return [type("W", (), {"text": w, "start": n * 0.4, "end": n * 0.4 + 0.35})() for n, w in enumerate(text.split())]

    assert scenes.scene_for(said("Let's play what he says about Quest 3."))[0].kind != "number"
    assert scenes.scene_for(said("We sold 3 houses in a week"))[0].kind == "number"
    assert scenes.scene_for(said("And finally, number three, and potentially most importantly, how trashy is it"))[0].kind != "list"
    assert scenes.scene_for(said("You need patience, skill, luck and money"))[0].kind == "list"


def test_a_late_scene_holds_no_pictures_back(tmp_path):
    """A scene at 80 seconds took 6 GB: every picture before it waited in memory."""
    import re
    import subprocess

    from clipforge.media import render

    red = _clip(tmp_path / "red.mp4", "color=c=red:s=1080x806:r=25", 2)

    def memory(at: float) -> int:
        parts = ["[0:v]setpts=PTS-STARTPTS[in]"]
        out = render.share_chain(parts, "[in]", {"start": at, "end": at + 2, "share": 0.42, "shift": 0.086}, 1, 0, 1080, 1920, fps="25")
        assert not any("trim=start" in p for p in parts)
        proc = subprocess.run(["ffmpeg", "-loglevel", "info", "-benchmark", "-y", "-f", "lavfi", "-t", "13", "-i", "testsrc2=s=1080x1920:r=25", "-i", str(red), "-filter_complex",
                               ";".join(parts), "-map", out, "-c:v", "libx264", "-preset", "ultrafast", str(tmp_path / "o.mp4")], capture_output=True, text=True, check=True)
        return int(re.search(r"maxrss=(\d+)", proc.stderr)[1])

    early, late = memory(0.5), memory(10.0)
    assert late < early + 300_000, (early, late)  # ten seconds held back are 780 MB more


def test_nobody_stands_in_two_rows():
    from clipforge.visual import groups

    people = [groups.Person([(t / 3, x, y, 150) for t in range(9)], 0.9) for x, y in ((420, 300), (700, 280), (980, 310))]
    for group, window in groups.rows(people, (1280, 720), (1080, 1920)):
        assert not [p for p in people if p not in group and groups._shown_in(p, window)]


def test_a_title_on_glitter_is_no_street():
    import cv2

    from clipforge.media import render

    rng = np.random.default_rng(1)
    looks = []
    for _ in range(3):
        g = cv2.GaussianBlur(rng.integers(20, 120, (360, 640)).astype(np.uint8), (0, 0), 4)
        cv2.putText(g, "I. CONCEPT AND CAST", (90, 190), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 255, 3)
        looks.append(g)
    assert render._letters_in_a_line(looks) >= 8
    assert render._letters_in_a_line([np.roll(g, 31 * n, axis=0) for n, g in enumerate(looks)]) < 8


def test_a_title_does_not_say_its_word_twice():
    from clipforge.media import metadata

    assert not metadata.local_copy("Excuse me?", "Excuse me?", source_title="gaming").youtube_title.startswith("Excuse: ")


def test_looks_into_a_short_shot_stay_in_it(tmp_path, monkeypatch):
    """Half a second late, the last look into a two-second title was already the next shot."""
    from clipforge.media import render
    from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy

    video = tmp_path / "two.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=25:d=2", "-f", "lavfi", "-i", "color=white:s=1280x720:r=25:d=3", "-filter_complex",
                    "[1]drawgrid=w=60:h=60:c=black[g];[0][g]concat=n=2:v=1", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(video)], check=True)
    seen = []
    real = render.ffmpeg_tools.sample_frames

    def kept(*a, **k):
        for t, frame in real(*a, **k):
            seen.append(frame)
            yield t, frame

    monkeypatch.setattr(render.ffmpeg_tools, "sample_frames", kept)
    shot = CropSegment(start_s=0.0, end_s=2.0, width=404, height=720, keyframes=[CropKeyframe(0.0, 438.0, 0.0)], strategy=Strategy.GENERAL)
    path = CropPath(source_width=1280, source_height=720, segments=[shot])
    render._protect_offscreen_content(video, path, render.plan_edits(0.0, 5.0, [], [], remove_silences=False, aspect="9:16"))
    assert len(seen) >= 5 and not [f for f in seen if f.mean() > 180]  # the next shot is white
