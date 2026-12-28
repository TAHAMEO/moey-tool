"""0.11.0: what is new in the engine: cut-outs of anything, selections, taking things out, captions word by word, Photoshop files, sound."""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np
import pytest

from clipforge.media import models
from clipforge.studio import document, drawing, ears, export, psd, smart
from clipforge.studio.compose import Composer, Sources


def needs(what: str):
    return pytest.mark.skipif(not all((models.model_path(k)).is_file() for k in smart.NEEDS[what]), reason=f"BLOCKED: the model for {what} isn't on this computer")


def scene(w: int = 900, h: int = 600) -> tuple[np.ndarray, np.ndarray]:
    """A table with a ball on it, and where the ball is."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    im = np.dstack([150 + 40 * np.sin(x / 60) + y * 0.05, 120 + 25 * np.sin(x / 60 + 0.5), 90 + 20 * np.cos(y / 40)])
    im += np.random.default_rng(1).normal(0, 3, im.shape)
    im = np.clip(im, 0, 255).astype(np.uint8)
    ball = np.zeros((h, w), np.uint8)
    cv2.circle(ball, (w // 2, h // 2), 110, 255, -1, cv2.LINE_AA)
    shade = np.clip(1.25 - np.hypot(x - w / 2 + 40, y - h / 2 + 40) / 190, 0.25, 1)[..., None]
    a = ball[..., None] / 255
    return (im * (1 - a) + np.array([215, 30, 40]) * shade * a).astype(np.uint8), ball


def test_the_document_keeps_the_new_things_and_drops_nonsense():
    it = document.item({"type": "image", "asset": "icon:x", "cutout": "object", "skin": 140, "behind": {"blur": 50, "what": "object"}, "mask": {"shape": "area", "rings": [[[0, 0], [1, 0], [1, 1]], [[0, 0]]]},
                        "retouch": [{"kind": "clone", "points": [[0.5, 0.5]], "from": [0.2, -9]}, {"kind": "redeye", "points": [[0.1, 0.1]]}]}, picture=True)
    assert it["cutout"] == "object" and it["skin"] == 100 and it["behind"] == {"blur": 50, "what": "object"} and len(it["mask"]["rings"]) == 1
    assert it["retouch"][0]["from"] == [0.2, -1] and it["retouch"][1]["kind"] == "redeye"
    assert "mask" not in document.item({"type": "image", "asset": "icon:x", "mask": {"shape": "area", "rings": []}})
    text = document.item({"type": "text", "text": "a b c", "said": [0, 0.5, 0.3], "lit": "box"})
    assert text["said"] == [0, 0.5, 0.5] and text["lit"] == "box" and "lit" not in document.item({"type": "text", "text": "a", "said": [0], "lit": "nothing"})
    video = document.item({"type": "video", "asset": "loop:x", "matte": {"asset": "11111111-1111-1111-1111-111111111111", "start": 2, "end": 5}})
    assert document.assets({"tracks": [{"items": [video]}]}) == {"loop:x", "11111111-1111-1111-1111-111111111111"}
    assert "matte" not in document.item({"type": "video", "asset": "loop:x", "matte": {"asset": "../../etc"}})


def test_the_word_that_is_said_stands_out():
    base = {"type": "text", "text": "one two three", "size": 0.12, "accent": "#FF0000", "fill": "#FFFFFF", "said": [0.0, 1.0, 2.0], "duration": 3, "width": 0.95}

    def red(lit: str, t: float) -> tuple[float, float]:
        doc = document.clean({"kind": "video", "w": 800, "h": 400, "tracks": [{"type": "visual", "items": [{**base, "id": "t", "start": 0, "lit": lit}]}]})
        with Sources(lambda _a: None) as src:
            im = Composer(doc, src).frame(t).astype(int)
        on = (im[..., 0] > 150) & (im[..., 1] < 90)
        return float(on.sum()), float(np.nonzero(on.any(0))[0].mean()) if on.any() else 0.0
    for lit in ("colour", "box", "pop", "underline"):
        first, second, third = (red(lit, t) for t in (0.5, 1.5, 2.5))
        assert first[0] and second[0] and third[0] and first[1] < second[1] < third[1], lit
    assert red("fill", 0.5)[0] < red("fill", 1.5)[0] < red("fill", 2.5)[0]
    doc = document.clean({"kind": "video", "w": 800, "h": 400, "tracks": [{"type": "visual", "items": [{**base, "start": 0, "lit": "one"}]}]})
    with Sources(lambda _a: None) as src:
        c = Composer(doc, src)
        ink = [int((c.frame(t) > 128).sum()) for t in (0.5, 1.5, 2.5)]
    assert ink[0] < ink[1] < ink[2]


def test_a_selection_is_an_outline_and_a_mask():
    ring = [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]
    hole = [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]]
    m = drawing.mask_of(document._mask({"shape": "area", "rings": [ring, hole], "feather": 0}), 200, 100)
    assert m[50, 60] == 1 and m[50, 100] == 0 and m[5, 5] == 0
    back = drawing.selected(smart.rings(m), 200, 100)
    assert float(np.abs(back - m).mean()) < 0.01
    im, ball = scene()
    got = smart.wand(im, 0.5, 0.5, 60) > 0.5
    assert (got & (ball > 128)).sum() / (got | (ball > 128)).sum() > 0.7
    everywhere = np.zeros((100, 200, 3), np.uint8)
    everywhere[:, 20:40] = everywhere[:, 150:170] = (0, 200, 0)
    assert smart.wand(everywhere, 0.15, 0.5, 20).mean() < 0.12 < smart.wand(everywhere, 0.15, 0.5, 20, joined=False).mean()


def test_copy_from_another_place_and_red_eyes():
    im = np.zeros((200, 400, 3), np.uint8)
    im[:, 200:] = (10, 200, 30)
    out = drawing.retouch(im, [{"kind": "clone", "points": [[0.25, 0.5]], "size": 0.3, "amount": 100, "soft": 0.0, "from": [0.5, 0.0]}])
    assert tuple(out[100, 100]) == (10, 200, 30) and tuple(out[10, 10]) == (0, 0, 0)
    face = np.full((400, 400, 3), (205, 160, 135), np.uint8)
    for x in (150, 250):
        cv2.circle(face, (x, 170), 9, (200, 30, 35), -1, cv2.LINE_AA)
    marks = smart.red_eyes(face, [(0.2, 0.1, 0.8, 0.9)])
    assert len(marks) == 2 and abs(min(m["points"][0][0] for m in marks) - 0.375) < 0.01
    fixed = drawing.retouch(face, marks)
    assert fixed[170, 150, 0] < 60 and tuple(fixed[300, 200]) == (205, 160, 135)


def test_a_crooked_photo_is_put_upright():
    flat = np.full((700, 1000, 3), (150, 190, 230), np.uint8)
    flat[420:] = (60, 110, 60)
    for x in range(100, 900, 160):
        cv2.rectangle(flat, (x, 260), (x + 80, 420), (120, 90, 70), -1)
    for turn in (-6.0, 3.0, 8.0):
        m = cv2.getRotationMatrix2D((500, 350), turn, 1.35)
        assert abs(smart.tilt(cv2.warpAffine(flat, m, (1000, 700))) - turn) < 0.4  # OpenCV turns to the left, the item to the right
    assert smart.tilt(flat) == 0.0
    assert smart.tilt(np.random.default_rng(2).integers(0, 255, (400, 400, 3), np.uint8)) == 0.0


def test_skin_gets_even_and_everything_else_stays():
    im = np.full((400, 600, 3), (205, 160, 135), np.uint8)
    im[:, 300:] = (60, 90, 200)
    noise = cv2.GaussianBlur(np.random.default_rng(3).normal(0, 40, (400, 600)).astype(np.float32), (0, 0), 2.0) * 1.2
    im = np.clip(im + noise[..., None], 0, 255).astype(np.uint8)
    out = smart.skin(im, 80)
    assert out[50:350, 50:250].std(0).mean() < 0.75 * im[50:350, 50:250].std(0).mean()
    assert np.abs(out[:, 360:].astype(int) - im[:, 360:]).mean() < 1


@needs("cutout")
def test_anything_is_cut_out(tmp_path):
    im, ball = scene()
    a = smart.cut_out(im)
    on, truth = a > 0.5, ball > 128
    assert (on & truth).sum() / (on | truth).sum() > 0.93
    path = tmp_path / "ball.png"
    cv2.imwrite(str(path), im[..., ::-1])
    key = "11111111-1111-1111-1111-111111111111"
    doc = document.clean({"kind": "picture", "w": 900, "h": 600, "background": {"colour": "#00FF00"}, "tracks": [{"type": "visual", "items": [{"type": "image", "asset": key, "cutout": "object"}]}]})
    with Sources(lambda _a: path, tmp_path) as src:
        out = Composer(doc, src).frame()
        assert tuple(out[20, 20]) == (0, 255, 0) and out[300, 450, 0] > 120 and (tmp_path / "mattes" / f"{key}.png").is_file()
        doc["tracks"][0]["items"][0] |= {"cutout": "", "behind": {"blur": 80, "what": "object"}}
        soft = Composer(document.clean(doc), src).frame()
    assert np.abs(soft[250:350, 400:500].astype(int) - im[250:350, 400:500]).mean() < 4
    grain = lambda x: float(np.std(x.astype(np.float32) - cv2.GaussianBlur(x.astype(np.float32), (0, 0), 2)))
    assert grain(soft[20:120, 20:200]) < 0.4 * grain(im[20:120, 20:200])


@needs("select")
def test_a_click_selects_the_thing():
    im, ball = scene()
    on, truth = smart.pick(im, 0.5, 0.5) > 0.5, ball > 128
    assert (on & truth).sum() / (on | truth).sum() > 0.85
    assert len(smart.rings(on.astype(np.float32))) == 1


@needs("erase")
def test_a_thing_is_taken_out_and_the_rest_stays_untouched():
    im, ball = scene()
    out = smart.erase(im, ball / 255)
    assert np.array_equal(out[:100], im[:100])
    red = (out[..., 0].astype(int) - out[..., 1] > 90) & (ball > 128)
    assert red.mean() < 0.002 and abs(float(out[ball > 128].mean()) - float(im[ball == 0].mean())) < 25
    with pytest.raises(ValueError, match="Nothing of the picture"):
        smart.erase(im, np.ones(im.shape[:2]))


@needs("larger")
def test_larger_is_sharper_than_a_blow_up():
    big = scene(1200, 800)[0]
    cv2.putText(big, "CLIPFORGE", (140, 200), cv2.FONT_HERSHEY_DUPLEX, 3.0, (20, 20, 20), 5, cv2.LINE_AA)
    small = cv2.resize(big, (300, 200), interpolation=cv2.INTER_AREA)
    out = smart.larger(np.dstack([small, np.full(small.shape[:2], 200, np.uint8)]), 4)
    plain = cv2.resize(small, (1200, 800), interpolation=cv2.INTER_CUBIC)
    edge = lambda x: cv2.Laplacian(cv2.cvtColor(x[100:220, 100:900, :3].copy(), cv2.COLOR_RGB2GRAY), cv2.CV_64F).var()
    assert out.shape == (800, 1200, 4) and out[..., 3].max() == 200 and edge(out) > 1.5 * edge(plain)
    assert np.abs(out[..., :3].astype(int) - big).mean() < 8


def test_photoshop_files_there_and_back(tmp_path):
    rng = np.random.default_rng(5)
    a = np.dstack([rng.integers(0, 255, (60, 80, 3), np.uint8), np.full((60, 80), 255, np.uint8)])
    b = np.zeros((20, 200, 4), np.uint8)
    b[5:15, 3:190] = (10, 20, 30, 128)
    path = tmp_path / "x.psd"
    psd.write(path, 200, 100, [psd.Layer("Grund", 5, 7, a), psd.Layer("शीर्षक é", 0, 50, b, 0.5, "multiply", True)], np.zeros((100, 200, 3), np.uint8))
    w, h, layers = psd.read(path)
    assert (w, h) == (200, 100) and [x.name for x in layers] == ["Grund", "शीर्षक é"]
    assert np.array_equal(layers[0].im, a) and np.array_equal(layers[1].im, b) and (layers[0].x, layers[0].y) == (5, 7)
    assert layers[1].blend == "multiply" and layers[1].hidden and abs(layers[1].opacity - 0.5) < 0.01
    from PIL import Image

    with Image.open(path) as im:  # another program reads it as well
        assert im.size == (200, 100) and im.format == "PSD" and im.n_frames == 2
    for broken in (b"nothing", path.read_bytes()[:900]):
        (tmp_path / "y.psd").write_bytes(broken)
        with pytest.raises(psd.BadFile):
            psd.read(tmp_path / "y.psd")


def _wav(path: Path, x: np.ndarray, rate: int = 22050) -> Path:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((np.clip(x, -1, 1) * 32000).astype("<i2").tobytes())
    return path


def _drums(bpm: float, seconds: float = 24, rate: int = 22050) -> np.ndarray:
    x, rng = np.zeros(int(rate * seconds), np.float32), np.random.default_rng(1)
    for i in range(int((seconds - 0.5) * bpm / 60)):
        a = int((0.25 + i * 60 / bpm) * rate)
        x[a:a + 2000] += (0.5 if i % 4 == 0 else 0.25) * rng.standard_normal(2000).astype(np.float32) * np.exp(-np.arange(2000) / 300)
    return x


def test_a_song_gets_as_long_as_the_video(tmp_path):
    rate, beat = 22050, 0.5
    t = np.arange(int(rate * beat)) / rate
    tones = [[220, 277, 330], [196, 247, 294], [175, 220, 262], [165, 208, 247]]  # four bars, over and over, and an end of its own
    x = np.concatenate([sum(np.sin(2 * np.pi * f * t) for f in tones[(n // 4) % 4]) * 0.15 * np.exp(-3 * t) for n in range(96)] + [np.sin(2 * np.pi * 110 * np.arange(3 * rate) / rate) * np.exp(-np.arange(3 * rate) / rate) * 0.5])
    song = _wav(tmp_path / "song.wav", (x + np.pad(_drums(120, 48), (0, 3 * rate))[: len(x)]).astype(np.float32))
    end = lambda p, long: np.abs(np.fft.rfft(ears.read(p, rate, start=long - 1.5, seconds=1)[:, 0]))
    for want in (22.0, 38.0, 75.0):
        got = ears.fit(song, want, tmp_path / "fit.m4a")
        long = len(ears.read(tmp_path / "fit.m4a", rate)) / rate
        assert abs(got["seconds"] - want) < 1.1 and abs(long - got["seconds"]) < 0.1 and got["jumps"], (want, got)
        assert all(abs((a - b) / beat - round((a - b) / beat)) < 0.12 for a, b in got["jumps"]), got  # the foot keeps tapping
        assert abs(int(end(tmp_path / "fit.m4a", long).argmax()) - 110) < 4, want  # its real end is still there
    quiet = _wav(tmp_path / "hum.wav", (0.2 * np.sin(2 * np.pi * 200 * np.arange(20 * rate) / rate)).astype(np.float32))
    assert abs(ears.fit(quiet, 8, tmp_path / "hum.m4a")["seconds"] - 8) < 0.1


def test_the_beat_is_found(tmp_path):
    for bpm in (96, 128):
        got = ears.beats(_wav(tmp_path / "d.wav", _drums(bpm)))
        true = np.arange(0.25, 24, 60 / bpm)
        off = [float(np.abs(true - b).min()) for b in got["beats"]]
        assert abs(got["bpm"] - bpm) < 1.5 and np.median(off) < 0.03 and got["sure"] > 0.5 and len(got["strong"]) * 4 - len(got["beats"]) <= 3
    assert ears.beats(_wav(tmp_path / "quiet.wav", np.zeros(22050 * 5)))["beats"] == []


def test_two_recordings_are_lined_up_by_their_sound(tmp_path):
    rng = np.random.default_rng(4)
    x = np.zeros(22050 * 20, np.float32)
    for at in np.sort(rng.uniform(0.2, 19, 45)):  # like syllables: never the same distance twice
        i = int(at * 22050)
        x[i:i + 3000] += 0.4 * rng.standard_normal(3000).astype(np.float32) * np.exp(-np.arange(3000) / 700)
    one, two = _wav(tmp_path / "1.wav", x), _wav(tmp_path / "2.wav", 0.4 * x[int(2.35 * 22050):] + 0.01 * rng.standard_normal(len(x) - int(2.35 * 22050)).astype(np.float32))
    seconds, sure = ears.lag(one, two)
    assert abs(seconds - 2.35) < 0.004 and sure > 0.4
    assert abs(ears.lag(two, one)[0] + 2.35) < 0.004
    assert ears.lag(one, _wav(tmp_path / "3.wav", _drums(100)))[1] < 0.2


@needs("separate")
def test_voice_and_music_come_apart(tmp_path):
    from clipforge.media import music

    song = music.write("happy", 8, tmp_path / "song.wav")
    v, m = tmp_path / "v.wav", tmp_path / "m.wav"
    assert ears.separate(song, 0, 8, v, m)
    before, voice, rest = (ears.read(p, 44100, channels=2) for p in (song, v, m))
    n = min(len(before), len(voice), len(rest))
    assert float((voice[:n] ** 2).mean()) < 0.05 * float((before[:n] ** 2).mean())  # nobody sings in it
    assert float(((voice[:n] + rest[:n] - before[:n]) ** 2).mean()) < 0.002 * float((before[:n] ** 2).mean())  # nothing gets lost


@pytest.mark.parametrize(("kind", "codec"), [("mp4", "h264"), ("hevc", "hevc"), ("mov", "prores"), ("gif", "gif"), ("mp3", "mp3"), ("wav", "pcm_s16le")])
def test_every_kind_of_export(tmp_path, kind, codec):
    sound = _wav(tmp_path / "s.wav", _drums(120, 2))
    doc = document.clean({"kind": "video", "w": 320, "h": 240, "fps": 30, "tracks": [{"type": "visual", "items": [{"type": "shape", "start": 0, "duration": 1, "keyframes": {"x": [{"t": 0, "v": 0.2}, {"t": 1, "v": 0.8}]}}]},
                                                                                {"type": "audio", "items": [{"type": "audio", "asset": "11111111-1111-1111-1111-111111111111", "start": 0, "duration": 1}]}]})
    out = tmp_path / f"out.{export.FORMATS[kind][1]}"
    made = export.video(doc, lambda: Sources(lambda _a: sound), out, kind=kind, short=480 if kind in ("mp4", "hevc") else 0, fps=24 if kind == "mp4" else 0)
    said = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,r_frame_rate", "-of", "csv=p=0", str(out)], capture_output=True, text=True, check=True).stdout
    assert codec in said and made["duration"] == pytest.approx(1, abs=0.05)
    if kind == "mp4":
        assert "640,480" in said and "24/1" in said and "aac" in said
    if kind == "gif":
        assert "15/1" in said and not made["sound"]
