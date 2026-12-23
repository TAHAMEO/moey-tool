"""0.8.3: the edit looks at the picture, scenes beside the speaker, colour per shot, J-cuts, free pictures."""

from __future__ import annotations

import itertools
import json
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest


def said(text: str, pace: float = 0.33, start: float = 0.0) -> list:
    return [SimpleNamespace(text=t, start=start + i * pace, end=start + i * pace + pace * 0.9) for i, t in enumerate(text.split())]


def looks(n: int, *, faces: float = 0.0, motion: float = 0.0, sharp: float = 60.0) -> list[dict]:
    return [{"t": i * 0.5, "motion": motion, "brightness": 90, "sharpness": sharp,
             "faces": [{"cx": 0.5, "cy": 0.4, "area": 0.03}] if i < n * faces else []} for i in range(n)]


# ------------------------------------------------------------------ what the picture is
@pytest.mark.parametrize("kw,cuts,kind", [
    ({"faces": 0.9, "motion": 2}, [], "speaker"), ({"faces": 0.05, "motion": 0.5}, [], "still"),
    ({"faces": 0.05, "motion": 0.5, "sharp": 2000}, [], "screen"), ({"faces": 0.1, "motion": 12}, [], "scenery"),
    ({"faces": 0.1, "motion": 4}, [3, 7, 11, 15, 19, 23], "scenery"), ({"faces": 0.45, "motion": 4}, [], "mixed")])
def test_the_picture_of_a_clip_is_understood(kw, cuts, kind):
    from clipforge.media import picture

    assert picture.read(looks(60, **kw), [(0, 30)], cuts).kind == kind
    assert picture.read([], [(0, 30)]) is None and picture.read(None, [(0, 30)]) is None


