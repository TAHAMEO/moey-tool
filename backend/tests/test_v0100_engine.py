"""0.10.0: the editing engine: what is set is what comes out, in the picture and in the sound."""

from __future__ import annotations

import itertools
import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np
import pytest

from clipforge.media import ffmpeg_tools
from clipforge.studio import compose, document, export, motion

RATE = 48000


def _ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


@pytest.fixture(scope="module")
def files(tmp_path_factory) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("engine")
    # the grey gets lighter with every frame: which moment of the file shows can be read off the picture
    _ff("-f", "lavfi", "-i", "color=black:s=320x180:r=30:d=4,format=gray,geq=lum='16+N*1.8'", "-f", "lavfi", "-i", "sine=440:d=4:r=48000", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "10", "-c:a", "aac", "-shortest", str(d / "ramp.mp4"))
    # a red ball in front of a green wall
    im = np.zeros((360, 640, 3), np.uint8)
    im[:] = (20, 200, 40)
    cv2.circle(im, (320, 180), 90, (210, 30, 30), -1)
    cv2.imwrite(str(d / "green.png"), im[..., ::-1])
    # a textured wall with one dark spot
    rng = np.random.default_rng(1)
    wall = cv2.GaussianBlur(rng.integers(120, 200, (400, 400, 3)).astype(np.uint8), (0, 0), 3)
    cv2.circle(wall, (200, 200), 14, (10, 10, 10), -1)
    cv2.imwrite(str(d / "spot.png"), wall)
    # a scene filmed with a shaking hand; and a square that walks through a still one
    scene = cv2.GaussianBlur(rng.integers(0, 255, (300, 460, 3)).astype(np.uint8), (0, 0), 2.5)
    for k in range(40):
        cv2.circle(scene, (int(rng.integers(460)), int(rng.integers(300))), int(rng.integers(4, 16)), tuple(int(v) for v in rng.integers(0, 255, 3)), -1)
    shake, walk = (cv2.VideoWriter(str(d / f"{n}.avi"), cv2.VideoWriter_fourcc(*"MJPG"), 30, (320, 180)) for n in ("shake", "walk"))
    offsets = []
    thing = rng.integers(0, 255, (9, 9, 3)).astype(np.uint8)
    thing = cv2.resize(thing, (36, 36), interpolation=cv2.INTER_NEAREST)
    for n in range(90):
        dx, dy = (int(v) for v in rng.integers(-9, 10, 2))
        offsets.append((dx, dy))
        shake.write(scene[60 + dy:240 + dy, 70 + dx:390 + dx])
        f = (scene[60:240, 70:390] * 0.35).astype(np.uint8)
        x, y = 40 + 2 * n, 50 + n // 2
        f[y:y + 36, x:x + 36] = thing
        walk.write(f)
    shake.release()
    walk.release()
    for n in ("shake", "walk"):
        _ff("-i", str(d / f"{n}.avi"), "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "12", str(d / f"{n}.mp4"))
    for hz in (300, 1000):
        _ff("-f", "lavfi", "-i", f"sine={hz}:d=4:r=48000", str(d / f"s{hz}.wav"))
    return {f"00000000-0000-0000-0000-{i:012d}": p for i, p in enumerate(d / n for n in ("ramp.mp4", "green.png", "spot.png", "shake.mp4", "walk.mp4", "s300.wav", "s1000.wav"))}


RAMP, GREEN, SPOT, SHAKE, WALK, LOW, HIGH = (f"00000000-0000-0000-0000-{i:012d}" for i in range(7))


def _doc(*items, w=320, h=180, kind="video", sound=(), **more) -> dict:
    return document.clean({"kind": kind, "w": w, "h": h, "fps": 30, "tracks": [{"type": "visual", "items": [i]} for i in items] + [{"type": "audio", "items": [i]} for i in sound], **more})


def _sources(files, tmp_path):
    return compose.Sources(files.get, tmp_path)


def _shot(files, tmp_path, doc, t=0.0) -> np.ndarray:
    with _sources(files, tmp_path) as src:
        return compose.Composer(doc, src).frame(t).astype(np.float32)


def _moment(im: np.ndarray) -> float:
    """Which second of the ramp this is."""
    return (float(im[60:120, 100:220].mean()) - 16) / 1.8 / 30


def _sound(files, tmp_path, doc, name="mix.wav") -> np.ndarray:
    out = tmp_path / name
    with _sources(files, tmp_path) as src:
        assert export.mix(doc, src, out, run=lambda a: ffmpeg_tools.run(a))
    with wave.open(str(out)) as w:
        assert w.getframerate() == RATE
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, w.getnchannels()).astype(np.float32) / 32768


