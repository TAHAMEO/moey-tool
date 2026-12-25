"""0.8.6: every shot framed for the people in it: rows for several people, a facecam on top, the split only where it shows the faces."""
import subprocess
from pathlib import Path

import pytest

from clipforge.media import render
from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy
from clipforge.visual import groups, split, stacks

SRC, OUT = (1280, 720), (1080, 1920)


def _person(cx, cy=300, w=90, n=6):
    return groups.Person([(i / 3, float(cx), float(cy), float(w)) for i in range(n)], sure=n)


def _shown(person, box) -> bool:
    """The whole face is inside the window."""
    x, y, w, h = box
    half = 0.5 * person.w
    return x <= person.cx - half and person.cx + half <= x + w and y <= person.cy - half and person.cy + half <= y + h


@pytest.mark.parametrize("places", [(250, 1000), (180, 640, 1100), (130, 420, 800, 1130), (120, 330, 640, 900, 1150), (110, 300, 520, 740, 950, 1160)])
def test_two_to_six_people_are_all_shown_large(places):
    persons = [_person(x, w=70 if len(places) > 4 else 90) for x in places]
    kind, placed = groups.shot_plan(persons, SRC, OUT)
    assert kind == "rows" and sum(len(g) for g, _ in placed) == len(persons)
    assert [p.cx for g, _ in placed for p in g] == sorted(places)  # read from left to right
    for group, box in placed:
        assert all(_shown(p, box) for p in group)
        assert box[0] >= 0 and box[1] >= 0 and box[0] + box[2] <= SRC[0] + 1 and box[1] + box[3] <= SRC[1] + 1
        whole_strip = OUT[0] / SRC[0]  # how large a face was with the frame shown whole
        assert all(p.w * OUT[0] / box[2] > 1.6 * p.w * whole_strip for p in group)
        for other in persons:  # nobody is cut in half at an edge
            if other not in group:
                inside = max(0.0, min(other.cx + 0.5 * other.w, box[0] + box[2]) - max(other.cx - 0.5 * other.w, box[0])) / other.w
                assert inside < 0.05 or inside > 0.95


def test_people_who_sit_together_share_one_window():
    persons = [_person(600, w=80), _person(740, w=80)]
    kind, box = groups.shot_plan(persons, SRC, OUT)
    assert kind == "one" and all(_shown(p, box) for p in persons)


def test_a_crowd_and_a_single_person_are_left_alone():
    assert groups.shot_plan([_person(60 + 130 * i, w=40) for i in range(9)], SRC, OUT)[0] == "leave"
    assert groups.shot_plan([_person(600)], SRC, OUT)[0] == "leave"


def test_faces_far_away_and_seen_once_are_not_people():
    def face(cx, side, sure=True):
        return {"cx": cx, "cy": 0.4, "area": (side / 1280) * (side / 720), "sure": sure}

    samples = [{"t": i / 3, "faces": [face(0.2, 100), face(0.8, 95), face(0.5, 25)] + ([face(0.6, 100)] if i == 2 else [])} for i in range(9)]
    assert sorted(round(p.cx) for p in groups.people(samples, SRC)) == [256, 1024]


# ------------------------------------------------------------------ the clip-wide split
def _samples(*times_and_faces):
    return [{"t": float(t), "faces": [{"cx": cx, "cy": cy, "area": 0.02} for cx, cy in faces]} for t, faces in times_and_faces]


def test_the_split_only_where_its_two_boxes_show_the_faces():
    layout = split.SplitLayout(top=split._box(0.25, 0.4, 0.02, *SRC, (0.0, 0.5)), bottom=split._box(0.75, 0.4, 0.02, *SRC, (0.5, 1.0)), coverage=0.7)
    keep = [(0.0, 20.0)]
    seated = _samples(*((t, [(0.25, 0.4), (0.75, 0.4)]) for t in range(20)))
    assert split.held(layout, seated, keep, *SRC) > 0.95
    cutting = _samples(*((t, [(0.25, 0.4), (0.75, 0.4)] if t % 2 else [(0.5, 0.4)]) for t in range(20)))  # a close-up in the middle in between
    assert split.held(layout, cutting, keep, *SRC) < 0.75
    assert split.held(layout, [], keep, *SRC) == 1.0