def test_the_plan_draws_more_on_a_still_picture_and_nothing_on_a_documentary():
    from clipforge.media.picture import Picture
    from clipforge.shorts import production_plan as pp

    words = [{"text": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate(("we walked home and talked about work. " * 8).split())]
    got = {k: pp.review(pp.make(words, 0, 22, picture=Picture(k))) for k in ("still", "scenery", "speaker", "screen")}
    assert [got[k].decisions["scenes"] for k in ("still", "scenery", "speaker", "screen")] == ["busy", "off", "mix", "mix"]
    assert any("nobody in view" in n for n in got["still"].review) and got["still"].to_dict()["picture"]["kind"] == "still"
    json.dumps(got["still"].to_dict())
    # without a look at the picture the plan is made all the same
    assert pp.review(pp.make(words, 0, 22)).decisions["scenes"] == "mix"


# ------------------------------------------------------------------ the style
def test_auto_weighs_words_by_how_often_they_come():
    from clipforge import styles

    long_talk = "and then the people came to the hall and sat down to hear it " * 40 + " these steps are business"
    assert styles.video_pick(long_talk, duration_s=300) is None  # two words in 500 are not "how-to talk"
    war = "The war took my brother. Everyone was afraid and many people died that winter in the city."
    pick = styles.resolve("auto", [], text=war, duration_s=12)
    assert pick.key == "documentary" and "serious" in pick.reason
    paisa = "Paisa kamai ka tareeqa simple hai, har mahine lakh rupay bachat karo aur karobar shuru karo."
    assert styles.resolve("auto", [], text=paisa, duration_s=8).key == "bold_creator"
    assert styles.resolve("auto", [], text="मेहनत करो, हिम्मत रखो, सपने पूरे होंगे और तुम सफल हो जाओगे", duration_s=5).key == "rise_up"


def test_auto_looks_at_the_picture_too():
    from clipforge import styles
    from clipforge.media.picture import Picture

    text = "the river runs past the old mill and on to the sea where the birds are"
    assert styles.resolve("auto", [], text=text, duration_s=6, picture=Picture("scenery", 0.1, 8)).key == "documentary"
    assert styles.resolve("auto", [], text=text, duration_s=6, picture=Picture("scenery", 0.0, 20)).key == "high_energy"
    assert styles.resolve("auto", [], text=text, duration_s=6, picture=Picture("speaker", 0.9, 3)).key == "signature"
    assert styles.resolve("pill_box", [], text=text, picture=Picture("scenery", 0.0, 20)).key == "pill_box"  # the owner's choice stays


# ------------------------------------------------------------------ scenes
@pytest.mark.parametrize("text,kind", [
    ("about 73 percent of small companies never survive", "ring"), ("back in 1969 we landed on the Moon", "year"),
    ("it went from 10 to 50 thousand people", "compare"), ("she moved to Pakistan with her family", "place"),
    ("वो भारत में रहते थे बहुत साल", "place"), ("we sold 300 cars that summer", "number")])
def test_new_scenes_are_found_and_drawn(text, kind):
    from clipforge.media import scenes

    scene, worth = scenes.scene_for(said(text))
    assert scene.kind == kind and worth >= 0.65
    scene.end = scene.start + 2.2
    for share in (0.0, 0.4):
        scene.share = share
        h = 640 if not share else 256
        paint = scenes._painter(scene, 360, h, first=True, last=True)
        frame = scenes._backdrop(360, h, "midnight")(0.0)
        empty = frame.copy()
        for t in (0.0, 0.05, 0.4, 1.2, 2.1):
            paint(frame, t)
        assert np.abs(frame.astype(int) - empty).max(axis=2).mean() > 1.5  # something is there
        assert frame.shape == (h, 360, 3)


def test_two_numbers_are_only_compared_when_they_are_set_against_each_other():
    from clipforge.media import scenes

    assert scenes.scene_for(said("3 days and 40 people came"))[0].kind == "number"
    assert scenes.scene_for(said("from 5 hours to 9 people"))[0].kind != "compare"
    assert scenes.scene_for(said("it is 5 to 5 now"))[0].kind != "compare"


def test_a_scene_never_mixes_two_sentences_or_shows_ums():
    from clipforge.media import scenes

    shown = scenes._key_words(said("very nice. Do you have any, uh, direct family here?"))
    assert "nice" not in shown.lower() and "uh" not in shown.lower().split()


def test_many_scenes_over_a_still_picture_and_only_facts_for_a_serious_subject():
    from clipforge.media import scenes

    words = said("The old house stood on the hill for years. " "In 1969 my brain was tired of money. " "Everyone walked home in the cold night. "
                 "We need food, water, and time. " "The phone rang again and nobody moved. " "It was a long and quiet winter evening. " * 2, 0.35)
    total = words[-1].end + 1
    few, many = scenes.plan(words, total), scenes.plan(words, total, mode="busy")
    assert len(many) > len(few) >= 1 and len(few) <= scenes.MIX_MOST
    assert all(b.start - a.start >= scenes.BUSY_SPACING - 0.01 for a, b in itertools.pairwise(many))
    calm = scenes.plan(words, total, mode="busy", calm=True)
    assert calm and {s.kind for s in calm} <= set(scenes.CALM) and calm[0].palette == "slate"


def test_a_scene_goes_above_the_speaker_only_where_the_face_stays_clear():
    from clipforge.media import extras

    room = extras.scene_room([(0.0, 20.0, 0.20, 0.36)])
    share = room(5, 8)
    assert extras.SHARE_H[0] <= share <= extras.SHARE_H[1]
    down = extras.share_shift([(0.0, 20.0, 0.20, 0.36)], 5, 8, share)
    head_top, chin = 0.20 - 0.16 * extras.SHARE_HAIR + down, 0.36 + down
    assert head_top >= share - 0.002 and chin <= extras.SHARE_CAPTIONS and down <= share
    assert extras.scene_room([])(5, 8) == 0 and extras.scene_room([(0, 6, 0.2, 0.36)])(5, 8) == 0  # nobody there, or not all the time
    assert extras.scene_room([(0, 20, 0.1, 0.6)])(5, 8) == 0  # a face that fills the picture


# ------------------------------------------------------------------ colour
@pytest.fixture(scope="module")
def two_cameras(tmp_path_factory):
    """12 s: a normal picture, a dark orange one, the normal one again."""
    out = tmp_path_factory.mktemp("cams") / "two.mp4"
    a, b = "testsrc2=s=480x270:r=30:d=4", "testsrc2=s=480x270:r=30:d=4,eq=brightness=-0.28:saturation=0.6,colorbalance=rm=0.35:bm=-0.35"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", a, "-f", "lavfi", "-i", b, "-f", "lavfi", "-i", a, "-f", "lavfi", "-i",
                    "sine=300:d=12", "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0[v]", "-map", "[v]", "-map", "3:a", "-pix_fmt", "yuv420p",
                    str(out)], check=True)
    return out