def _tone(a: np.ndarray, start: float, end: float) -> tuple[float, float]:
    """(the strongest tone in Hz, how loud 0-1)"""
    x = a[int(start * RATE):int(end * RATE)].mean(1)
    f = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return float(np.argmax(f) * RATE / len(x)), float(np.sqrt((x ** 2).mean()))


# ------------------------------------------------------------------ time
@pytest.mark.parametrize(("more", "at", "second"), [
    ({}, 1.0, 1.0), ({"in": 1.5}, 1.0, 2.5), ({"speed": 2}, 1.0, 2.0), ({"speed": 0.5}, 1.0, 0.5), ({"reverse": True}, 0.5, 1.5), ({"freeze": True, "in": 2}, 1.0, 2.0),
    ({"speed_curve": [[0, 1], [1, 3]]}, 1.0, 1.5)])
def test_the_right_moment_shows(files, tmp_path, more, at, second):
    doc = _doc({"type": "video", "asset": RAMP, "start": 0, "duration": 2, **more})
    assert _moment(_shot(files, tmp_path, doc, at)) == pytest.approx(second, abs=0.06)


def test_keyframes_move_and_fade(files, tmp_path):
    box = {"type": "shape", "shape": "rect", "w": 0.1, "h": 0.1, "fill": "#FFFFFF", "start": 1, "duration": 2, "keyframes": {
        "x": [{"t": 0, "v": 0.2, "ease": "linear"}, {"t": 2, "v": 0.8, "ease": "linear"}], "opacity": [{"t": 0, "v": 1, "ease": "linear"}, {"t": 2, "v": 0, "ease": "linear"}]}}
    doc = _doc(box)
    assert _shot(files, tmp_path, doc, 0.5).max() == 0
    for t, x, light in ((1.0, 0.2, 255), (2.0, 0.5, 127.5), (2.5, 0.65, 64)):
        im = _shot(files, tmp_path, doc, t)[..., 0]
        cols = np.nonzero(im.max(0) > 5)[0]
        assert cols.mean() / 320 == pytest.approx(x, abs=0.02) and im.max() == pytest.approx(light, abs=6)


@pytest.mark.parametrize("smooth", ["blend", "flow"])
def test_slow_motion_makes_pictures_in_between(files, tmp_path, smooth):
    doc = _doc({"type": "video", "asset": WALK, "start": 0, "duration": 4, "speed": 0.25, "smooth": smooth})
    with _sources(files, tmp_path) as src:
        c = compose.Composer(doc, src)
        shots = [c.frame(1.0 + n / 30).astype(np.float32) for n in range(5)]
    steps = [float(np.abs(a - b).mean()) for a, b in itertools.pairwise(shots)]
    assert min(steps) > 0.1  # without it three of four pictures would be the same


# ------------------------------------------------------------------ pictures
def test_green_screen(files, tmp_path):
    ground = {"type": "shape", "shape": "rect", "w": 1, "h": 1, "fill": "#0000FF"}
    im = _shot(files, tmp_path, _doc(ground, {"type": "image", "asset": GREEN, "chroma": {"colour": "#14C828", "similar": 40, "smooth": 20, "spill": 60}}, w=640, h=360, kind="picture"))
    assert im[20, 20].tolist() == pytest.approx([0, 0, 255], abs=3)  # the wall is gone
    assert im[180, 320].tolist() == pytest.approx([210, 30, 30], abs=12)  # the ball is still there, in its own colour
    edge = im[180, 224:236]
    assert (edge[:, 1] < 90).all()  # and no green rim around it


