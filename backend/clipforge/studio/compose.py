"""One picture of a project at a moment (0.10.0). The preview, every frame of the export and a finished thumbnail come from here."""

from __future__ import annotations

import bisect
import logging
import math
import re
import subprocess
import threading
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

import cv2
import numpy as np

from . import colour, document, drawing, effects

log = logging.getLogger(__name__)
ASSETS = Path(__file__).resolve().parents[1] / "assets"


class Missing(RuntimeError):
    """A file of the project isn't there any more."""


def builtin(asset: str) -> Path | None:
    """The tool's own pictures, sounds and backgrounds: ``icon:emoji_u1f525``, ``sfx:whoosh``…"""
    kind, _, name = asset.partition(":")
    if kind == "music":
        return _music(name)
    folder, ends = {"icon": ("icons", (".png",)), "background": ("backgrounds", (".jpg", ".png")), "loop": ("loops", (".mp4",)), "sfx": ("sfx", (".wav", ".ogg", ".mp3"))}.get(kind, ("", ()))
    if not folder or "/" in name or "\\" in name or ".." in name:
        return None
    return next((p for e in ends if (p := ASSETS / folder / f"{name}{e}").is_file()), None)


_music_lock = threading.Lock()


def _music(name: str) -> Path | None:
    """Music the tool writes itself: ``calm`` or ``calm.3`` (another piece in the same mood), three minutes, made once."""
    from ..config import get_settings
    from ..media import music

    mood, _, seed = name.partition(".")
    if mood not in music.MOODS or (seed and not seed.isdigit()):
        return None
    out = get_settings().data_dir / "cache" / "music" / f"studio-{mood}-{int(seed or 0) % 100}.wav"
    with _music_lock:
        if not out.is_file():
            out.parent.mkdir(parents=True, exist_ok=True)
            part = out.with_suffix(".part.wav")
            music.write(mood, 180, part, seed=int(seed or 0) % 100)
            part.replace(out)
    return out


class Reader:
    """Frames of a video in the size they are needed, one after the other; it jumps only when it has to."""

    def __init__(self, path: Path, w: int, h: int, fps: float, *, length: float, stabiliser=None, light: str = ""):
        self.path, self.w, self.h, self.fps, self.length = path, w, h, fps, length
        self.proc: subprocess.Popen | None = None
        self.at = -1
        self.keep: OrderedDict[int, np.ndarray] = OrderedDict()
        self.most = max(4, min(90, int(260e6 / max(1, w * h * 3))))
        self.stabiliser, self.light = stabiliser, light

    def _open(self, n: int) -> None:
        self.close()
        self.proc = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{max(0.0, n / self.fps):.4f}", "-i", str(self.path), "-an", "-sn", "-vf",
                                      f"fps={self.fps:.5f}:start_time=0,scale={self.w}:{self.h}:flags=bicubic,{self.light}format=rgb24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     bufsize=self.w * self.h * 3)
        self.at = n - 1

    def frame(self, n: int) -> np.ndarray | None:
        n = max(0, min(n, max(0, math.ceil(self.length * self.fps) - 1)))
        if n in self.keep:
            return self.keep[n]
        if self.proc is None or n <= self.at or n - self.at > max(8, 2.5 * self.fps):
            # backwards: from a little before, so the frames that follow (going back) are there already
            back = min(self.most - 2, int(self.fps)) if self.at >= 0 and self.at - n < 4 * self.fps and n <= self.at else 0
            self._open(max(0, n - back))
        size, last = self.w * self.h * 3, None
        while self.at < n:
            raw = self.proc.stdout.read(size) if self.proc and self.proc.stdout else b""
            if len(raw) < size:  # the end of the file came sooner than its length says: its last picture stays
                last = self.keep[max(self.keep)] if self.keep else None
                break
            self.at += 1
            last = np.frombuffer(raw, np.uint8).reshape(self.h, self.w, 3)
            self.keep[self.at] = last
            while len(self.keep) > self.most:
                self.keep.popitem(last=False)
        if last is not None and n not in self.keep:
            self.keep[n] = last
        return last

    def close(self) -> None:
        if self.proc is not None:
            self.proc.kill()
            if self.proc.stdout:
                self.proc.stdout.close()
            self.proc.wait()
            self.proc = None
        self.at = -1