def test_each_camera_gets_one_correction(two_cameras):
    from clipforge.media import grading

    shots, stats = grading.shots(two_cameras, [(0.0, 12.0)], [4.0, 8.0])
    assert [s.look for s in shots] == [0, 1, 0] and len(stats) == 2
    assert grading.correction(stats[0]).filters != grading.correction(stats[1]).filters
    one, _ = grading.shots(two_cameras, [(0.0, 12.0)], [])
    assert len(one) == 1


def test_corrections_are_switched_exactly_on_the_cut(two_cameras, tmp_path):
    from clipforge.media import render

    plan = render.plan_edits(0, 12, [], [], remove_silences=False, aspect="16:9", burn_captions=False)
    plan.grade_shots = [{"start": 0, "end": 4, "filters": []}, {"start": 4, "end": 8, "filters": ["lutrgb=r=0:g=0:b=0"]},
                        {"start": 8, "end": 12, "filters": []}]
    plan.fade_in = plan.fade_out = False
    plan.fps = 30
    out = tmp_path / "o.mp4"
    render.render(two_cameras, plan, [], out, tmp_path / "w", has_video=True, has_audio=True)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-vf", "scale=1:1:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, check=True).stdout
    dark = [i for i, v in enumerate(raw) if v < 24]
    assert dark[0] == 120 and dark[-1] == 239 and len(dark) == 120


def test_a_dark_stage_stays_dark_and_a_face_against_the_light_is_helped():
    from clipforge.media.grading import Stats, correction

    stage = Stats(2, 14, 159, 0.88, 1.0, 1.0, 0.3, 90)
    assert not any("curves" in f for f in correction(stage).filters)
    backlit = Stats(4, 150, 250, 0.1, 1.0, 1.0, 0.3, 90, face=45, face_high=70)
    assert any("face" in r for r in correction(backlit).reasons)
    # dark skin in good light is not "underexposed": nothing moves it toward some right brightness
    fine = Stats(4, 110, 240, 0.1, 1.0, 1.0, 0.3, 90, face=70, face_high=110)
    assert not any("exposure" in r or "lighting" in r for r in correction(fine).reasons)
    assert "black-and-white" in " ".join(correction(Stats(4, 110, 240, 0.1, 1, 1, 0.01, 90)).reasons)


# ------------------------------------------------------------------ J-cuts
def test_sound_leads_only_over_silence_at_a_jump():
    from clipforge.media import render

    words = [{"text": "a", "start": 3.0, "end": 4.7}, {"text": "b", "start": 12.0, "end": 14.0}]
    plan = render.plan_edits(3, 15, [], words, remove_silences=False, aspect="16:9")
    plan.keep, plan.fps, plan.sound_leads = [(3.0, 6.0), (11.0, 15.0)], 30, True
    pieces = [(0.0, 3.0, None), (8.0, 12.0, None)]
    assert render.sound_leads(plan, pieces, [90, 120], words) == {1: 5}
    talking = [*words, {"text": "c", "start": 6.05, "end": 6.4}]  # lips would move without a voice
    assert render.sound_leads(plan, pieces, [90, 120], talking) == {}
    plan.transition = "flash"
    assert render.sound_leads(plan, pieces, [90, 120], words) == {}
    plan.transition, plan.sound_leads = "none", False
    assert render.sound_leads(plan, pieces, [90, 120], words) == {}


# ------------------------------------------------------------------ screens
def test_the_camera_goes_where_a_screen_changes():
    from clipforge.media import screen_focus as sf

    still = np.full((180, 320), 200, np.uint8)
    frames = [still.copy() for _ in range(80)]
    for i in range(20, 80):  # typing at the lower right from 5 s on
        frames[i][140:146, 220 + (i % 12) * 4:224 + (i % 12) * 4] = 0
    boxes = sf.activity(frames)
    assert boxes[5] is None and boxes[40] is not None
    got = sf.views(boxes, 20.0, 320 / 180)
    assert got[0][2] is None and got[0][0] == 0.0 and got[-1][1] == 20.0
    close = [v for _a, _b, v in got if v]
    assert close and close[0][0] > 0.6 and close[0][1] > 0.6 and close[0][2] < 0.7
    assert all(abs(a[1] - b[0]) < 1e-6 for a, b in itertools.pairwise(got))
    assert sf.views([None] * 80, 20.0, 1.78) == [(0.0, 20.0, None)]