# ------------------------------------------------------------------ a facecam over a game
def test_the_facecam_is_on_top_and_the_game_under_it():
    path = CropPath(source_width=1280, source_height=720, segments=[CropSegment(0.0, 10.0, 404, 720, [CropKeyframe(0.0, 438.0, 0.0)], Strategy.GENERAL)])
    stacks.camera_over(path, (0.0, 0.0, 320.0, 240.0), (160.0, 110.0, 80.0), OUT)
    cam, game = path.segments[0].tiles
    assert (cam.y, cam.h + game.h, game.y) == (0, OUT[1], cam.h) and cam.w == game.w == OUT[0]
    k = cam.segment.keyframes[0]
    assert k.x <= 120 and k.x + cam.segment.width >= 200 and cam.segment.width <= 322  # the face, and only the camera's own picture
    assert game.segment.keyframes[0].x >= 318  # the camera isn't shown a second time inside the game
    for t in (cam, game):  # nothing is stretched
        assert abs(t.segment.width / t.segment.height - t.w / t.h) < 0.02


# ------------------------------------------------------------------ in the finished Short
def _bars(path: Path, seconds: float = 4.0) -> Path:
    """Four coloured quarters side by side, with a sound."""
    parts = ",".join(f"drawbox=x={320 * i}:y=0:w=320:h=720:color={c}:t=fill" for i, c in enumerate(("red", "green", "blue", "yellow")))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=black:s=1280x720:r=30:d={seconds},{parts}", "-f", "lavfi", "-i", f"sine=300:d={seconds}",
                    "-shortest", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _rows_everywhere(monkeypatch, people):
    def sample(_video, keep, **_kw):
        a, b = keep[0][0], keep[-1][1]
        return [{"t": a + 0.1 + i * 0.33, "faces": [{"cx": x, "cy": 0.45, "area": 0.012, "sure": True} for x in people]} for i in range(int((b - a) * 3))]

    monkeypatch.setattr(split, "sample_faces", sample)


def test_rows_in_the_picture_and_captions_on_the_line_between_them(tmp_path, monkeypatch):
    import cv2

    video = _bars(tmp_path / "in.mp4")
    _rows_everywhere(monkeypatch, (0.12, 0.88))
    plan = render.EditPlan(clip_start=0.0, clip_end=4.0, keep=[(0.0, 4.0)], burn_captions=True)
    plan.group_follow = False
    path = render.crop_path_for(video, plan, has_video=True)
    assert any(s.tiles for s in path.segments), plan.notes
    words = [{"text": w, "start": 0.4 + i * 0.4, "end": 0.75 + i * 0.4} for i, w in enumerate(["this", "is", "said", "by", "two", "people"])]
    out = tmp_path / "out.mp4"
    render.render(video, plan, words, out, tmp_path / "work", has_video=True, has_audio=True, crop_path=path)
    cap = cv2.VideoCapture(str(out))
    cap.set(cv2.CAP_PROP_POS_MSEC, 2000)
    ok, frame = cap.read()
    assert ok and frame.shape[:2] == (1920, 1080)
    upper, lower = frame[300, 540], frame[1650, 540]  # blue, green, red
    assert upper[2] > 150 and upper[0] < 90 and upper[1] < 90, upper  # the left person's red quarter above …
    assert lower[2] > 150 and lower[1] > 150 and lower[0] < 90, lower  # … the right one's yellow quarter below
    seam = path.segments[0].tiles[1].y
    band = frame[seam - 110:seam + 110].min(axis=2)
    assert (band > 200).mean() > 0.005  # white letters of the captions


def test_split_screen_off_puts_nobody_above_anybody(tmp_path, monkeypatch):
    video = _bars(tmp_path / "in.mp4")
    _rows_everywhere(monkeypatch, (0.12, 0.88))
    plan = render.EditPlan(clip_start=0.0, clip_end=4.0, keep=[(0.0, 4.0)])
    plan.group_rows = False
    assert not any(s.tiles for s in render.crop_path_for(video, plan, has_video=True).segments)


def test_the_blur_at_the_bottom_rests_while_people_show_in_rows():
    parts: list[str] = []
    render.bottom_blur_chain(parts, "[v]", 1080, 1920, 10.0, fps="30", away=[(2.0, 5.0)])
    assert "enable='not(between(t,2.000,5.000))'" in ";".join(parts)


