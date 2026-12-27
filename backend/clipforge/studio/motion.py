"""Movement in a video (0.10.0): hold a shaky picture still, and follow a thing so that words or a sticker stay on it."""

from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np

log = logging.getLogger(__name__)
_FPS = 60.0  # a hand shakes quickly: every frame is looked at


def _look(path: Path, start: float, end: float, width: int, fps: float):
    """Small grey frames with their times."""
    from ..media import ffmpeg_tools

    info = ffmpeg_tools.probe(path)
    if not info.width or not info.height:
        return
    w, h = min(width, info.width) // 2 * 2, round(min(width, info.width) * info.height / info.width / 2) * 2
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{max(0, start):.3f}", "-t", f"{max(0.1, end - start):.3f}", "-i", str(path), "-an", "-vf", f"fps={fps},scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        n = 0
        while p.stdout and len(raw := p.stdout.read(w * h)) == w * h:
            yield start + n / fps, np.frombuffer(raw, np.uint8).reshape(h, w)
            n += 1
    finally:
        p.kill()
        if p.stdout:
            p.stdout.close()
        p.wait()


def camera_path(path: Path, start: float, end: float, cache: Path | None = None) -> dict[str, Any]:
    """How the camera moved: for every look the correction (dx, dy as shares of the picture, turn) that makes it calm."""
    key = hashlib.sha256(f"2|{path}|{path.stat().st_size}|{start:.2f}|{end:.2f}".encode()).hexdigest()[:24]
    kept = cache / f"steady-{key}.json" if cache else None
    if kept and kept.exists():
        return json.loads(kept.read_text())
    from ..media import ffmpeg_tools

    fps = min(_FPS, float(ffmpeg_tools.probe(path).fps or 30))
    steps, times, last = [], [], None
    for t, g in _look(path, start, end, 480, fps):
        dx = dy = da = 0.0
        if last is not None:
            pts = cv2.goodFeaturesToTrack(last, 160, 0.01, 12)
            if pts is not None and len(pts) >= 12:
                new, ok, _ = cv2.calcOpticalFlowPyrLK(last, g, pts, None)
                good = ok.ravel() == 1
                if good.sum() >= 10 and (m := cv2.estimateAffinePartial2D(pts[good], new[good], ransacReprojThreshold=2.0)[0]) is not None:
                    da = float(np.arctan2(m[1, 0], m[0, 0]))
                    mid = m @ np.array([g.shape[1] / 2, g.shape[0] / 2, 1.0])
                    dx, dy = float(mid[0] / g.shape[1] - 0.5), float(mid[1] / g.shape[0] - 0.5)
                    if abs(dx) > 0.25 or abs(dy) > 0.25 or abs(da) > 0.35:  # a cut, not a movement
                        dx = dy = da = 0.0
        steps.append((dx, dy, da))
        times.append(round(t, 4))
        last = g
    way = np.cumsum(np.array(steps or [(0, 0, 0)], np.float64), axis=0)
    r = max(1, int(fps * 0.9))
    kernel = np.exp(-0.5 * (np.arange(-r, r + 1) / (r / 2.2)) ** 2)
    kernel /= kernel.sum()
    calm = np.stack([np.convolve(np.pad(way[:, i], r, mode="edge"), kernel, mode="valid") for i in range(3)], 1)
    out = {"t": times or [start], "fix": np.round(calm - way, 5).tolist()}
    if kept:
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps(out))
    return out