# ------------------------------------------------------------------ free pictures
class Web:
    """The collections, played back."""

    def __init__(self, pages=(), status=200):
        self.pages, self.status, self.asked = list(pages), status, []

    def get(self, url, params=None):
        self.asked.append((url, params))
        body = {"query": {"pages": {str(i): p for i, p in enumerate(self.pages)}}} if "wikimedia" in url else {"results": [], "collection": {"items": []}}

        def bad():
            if self.status >= 400:
                raise RuntimeError(self.status)
        return SimpleNamespace(status_code=self.status, json=lambda: body, raise_for_status=bad)


def page(title, licence="CC0", w=3000, h=2000, index=1, **meta):
    return {"index": index, "title": f"File:{title}.jpg", "imageinfo": [{"mime": "image/jpeg", "width": w, "height": h, "thumburl": f"https://upload.wikimedia.org/{index}.jpg",
            "descriptionurl": "https://commons.wikimedia.org/x", "extmetadata": {"LicenseShortName": {"value": licence}, "Artist": {"value": "<a>Someone</a>"}, **meta}}]}


def test_only_things_that_can_be_photographed_are_searched():
    from clipforge.visual import free_stock as fs

    words = [{"text": t, "start": 0, "end": 1} for t in ["I", "love", "my", "coffee,", "and", "coffee", "from", "Lahore", "is", "a", "strong", "opinion", "about", "bridges"]]
    assert [q for _s, q in fs.things_in(words)] == ["coffee", "lahore landscape", "bridge"]
    assert fs.things_in([{"text": t, "start": 0, "end": 1} for t in ["honestly", "it", "was", "a", "feeling", "of", "success", "and", "hope"]]) == []
    assert fs.things_in([{"text": "चाय", "start": 0, "end": 1}]) == [("चाय", "tea")]


def test_a_free_picture_is_filmed_once_and_keeps_its_licence(tmp_path):
    import cv2

    from clipforge.visual import free_stock as fs

    rng = np.random.default_rng(1)
    picture = cv2.resize(rng.integers(0, 255, (20, 30, 3), np.uint8), (1500, 1000), interpolation=cv2.INTER_CUBIC)
    web = Web([page("Coffee shop logo", index=1), page("Man drinking coffee", index=2), page("Coffee cup", "CC BY-SA 4.0", index=3),
               page("Coffee small", w=600, h=400, index=4), page("Tea", index=5), page("Cup of coffee", index=6)])
    fetched = []

    def download(url, dest):
        fetched.append(url)
        cv2.imwrite(str(dest) + ".jpg", picture)
        (dest.parent / (dest.name + ".jpg")).replace(dest)

    src = fs.FreePictures(tmp_path, client=web, download=download)
    words = [{"text": "coffee", "start": 0, "end": 1}]
    clips = fs.for_clip(words, tmp_path, aspect=(180, 320), fps=30, source=src)
    assert fetched == ["https://upload.wikimedia.org/6.jpg"] and len(clips) == 1
    assert clips[0].credit["licence"] == "CC0" and clips[0].credit["author"] == "Someone" and clips[0].word == "coffee"
    shape = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,nb_frames", "-of", "csv=p=0", clips[0].path],
                           capture_output=True, text=True, check=True).stdout.strip()
    assert shape == "180,320,180"
    asked = len(web.asked)
    fs.for_clip(words, tmp_path, aspect=(180, 320), fps=30, source=fs.FreePictures(tmp_path, client=web, download=download))
    assert len(web.asked) == asked and len(fetched) == 1  # from the cache
    # only the word leaves the computer
    assert all("coffee" in json.dumps(p) and "User" not in json.dumps(p) for _u, p in web.asked)


