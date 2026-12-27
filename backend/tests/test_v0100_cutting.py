"""0.10.0: who talks is heard as well as seen, upright videos inside a wide picture, people who leave the picture."""

import subprocess

import numpy as np
import pytest

from clipforge.visual import groups, speakers, talks


def _mouth(moves, seconds=12.0):
    rng = np.random.default_rng(4)
    return [(k / speakers.FPS, 0.02 + abs(rng.normal(0, 0.05 if moves else 0.002))) for k in range(int(seconds * speakers.FPS))]


# ------------------------------------------------------------------ who talks
def test_sound_settles_it_when_both_mouths_move():
    """Somebody chews or laughs while the other one talks."""
    seconds, heard = 12.0, np.full((2, 300), -2.0, np.float32)
    heard[0, :150], heard[1, 150:] = 2.0, 2.0
    turns = speakers.turns([_mouth(True), _mouth(True)], [(0.0, seconds)], heard=[heard])
    assert [who for *_, who in turns] == [0, 1] and abs(turns[0][1] - 6.0) < 0.8


def test_nobody_in_the_picture_talks():
    """A voice from outside: the picture stays on everybody."""
    assert speakers.turns([_mouth(True), _mouth(True)], [(0.0, 12.0)], heard=[np.full((2, 300), -3.0, np.float32)]) == [(0.0, 12.0, None)]


def test_a_part_without_sound_goes_by_the_mouths():
    turns = speakers.turns([_mouth(True), _mouth(False)], [(0.0, 12.0)], heard=[None])
    assert {who for *_, who in turns} == {0}


def test_the_network_gives_a_mark_for_every_frame():
    rng = np.random.default_rng(1)
    marks = talks.marks(rng.integers(0, 255, (2, 330, talks.SIDE, talks.SIDE), np.uint8), rng.normal(0, 2000, int(330 / talks.FPS * talks.RATE)))
    assert marks.shape == (2, 330) and np.isfinite(marks).all()


def test_the_sound_marks_are_there_for_a_short_sound_too():
    assert talks.sound_marks(np.zeros(900), 40).shape == (40, 13)


def test_a_video_without_sound_has_no_voice(tmp_path):
    f = tmp_path / "quiet.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=320x180:d=2", str(f)], check=True)
    assert talks.voice(f, 0, 2) is None


# ------------------------------------------------------------------ an upright video in a wide one
@pytest.mark.parametrize("back", ["color=white:s=1280x720:r=15:d=4", "color=black:s=1280x720:r=15:d=4", "testsrc2=s=1280x720:r=15:d=4,boxblur=30"])
def test_an_upright_video_is_found(tmp_path, back):
    f = tmp_path / "up.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", back, "-f", "lavfi", "-i", "testsrc2=s=404x720:r=15:d=4,noise=alls=30:allf=t", "-filter_complex", "[0][1]overlay=438:0", "-t", "4", str(f)], check=True)
    x, y, w, h = groups.phone_video(f, 0, 4, (1280, 720))
    assert abs(x - 438) < 14 and y < 14 and abs(w - 404) < 24 and h > 690


def test_an_ordinary_wide_picture_is_none(tmp_path):
    f = tmp_path / "wide.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=15:d=3,noise=alls=30:allf=t", str(f)], check=True)
    assert groups.phone_video(f, 0, 3, (1280, 720)) is None


# ------------------------------------------------------------------ coming and going
def _samples(paths, seconds=12.0, fps=3.0):
    out = []
    for k in range(int(seconds * fps)):
        t = k / fps
        out.append({"t": t, "faces": [{"cx": x / 1280, "cy": 0.4, "area": 120 * 120 / (1280 * 720)} for p in paths if (x := p(t)) is not None]})
    return out


def test_somebody_who_leaves_ends_the_rows():
    walks = lambda t: 400 - 55 * t if t < 6.5 else None
    parts = groups.comings_and_goings(_samples([walks, lambda t: 800]), (1280, 720), 0.0, 12.0)
    assert len(parts) == 2 and 5.5 < parts[0][1] < 7.2 and parts[0][1] == parts[1][0]


def test_somebody_who_looks_down_stays():
    nods = lambda t: None if 4 < t < 7 else 400
    assert groups.comings_and_goings(_samples([nods, lambda t: 800]), (1280, 720), 0.0, 12.0) == [(0.0, 12.0)]
