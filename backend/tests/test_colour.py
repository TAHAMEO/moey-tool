"""0.8.1: standard colour for every Short (media/colour.py) — HDR tone-mapping and BT.709 tags."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from clipforge.media import colour, ffmpeg_tools, render, smart_source


def _info(**tags) -> SimpleNamespace:
    base = {"color_transfer": None, "color_primaries": None, "color_space": None, "color_range": None,
            "pix_fmt": "yuv420p"}
    return SimpleNamespace(**{**base, **tags})


def test_standard_and_untagged_video_is_left_as_it_is():
    assert colour.conversion(_info()) is None
    assert colour.conversion(_info(color_transfer="bt709", color_primaries="bt709", color_space="bt709",
                                   color_range="tv")) is None
    assert colour.conversion(_info(color_transfer="unknown", color_space="unknown")) is None


def test_hlg_and_pq_are_tone_mapped_with_white_at_203_nits():
    hlg = colour.conversion(_info(color_transfer="arib-std-b67", color_primaries="bt2020", color_space="bt2020nc",
                                  color_range="tv", pix_fmt="yuv420p10le"))
    assert hlg.reason == "HDR (HLG)" and not hlg.scale_options
    assert "tin=arib-std-b67:pin=bt2020:min=bt2020nc:rin=tv:t=linear:npl=203" in hlg.filters
    assert "tonemap=tonemap=mobius:param=0.6:desat=0:peak=4.926" in hlg.filters  # 1000 / 203 cd/m²
    assert hlg.filters.endswith("zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    # PQ: the peak the file declares, else 1000 cd/m²; untagged colours get the standard's own.
    assert "peak=19.704" in colour.conversion(_info(color_transfer="smpte2084"), peak_nits=4000).filters
    pq = colour.conversion(_info(color_transfer="smpte2084"))
    assert pq.reason == "HDR (PQ)" and "pin=bt2020:min=bt2020nc" in pq.filters and "peak=4.926" in pq.filters
    assert colour.hdr_kind(_info(color_transfer="smpte2084")) == "PQ" and colour.hdr_kind(_info()) is None


def test_wide_colour_sd_colours_and_full_range_are_converted_without_tone_mapping():
    wide = colour.conversion(_info(color_primaries="bt2020", color_space="bt2020nc", color_transfer="bt2020-10"))
    assert wide.reason == "wide colour (BT.2020)" and "tonemap" not in wide.filters and "tin=bt2020-10" in wide.filters
    p3 = colour.conversion(_info(color_primaries="smpte432", color_transfer="iec61966-2-1"))
    assert p3.reason == "wide colour (Display P3)" and "pin=smpte432:min=bt709" in p3.filters
    sd = colour.conversion(_info(color_space="smpte170m", color_primaries="smpte170m", color_transfer="smpte170m"))
    assert sd.reason == "BT.601 colours" and not sd.filters
    assert sd.as_filter() == "scale=w=iw:h=ih:in_color_matrix=bt601:out_color_matrix=bt709"
    full = colour.conversion(_info(pix_fmt="yuvj420p"))
    assert full.reason == "full-range picture" and full.scale_options == ":in_range=full:out_range=limited"
    both = colour.conversion(_info(color_space="bt470bg", color_range="pc"))
    assert both.reason == "BT.601 colours and full-range picture"
    # What the keep-the-original check reads (ffprobe's stream fields).
    assert colour.describe_stream({"color_transfer": "arib-std-b67"}) == "HDR (HLG)"
    assert colour.describe_stream({"color_space": "bt709", "color_range": "tv", "pix_fmt": "yuv420p"}) is None


# ----------------------------------------------------------------- with FFmpeg
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or not colour.can_convert(),
                                  reason="FFmpeg with zscale and tonemap not installed")


def _ssim(a: Path, b: Path) -> float:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(a), "-i", str(b), "-lavfi", "[0:v][1:v]ssim",
                          "-f", "null", "-"], capture_output=True, text=True, check=True).stderr
    return float(re.search(r"All:([0-9.]+)", out).group(1))


def _levels(path: Path) -> tuple[float, float]:
    """Mean brightness (8-bit steps) and mean colour saturation."""
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "signalstats,metadata=print:file=-",
                          "-f", "null", "-"], capture_output=True, text=True, check=True).stdout
    y = [float(v) for v in re.findall(r"YAVG=([0-9.]+)", out)]
    s = [float(v) for v in re.findall(r"SATAVG=([0-9.]+)", out)]
    return sum(y) / len(y), sum(s) / len(s)


@pytest.fixture(scope="module")
def hdr(tmp_path_factory) -> SimpleNamespace:
    """A standard (SDR) reference, its HLG version mastered as ITU-R BT.2408 asks (white at 203 cd/m²), and
    an 8-bit H.264 HLG copy, like the edit copy 0.8.0 made of an HLG video."""
    d = tmp_path_factory.mktemp("hdr")
    ref, hlg, hlg8 = d / "ref.mp4", d / "hlg.mp4", d / "hlg8.mp4"
    tags709 = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv"]
    tags_hlg = ["-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc", "-color_range", "tv"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=330:duration=2", "-vf", "lutyuv=y=16+(val-16)*0.55",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-pix_fmt", "yuv420p", *tags709,
                    "-c:a", "aac", "-shortest", str(ref)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(ref), "-vf",
                    ("zscale=tin=bt709:min=bt709:pin=bt709:rin=tv:t=linear,format=gbrpf32le,"
                     "zscale=p=bt2020:t=arib-std-b67:m=bt2020nc:r=tv:npl=203,format=yuv420p10le"),
                    "-c:v", "libx265", "-preset", "ultrafast", "-crf", "10", "-x265-params", "log-level=error",
                    *tags_hlg, "-c:a", "copy", str(hlg)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(hlg), "-vf", "format=yuv420p", "-c:v", "libx264",
                    "-preset", "ultrafast", "-crf", "12", *tags_hlg, "-c:a", "copy", str(hlg8)], check=True)
    return SimpleNamespace(dir=d, ref=ref, hlg=hlg, hlg8=hlg8)


@needs_ffmpeg
def test_an_hlg_video_becomes_a_standard_edit_copy_that_looks_like_the_original(hdr):
    report: dict = {}
    new = ffmpeg_tools.make_mezzanine(hdr.hlg, hdr.dir / "new.mp4", ffmpeg_tools.probe(hdr.hlg), standard_colour=True,
                                      report=report)
    assert report == {"colour": "HDR (HLG)"}
    assert (new.color_primaries, new.color_transfer, new.color_space, new.color_range, new.pix_fmt) == \
        ("bt709", "bt709", "bt709", "tv", "yuv420p")
    old = ffmpeg_tools.make_mezzanine(hdr.hlg, hdr.dir / "old.mp4", ffmpeg_tools.probe(hdr.hlg))  # the 0.8.0 way
    assert old.color_transfer == "arib-std-b67"
    (ref_y, ref_s), (new_y, new_s), (old_y, old_s) = (_levels(p) for p in (hdr.ref, hdr.dir / "new.mp4",
                                                                            hdr.dir / "old.mp4"))
    assert _ssim(hdr.dir / "new.mp4", hdr.ref) > _ssim(hdr.dir / "old.mp4", hdr.ref) + 0.04
    assert abs(new_y - ref_y) < 5 and abs(old_y - ref_y) > 10  # 0.8.0: grey and washed out
    assert new_s > 0.8 * ref_s and old_s < 0.6 * ref_s


@needs_ffmpeg
def test_an_hdr_original_is_not_kept_as_it_is_when_its_colours_need_converting(hdr):
    info = ffmpeg_tools.probe(hdr.hlg8)
    check = smart_source.can_copy(hdr.hlg8, info, standard_colour=True)
    assert not check.ok and check.reason == "HDR (HLG), converted to standard colour"
    assert smart_source.can_copy(hdr.hlg8, info).ok  # the 0.8.0 way keeps it


@needs_ffmpeg
def test_a_failing_conversion_falls_back_to_the_0_8_0_edit_copy(hdr, monkeypatch, caplog):
    monkeypatch.setattr(colour, "conversion", lambda *a, **k: colour.Conversion("HDR (HLG)", filters="zscale=t=nonsense"))
    monkeypatch.setattr(ffmpeg_tools.log, "disabled", False)  # the test database's migrations switch loggers off
    report: dict = {}
    out = ffmpeg_tools.make_mezzanine(hdr.hlg, hdr.dir / "fallback.mp4", ffmpeg_tools.probe(hdr.hlg),
                                      standard_colour=True, report=report)
    assert report == {"colour_failed": "HDR (HLG)"} and out.has_video and out.color_transfer == "arib-std-b67"
    assert "Converting the colours" in caplog.text


@needs_ffmpeg
def test_every_short_is_tagged_bt709_and_an_hdr_edit_copy_from_0_8_0_is_converted_on_the_way(hdr):
    def short(mez: Path, name: str, standard: bool) -> tuple[dict, ffmpeg_tools.ProbeResult]:
        plan = render.plan_edits(0.0, 1.8, [], [], aspect="16:9", burn_captions=False, fade_in=False)
        plan.standard_colour = standard
        out = hdr.dir / f"{name}.mp4"
        decisions = render.render(mez, plan, [], out, hdr.dir / "w", has_video=True, has_audio=True)
        return decisions, ffmpeg_tools.probe(out)

    std = ffmpeg_tools.make_mezzanine(hdr.ref, hdr.dir / "ref_mez.mp4", ffmpeg_tools.probe(hdr.ref),
                                      standard_colour=True)
    assert std.color_space == "bt709"
    decisions, out = short(hdr.dir / "ref_mez.mp4", "short_sdr", True)
    assert decisions["colour"] == {"standard": True, "converted": None}
    assert (out.color_primaries, out.color_transfer, out.color_space, out.color_range) == ("bt709",) * 3 + ("tv",)
    decisions, out = short(hdr.hlg8, "short_hdr", True)
    assert decisions["colour"] == {"standard": True, "converted": "HDR (HLG)"} and out.color_transfer == "bt709"
    assert any("converted to standard BT.709 while rendering (HDR (HLG))" in n for n in decisions["notes"])
    # Off: the 0.8.0 way, nothing converted and nothing tagged.
    decisions, out = short(hdr.hlg8, "short_off", False)
    assert decisions["colour"] is None and out.color_transfer == "arib-std-b67"
    # A B-roll file in HDR gets its own conversion.
    assert "tonemap=tonemap=mobius" in colour.to_standard(None, hdr.hlg)[0]
    assert colour.to_standard(None, hdr.dir / "ref_mez.mp4") == (None, True, None)


@needs_ffmpeg
def test_hdr10_peak_is_read_from_the_file(hdr):
    pq = hdr.dir / "pq.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(hdr.hlg), "-t", "0.5", "-c:v", "libx265", "-preset",
                    "ultrafast", "-x265-params", ("log-level=error:hdr10=1:max-cll=4000,400:master-display="
                                                 "G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,50)"),
                    "-color_trc", "smpte2084", "-an", str(pq)], check=True)
    assert colour.hdr_peak_nits(pq) == 4000
    assert colour.hdr_peak_nits(hdr.ref) is None
