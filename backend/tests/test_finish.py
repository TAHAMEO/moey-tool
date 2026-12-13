"""0.8.1 picture finishing (media/finish.py): measured first, then a dark clip brightened, a grainy one
cleaned of its grain and an enlarged picture sharpened; anything that fails leaves the picture as it is."""

from __future__ import annotations

import subprocess

import numpy as np
import pytest

from clipforge.media import ffmpeg_tools, finish, render


def _video(path, chain: str = "", *, crf: int = 16, seconds: float = 4.0, size: str = "1280x720"):
    vf = ["-vf", chain] if chain else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=f=220:r=48000:d={seconds}", *vf, "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", str(crf), "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


DARK = "lutyuv=y=16+(val-16)*0.5:u=128+(val-128)*0.5:v=128+(val-128)*0.5"


def _mean_luma(path, at: float = 1.0) -> float:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(path), "-frames:v", "1", "-vf",
                          "extractplanes=y", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"],
                         capture_output=True, check=True).stdout
    return float(np.frombuffer(raw, np.uint8).mean())


def test_frames_are_spread_over_the_kept_parts():
    assert finish.sample_times([(0.0, 12.0)], 6) == [1.0, 3.0, 5.0, 7.0, 9.0, 11.0]
    times = finish.sample_times([(10.0, 12.0), (20.0, 24.0)], 3)
    assert times == pytest.approx([11.0, 21.0, 23.0])
    assert finish.sample_times([], 6) == []


def test_a_pgm_frame_is_read_even_when_its_first_pixel_looks_like_white_space():
    pixels = np.array([[10, 32, 200], [9, 13, 255]], np.uint8)  # "\n", " ", "\t", "\r"
    image = finish._pgm(b"P5\n3 2\n255\n" + pixels.tobytes())
    assert image is not None and (image == pixels).all()
    assert finish._pgm(b"not an image") is None
    assert finish._pgm(b"P5\n3 2\n255\n" + b"\x00") is None  # cut short


def test_the_filters():
    assert finish.brighten_filter(1.5) == ("lutyuv=y='clip(16+(val-16)*1.500\\,16\\,235)':"
                                           "u='clip(128+(val-128)*1.500\\,16\\,240)':v='clip(128+(val-128)*1.500\\,16\\,240)'")
    assert finish.brighten_filter(1.5, full_range=True).startswith("lutyuv=y='clip(0+(val-0)*1.500\\,0\\,255)'")
    assert finish.sharpen_filter(1.2) is None
    assert finish.sharpen_filter(1.33) == finish.SHARPEN == "unsharp=3:3:0.6:3:3:0"  # 1440p cropped to 9:16
    assert finish.sharpen_filter(1.78) == finish.SHARPEN_MORE  # 1080p
    assert finish.Finish().filters() is None
    both = finish.Finish(gain=1.5, denoise=True).filters()
    assert both.startswith(f"format=yuv420p,{finish.DENOISE},lutyuv=")


@pytest.mark.parametrize("pix_fmt, black", [("yuv420p", 0), ("yuvj420p", 16), ("yuv420p10le", 16)])
def test_a_full_range_picture_is_brightened_at_the_levels_it_has_then(pix_fmt, black):
    # What FFmpeg does to a full-range picture in format=yuv420p (where the measurement and the filters start).
    chain = f"color=c=black:s=64x64:d=1,format={pix_fmt},lutyuv=y=0,setparams=range=pc,format=yuv420p,extractplanes=y"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", chain, "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    assert raw[0] == black
    assert finish.full_range("pc", pix_fmt) is (black == 0)
    assert not finish.full_range("tv", "yuv420p") and not finish.full_range(None, "yuv420p")