def steady(sources: Any, it: dict[str, Any], im: np.ndarray, at: float) -> np.ndarray:
    from . import document

    store = sources.__dict__.setdefault("_steady", {})
    if it["id"] not in store:
        a, b = it["in"], it["in"] + document.played(it, it["duration"])
        store[it["id"]] = camera_path(sources.path(it["asset"]), max(0.0, a - 0.5), b + 0.5, sources.cache)
    plan, k = store[it["id"]], it["stabilise"] / 100
    fix = np.array(plan["fix"])
    dx, dy, da = (float(np.interp(at, plan["t"], fix[:, i])) * k for i in range(3))
    room = 1 + 0.12 * k  # a little closer, so the edges don't show
    limit = (room - 1) / 2
    dx, dy = max(-limit, min(limit, dx)), max(-limit, min(limit, dy))
    h, w = im.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), -np.degrees(da), room)
    m[:, 2] += (dx * w, dy * h)
    return cv2.warpAffine(im, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def follow(path: Path, start: float, end: float, box: tuple[float, float, float, float], *, fps: float = 15.0) -> list[dict[str, float]]:
    """Follow what is in ``box`` (x, y, w, h as shares) from ``start``: [{t, x, y, scale}] with the middle of the thing. It stops where it is lost."""
    out: list[dict[str, float]] = []
    last = pts = first = None
    x, y, w, h = box
    cx, cy, size, home = x + w / 2, y + h / 2, 1.0, None
    for t, g in _look(path, start, end, 640, fps):
        H, W = g.shape
        if last is None:
            home = g[max(0, int(y * H)):int((y + h) * H), max(0, int(x * W)):int((x + w) * W)].copy()
            if home.size < 64:
                return []
        else:
            if pts is None or len(pts) < 8:
                m = np.zeros_like(last)
                bw, bh = w * size * W, h * size * H
                cv2.rectangle(m, (int(cx * W - bw / 2), int(cy * H - bh / 2)), (int(cx * W + bw / 2), int(cy * H + bh / 2)), 255, -1)
                pts = cv2.goodFeaturesToTrack(last, 80, 0.005, 4, mask=m)
            if pts is None or len(pts) < 3:
                break
            new, ok, _ = cv2.calcOpticalFlowPyrLK(last, g, pts, None, winSize=(25, 25), maxLevel=4)
            back, ok2, _ = cv2.calcOpticalFlowPyrLK(g, last, new, None, winSize=(25, 25), maxLevel=4)
            good = (ok.ravel() == 1) & (ok2.ravel() == 1) & (np.linalg.norm((back - pts).reshape(-1, 2), axis=1) < 1.5)
            if good.sum() < 3:
                break
            a, b = pts[good].reshape(-1, 2), new[good].reshape(-1, 2)
            move = np.median(b - a, axis=0)
            keep = np.linalg.norm(b - a - move, axis=1) < 4
            if keep.sum() >= 4:
                da, db = (np.linalg.norm(p[keep] - p[keep].mean(0), axis=1).mean() for p in (a, b))
                size *= float(np.clip(db / max(da, 1e-3), 0.95, 1.05))
            cx, cy = cx + float(move[0]) / W, cy + float(move[1]) / H
            pts = b[keep].reshape(-1, 1, 2) if keep.sum() >= 3 else b.reshape(-1, 1, 2)
            if not (-0.05 < cx < 1.05 and -0.05 < cy < 1.05):
                break
            # small slips add up: look for the thing itself near where it should be
            first = first or 0
            first += 1
            if first % 5 == 0 and home is not None:
                th, tw = max(8, round(home.shape[0] * size)), max(8, round(home.shape[1] * size))
                x0, y0 = int(cx * W - tw * 0.75), int(cy * H - th * 0.75)
                field = g[max(0, y0):y0 + int(th * 1.5), max(0, x0):x0 + int(tw * 1.5)]
                if field.shape[0] > th and field.shape[1] > tw:
                    _, best, _, where = cv2.minMaxLoc(cv2.matchTemplate(field, cv2.resize(home, (tw, th)), cv2.TM_CCOEFF_NORMED))
                    if best > 0.75:
                        cx, cy = (max(0, x0) + where[0] + tw / 2) / W, (max(0, y0) + where[1] + th / 2) / H
        out.append({"t": round(t, 3), "x": round(cx, 5), "y": round(cy, 5), "scale": round(size, 4)})
        last = g
    return out