def test_a_busy_collection_is_left_alone_and_asked_again_next_time(tmp_path):
    from clipforge.visual import free_stock as fs

    web = Web(status=429)
    src = fs.FreePictures(tmp_path, client=web)
    words = [{"text": t, "start": i, "end": i + 1} for i, t in enumerate(["coffee", "bridge", "horse"])]
    assert fs.for_clip(words, tmp_path, aspect=(180, 320), fps=30, source=src) == []
    assert len(web.asked) == 2 and not list(tmp_path.glob("*.none"))  # one try at each collection, nothing remembered as "no picture"
    empty = fs.FreePictures(tmp_path, client=Web())
    assert empty.film("coffee", "coffee") is None and list(tmp_path.glob("*.none"))


def test_a_found_picture_comes_on_its_word():
    from clipforge.visual import broll

    words = [{"text": t, "start": 4 + i * 0.4, "end": 4 + i * 0.4 + 0.35} for i, t in enumerate(
        ["We", "were", "sitting", "there", "with", "a", "big", "coffee", "and", "talking", "about", "the", "whole", "plan", "again."])]
    clip = broll.LibraryClip("free:1", "coffee", path="x.mp4", duration=6, word="coffee", credit={"licence": "CC0"})

    class Same:
        def embed(self, texts):
            return np.ones((len(texts), 4), np.float32) / 2

    placed, _s, _n = broll.plan(words, 30, [clip], embedder=Same())
    at = next(w["start"] for w in words if w["text"] == "coffee")
    assert len(placed) == 1 and abs(placed[0].start - (at - 0.15)) < 0.01 and placed[0].credit["licence"] == "CC0"
    other = broll.LibraryClip("free:2", "horse", path="y.mp4", duration=6, word="horse")
    assert broll.plan(words, 30, [other], embedder=Same())[0] == []  # never on a line that does not say it


# ------------------------------------------------------------------ settings
def test_new_settings_have_safe_defaults_and_reach_the_plan():
    from clipforge.handlers.media_jobs import _extras_onto
    from clipforge.media import render
    from clipforge.services.app_settings import ClipSettings, VisualSettings
    from clipforge.styles import PRESETS

    c, v = ClipSettings(), VisualSettings()
    assert (c.scene_layout, c.color_per_shot, c.sound_leads, c.screen_focus) == ("auto", True, True, True)
    assert v.broll_free is False and v.split_screen == "auto"
    plan = render.plan_edits(0, 20, [], [], remove_silences=False, aspect="9:16")
    _extras_onto(plan, c, PRESETS["signature"], text="hello", decided={"scenes": "busy", "scenes_calm": True})
    assert plan.scenes == "busy" and plan.scenes_auto and plan.scenes_calm
    _extras_onto(plan, ClipSettings(animated_scenes="off"), PRESETS["signature"], text="hello", decided={"scenes": "busy"})
    assert plan.scenes == "off" and not plan.scenes_auto


# ------------------------------------------------------------------ what the trial edits showed
def test_a_quiet_game_is_not_cut_down_to_its_few_words():
    from clipforge.media import render

    words = [{"text": "there", "start": 20.0, "end": 20.5}, {"text": "floor", "start": 60.0, "end": 60.6}]
    quiet = render.plan_edits(10, 80, [(10, 19.5), (21, 59.5), (61, 80)], words, remove_silences=True)
    assert quiet.keep == [(10, 80)] and any("about the picture" in n for n in quiet.notes)
    talk = [{"text": "word", "start": 10 + i * 0.5, "end": 10.45 + i * 0.5} for i in range(60)]
    assert render.plan_edits(10, 80, [(41, 60)], talk, remove_silences=True).removed_silence_s > 15


def test_a_hyphen_belongs_to_its_word():
    from clipforge.media import transcription as tr

    said = [(" E", 1.0, 1.2), ("-Tank", 1.2, 1.6), (" -", 2.0, 2.1), (" and", 2.2, 2.4), (" -5", 6.0, 6.4)]
    model = SimpleNamespace(transcribe=lambda audio, **o: ([SimpleNamespace(words=[
        SimpleNamespace(word=w, start=a, end=b, probability=0.9) for w, a, b in said])], None))
    words = tr.FasterWhisperEngine()._transcribe(model, np.zeros(16000, np.float32), 0.0, "en")
    assert [w.text for w in words] == ["E-Tank", "-", "and", "-5"] and (words[0].start, words[0].end) == (1.0, 1.6)


