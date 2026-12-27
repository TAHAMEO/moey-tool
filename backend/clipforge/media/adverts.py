"""Drawing an advert over the clip (0.9.0, services/adverts.py says what and when): a banner at the top, a badge in the
corner, or the whole picture for a few seconds while the talk goes on."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

#: width and height the file may take up, as shares of the picture
BOX = {"9:16": {"banner": (0.88, 0.12), "badge": (0.30, 0.10)}, "1:1": {"banner": (0.80, 0.16), "badge": (0.24, 0.15)},
       "16:9": {"banner": (0.55, 0.17), "badge": (0.16, 0.16)}}
FADE_S = 0.25


@dataclass
class Ad:
    path: str
    picture: bool
    at: float
    seconds: float
    place: str
    note: str
    size: tuple[int, int] = (0, 0)
    left: int = 0
    top: int = 0


def place(wanted: list[dict], *, aspect: str, width: int, height: int, total: float, workspace: Path, low: bool = False) -> list[Ad]:
    """Where each goes and, for a picture, the file as it is drawn. ``low``: the top is taken (a headline)."""
    from . import ffmpeg_tools

    out: list[Ad] = []
    free = 0.0
    for n, w in enumerate(sorted(wanted, key=lambda a: float(a["at"]))):
        at = max(free, min(max(0.0, float(w["at"])), max(0.0, total - 1.0)))
        seconds = min(float(w["seconds"]), total - at)
        if seconds < 0.8 or not Path(w["path"]).exists():
            continue
        ad = Ad(path=str(w["path"]), picture=bool(w.get("picture")), at=round(at, 3), seconds=round(seconds, 3), place=w.get("place") or "banner", note=str(w.get("note") or "Ad"))
        if ad.picture:
            size, ad.path = _draw(Path(w["path"]), ad.place, aspect, width, height, workspace / f"advert{n}.png")
        else:
            info = ffmpeg_tools.probe(Path(w["path"]))
            size = (width, height) if ad.place == "full" else _fit(info.width or 16, info.height or 9, ad.place, aspect, width, height)
        ad.size = size
        edge = round(width * 0.055)
        if ad.place == "banner":
            ad.left, ad.top = (width - size[0]) // 2, round(height * (0.80 if low else 0.085)) - (size[1] // 2 if low else 0)
            ad.top = max(edge, min(height - size[1] - edge, ad.top))
        elif ad.place == "badge":
            ad.left, ad.top = width - size[0] - edge, round(height * (0.27 if low else 0.085))
        out.append(ad)
        free = at + seconds + 0.2
    return out


def _fit(w: int, h: int, where: str, aspect: str, width: int, height: int) -> tuple[int, int]:
    most_w, most_h = BOX[aspect][where]
    scale = min(most_w * width / w, most_h * height / h)
    return max(2, int(w * scale) // 2 * 2), max(2, int(h * scale) // 2 * 2)


def _draw(src: Path, where: str, aspect: str, width: int, height: int, out: Path) -> tuple[tuple[int, int], str]:
    from PIL import Image, ImageDraw, ImageFilter, ImageOps

    with Image.open(src) as opened:
        img = ImageOps.exif_transpose(opened).convert("RGBA")
    out.parent.mkdir(parents=True, exist_ok=True)
    if where == "full":
        back = ImageOps.fit(img, (width, height)).filter(ImageFilter.GaussianBlur(width / 26))
        page = Image.alpha_composite(Image.new("RGBA", (width, height), (16, 16, 20, 255)), back)
        page = Image.blend(page, Image.new("RGBA", page.size, (0, 0, 0, 255)), 0.25)
        same = abs(img.width / img.height - width / height) < 0.03
        room = (width, height) if same else (int(width * 0.92), int(height * 0.80))
        img = ImageOps.contain(img, room, Image.LANCZOS)
        page.alpha_composite(img, ((width - img.width) // 2, (height - img.height) // 2))
        page.save(out)
        return (width, height), str(out)
    size = _fit(img.width, img.height, where, aspect, width, height)
    img = img.resize(size, Image.LANCZOS)
    if img.getchannel("A").getextrema()[0] > 250:  # a plain rectangle gets round corners; a cut-out logo stays as it is
        r = max(4, min(size) // 8)
        mask = Image.new("L", (size[0] * 2, size[1] * 2), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] * 2 - 1, size[1] * 2 - 1), r * 2, fill=255)
        img.putalpha(mask.resize(size, Image.LANCZOS))
    img.save(out)
    return size, str(out)


def inputs(ads: list[Ad], fps: str) -> list[list[str]]:
    return [["-loop", "1", "-framerate", fps, "-t", f"{a.seconds:.3f}", "-i", a.path] if a.picture else ["-stream_loop", "-1", "-t", f"{a.seconds:.3f}", "-i", a.path]
            for a in ads]


def chain(parts: list[str], current: str, ads: list[Ad], indices: list[int], *, width: int, height: int) -> str:
    for n, (a, i) in enumerate(zip(ads, indices, strict=True)):
        shape = "" if a.picture else (f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}," if a.place == "full"
                                      else f"scale={a.size[0]}:{a.size[1]},")
        parts.append(f"[{i}:v]{shape}setsar=1,format=rgba,fade=t=in:st=0:d={FADE_S}:alpha=1,fade=t=out:st={max(0.0, a.seconds - FADE_S):.3f}:d={FADE_S}:alpha=1,"
                     f"setpts=PTS-STARTPTS+{a.at:.3f}/TB[ad{n}]")
        parts.append(f"{current}[ad{n}]overlay={a.left}:{a.top}:eof_action=pass:enable='between(t,{a.at:.3f},{a.at + a.seconds:.3f})'[vad{n}]")
        current = f"[vad{n}]"
    return current
