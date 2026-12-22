"""Background change (0.8.2): the speaker is cut out and put in front of another background.

It happens on the source picture, before the crop: the new background stands still in the room while the
camera (the crop, the zooms) moves over speaker and background together, like a real set. MediaPipe's
selfie segmenter finds the person on every frame; a guided filter then pulls the edge of that small
mask onto the real edges of the picture (hair, shoulders, fingers), and the edge takes a little of the
new background's light, so nobody looks pasted on.

Left alone, with the reason in the clip's details: a clip with no clear person (a screen, a landscape),
and one where the speaker is only a small part of the picture.
"""

from __future__ import annotations

import logging
import queue
import subprocess
import threading
from pathlib import Path

import cv2
import numpy as np

from ..vendor.autoclip import ffmpeg as vff
from . import ffmpeg_tools

log = logging.getLogger(__name__)

DIR = Path(__file__).resolve().parents[1] / "assets" / "backgrounds"
BUILTIN = {
    "studio": "Podcast studio", "library": "Library", "office": "Bright office", "newsroom": "News studio", "brick": "Brick wall",
    "spotlight": "Dark spotlight", "gold": "Gold lights", "neon": "Neon city", "sunset": "Sunset", "space": "Space",
    "pastel": "Pastel", "paper": "Notebook", "comic": "Comic",
}
#: made from the source's own background
OWN_PICTURE = {"blur": "Your own background, strongly blurred", "grey": "Your own background in black and white"}
VIDEO = {".mp4", ".mov", ".webm", ".mkv", ".gif"}
#: The person must fill at least this much of the picture, on most sampled frames.
MIN_SHARE, MIN_FRAMES = 0.045, 0.7
#: Longer side of the segmenter's input and of the refined edge.
SEG_SIDE, EDGE_SIDE = 512, 960


class NoPerson(RuntimeError):
    """The clip has no clear person to keep."""


def valid(key: str) -> bool:
    return key in ("", "off") or key in BUILTIN or key in OWN_PICTURE or key.startswith("custom:")


def _segmenter(video_mode: bool):
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import ImageSegmenter, ImageSegmenterOptions, RunningMode

    from . import models

    return ImageSegmenter.create_from_options(ImageSegmenterOptions(
        base_options=BaseOptions(model_asset_path=str(models.ensure("selfie_segmenter"))),
        running_mode=RunningMode.VIDEO if video_mode else RunningMode.IMAGE, output_confidence_masks=True, output_category_mask=False))


def _image(rgb: np.ndarray):
    import mediapipe as mp

    return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))


def _conf(result, shape: tuple[int, int]) -> np.ndarray:
    m = np.asarray(result.confidence_masks[0].numpy_view(), np.float32) if result.confidence_masks else np.zeros(shape, np.float32)
    return np.squeeze(m).copy()