def test_a_dark_hall_is_framed_on_its_screen():
    from clipforge.media.render import _tight_window, _without_bars

    path = SimpleNamespace(source_width=1920, source_height=1080)
    middle = np.zeros(640)
    middle[200:420] = 1
    x, width = _tight_window([middle], path)
    assert 860 <= width <= 900 and x <= 600 and x + width >= 1255
    assert _tight_window([np.ones(640)], path) is None and _tight_window([], path) is None
    bars = np.r_[np.zeros(40), np.full(280, 200.0), np.zeros(40)]
    assert _without_bars([bars], 1080) == (120, 840) and _without_bars([np.full(360, 90.0)], 1080) == (0, 1080)


def test_a_caption_leaves_the_lips_when_the_face_fills_the_picture(monkeypatch):
    from clipforge.media import render

    monkeypatch.setattr(render, "obstacle_spans", lambda *a: [(0, 10, 0.12, 0.78)])
    place = render.caption_placement(None, None, 0.30)
    assert 1 - place(1, 2, 0.05) > 0.8
    monkeypatch.setattr(render, "obstacle_spans", lambda *a: [(0, 10, 0.2, 0.5)])
    assert render.caption_placement(None, None, 0.30)(1, 2, 0.05) is None


def test_the_sound_is_read_apart_from_the_pictures(two_cameras, tmp_path, monkeypatch):
    from clipforge.media import ffmpeg_tools, render

    seen, real = [], ffmpeg_tools.run
    monkeypatch.setattr(ffmpeg_tools, "run", lambda args, *a, **k: (seen.append([str(x) for x in args]), real(args, *a, **k))[1])
    plan = render.plan_edits(0, 12, [], [], remove_silences=False, aspect="16:9", burn_captions=False)
    plan.keep, plan.fps = [(0.0, 3.0), (5.0, 8.0), (9.0, 11.0)], 30
    out = tmp_path / "o.mp4"
    render.render(two_cameras, plan, [], out, tmp_path / "w", has_video=True, has_audio=True)
    args = next(a for a in seen if a.count("-an") == 3)
    assert args.count("-vn") == 1
    got = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=duration", "-of", "csv=p=0", str(out)], capture_output=True,
                         text=True, check=True).stdout.split()
    assert abs(float(got[0]) - 8) < 0.05 and abs(float(got[1]) - 8) < 0.05