class Sources:
    """Where the project's files are, opened once each. ``find``: the path of an asset (or None)."""

    def __init__(self, find: Callable[[str], Path | None], cache: Path | None = None):
        self._find, self.cache = find, cache
        self._paths: dict[str, Path] = {}
        self._images: OrderedDict[tuple, np.ndarray] = OrderedDict()
        self._readers: OrderedDict[tuple, Reader] = OrderedDict()
        self._info: dict[str, tuple[int, int, float, float]] = {}
        self._light: dict[str, str] = {}  # what turns a phone's HDR into ordinary colours
        self._people: OrderedDict[tuple, np.ndarray | None] = OrderedDict()
        self._segmenter: Any = None

    def path(self, asset: str) -> Path:
        if asset not in self._paths:
            found = builtin(asset) if ":" in asset else self._find(asset)
            if found is None or not Path(found).exists():
                raise Missing(f"A file of this project isn't there any more ({asset[:8]}…).")
            self._paths[asset] = Path(found)
        return self._paths[asset]

    def video(self, asset: str) -> tuple[int, int, float, float]:
        """(width, height, frames a second, seconds)"""
        if asset not in self._info:
            from ..media import ffmpeg_tools

            p = ffmpeg_tools.probe(self.path(asset))
            self._info[asset] = (int(p.width or 0), int(p.height or 0), float(p.fps or 30), float(p.duration_s or 0))
            self._light[asset] = ffmpeg_tools.normal_light(p.hdr)
        return self._info[asset]

    def image(self, asset: str) -> np.ndarray:
        """RGBA, turned the right way round."""
        key = ("image", asset)
        if key not in self._images:
            from PIL import Image, ImageOps

            with Image.open(self.path(asset)) as im:
                im = ImageOps.exif_transpose(im).convert("RGBA")
                if max(im.size) > 6000:
                    im.thumbnail((6000, 6000), Image.LANCZOS)
                self._put(key, np.asarray(im))
        return self._images[key]

    def _put(self, key: tuple, a: np.ndarray) -> np.ndarray:
        self._images[key] = a
        while sum(x.nbytes for x in self._images.values()) > 700e6 and len(self._images) > 1:
            self._images.popitem(last=False)
        return a

    def kept(self, key: tuple, make: Callable[[], np.ndarray]) -> np.ndarray:
        if key in self._images:
            self._images.move_to_end(key)
            return self._images[key]
        return self._put(key, make())

    def reader(self, item_id: str, asset: str, w: int, h: int, fps: float) -> Reader:
        key = (item_id, asset, w, h)
        if key not in self._readers:
            while len(self._readers) >= 8:
                self._readers.popitem(last=False)[1].close()
            self._readers[key] = Reader(self.path(asset), w, h, fps, length=self.video(asset)[3], light=self._light.get(asset, ""))
        self._readers.move_to_end(key)
        return self._readers[key]

    def person(self, key: tuple, im: np.ndarray) -> np.ndarray | None:
        """Where people are in a picture (0-1), with the edges of the picture."""
        if key not in self._people:
            self._people[key] = self._segment(im)
            while len(self._people) > 24:
                self._people.popitem(last=False)
        return self._people[key]

    def matte(self, asset: str) -> np.ndarray:
        """What a photo is about (0-1), whole and uncropped; worked out once and kept on the disk."""
        def make() -> np.ndarray:
            from . import smart

            kept = self.cache / "mattes" / f"{re.sub(r'[^A-Za-z0-9-]', '_', asset)}.png" if self.cache else None
            if kept is not None and kept.is_file() and (a := cv2.imread(str(kept), cv2.IMREAD_GRAYSCALE)) is not None:
                return a
            im = self.image(asset)
            a = (smart.cut_out(np.ascontiguousarray(im[..., :3])) * (im[..., 3] / 255) * 255 + 0.5).astype(np.uint8)
            if kept is not None:
                kept.parent.mkdir(parents=True, exist_ok=True)
                part = kept.with_name(f"{kept.stem}.{threading.get_ident()}.part.png")
                cv2.imwrite(str(part), a)
                part.replace(kept)
            return a
        return self.kept(("matte", asset), make)

    def _segment(self, im: np.ndarray) -> np.ndarray | None:
        try:
            import mediapipe as mp
            from PIL import Image

            if self._segmenter is None:
                from mediapipe.tasks.python import BaseOptions
                from mediapipe.tasks.python.vision import ImageSegmenter, ImageSegmenterOptions

                from ..media import models

                self._segmenter = ImageSegmenter.create_from_options(ImageSegmenterOptions(base_options=BaseOptions(model_asset_path=str(models.ensure("selfie_segmenter"))), output_confidence_masks=True,
                                                                                           output_category_mask=False))
            k = min(1.0, 720 / max(im.shape[:2]))
            small = np.ascontiguousarray(cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im)
            got = self._segmenter.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=small))
            if not got.confidence_masks:
                return None
            from ..media.picture_text import _cut_out

            return _cut_out(Image.fromarray(im), np.squeeze(got.confidence_masks[0].numpy_view()).astype(np.float32).copy())
        except Exception as exc:  # noqa: BLE001 - without the model the whole picture stays
            log.warning("Nobody could be cut out: %s", exc)
            return None

    def close(self) -> None:
        for r in self._readers.values():
            r.close()
        self._readers.clear()
        if self._segmenter is not None:
            self._segmenter.close()
            self._segmenter = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