def person_share(video: Path, start: float, end: float, *, samples: int = 8) -> tuple[float, float]:
    """(share of sampled frames with a person, the person's median share of the picture there)."""
    capture = cv2.VideoCapture(str(video))
    shares = []
    try:
        with _segmenter(False) as seg:
            for t in np.linspace(start + 0.2, max(start + 0.2, end - 0.3), samples):
                capture.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000)
                ok, frame = capture.read()
                if not ok:
                    continue
                k = SEG_SIDE / max(frame.shape[:2])
                small = cv2.resize(frame, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
                shares.append(float((_conf(seg.segment(_image(small[:, :, ::-1])), small.shape[:2]) > 0.6).mean()))
    finally:
        capture.release()
    seen = [s for s in shares if s >= MIN_SHARE]
    return (len(seen) / len(shares) if shares else 0.0), float(np.median(seen)) if seen else 0.0


class _Scenery:
    """The new background, one frame at a time, always the size of the source picture."""

    def __init__(self, key: str, path: str | None, width: int, height: int, fps: float):
        self.key, self.size = key, (width, height)
        self.proc = None
        self.still = None
        self.bytes = width * height * 3
        if key in OWN_PICTURE:
            return
        file = Path(path) if key.startswith("custom:") and path else DIR / f"{key}.jpg"
        if not file.exists():
            raise FileNotFoundError(f"the background {file.name} is missing")
        cover = f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,crop={width}:{height}"
        if file.suffix.lower() in VIDEO:
            self.proc = subprocess.Popen(["ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(file), "-an", "-vf", f"fps={fps:.6f},{cover}",
                                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
            first = self.proc.stdout.read(self.bytes)
            if len(first) < self.bytes:
                raise ValueError("the background video could not be read")
            self.still = np.frombuffer(first, np.uint8).reshape(height, width, 3)
        else:
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(file), "-frames:v", "1", "-vf", cover, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                                 capture_output=True, check=True, timeout=60).stdout
            self.still = np.frombuffer(raw, np.uint8).reshape(height, width, 3)

    def frame(self, source: np.ndarray, alpha: np.ndarray) -> np.ndarray:
        if self.key == "grey":
            return cv2.cvtColor(cv2.cvtColor(source, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        if self.key == "blur":
            # blurred without the person, so no halo of them is smeared around the edge
            w, h = self.size
            sw, sh = max(2, w // 8), max(2, h // 8)
            small = cv2.resize(source, (sw, sh), interpolation=cv2.INTER_AREA).astype(np.float32)
            keep = 1 - cv2.dilate(cv2.resize(alpha, (sw, sh), interpolation=cv2.INTER_AREA), np.ones((5, 5), np.uint8))
            s = max(3.0, h / 8 / 28)
            soft = cv2.GaussianBlur(small * keep[..., None], (0, 0), s * 2)
            weight = cv2.GaussianBlur(keep, (0, 0), s * 2)[..., None]
            wide = cv2.GaussianBlur(small, (0, 0), s * 4)
            out = np.where(weight > 0.02, soft / np.maximum(weight, 0.02), wide)
            return cv2.resize(out, (w, h), interpolation=cv2.INTER_CUBIC).clip(0, 255).astype(np.uint8)
        if self.proc is not None:
            raw = self.proc.stdout.read(self.bytes)
            if len(raw) == self.bytes:
                self.still = np.frombuffer(raw, np.uint8).reshape(self.size[1], self.size[0], 3)
        return self.still

    def close(self) -> None:
        if self.proc is not None:
            self.proc.kill()
            self.proc.wait()
            self.proc.stdout.close()


def refine(frame: np.ndarray, conf: np.ndarray) -> np.ndarray:
    """The small mask on the picture's real edges: a guided filter, then a firm but soft step."""
    h, w = frame.shape[:2]
    k = min(1.0, EDGE_SIDE / max(h, w))
    size = (max(2, round(w * k)), max(2, round(h * k)))
    guide = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
    rough = cv2.resize(conf, size, interpolation=cv2.INTER_LINEAR)
    fine = cv2.ximgproc.guidedFilter(guide, rough, max(4, round(max(size) / 90)), 1e-4 * 255 * 255)
    p = np.clip((fine - 0.40) / 0.42, 0, 1)
    p = p * p * (3 - 2 * p)
    return cv2.resize(p, (w, h), interpolation=cv2.INTER_LINEAR)


def one_person(conf: np.ndarray) -> np.ndarray:
    """Leave out what is not the person: small patches away from them (burned-in letters, a lamp) and
    half-sure areas such as the back of a chair. The mask stays soft only near its sure part."""
    sure = (conf > 0.72).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(sure, connectivity=8)
    if n < 2:
        return conf
    areas = stats[1:, cv2.CC_STAT_AREA]
    keep = np.isin(labels, 1 + np.nonzero(areas >= 0.12 * areas.max())[0]).astype(np.uint8)
    reach = max(5, round(max(conf.shape) / 46)) | 1
    near = cv2.dilate(keep, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (reach, reach))).astype(np.float32)
    return conf * cv2.GaussianBlur(near, (0, 0), 1.2)


def edge_light(back: np.ndarray) -> np.ndarray:
    """The background's soft light, for the edge of the person."""
    small = cv2.resize(back, (max(2, back.shape[1] // 16), max(2, back.shape[0] // 16)), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), 3), (back.shape[1], back.shape[0]), interpolation=cv2.INTER_LINEAR)


def blend(frame: np.ndarray, back: np.ndarray, alpha: np.ndarray, light: np.ndarray | None = None) -> np.ndarray:
    """Person over background, with a little of the background's light on the edge. Only the part of the
    picture the person is in is worked on."""
    out = back.copy()
    box = cv2.boundingRect((alpha > 0.004).astype(np.uint8))
    if not box[2]:
        return out
    part = np.s_[box[1]:box[1] + box[3], box[0]:box[0] + box[2]]
    a = alpha[part].copy()
    edge = cv2.multiply(a, 1 - a, scale=0.9)
    lit = cv2.blendLinear(frame[part].copy(), (edge_light(back) if light is None else light)[part].copy(), 1 - edge, edge)
    out[part] = cv2.blendLinear(lit, back[part].copy(), a, 1 - a)
    return out


def replace(video: Path, start: float, end: float, key: str, out: Path, *, path: str | None = None, cancelled=None,
            on_progress=None) -> dict:
    """Write ``out``: the stretch [start, end] of ``video`` with the new background (its sound copied
    exactly). The first picture of ``out`` is the source's picture at ``start``."""
    seen, share = person_share(video, start, end)
    if seen < MIN_FRAMES:
        raise NoPerson("no clear person in most of this clip")
    info = ffmpeg_tools.probe(video)
    w, h, fps = int(info.width), int(info.height), float(info.fps or 30.0)
    total = max(1, round((end - start) * fps))
    out.parent.mkdir(parents=True, exist_ok=True)
    size = w * h * 3
    reader = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{start:.6f}", "-t", f"{end - start:.6f}", "-i", str(video), "-an",
                               "-vf", f"fps={fps:.6f}:start_time=0", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    scenery = writer = light = lit_by = None
    done = 0
    todo: queue.Queue = queue.Queue(maxsize=6)
    failed: list[BaseException] = []

    def read_and_cut() -> None:
        """Reading and finding the person run beside the drawing (two cores at work, not one)."""
        try:
            k = SEG_SIDE / max(w, h)
            prev, n = None, 0
            with _segmenter(True) as seg:
                while True:
                    raw = reader.stdout.read(size)
                    if len(raw) < size:
                        break
                    frame = np.frombuffer(raw, np.uint8).reshape(h, w, 3)
                    small = cv2.resize(frame, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
                    conf = _conf(seg.segment_for_video(_image(small[:, :, ::-1]), round(n * 1000 / fps)), small.shape[:2])
                    if prev is not None:
                        # steady edges: where little changed the last mask still counts; real moves pass at once
                        same = np.clip(1 - np.abs(conf - prev) * 2.5, 0, 1) * 0.55
                        conf = conf * (1 - same) + prev * same
                    prev = conf
                    todo.put((frame, conf))
                    n += 1
        except BaseException as exc:  # noqa: BLE001 - handed to the caller's thread
            failed.append(exc)
        finally:
            todo.put(None)

    thread = threading.Thread(target=read_and_cut, name="cut-out", daemon=True)
    try:
        scenery = _Scenery(key, path, w, h, fps)
        writer = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", f"{fps:.6f}", "-i", "-",
                                   "-ss", f"{start:.6f}", "-t", f"{end - start:.6f}", "-i", str(video), "-map", "0:v", "-map", "1:a?",
                                   # visually lossless and quick to read back: this copy is encoded once more
                                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "9", "-g", str(max(1, round(fps / 2))), "-bf", "0",
                                   "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(out)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        thread.start()
        while (item := todo.get()) is not None:
            if cancelled is not None and cancelled():
                raise vff.Cancelled("cancelled")
            frame, conf = item
            alpha = refine(frame, one_person(conf))
            back = scenery.frame(frame, alpha)
            if light is None or back is not lit_by:
                light, lit_by = edge_light(back), back
            writer.stdin.write(blend(frame, back, alpha, light).tobytes())
            done += 1
            if on_progress is not None and done % 15 == 0:
                on_progress(min(1.0, done / total))
        if failed:
            raise failed[0]
        writer.stdin.close()
        err = writer.stderr.read().decode("utf-8", "replace")
        if writer.wait(timeout=300) or done < 0.9 * total:
            raise RuntimeError(f"the new background could not be written ({done} of {total} frames): {err[-300:]}")
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    finally:
        reader.kill()
        while thread.is_alive():  # let the cut-out thread see the end
            try:
                todo.get_nowait()
            except queue.Empty:
                thread.join(0.05)
        reader.wait()
        reader.stdout.close()
        if writer is not None:
            if writer.poll() is None:
                writer.kill()
                writer.wait()
            writer.stderr.close()
        if scenery is not None:
            scenery.close()
    return {"background": key, "person_share": round(share, 3), "frames": done}