def test_no_present_on_free_in_a_sad_story():
    from clipforge.shorts import production_plan as pp

    text = "Everyone was scared of the war. People died that winter and nobody was free to go home. We were afraid and we cried. "
    words = [{"text": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate((text * 3).split())]
    d = pp.review(pp.make(words, 0, words[-1]["end"], style_spec=SimpleNamespace(cards=True))).decisions
    assert d["scenes_calm"] and not d["explainer_cards"] and not d["animations"]


# ------------------------------------------------------- a video where nobody speaks
def _quiet_source(duration=60.0):
    from clipforge.media import highlights

    visual = [{"t": n / 2, "faces": [], "motion": 30.0 if 24 <= n / 2 < 48 else 1.0, "sharpness": 300.0, "brightness": 120.0}
              for n in range(int(duration * 2))]
    return highlights.SourceSignals(duration=duration, visual=visual, scenes=[{"start": 0.0}, {"start": 24.0}, {"start": 48.0}],
                                    levels_db=[-20.0 if 24 <= n / 2 < 48 else -45.0 for n in range(int(duration * 2))])


def test_a_video_without_speech_is_cut_by_its_pictures():
    from clipforge.media import highlights

    req = highlights.SelectionRequest(count=2, min_s=15, max_s=30)
    chosen, stats = highlights.from_pictures(_quiet_source(), req)
    assert (chosen[0].start, chosen[0].end) == (24.0, 48.0) and stats["candidates"] >= 2
    assert all(15 <= c.duration <= 30 for c in chosen)
    assert highlights.from_pictures(highlights.SourceSignals(duration=30.0), req)[0] == []  # sound only: nothing to see


def test_a_split_box_stays_on_its_own_side():
    from clipforge.visual import split

    box = split._box(0.25, 0.5, 0.03, 1920, 1080, (0.0, 0.5))
    other = split._box(0.75, 0.5, 0.03, 1920, 1080, (0.5, 1.0))
    assert box.x + box.w <= 962 and other.x >= 958
    assert abs(box.w / box.h - split.HALF_ASPECT) < 0.02


# ------------------------------------------------------- the language really spoken
def _hearing(monkeypatch, heard, seconds=120.0):
    import numpy as np

    from clipforge.media import transcription as tr

    engine, calls = tr.FasterWhisperEngine(), []

    class Model:
        def detect_language(self, audio, vad_filter=True):
            calls.append(1)
            p = heard[min(len(calls), len(heard)) - 1]
            return max(p, key=p.get), max(p.values()), list(p.items())

    monkeypatch.setattr(engine, "_local_model", lambda: "m")
    monkeypatch.setattr(engine, "_load", lambda *a, **k: Model())
    monkeypatch.setattr(engine, "device", lambda: ("cpu", "int8"))
    monkeypatch.setattr(tr.ffmpeg_tools, "wav_duration", lambda p: seconds)
    monkeypatch.setattr(tr.ffmpeg_tools, "read_wav", lambda p, a=0, b=None: np.zeros(16000, np.int16))
    return engine, calls


def test_the_language_spoken_wins_only_when_it_is_clear(monkeypatch, tmp_path):
    engine, calls = _hearing(monkeypatch, [{"hi": 0.9, "en": 0.05}])
    assert engine.hear_language(tmp_path, "en") == "hi" and len(calls) == 3
    engine, calls = _hearing(monkeypatch, [{"en": 0.95, "hi": 0.02}])
    assert engine.hear_language(tmp_path, "en") == "en" and len(calls) == 1  # one listen is enough
    engine, _ = _hearing(monkeypatch, [{"hi": 0.9, "en": 0.1}, {"en": 0.5, "hi": 0.5}, {"en": 0.55, "hi": 0.3}])
    assert engine.hear_language(tmp_path, "en") == "en"  # mixed: what Settings say
    engine, _ = _hearing(monkeypatch, [{"hi": 0.95, "ur": 0.04}])
    assert engine.hear_language(tmp_path, "ur") == "ur"  # Urdu is often heard as Hindi
    engine, _ = _hearing(monkeypatch, [{"hi": 0.58, "en": 0.22, "ur": 0.16}], seconds=23)
    assert engine.hear_language(tmp_path, "en") == "hi"  # Hindi and Urdu together are clear


def test_pieces_of_one_shot_share_one_colour(two_cameras):
    from clipforge.media import grading

    # a pause cut out inside the first shot: no source cut between the pieces, so one look
    shots, _ = grading.shots(two_cameras, [(0.0, 1.5), (2.0, 3.8), (4.2, 7.5)], [4.0, 8.0])
    assert [s.look for s in shots][:2] == [0, 0] and shots[2].look == 1


def test_a_face_that_never_moves_is_no_speaker():
    from clipforge.media import picture

    def looks(step):
        return [{"t": n / 2, "faces": [{"cx": 0.16 + step * (n % 2), "cy": 0.34, "area": 0.045}], "motion": 0.15, "sharpness": 2300.0,
                 "brightness": 96.0} for n in range(40)]
    assert picture.read(looks(0.0), [(0.0, 20.0)]).kind == "screen"  # window shapes on a screen recording
    assert picture.read(looks(0.01), [(0.0, 20.0)]).kind == "speaker"


def test_a_science_film_is_not_a_money_talk():
    from clipforge import styles
    from clipforge.media.picture import Picture

    text = ("It was installed in the International Space Station in 2002 to allow small and medium-sized investigations from many disciplines, "
            "including biotechnology, combustion science and fluid physics. Many of these experiments can involve fluids and flames. "
            "Every investigation is watched by the astronauts and by researchers on Earth.")
    film = Picture("mixed", 0.4, 5.0, 100.0, 9.0)
    assert styles.auto_pick(text, duration_s=22, picture=film)[0] == "documentary"
    assert styles.auto_pick(text, duration_s=22)[0] != "bold_creator"
    assert styles.auto_pick("I invested my money and my investments made a profit for the business", duration_s=6)[0] == "bold_creator"


def test_or_between_two_deeds_is_not_a_choice():
    from clipforge.media import scenes

    assert scenes.scene_for(said("make the astronauts sick or damage the station"))[0].kind != "versus"
    assert scenes.scene_for(said("would you take coffee or tea?"))[0].kind == "versus"


def test_a_number_never_borrows_words_from_the_next_sentence():
    from clipforge.media import scenes

    s, _ = scenes.scene_for(said("around age 10. The first person is Rafaela"))
    assert "Rafaela" not in s.text and "first" not in s.text
    assert scenes.scene_for(said("10. The first person is Rafaela"))[1] < 0.3  # nothing to say what it counts


def test_one_mistaken_face_does_not_light_a_dark_stage(tmp_path):
    from clipforge.media import grading

    stage = tmp_path / "stage.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x0d0d0d:s=480x270:r=30:d=12,drawbox=x=20:y=40:w=90:h=120:c=0xa0c8ff:t=fill",
                    "-pix_fmt", "yuv420p", str(stage)], check=True)
    looks = [{"t": n / 2, "faces": [{"cx": 0.7, "cy": 0.5, "area": 0.03}] if n == 3 else []} for n in range(24)]
    _, stats = grading.shots(stage, [(0.0, 12.0)], [], looks)
    assert stats[0].face is None and any("blacks stay black" in r for r in grading.correction(stats[0]).reasons)