def test_grain_is_measured_on_the_flat_parts():
    rng = np.random.default_rng(0)
    ramp = np.tile(np.linspace(40, 200, 640), (360, 1))  # smooth: no grain
    assert finish.grain_sigma(ramp.astype(np.uint8)) < 0.5
    grainy = np.clip(ramp + rng.normal(0, 5, ramp.shape), 0, 255).astype(np.uint8)
    assert finish.grain_sigma(grainy) == pytest.approx(5.0, rel=0.15)
    assert finish.grain_sigma(np.full((360, 640), 8, np.uint8)) is None  # black: noise can't show
    flat = np.full((360, 640), 48, np.uint8)
    flat[100:200, 200:300] = rng.integers(0, 255, (100, 100))  # a busy patch on a plain wall
    assert finish.grain_sigma(flat) == pytest.approx(0.0, abs=0.1)


def test_a_dark_clip_is_brightened_and_a_normal_one_left_alone(tmp_path):
    normal = finish.measure(_video(tmp_path / "normal.mp4"), [(0.0, 4.0)])
    assert normal.measured and normal.gain is None and not normal.denoise and normal.filters() is None
    dark = finish.measure(_video(tmp_path / "dark.mp4", DARK), [(0.0, 4.0)])
    assert dark.measured and dark.mean < finish.DARK_MEAN and dark.white < finish.DARK_WHITE
    assert 1.6 <= dark.gain <= finish.MAX_GAIN and "lutyuv" in dark.filters()


def test_a_grainy_clip_is_cleaned(tmp_path):
    grainy = _video(tmp_path / "grainy.mp4", "noise=c0s=12:c0f=t:c1s=6:c1f=t:c2s=6:c2f=t", crf=8)
    found = finish.measure(grainy, [(0.0, 4.0)])
    assert found.grain >= finish.GRAIN_SIGMA and found.denoise and finish.DENOISE in found.filters()


def test_a_step_this_ffmpeg_cannot_do_is_left_out(tmp_path, monkeypatch):
    dark = _video(tmp_path / "dark.mp4", DARK)
    monkeypatch.setattr(ffmpeg_tools, "has_filters", lambda *names: not {"lutyuv", "unsharp"} & set(names))
    found = finish.measure(dark, [(0.0, 4.0)])
    assert found.measured and found.gain is None and found.filters() is None
    assert found.reason == "this FFmpeg lacks lutyuv"
    assert finish.sharpen_filter(2.0) is None


def test_a_picture_that_cannot_be_read_is_left_as_it_is(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    found = finish.measure(broken, [(0.0, 4.0)])
    assert not found.measured and found.filters() is None and found.reason


@pytest.mark.slow
def test_render_brightens_a_dark_clip_and_sharpens_the_enlarged_picture(tmp_path):
    # The detail in the middle (a person's place), so the 9:16 Short crops it and enlarges it 2.7 times.
    dark = tmp_path / "dark.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x303030:s=1280x720:r=30:d=4", "-f",
                    "lavfi", "-i", "testsrc2=s=360x640:r=30:d=4", "-f", "lavfi", "-i", "sine=f=220:r=48000:d=4",
                    "-filter_complex", f"[0:v][1:v]overlay=(W-w)/2:(H-h)/2,{DARK}[v]", "-map", "[v]", "-map", "2:a",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", str(dark)], check=True)

    def plan(on: bool) -> render.EditPlan:
        return render.EditPlan(clip_start=0.0, clip_end=4.0, keep=[(0.0, 4.0)], burn_captions=False, punch_in=False,
                               fade_in=False, fade_out=False, render_quality="balanced", finish_picture=on)

    off = render.render(dark, plan(False), [], tmp_path / "off.mp4", tmp_path / "work", has_video=True, has_audio=True)
    on = render.render(dark, plan(True), [], tmp_path / "on.mp4", tmp_path / "work", has_video=True, has_audio=True)
    assert off["picture"] is None
    picture = on["picture"]
    assert picture["brightened"] and picture["sharpened"] and not picture["denoised"]  # 720 -> 1920 high: 2.7x
    assert on["crop_strategies"] and not any(n.startswith("kept full frame") for n in on["notes"])
    assert any(n.startswith("Picture: brightened") for n in on["notes"])
    assert _mean_luma(tmp_path / "on.mp4") > _mean_luma(tmp_path / "off.mp4") + 20
    assert ffmpeg_tools.probe(tmp_path / "on.mp4").duration_s == pytest.approx(4.0, abs=0.2)
