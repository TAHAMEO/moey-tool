"""Standard colour: every Short comes out as standard BT.709 video (0.8.1).

Phones film in HDR more and more: an iPhone records HLG by default, and many Android phones record
HDR10 (PQ). Both use the wide BT.2020 colours and a brightness curve made for HDR screens. Before
0.8.1 the edit copy kept those pixel values in 8 bits and went on as if they were ordinary video, so a
Short made from an HDR video came out grey and washed out (measured below), with captions, B-roll and
the cover in ordinary colours on top.

Now the edit copy turns HDR into the standard picture ("tone-mapping") with FFmpeg's zscale and
tonemap filters:

* the HDR brightness curve is turned into light with HDR reference white (203 cd/m², ITU-R BT.2408)
  as 1.0, so white paper, faces and walls keep their brightness;
* the BT.2020 colours become BT.709 colours;
* highlights above white (up to 1000 cd/m² for HLG, or the peak the file declares for PQ) roll off
  smoothly into the top of the range (``tonemap=mobius`` with its knee at 0.6: everything darker than
  60% of white is not changed) instead of being cut off;
* the result is BT.709, limited range, 8-bit 4:2:0 again.

Measured (docs/TEST_RESULTS.md, 0.8.1) on HLG and PQ versions of two SDR phone videos, mastered as
BT.2408 asks: SSIM against the SDR original 0.990–0.995 (the exact inverse of the mastering, the best
possible, scores 0.992–0.995), brightness within half a step of 255 and colour saturation within
0.3%; the 0.8.0 edit copy scored 0.962–0.988, up to 29 steps darker and 31–65% less saturated. The
popular ``tonemap=hable`` chain scored 0.982–0.986, 10–19 steps darker and 15% less saturated.

Video with the wide BT.2020 colours but the ordinary brightness curve gets the colour conversion
without the tone-mapping; ordinary video tagged with the older BT.601 colour matrix (SD video, some
webcams and screen recorders) gets its matrix converted, and full-range video its range. Video that
is already BT.709, or not tagged at all, is left as it is (players treat untagged HD video as BT.709).
Every Short is then tagged BT.709, so every player and platform shows it the same way.

Settings → Clips → "Standard colour for every Short" (``standard_colour``, on) switches all of this
off: the 0.8.0 way. When a conversion fails (an FFmpeg without zscale), the edit copy is made the 0.8.0
way and the job log says so.
"""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

#: HDR brightness curves (ffprobe's names) and how they are called in the app.
HDR_TRANSFERS = {"arib-std-b67": "HLG", "smpte2084": "PQ"}
#: Colours wider than BT.709 (ffprobe's names and what they are called).
WIDE_PRIMARIES = {"bt2020": "BT.2020", "smpte431": "DCI-P3", "smpte432": "Display P3"}
WIDE_MATRICES = ("bt2020nc", "bt2020c")
#: Brightness curves zscale is told about as they are; any other SDR curve is read as BT.709's.
KNOWN_TRANSFERS = ("bt709", "smpte170m", "bt2020-10", "bt2020-12", "iec61966-2-1", "arib-std-b67", "smpte2084")
#: The older SD colour matrix (BT.601), in its two names.
SD_MATRICES = ("bt470bg", "smpte170m")
FULL_RANGE_PIX_FMTS = ("yuvj420p", "yuvj422p", "yuvj444p")
#: Brightness of HDR reference white (ITU-R BT.2408): what becomes white in the standard picture.
REFERENCE_WHITE_NITS = 203.0
#: Peak of the HLG reference display (ITU-R BT.2100).
HLG_PEAK_NITS = 1000.0
#: A PQ video's peak when it does not declare one (most phones and HDR10 masters stay within it).
PQ_DEFAULT_PEAK_NITS = 1000.0
#: Everything below this share of white keeps its brightness; above it, highlights roll off.
KNEE = 0.6

#: Output options that tag a video as standard BT.709, limited range.
BT709_TAGS = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv"]


@dataclass(frozen=True)
class Conversion:
    """How a video's colours become standard BT.709."""

    #: In words, for the job log ("HDR (HLG)", "wide colour (BT.2020)", ...).
    reason: str
    #: Options for the ``scale`` filter that already resizes the picture (matrix and range only).
    scale_options: str = ""
    #: Filters run after resizing (HDR and wide colour), ending in 8-bit 4:2:0.
    filters: str = ""

    def as_filter(self) -> str:
        """The conversion as a filter chain of its own (for a picture that is not resized first)."""
        chain = [f"scale=w=iw:h=ih{self.scale_options}"] if self.scale_options else []
        if self.filters:
            chain.append(self.filters)
        return ",".join(chain)


def hdr_kind(info) -> str | None:
    """"HLG" or "PQ" for an HDR video (``info`` is a probe), else None."""
    return HDR_TRANSFERS.get(getattr(info, "color_transfer", None) or "")


def _value(value: str | None) -> str | None:
    return None if value in (None, "", "unknown", "unspecified", "reserved") else value