@pytest.mark.parametrize("place,low,high", [("low", 0.70, 0.83), ("middle", 0.45, 0.6), ("high", 0.12, 0.32)])
def test_the_captions_stand_where_the_owner_wants_them(tmp_path, place, low, high):
    import cv2
    import numpy as np

    video = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=0x103050:s=720x1280:r=30:d=3", "-f", "lavfi", "-i", "sine=300:d=3", "-shortest", "-pix_fmt", "yuv420p", str(video)], check=True)
    plan = render.EditPlan(clip_start=0.0, clip_end=3.0, keep=[(0.0, 3.0)], burn_captions=True)
    plan.caption_place, plan.progress_bar = place, False
    words = [{"text": w, "start": 0.2 + i * 0.45, "end": 0.6 + i * 0.45} for i, w in enumerate(["words", "in", "their", "own", "place"])]
    render.render(video, plan, words, tmp_path / "out.mp4", tmp_path / "work", has_video=True, has_audio=True)
    cap = cv2.VideoCapture(str(tmp_path / "out.mp4"))
    cap.set(cv2.CAP_PROP_POS_MSEC, 1300)
    ok, frame = cap.read()
    rows = np.flatnonzero((frame.min(axis=2) > 200).any(axis=1)) / frame.shape[0]
    assert ok and rows.size and low <= rows.mean() <= high, rows.mean() if rows.size else None


def test_the_facecam_layout_wins_over_the_plan_to_keep_the_picture_whole(tmp_path, monkeypatch):
    """The visual plan had already said "kept whole" for a facecam video, and the camera never went on top."""
    video = _bars(tmp_path / "in.mp4")
    monkeypatch.setattr(render, "build_crop_path", lambda *a, **k: render.centre_crop(1280, 720, 2.0, aspect_w=9, aspect_h=16))
    asked = []
    monkeypatch.setattr(render, "_camera_on_top", lambda *a, **k: asked.append(1) or True)
    plan = render.EditPlan(clip_start=0, clip_end=2, keep=[(0, 2)], picture_in_picture=True)
    plan.notes = [render.WHOLE_NOTE]
    render.crop_path_for(video, plan, has_video=True)
    assert asked and not plan.picture_in_picture and not plan.notes


def _glitter(title: str | None):
    import cv2
    import numpy as np

    rng, looks = np.random.default_rng(3), []
    for _ in range(5):
        im = np.full((360, 640), 40, np.uint8)
        for x, y in zip(rng.integers(0, 640, 900), rng.integers(0, 360, 900), strict=True):
            cv2.circle(im, (int(x), int(y)), 1, int(rng.integers(120, 255)), -1)
        if title == "middle":
            cv2.putText(im, "THE JUDGING", (160, 190), 0, 1.6, 255, 3)
        elif title == "edge":  # the numbers of a game
            cv2.putText(im, "HP 100", (8, 30), 0, 0.8, 255, 2)
            cv2.putText(im, "12/30", (540, 350), 0, 0.8, 255, 2)
        looks.append(im)
    return looks


def test_a_title_on_a_moving_picture_is_found_and_the_numbers_of_a_game_are_not():
    import numpy as np

    columns = render._standing_title(_glitter("middle"))
    assert columns
    seen = np.flatnonzero(np.max(columns, axis=0))
    assert 150 <= seen[0] <= 175 and 440 <= seen[-1] <= 510
    assert render._standing_title(_glitter("edge")) == []
    assert render._standing_title(_glitter(None)) == []


def test_the_opening_words_know_where_the_face_is_when_the_picture_follows_who_talks():
    layout = {"kind": "split", "top": {"x": 26, "y": 0, "w": 292, "h": 260}, "bottom": {"x": 319, "y": 0, "w": 320, "h": 284},
              "full": [{"x": 70, "y": 0, "w": 202, "h": 360}, {"x": 377, "y": 0, "w": 202, "h": 360}], "close": [], "heads": [(171, 85, 80), (478, 110, 80)],
              "views": [{"start": 0, "end": 2, "kind": "full", "person": 0}, {"start": 2, "end": 4, "kind": "half", "person": None}]}
    plan = render.EditPlan(clip_start=0, clip_end=4, keep=[(0, 4)], layout=layout)
    path = CropPath(640, 360, [CropSegment(0, 2, 640, 360), CropSegment(2, 4, 640, 360)])
    alone, upper, lower = render.view_spans(plan, path, both=True)
    assert alone[2] < 0.1 and 0.35 < alone[3] < 0.45
    y = render.free_text_y(0.42, 0.09, [alone[2:]], top=0.1, bottom=0.7)
    assert y - 0.09 >= alone[3]
    assert upper[3] < 0.5 < lower[2] < lower[3] <= 1
    assert len(render.view_spans(plan, path)) == 1  # memes and scenes: only where one person fills the frame