def test_a_spot_is_removed_without_a_trace(files, tmp_path):
    plain = {"type": "image", "asset": SPOT, "fit": "stretch"}
    before = _shot(files, tmp_path, _doc(plain, w=400, h=400, kind="picture"))
    after = _shot(files, tmp_path, _doc({**plain, "retouch": [{"kind": "heal", "points": [[0.5, 0.5]], "size": 0.1, "soft": 0.3}]}, w=400, h=400, kind="picture"))
    assert before[200, 200].mean() < 30 and after[190:210, 190:210].min() > 110
    around = before[120:160, 120:160]
    assert after[185:215, 185:215].std() > 0.5 * around.std()  # it has the grain of the wall, not a flat patch
    assert np.abs(after - before)[:120].max() == 0  # nothing else was touched


def test_a_shaky_video_is_held_still(files, tmp_path):
    def shaking(**more) -> float:
        doc = _doc({"type": "video", "asset": SHAKE, "start": 0, "duration": 2.9, **more})
        with _sources(files, tmp_path) as src:
            c = compose.Composer(doc, src)
            shots = [cv2.cvtColor(c.frame(n / 30).copy(), cv2.COLOR_RGB2GRAY)[30:150, 50:270].astype(np.float32) for n in range(20, 60)]
        return float(np.mean([np.hypot(*cv2.phaseCorrelate(a, b)[0]) for a, b in itertools.pairwise(shots)]))

    assert shaking() > 5
    assert shaking(stabilise=100) < 0.15 * shaking()


def test_a_thing_is_followed(files):
    path = motion.follow(files[WALK], 0.0, 2.8, (40 / 320, 50 / 180, 36 / 320, 36 / 180))
    assert path[-1]["t"] > 2.6
    for p in path[::8]:
        n = p["t"] * 30
        assert p["x"] * 320 == pytest.approx(40 + 2 * n + 18, abs=3) and p["y"] * 180 == pytest.approx(50 + n / 2 + 18, abs=3)


def test_a_mask_shows_only_its_part(files, tmp_path):
    im = _shot(files, tmp_path, _doc({"type": "shape", "shape": "rect", "w": 1, "h": 1, "fill": "#FFFFFF", "mask": {"shape": "ellipse", "x": 0.5, "y": 0.5, "w": 0.5, "h": 0.5, "feather": 0}}, kind="picture"))
    assert im[90, 160].min() > 250 and im[10, 10].max() < 5 and im[90, 60].max() < 5


# ------------------------------------------------------------------ sound
def test_sounds_come_at_their_time_and_loudness(files, tmp_path):
    doc = _doc({"type": "shape", "start": 0, "duration": 4}, sound=[{"type": "audio", "asset": LOW, "start": 0, "duration": 1.5}, {"type": "audio", "asset": HIGH, "start": 2, "duration": 1.5, "volume": 0.5}], master={"even": False})
    a = _sound(files, tmp_path, doc)
    assert len(a) / RATE == pytest.approx(4, abs=0.05)
    (hz1, l1), (hz2, l2) = _tone(a, 0.2, 1.3), _tone(a, 2.2, 3.3)
    assert hz1 == pytest.approx(300, abs=3) and hz2 == pytest.approx(1000, abs=3) and l2 / l1 == pytest.approx(0.5, abs=0.06)
    assert _tone(a, 1.6, 1.9)[1] < 0.001