def test_the_camera_follows_the_videos_own_cuts_and_reframes_a_long_answer():
    from clipforge.visual import motion

    words = [{"text": f"word{n}" + ("." if n % 12 == 11 else ""), "start": n / 2, "end": n / 2 + 0.4} for n in range(80)]
    inputs = motion.MotionInputs(duration=40.0, words=words, cuts=[], roles=[], existing_changes=[8.0], blocked=[])
    effects, _ = motion.plan(inputs, pacing=False, role_effects=False, drift=True)
    assert effects[0].end <= 8.0 <= effects[1].start  # the source changes its shot at 8 s: so does the camera
    close = [e for e in effects if e.kind == "pace_punch"]
    assert len(close) >= 2 and all(e.scale >= 1.1 and e.duration >= 3.4 for e in close)
    assert all(any(abs(e.start - w["start"]) < 0.1 for w in words) for e in close)  # never inside a word
    assert all(a.end <= b.start + 0.001 for a, b in itertools.pairwise(effects))
    assert motion.longest_static(inputs, effects, []) < 12
    quiet = motion.MotionInputs(duration=40.0, words=[], cuts=[], roles=[], existing_changes=[], blocked=[])
    assert [e.kind for e in motion.plan(quiet, pacing=False, role_effects=False, drift=True)[0]] == ["push_in"]  # nobody talks


def test_talk_with_commas_is_not_a_list():
    from clipforge.media import scenes

    s, _ = scenes.scene_for(said("Well, I would love to, uh, now pass the microphone"))
    assert s.kind != "list"
    s, _ = scenes.scene_for(said("They look and feel like new, fresh and fragrant"))
    assert s.kind == "list"


def test_a_hindi_word_keeps_its_own_letters():
    from clipforge.media.transcription import own_letters

    assert own_letters("λोग") == "लोग" and own_letters("हिंदी") == "हिंदी" and own_letters("café") == "café" and own_letters("λ") == "λ"
    assert own_letters("को\ufffd\ufffdने") == "कोने" and own_letters("\ufffd") == ""


def test_hindi_and_urdu_are_written_in_their_own_letters_only():
    from clipforge.media import transcription as tr

    plain = [*range(33, 127), *range(161, 173), *range(174, 256)]
    letter = {b: chr(b) for b in plain}
    letter.update({b: chr(256 + n) for n, b in enumerate(b for b in range(256) if b not in plain)})
    pieces = ["और", "اور", "лог", "λ", "hello", " और", "é"]
    names = ["".join(letter[b] for b in p.encode()) for p in pieces] + ["<|hi|>"]
    tok = SimpleNamespace(get_vocab_size=lambda: len(names), id_to_token=lambda i: names[i])
    tr._foreign.clear()
    assert tr.foreign_tokens(tok, "hi") == [1, 2, 3]
    assert tr.foreign_tokens(tok, "ur") == [0, 2, 3, 5]
    assert tr.foreign_tokens(tok, "en") == [] and tr.foreign_tokens(tok, None) == []
    tr._foreign.clear()