# ------------------------------------------------------------------ one item
class Composer:
    def __init__(self, doc: dict[str, Any], sources: Sources, size: tuple[int, int] | None = None, *, lut: Callable[[str], Path | None] | None = None):
        self.doc, self.src = doc, sources
        self.W, self.H = size or (doc["w"], doc["h"])
        self.unit = min(self.W, self.H) / 1080  # effects are made for 1080 on the short side
        self.lut = lut or (lambda _name: None)
        self.picture = doc["kind"] == "picture"
        self._flat: np.ndarray | None = None
        self._still: OrderedDict[str, tuple] = OrderedDict()  # items that don't move are placed once
        self.boxes: dict[str, tuple[float, float, float, float, float]] = {}  # where the drawn items are: middle, width, height (shares), degrees

    # -- the raw picture of an item: RGBA of the size it is shown in
    def _natural(self, it: dict[str, Any], iw: int, ih: int) -> tuple[float, float]:
        """The size at scale 1, in pixels of the canvas."""
        c = it.get("crop") or {}
        cw, ch = iw * (1 - c.get("l", 0) - c.get("r", 0)), ih * (1 - c.get("t", 0) - c.get("b", 0))
        if it.get("fit") == "stretch":
            return self.W, self.H
        k = (max if it.get("fit", "cover") == "cover" else min)(self.W / cw, self.H / ch)
        return cw * k, ch * k

    def _most(self, it: dict[str, Any], prop: str) -> float:
        frames = (it.get("keyframes") or {}).get(prop)
        return max(f["v"] for f in frames) if frames else it.get(prop, 1.0)

    def _raw(self, it: dict[str, Any], t: float, zoom: float) -> tuple[np.ndarray, tuple] | None:
        """(RGB or RGBA, a key of what it shows). For videos of a size that fits their largest moment, so the reader needn't start again."""
        c = it.get("crop") or {}
        if it["type"] == "image":
            full = self.src.image(it["asset"])
            if it.get("retouch"):
                import json

                key = ("retouch", it["asset"], json.dumps(it["retouch"]))
                full = self.src.kept(key, lambda: np.dstack([drawing.retouch(np.ascontiguousarray(full[..., :3]), it["retouch"]), full[..., 3]]))
            else:
                key = ("image", it["asset"])
            h, w = full.shape[:2]
        else:
            w, h, fps, _length = self.src.video(it["asset"])
            if not w or not h:
                return None
            nw, nh = self._natural(it, w, h)
            most = max(0.02, self._most(it, "scale")) * max(self._most(it, "stretch_x"), self._most(it, "stretch_y"))
            k = min(1.0, max(nw / (w * (1 - c.get("l", 0) - c.get("r", 0))), nh / (h * (1 - c.get("t", 0) - c.get("b", 0)))) * most)
            rw, rh = max(2, round(w * k / 2) * 2), max(2, round(h * k / 2) * 2)
            fps = min(60.0, fps)
            reader = self.src.reader(it["id"], it["asset"], rw, rh, fps)
            at = document.source_time(it, t) * fps
            n = int(at + 1e-4)
            full = reader.frame(n)
            if full is None:
                return None
            share = at - n
            if it.get("smooth", "off") != "off" and not it.get("freeze") and 0.08 < share < 0.92 and it.get("speed", 1) < 1.01 and (after := reader.frame(n + 1)) is not None:
                full = between(full, after, share) if it["smooth"] == "flow" else cv2.addWeighted(full, 1 - share, after, share, 0)
            if it.get("stabilise"):
                from . import motion

                full = motion.steady(self.src, it, full, at / fps)
            key, h, w = ("video", it["id"], round(at, 2)), rh, rw
        if c:
            full = full[round(h * c["t"]):max(round(h * c["t"]) + 1, round(h * (1 - c["b"]))), round(w * c["l"]):max(round(w * c["l"]) + 1, round(w * (1 - c["r"])))]
            key = (*key, *c.values())
        return full, key

    def _inside(self, it: dict[str, Any], t: float, w: int, h: int) -> np.ndarray | None:
        """The photo or video that fills letters or a shape, ``w`` x ``h``: as large as it must be, no empty border."""
        i = it["inside"]
        full = self._raw({"type": i["type"], "asset": i["asset"], "id": f"{it['id']}-inside", "start": it["start"], "duration": it["duration"], "in": 0.0, "speed": 1.0, "fit": "cover", "scale": 1.0, "stretch_x": 1.0, "stretch_y": 1.0}, t, 1.0)
        if full is None:
            return None
        im = full[0][..., :3]
        ih, iw = im.shape[:2]
        k = max(w / iw, h / ih) * i["zoom"]
        cw, ch = min(iw, w / k), min(ih, h / k)
        x, y = (iw - cw) * i["x"], (ih - ch) * i["y"]
        part = im[int(y):max(int(y) + 1, int(y + ch)), int(x):max(int(x) + 1, int(x + cw))]
        return cv2.resize(np.ascontiguousarray(part), (w, h), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)

    @staticmethod
    def _cropped(a: np.ndarray, c: dict[str, float] | None) -> np.ndarray:
        if not c:
            return a
        h, w = a.shape[:2]
        return a[round(h * c["t"]):max(round(h * c["t"]) + 1, round(h * (1 - c["b"]))), round(w * c["l"]):max(round(w * c["l"]) + 1, round(w * (1 - c["r"])))]

    def _object(self, it: dict[str, Any], raw: np.ndarray, t: float, pw: int, ph: int) -> np.ndarray | None:
        """What the picture is about, or what was chosen in a video (0-1); None when that isn't known."""
        if it["type"] == "image":
            try:
                a = self._cropped(self.src.matte(it["asset"]), it.get("crop"))
            except Missing:
                raise
            except Exception as exc:  # noqa: BLE001 - without the model the whole picture stays
                log.warning("Nothing could be cut out: %s", exc)
                return None
            return cv2.resize(a, (pw, ph), interpolation=cv2.INTER_AREA if pw < a.shape[1] else cv2.INTER_LINEAR).astype(np.float32) / 255
        m = it.get("matte")
        if not m:
            return None
        w, h, fps, _length = self.src.video(m["asset"])
        reader = self.src.reader(f"{it['id']}-matte", m["asset"], w, h, fps)
        at = max(0.0, document.source_time(it, t) - m["start"]) * fps
        n, share = int(at + 1e-4), at - int(at + 1e-4)
        a = reader.frame(n)
        if a is None:
            return None
        if share > 0.05 and (b := reader.frame(n + 1)) is not None:
            a = cv2.addWeighted(a, 1 - share, b, share, 0)
        a = self._cropped(a[..., 0], it.get("crop")).astype(np.float32) / 255
        if m.get("exact"):  # 0.12.0: several things made into one: its edges are known, nothing has to be found
            return np.clip(cv2.resize(a, (pw, ph), interpolation=cv2.INTER_LINEAR if pw > a.shape[1] else cv2.INTER_AREA), 0, 1)
        a = cv2.resize(a, (pw, ph), interpolation=cv2.INTER_CUBIC if pw > a.shape[1] else cv2.INTER_AREA)
        from . import smart

        rgb = cv2.resize(raw[..., :3], (pw, ph), interpolation=cv2.INTER_AREA) if raw.shape[:2] != (ph, pw) else raw[..., :3]
        g = cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
        return np.clip((smart._guided(g, np.clip(a, 0, 1), max(2, round(max(pw, ph) / 220)), 4e-4) - 0.3) / 0.5, 0, 1)

    def _settings(self, it: dict[str, Any], t: float) -> dict[str, Any]:
        s = it.get("colour") or {}
        moved = {k: round(document.value(it, k, t, s.get(k, 0))) for k in ("exposure", "contrast", "saturation", "temperature") if k in (it.get("keyframes") or {})}
        return {**s, **moved} if moved else s

    def _colours(self, rgb: np.ndarray, s: dict[str, Any], t: float) -> np.ndarray:
        if not s:
            return rgb
        rgb = colour.apply_table(rgb, colour.table(s, self.lut(s["lut"]) if s.get("lut") else None))
        return colour.detail(rgb, s, scale=self.unit, seed=int(t * self.doc["fps"]))

    def layer(self, it: dict[str, Any], t: float, pose: dict[str, float]) -> tuple[np.ndarray, np.ndarray, float, float] | None:
        """(RGB, alpha 0-1, width, height on the canvas) before it is turned and put in its place."""
        scale = max(0.005, document.value(it, "scale", t, 1.0) * pose.get("scale", 1.0))
        sx, sy = document.value(it, "stretch_x", t, 1.0) * pose.get("wide", 1.0), document.value(it, "stretch_y", t, 1.0)
        kind = it["type"]
        if kind in ("video", "image"):
            got = self._raw(it, t, scale)
            if got is None:
                return None
            raw, key = got
            k = [a / b for a, b in zip(self._natural({**it, "crop": None}, raw.shape[1], raw.shape[0]), (raw.shape[1], raw.shape[0]), strict=True)]
            w, h = raw.shape[1] * k[0] * scale * sx, raw.shape[0] * k[1] * scale * sy
            # nothing larger than what fits on the canvas three times over is ever drawn
            pw, ph = max(1, round(min(w, raw.shape[1] * 1.0 if w > raw.shape[1] * 2 else w))), max(1, round(min(h, raw.shape[0] * 1.0 if h > raw.shape[0] * 2 else h)))
            settings = self._settings(it, t)

            def ready() -> np.ndarray:
                im = raw
                if (pw, ph) != (raw.shape[1], raw.shape[0]):
                    im = cv2.resize(raw, (pw, ph), interpolation=cv2.INTER_AREA if pw < raw.shape[1] else cv2.INTER_CUBIC)
                im = np.ascontiguousarray(im)
                a = im[..., 3:] if im.shape[2] == 4 else None
                out = self._colours(np.ascontiguousarray(im[..., :3]), settings, t)
                return out if a is None else np.dstack([out, a])

            if kind == "image":
                import json

                im = self.src.kept((key, pw, ph, json.dumps(settings, sort_keys=True)), ready)
            else:
                im = ready()
            rgb = im[..., :3]
            a = im[..., 3].astype(np.float32) / 255 if im.shape[2] == 4 else None
            mask = it.get("mask") or {}
            behind = it.get("behind") or {}
            alone = it.get("cutout") == "object" or behind.get("what") == "object"
            thing = self._object(it, raw, t, pw, ph) if alone or it.get("matte") else None
            if it.get("matte") and thing is not None:  # chosen in this video before: every tool means that
                people = thing
            elif it.get("cutout") or mask.get("shape") in ("person", "background") or behind or it.get("skin"):
                people = self.src.person((key, pw, ph), np.ascontiguousarray(cv2.resize(raw[..., :3], (pw, ph), interpolation=cv2.INTER_AREA) if raw.shape[:2] != (ph, pw) else raw[..., :3]))
            else:
                people = None
            if it.get("chroma"):
                rgb, cut = drawing.chroma(np.ascontiguousarray(rgb), it["chroma"])
                a = cut if a is None else a * cut
            if it.get("skin"):
                from . import smart

                rgb = smart.skin(np.ascontiguousarray(rgb), it["skin"], people)
            about = thing if thing is not None else people
            if behind and about is not None:  # blurred without the person in it, so nothing shines around them
                far, soft = 1 - about, behind["blur"] * 0.3 * max(pw, ph) / 1080
                n = max(1, min(6, int(soft / 3)))
                small = (max(2, pw // n), max(2, ph // n))
                f = cv2.resize(rgb.astype(np.float32) * far[..., None], small, interpolation=cv2.INTER_AREA)
                k = cv2.GaussianBlur(cv2.resize(far, small, interpolation=cv2.INTER_AREA), (0, 0), max(0.6, soft / n))
                f = cv2.GaussianBlur(f, (0, 0), max(0.6, soft / n)) / np.maximum(k, 0.004)[..., None]
                rgb = drawing.blend(np.clip(cv2.resize(f, (pw, ph), interpolation=cv2.INTER_LINEAR), 0, 255).astype(np.uint8), np.ascontiguousarray(rgb), about)
            if it.get("cutout") and about is not None:
                cut = 1 - about if it["cutout"] == "background" else about
                a = cut if a is None else a * cut
                if kind == "image" and it["cutout"] != "background":
                    from . import smart

                    rgb = smart.clean_edges(np.ascontiguousarray(rgb), cut)
            if it.get("radius"):
                cut = drawing.mask_of({"shape": "rect", "x": 0.5, "y": 0.5, "w": 1, "h": 1, "rotate": 0, "feather": 1e-4, "radius": it["radius"]}, pw, ph)
                a = cut if a is None else a * cut
        elif kind == "text":
            state = {k: v for k, v in pose.items() if k in ("type", "rise", "grow", "each")}
            if it.get("said") and it.get("lit"):
                now = bisect.bisect_right(it["said"], t + 1e-3) - 1
                state |= {"now": now, "beat": 0.0 if now < 0 else min(4, int((t - it["said"][now]) / 0.03) + 1) / 4}
            im = drawing.text_picture(it, self.W, self.H, min(4.0, scale), state)
            shrink = scale / min(4.0, scale)
            w, h = im.shape[1] * shrink * sx, im.shape[0] * shrink * sy
            rgb, a, people = im[..., :3], im[..., 3].astype(np.float32) / 255, None
            if it.get("inside") and (photo := self._inside(it, t, im.shape[1], im.shape[0])) is not None:
                plain = {**it, "inside": None}  # drawn in black and in white: where the two differ is the ink of the letters, not their edge or box
                dark, light = (drawing.text_picture({**plain, "fill": {"colour": c}}, self.W, self.H, min(4.0, scale), state)[..., 0].astype(np.float32) for c in ("#000000", "#FFFFFF"))
                rgb = drawing.blend(np.ascontiguousarray(rgb), photo, np.clip((light - dark) / 255, 0, 1))
        elif kind == "shape":
            w, h = max(1.0, it["w"] * self.W * scale * sx), max(1.0, it["h"] * self.H * scale * sy)
            pw, ph = round(min(w, 2.5 * self.W)) or 1, round(min(h, 2.5 * self.H)) or 1
            im = drawing.shape_picture(it, pw, ph)
            w, h = w * im.shape[1] / pw, h * im.shape[0] / ph
            rgb, a, people = im[..., :3], im[..., 3].astype(np.float32) / 255, None
            if it.get("inside") and (photo := self._inside(it, t, im.shape[1], im.shape[0])) is not None:
                rgb = photo
        elif kind == "draw":
            w, h = self.W * scale * sx, self.H * scale * sy
            im = drawing.brush(it.get("strokes") or [], self.W, self.H, colour=True)
            rgb, a, people = im[..., :3], im[..., 3].astype(np.float32) / 255, None
        else:
            return None
        if kind not in ("video", "image") and (settings := self._settings(it, t)):
            rgb = self._colours(np.ascontiguousarray(rgb), settings, t)
        if it.get("effects"):
            rgb = effects.apply(np.ascontiguousarray(rgb), it["effects"], t, self.unit)
        if it.get("mask"):
            cut = drawing.mask_of(self._moved_mask(it, t), rgb.shape[1], rgb.shape[0], person=people)
            a = cut if a is None else a * cut
        blur = document.value(it, "blur", t, 0.0) * 0.4 + pose.get("blur", 0.0)
        smear = pose.get("smear", 0.0)
        if blur > 0.2 or smear > 0.02:
            a = np.ones(rgb.shape[:2], np.float32) if a is None else a
            pad = math.ceil(3 * max(1.0, blur * self.unit)) if blur > 0.2 else math.ceil(60 * smear * self.unit)
            k = rgb.shape[1] / max(1.0, w)
            rgb, a = cv2.copyMakeBorder(rgb, pad, pad, pad, pad, cv2.BORDER_REPLICATE), cv2.copyMakeBorder(a, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
            soft = (lambda x: colour.soften(x, blur * self.unit * k)) if blur > 0.2 else (lambda x: cv2.blur(x, (2 * pad + 1, 1)))
            pre = soft(rgb.astype(np.float32) * a[..., None])
            a = soft(a)
            rgb = np.clip(pre / np.maximum(a, 1e-3)[..., None], 0, 255).astype(np.uint8)
            w, h = w * rgb.shape[1] / (rgb.shape[1] - 2 * pad), h * rgb.shape[0] / (rgb.shape[0] - 2 * pad)
        if "show" in pose and pose["show"] < 1:
            a = np.ones(rgb.shape[:2], np.float32) if a is None else a.copy()
            a[:, int(rgb.shape[1] * max(0.0, pose["show"])):] = 0
        return rgb, (np.ones(rgb.shape[:2], np.float32) if a is None else a), w, h

    @staticmethod
    def _moved_mask(it: dict[str, Any], t: float) -> dict[str, Any]:
        m, frames = it["mask"], it.get("keyframes") or {}
        moved = {k: document.value(it, f"mask_{k}", t) for k in ("x", "y", "w", "h", "rotate") if f"mask_{k}" in frames}
        return {**m, **moved} if moved else m

    def pose(self, it: dict[str, Any], t: float) -> dict[str, float]:
        """Where the animations have the item at this moment."""
        out: dict[str, float] = {"dx": 0.0, "dy": 0.0, "scale": 1.0, "angle": 0.0, "opacity": 1.0}
        parts = []
        if (m := it.get("anim_in")) and t < m["duration"]:
            parts.append(effects.pose(m["type"], max(0.0, t / m["duration"])))
        if (m := it.get("anim_out")) and it["duration"] - t < m["duration"]:
            parts.append(effects.pose(m["type"], max(0.0, (it["duration"] - t) / m["duration"])))
        if m := it.get("anim_loop"):
            parts.append(effects.loop_pose(m["type"], t, m["duration"], it["duration"]))
        for p in parts:
            for k, v in p.items():
                out[k] = out[k] * v if k in ("scale", "opacity") else out.get(k, 0.0) + v if k in ("dx", "dy", "angle") else v
        return out

    def _place(self, canvas: np.ndarray, it: dict[str, Any], t: float) -> np.ndarray:
        pose = self.pose(it, t)
        opacity = document.value(it, "opacity", t, 1.0) * pose["opacity"]
        if opacity <= 0.002:
            return canvas
        if it["type"] == "adjust":
            return self._adjust(canvas, it, t, opacity)
        parts = self._still.get(it["id"])
        if parts is None:
            parts = self._laid(it, t, pose)
            if self._rests(it):
                self._still[it["id"]] = parts
                while len(self._still) > 40 or sum(p[2].nbytes + p[3].nbytes for p in self._still.values() if p) > 400e6 and len(self._still) > 1:
                    self._still.popitem(last=False)
        if not parts:
            return canvas
        x0, y0, im, al, soft, fat = parts
        y1, x1 = y0 + im.shape[0], x0 + im.shape[1]
        part = canvas[y0:y1, x0:x1]
        if soft is not None:
            part = drawing.blend(part, np.full_like(part, drawing.rgb(it["shadow"]["colour"])), soft * opacity)
        if fat is not None:
            part = drawing.blend(part, np.full_like(part, drawing.rgb(it["outline"]["colour"])), fat * opacity)
        if it["blend"] == "normal" and opacity > 0.998 and im.shape[0] * im.shape[1] > 0.6 * self.W * self.H and float(al.min()) > 0.998:
            part = im
        else:
            part = drawing.blend(part, im, al * opacity if opacity < 0.998 else al, it["blend"])
        canvas[y0:y1, x0:x1] = part
        return canvas

    def _rests(self, it: dict[str, Any]) -> bool:
        """Looks the same at every moment (only how strong it shows may change)."""
        fades = {"fade", None}
        return (it["type"] in ("image", "text", "shape", "draw") and not it.get("lit") and not it.get("effects") and not (set(it.get("keyframes") or {}) - {"opacity"}) and (it.get("anim_loop") or {}).get("type") in (None, "blink")
                and (it.get("anim_in") or {}).get("type") in fades and (it.get("anim_out") or {}).get("type") in fades and not any((it.get("colour") or {}).get(k) for k in ("grain", "look")))

    def _laid(self, it: dict[str, Any], t: float, pose: dict[str, float]) -> tuple:
        """The item turned, sized and cut to where it shows: (x, y, picture, alpha, shadow, outline); empty when it is outside."""
        got = self.layer(it, t, pose)
        if got is None:
            return ()
        rgb, a, w, h = got
        cx, cy = (document.value(it, "x", t, 0.5) + pose["dx"]) * self.W, (document.value(it, "y", t, 0.5) + pose["dy"]) * self.H
        angle = math.radians(document.value(it, "rotate", t, 0.0) + pose["angle"])
        ih, iw = rgb.shape[:2]
        fx, fy = w / iw * (-1 if it.get("flip_h") else 1), h / ih * (-1 if it.get("flip_v") else 1)
        self.boxes[it["id"]] = (cx / self.W, cy / self.H, w / self.W, h / self.H, math.degrees(angle))
        cos, sin = math.cos(angle), math.sin(angle)
        # pixel centres: the middle of the item lands on (cx, cy)
        m = np.array([[cos * fx, -sin * fy, 0], [sin * fx, cos * fy, 0], [0, 0, 1]], np.float64)
        mid = m @ np.array([iw / 2, ih / 2, 0])
        m[0, 2], m[1, 2] = cx - mid[0], cy - mid[1]
        if it.get("corners"):
            here = np.float32([[0, 0], [iw, 0], [iw, ih], [0, ih]])
            m = m @ cv2.getPerspectiveTransform(here, np.float32([[x * iw, y * ih] for x, y in it["corners"]])).astype(np.float64)
        # half a pixel: OpenCV counts from pixel centres
        half, back = np.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, 1.0]]), np.array([[1, 0, -0.5], [0, 1, -0.5], [0, 0, 1.0]])
        m = back @ m @ half
        edge = m @ np.array([[-1, iw, iw, -1], [-1, -1, ih, ih], [1, 1, 1, 1.0]])
        edge = edge[:2] / edge[2]
        extra = 0
        if s := it.get("shadow"):
            extra = math.ceil((3 * s["blur"] + max(abs(s["x"]), abs(s["y"]))) * self.H)
        if it.get("outline"):
            extra = max(extra, math.ceil(it["outline"]["width"] * self.H) + 2)
        x0, y0 = max(0, math.floor(edge[0].min()) - extra), max(0, math.floor(edge[1].min()) - extra)
        x1, y1 = min(self.W, math.ceil(edge[0].max()) + 1 + extra), min(self.H, math.ceil(edge[1].max()) + 1 + extra)
        if x1 <= x0 or y1 <= y0:
            return ()
        bw, bh = x1 - x0, y1 - y0
        m = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1.0]]) @ m
        still = abs(m[0, 0] - 1) < 1e-6 and abs(m[1, 1] - 1) < 1e-6 and abs(m[0, 1]) < 1e-9 and abs(m[1, 0]) < 1e-9 and not it.get("corners")
        whole = still and abs(m[0, 2] - round(m[0, 2])) < 0.02 and abs(m[1, 2] - round(m[1, 2])) < 0.02 or still and not any(k in (it.get("keyframes") or {}) for k in ("x", "y")) and not pose["dx"] and not pose["dy"]
        if whole:  # nothing turns or grows: the pixels are taken as they are
            dx, dy = round(m[0, 2]), round(m[1, 2])
            im, al = np.zeros((bh, bw, 3), np.uint8), np.zeros((bh, bw), np.float32)
            sx0, sy0, sx1, sy1 = max(0, -dx), max(0, -dy), min(iw, bw - dx), min(ih, bh - dy)
            if sx1 > sx0 and sy1 > sy0:
                im[sy0 + dy:sy1 + dy, sx0 + dx:sx1 + dx] = rgb[sy0:sy1, sx0:sx1]
                al[sy0 + dy:sy1 + dy, sx0 + dx:sx1 + dx] = a[sy0:sy1, sx0:sx1]
        else:
            way = cv2.INTER_CUBIC if abs(fx) > 1.3 else cv2.INTER_LINEAR
            im = cv2.warpPerspective(np.ascontiguousarray(rgb), m, (bw, bh), flags=way, borderMode=cv2.BORDER_REPLICATE)
            al = np.clip(cv2.warpPerspective(cv2.copyMakeBorder(a, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0), m @ np.array([[1, 0, -1], [0, 1, -1], [0, 0, 1.0]]), (bw, bh), flags=cv2.INTER_LINEAR), 0, 1)
        soft = fat = None
        if s := it.get("shadow"):
            soft = cv2.warpAffine(al, np.float32([[1, 0, s["x"] * self.H], [0, 1, s["y"] * self.H]]), (bw, bh))
            if s["blur"] > 0.0005:
                soft = colour.soften(soft, s["blur"] * self.H)
            soft = soft * s["opacity"]
        if o := it.get("outline"):
            fat = drawing._grow((al * 255).astype(np.uint8), o["width"] * self.H)
        return x0, y0, im, al, soft, fat

    def _adjust(self, canvas: np.ndarray, it: dict[str, Any], t: float, opacity: float) -> np.ndarray:
        """Colours and effects for everything under it."""
        out = self._colours(canvas, self._settings(it, t), t)
        if it.get("effects"):
            out = effects.apply(np.ascontiguousarray(out), it["effects"], t, self.unit)
        if (blur := document.value(it, "blur", t, 0.0)) > 0.2:
            out = colour.soften(out, blur * 0.4 * self.unit)
        if m := it.get("mask"):
            people = self.src.person(("canvas", id(canvas), round(t, 3)), canvas) if m["shape"] in ("person", "background") else None
            return drawing.blend(canvas, out, drawing.mask_of(self._moved_mask(it, t), self.W, self.H, person=people) * opacity, it["blend"])
        return out if opacity > 0.998 and it["blend"] == "normal" else drawing.blend(canvas, out, np.full(canvas.shape[:2], opacity, np.float32), it["blend"])

    def sprite(self, it: dict[str, Any], t: float) -> tuple[np.ndarray, tuple[float, float]] | None:
        """One item alone, upright, at its size at scale 1 or as set: (RGBA, its middle as a share of that picture). The browser moves this
        while the video plays or something is dragged; the real picture is drawn again as soon as it stands still."""
        still = {k: v for k, v in it.items() if k not in ("keyframes", "anim_in", "anim_out", "anim_loop", "flip_h", "flip_v", "rotate")} | {"x": 0.5, "y": 0.5, "opacity": 1}
        parts = self._laid(still, t, {"dx": 0.0, "dy": 0.0, "scale": 1.0, "angle": 0.0, "opacity": 1.0})
        if not parts:
            return None
        x0, y0, im, al, soft, fat = parts
        rgb, a = im.astype(np.float32), al[..., None]
        for under, key in ((fat, "outline"), (soft, "shadow")):
            if under is not None:
                b = under[..., None]
                whole = a + b * (1 - a)
                rgb = np.where(whole > 1e-4, (rgb * a + np.array(drawing.rgb(it[key]["colour"]), np.float32) * b * (1 - a)) / np.maximum(whole, 1e-4), rgb)
                a = whole
        out = np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), (np.clip(a, 0, 1) * 255).astype(np.uint8)])
        return out, ((self.W / 2 - x0) / im.shape[1], (self.H / 2 - y0) / im.shape[0])

    # -- the whole picture
    def _ground(self, t: float) -> np.ndarray:
        b = self.doc["background"]
        if b["type"] == "blur":
            it = next((i for tr in self.doc["tracks"] if tr["type"] == "visual" and not tr.get("hidden") for i in tr["items"] if i["type"] in ("video", "image") and not i.get("hidden") and i["start"] <= t < i["start"] + i["duration"]), None)
            if it is not None and (got := self._raw(it, t - it["start"], 1.0)) is not None:
                im = got[0][..., :3]
                k = max(self.W / im.shape[1], self.H / im.shape[0])
                n = max(1, min(8, int(4 * self.unit) or 1))
                small = cv2.resize(im, (max(2, round(im.shape[1] * k / n)), max(2, round(im.shape[0] * k / n))), interpolation=cv2.INTER_AREA)
                y, x = (small.shape[0] - self.H // n) // 2, (small.shape[1] - self.W // n) // 2
                small = cv2.GaussianBlur(small[max(0, y):max(0, y) + self.H // n + 1, max(0, x):max(0, x) + self.W // n + 1], (0, 0), max(0.5, b["blur"] * 0.9 * self.unit / n))
                return (cv2.resize(small, (self.W, self.H), interpolation=cv2.INTER_CUBIC) * 0.72).astype(np.uint8)
        if self._flat is None:
            self._flat = np.clip(drawing.paint(b, self.W, self.H), 0, 255).astype(np.uint8)
        return self._flat

    def frame(self, t: float = 0.0, *, only: set[str] | None = None, without: set[str] | None = None) -> np.ndarray:
        """The picture at ``t`` seconds: RGB. ``without``: items left out (while one is being dragged in the browser)."""
        canvas = self._ground(t).copy()
        for track in self.doc["tracks"]:
            if track["type"] != "visual" or track.get("hidden"):
                continue
            items = [i for i in track["items"] if not i.get("hidden") and (only is None or i["id"] in only) and i["id"] not in (without or ())]
            if self.picture:
                for it in items:
                    canvas = self._place(canvas, it, 0.0)
                continue
            for change in _changes(items, t):
                if change[0] == "both":
                    _, before, it, p = change
                    a = self._place(canvas.copy(), before, t - before["start"])
                    b = self._place(canvas.copy(), {**it, "anim_in": None}, t - it["start"])
                    canvas = effects.transition(it["transition"]["type"], a, b, p, self.unit)
                else:
                    canvas = self._place(canvas, change[1], t - change[1]["start"])
        return canvas


def see_through(c: Composer, t: float = 0.0, *, without: set[str] | None = None) -> np.ndarray:
    """The picture with nothing behind it: RGBA. Drawn once over black and once over white; where both are the same it is solid."""
    return apart_from_back(over(c, t, 0, without=without), over(c, t, 255, without=without))


def over(c: Composer, t: float, grey: int, *, without: set[str] | None = None) -> np.ndarray:
    """The picture on one even background."""
    flat = c._flat
    try:
        c._flat = np.full((c.H, c.W, 3), grey, np.uint8)
        return c.frame(t, without=without)
    finally:
        c._flat = flat


def apart_from_back(dark: np.ndarray, light: np.ndarray) -> np.ndarray:
    """RGBA out of the same picture over black and over white."""
    gone = cv2.subtract(light, dark)
    if int(gone.max()) <= 2:
        return cv2.merge([*cv2.split(dark), np.full(dark.shape[:2], 255, np.uint8)])
    alpha = 255 - cv2.transform(gone, np.full((1, 3), 1 / 3, np.float32))
    rgb = cv2.divide(dark, cv2.merge([alpha] * 3), scale=255)
    rgb[alpha == 0] = 0
    return cv2.merge([*cv2.split(rgb), alpha])


def _changes(items: list[dict[str, Any]], t: float) -> list[tuple]:
    """What a track shows at ``t``: single items, or two of them while one turns into the other (half before the cut, half after)."""
    out: list[tuple] = []
    used: set[str] = set()
    for n, it in enumerate(items):
        tr = it.get("transition")
        if not tr or not n:
            continue
        before = items[n - 1]
        if abs(before["start"] + before["duration"] - it["start"]) > 0.08:
            continue
        d = min(tr["duration"], before["duration"], it["duration"])
        if it["start"] - d / 2 <= t < it["start"] + d / 2:
            out.append(("both", before, it, (t - it["start"]) / d + 0.5))
            used |= {before["id"], it["id"]}
    out += [("one", i) for i in items if i["id"] not in used and i["start"] - 1e-6 <= t < i["start"] + i["duration"] - 1e-6]
    return out


def between(a: np.ndarray, b: np.ndarray, p: float) -> np.ndarray:
    """A new picture between two (smooth slow motion): every point is moved along its path instead of fading over."""
    k = min(1.0, 360 / max(a.shape[:2]))
    ga, gb = (cv2.cvtColor(cv2.resize(x, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY) for x in (a, b))
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
    there, back = dis.calc(ga, gb, None), dis.calc(gb, ga, None)
    h, w = a.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    fa, fb = (cv2.resize(f, (w, h)) / k for f in (there, back))
    one = cv2.remap(a, x - fa[..., 0] * p, y - fa[..., 1] * p, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    two = cv2.remap(b, x - fb[..., 0] * (1 - p), y - fb[..., 1] * (1 - p), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return cv2.addWeighted(one, 1 - p, two, p, 0)