@pytest.mark.parametrize(("more", "hz"), [({"speed": 2}, 300), ({"speed": 2, "sound": {"keep_pitch": False}}, 600), ({"sound": {"pitch": 12}}, 600), ({"speed": 0.5}, 300)])
def test_speed_and_pitch(files, tmp_path, more, hz):
    a = _sound(files, tmp_path, _doc(sound=[{"type": "audio", "asset": LOW, "start": 0, "duration": 1.8, **more}], master={"even": False}))
    assert _tone(a, 0.3, 1.5)[0] == pytest.approx(hz, rel=0.02)


def test_volume_follows_its_keyframes_and_fades(files, tmp_path):
    a = _sound(files, tmp_path, _doc(sound=[{"type": "audio", "asset": LOW, "start": 0, "duration": 4, "fade_in": 1, "keyframes": {"volume": [{"t": 2, "v": 1, "ease": "linear"}, {"t": 3, "v": 0, "ease": "linear"}]}}], master={"even": False}))
    loud = [_tone(a, t, t + 0.1)[1] for t in (0.05, 0.5, 1.5, 2.45, 3.2)]
    assert loud[0] < 0.2 * loud[2] and loud[1] == pytest.approx(0.55 * loud[2], rel=0.2) and loud[3] == pytest.approx(0.5 * loud[2], rel=0.2) and loud[4] < 0.001


def test_music_steps_back_while_somebody_speaks(files, tmp_path):
    doc = _doc(sound=[{"type": "audio", "asset": LOW, "start": 0, "duration": 4, "sound": {"duck": True}}, {"type": "audio", "asset": HIGH, "start": 1.5, "duration": 1}], master={"even": False})
    a = _sound(files, tmp_path, doc)

    def low(t: float) -> float:
        x = a[int(t * RATE):int((t + 0.5) * RATE)].mean(1)
        return float(np.abs(np.fft.rfft(x * np.hanning(len(x))))[int(290 * 0.5):int(310 * 0.5) + 1].max())

    assert low(1.8) < 0.5 * low(0.7) and low(3.4) > 0.8 * low(0.7)


def test_the_whole_export(files, tmp_path):
    """Two clips with a transition, words, a backwards part and sound: length, size and the moments are right."""
    doc = document.clean({"kind": "video", "w": 360, "h": 640, "fps": 30, "background": {"type": "blur"}, "tracks": [
        {"type": "visual", "items": [{"type": "video", "asset": RAMP, "start": 0, "duration": 1.5, "fit": "contain"}, {"type": "video", "asset": RAMP, "start": 1.5, "duration": 1.5, "in": 1, "reverse": True, "fit": "contain", "transition": {"type": "dissolve", "duration": 0.4}}]},
        {"type": "visual", "items": [{"type": "text", "text": "HELLO", "start": 0.5, "duration": 2, "y": 0.2, "anim_in": {"type": "pop", "duration": 0.3}}]}]})
    out = tmp_path / "out.mp4"
    told = []
    made = export.video(doc, lambda: _sources(files, tmp_path), out, quality="draft", progress=lambda f, _l: told.append(f))
    p = ffmpeg_tools.probe(out)
    assert made["duration"] == pytest.approx(3, abs=0.05) and p.duration_s == pytest.approx(3, abs=0.08) and p.has_audio and p.width * 640 == p.height * 360
    assert told == sorted(told) and told[-1] > 0.9
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-vf", "scale=360:640,fps=30", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    v = np.frombuffer(raw, np.uint8).reshape(-1, 640, 360, 3).astype(np.float32)
    assert abs(len(v) - 90) <= 1
    middle = v[:, 300:340, 100:260].mean((1, 2, 3))
    assert middle[5] < middle[35] and middle[60] > middle[85]  # forwards, then backwards
    assert v[30, 60:200].max() > 240 and v[5, 60:200].max() < 200  # the words are there only in their time


def test_stopping_an_export_stops_it(files, tmp_path):
    doc = _doc({"type": "video", "asset": RAMP, "start": 0, "duration": 3})
    with pytest.raises(export.Stopped):
        export.video(doc, lambda: _sources(files, tmp_path), tmp_path / "no.mp4", stop=lambda: True)
    assert not (tmp_path / "no.mp4").exists()