def conversion(info, *, peak_nits: float | None = None) -> Conversion | None:
    """How this picture becomes standard BT.709, or None when it already is (or is not tagged).

    ``info`` is a probe (``ffmpeg_tools.ProbeResult``) of the video; ``peak_nits`` the brightest the
    video gets (PQ only; :func:`hdr_peak_nits` reads it from the file)."""
    transfer = _value(getattr(info, "color_transfer", None))
    primaries = _value(getattr(info, "color_primaries", None))
    matrix = _value(getattr(info, "color_space", None))
    full = getattr(info, "color_range", None) == "pc" or getattr(info, "pix_fmt", None) in FULL_RANGE_PIX_FMTS
    hdr = HDR_TRANSFERS.get(transfer or "")
    wide = primaries in WIDE_PRIMARIES or matrix in WIDE_MATRICES
    if hdr or wide:
        # The input is described in full (a missing tag gets the standard's own value), so zscale never
        # has to guess; the light is measured with reference white as 1.0.
        tin = transfer if transfer in KNOWN_TRANSFERS else "bt709"
        pin = primaries if primaries in (*WIDE_PRIMARIES, "bt709", "bt470bg", "smpte170m") else "bt2020"
        min_ = matrix or ("bt2020nc" if pin == "bt2020" else "bt709")
        head = (f"zscale=tin={tin}:pin={pin}:min={min_}:rin={'pc' if full else 'tv'}:t=linear"
                f":npl={REFERENCE_WHITE_NITS:g},format=gbrpf32le,zscale=p=bt709")
        tail = "zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
        if hdr:
            peak = HLG_PEAK_NITS if hdr == "HLG" else (peak_nits or PQ_DEFAULT_PEAK_NITS)
            relative = max(1.0, peak / REFERENCE_WHITE_NITS)
            tone = f"tonemap=tonemap=mobius:param={KNEE}:desat=0:peak={relative:.3f}"
            return Conversion(reason=f"HDR ({hdr})", filters=f"{head},{tone},{tail}")
        return Conversion(reason=f"wide colour ({WIDE_PRIMARIES.get(pin, 'BT.2020')})", filters=f"{head},{tail}")
    options, reasons = "", []
    if matrix in SD_MATRICES:
        options += ":in_color_matrix=bt601:out_color_matrix=bt709"
        reasons.append("BT.601 colours")
    if full:
        options += ":in_range=full:out_range=limited"
        reasons.append("full-range picture")
    return Conversion(reason=" and ".join(reasons), scale_options=options) if options else None


def describe_stream(stream: dict) -> str | None:
    """Why an ffprobe video stream (``-show_streams``) is not standard BT.709, or None when it is."""
    from types import SimpleNamespace

    found = conversion(SimpleNamespace(color_transfer=stream.get("color_transfer"),
                                       color_primaries=stream.get("color_primaries"),
                                       color_space=stream.get("color_space"),
                                       color_range=stream.get("color_range"), pix_fmt=stream.get("pix_fmt")))
    return found.reason if found else None


def hdr_peak_nits(path: Path) -> float | None:
    """The brightest a PQ video gets, from its first frame's HDR10 metadata (MaxCLL, else the mastering
    display's peak), or None when it declares none."""
    from .ffmpeg_tools import SAFE_INPUT

    try:
        proc = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals", "%+#1",
                               "-show_frames", "-show_entries", "frame=side_data_list", "-print_format", "json",
                               *SAFE_INPUT, str(path)], check=False, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60)
        frames = json.loads(proc.stdout or "{}").get("frames") or [{}]
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    content = mastering = None
    for side in frames[0].get("side_data_list") or []:
        kind = side.get("side_data_type", "")
        try:
            if kind == "Content light level metadata":
                content = float(side.get("max_content") or 0)
            elif kind == "Mastering display metadata":
                num, _, den = str(side.get("max_luminance") or "0").partition("/")
                mastering = float(num) / float(den or 1)
        except (TypeError, ValueError, ZeroDivisionError):
            continue
    for peak in (content, mastering):
        if peak and 100 <= peak <= 10000:
            return peak
    return None


def to_standard(info, video: Path) -> tuple[str | None, bool, str | None]:
    """A video's way to standard BT.709 colour: the filter chain that converts it (None when it needs
    none, or none can run here), whether the result is standard BT.709, and what is converted. ``info``
    is the video's probe (None: probed here)."""
    from .ffmpeg_tools import MediaError, probe

    try:
        info = info or probe(video)
    except MediaError:
        return None, False, None
    needed = conversion(info, peak_nits=hdr_peak_nits(video) if hdr_kind(info) == "PQ" else None)
    if needed is None:
        return None, True, None
    if needed.filters and not can_convert():
        return None, False, None
    return needed.as_filter(), True, needed.reason


@lru_cache(maxsize=1)
def can_convert() -> bool:
    """True when this FFmpeg has the filters HDR and wide colour need (zscale, tonemap)."""
    from ..vendor.autoclip import ffmpeg as vff

    try:
        out = subprocess.run([vff.ffmpeg_path(), "-hide_banner", "-filters"], check=False, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    names = {line.split()[1] for line in out.splitlines() if len(line.split()) > 2}
    missing = {"zscale", "tonemap"} - names
    if missing:
        log.warning("This FFmpeg lacks %s: HDR and wide-colour videos are prepared without converting their colours",
                    ", ".join(sorted(missing)))
    return not missing