def test_captions_leave_the_line_between_rows_while_a_card_covers_everything():
    from clipforge.visual.stacks import tile

    rows = [tile((0, 0, 400, 350), 0, 6, 0, 1080, 960), tile((400, 0, 400, 350), 0, 6, 960, 1080, 960)]
    path = CropPath(1280, 720, [CropSegment(0, 6, 1280, 720, tiles=rows)])
    plan = render.EditPlan(clip_start=0, clip_end=6, keep=[(0, 6)])
    plan.broll = [{"start": 2.0, "end": 4.0, "scene": "number"}]
    place = render.on_the_seam(plan, path, None)
    assert place(0.5, 1.0, 0.06) is not None and place(2.5, 3.0, 0.06) is None and place(4.5, 5.0, 0.06) is not None


def test_a_film_shown_beside_a_speaker_is_no_facecam():
    speaker = {"faces": [{"cx": 0.3, "cy": 0.35, "area": 0.03, "sure": True}, {"cx": 0.8, "cy": 0.4, "area": 0.004, "sure": True}]}
    game = {"faces": [{"cx": 0.8, "cy": 0.4, "area": 0.01, "sure": True}, {"cx": 0.3, "cy": 0.35, "area": 0.03, "sure": False}]}
    box = (0.62, 0.2, 0.34, 0.34)
    assert stacks._large_face_outside([speaker] * 10, box)
    assert not stacks._large_face_outside([game] * 10, box)


def test_a_view_is_framed_for_where_the_person_is_and_a_shot_without_them_is_shown_whole():
    from clipforge.visual import speakers
    from clipforge.visual.contracts import SplitBox, SplitLayout, SplitView

    box = {"w": 404, "h": 720, "y": 0}
    layout = SplitLayout(top=SplitBox(x=0, y=160, w=632, h=560), bottom=SplitBox(x=632, y=144, w=648, h=576), coverage=0.9,
                         full=[SplitBox(x=113, **box), SplitBox(x=753, **box)], close=[],
                         views=[SplitView(start=0, end=2, kind="full", person=0), SplitView(start=2, end=4, kind="full", person=0), SplitView(start=4, end=6, kind="half")])
    still = [(t / 5, 310.0, 330.0, 225.0) for t in range(10)]
    leaning = [(2.1 + t / 6, 130.0, 330.0, 225.0) for t in range(10)]
    speakers.settle(layout, [still + leaning, []], ((0.0, 0.5), (0.5, 1.0)), (1280, 720))
    first, second, third = layout.views
    assert not first.boxes  # it was in the picture: nothing moves
    b = second.boxes[0]
    assert b.x <= 130 - 0.5 * 160 and 130 + 0.5 * 160 <= b.x + b.w
    assert third.kind == "whole"
    chain = ";".join(render.split_piece_chain("[0:v]trim=0:1", 0, layout.model_dump(), 1080, 1920, view=third.model_dump()))
    assert "overlay" in chain and "vstack" not in chain


def test_a_close_face_that_jumps_aside_is_followed():
    from clipforge.vendor.autoclip import reframe
    from clipforge.vendor.autoclip.reframe.faces import FaceObservation
    from clipforge.vendor.autoclip.reframe.tracker import FaceTrack

    def path(places):
        track = FaceTrack(id=1, observations=[FaceObservation(i * 0.25, x, 300, 215, 260, 260, 0.0) for i, x in enumerate(places)])
        return reframe._track_segment(track, start_s=0, end_s=len(places) * 0.25, source_w=960, source_h=720, crop_w=404, crop_h=720, config=reframe.ReframeConfig(aspect_w=9, aspect_h=16))

    jumps = path([450] * 16 + [200] * 16)
    xs = [k.x for k in jumps.keyframes]
    assert max(xs) > 200 and min(xs) < 40
    assert len(path([450, 455, 448, 452] * 8).keyframes) == 1


def test_the_words_of_a_versus_card_are_readable_on_every_palette():
    from clipforge.media import scenes

    assert scenes._readable_on("#F5F1EA") == "#111111" and scenes._readable_on("#FFFFFF") == "#111111"
    assert scenes._readable_on("#111111") == "#FFFFFF" and scenes._readable_on("#1B2A6B") == "#FFFFFF"
