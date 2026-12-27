"""0.10.0: whose voice is it? A small network looks at each mouth and listens at the same time.

Mouths alone are fooled by laughing, chewing and "mm-hm". In a talk between a man and a woman (the pitch of the voice says who speaks)
the mouths alone were right in 94 % of the half seconds, this in 99 %. The network is LR-ASD (Liao et al., 2025, MIT licence, weights
learned on AVA-ActiveSpeaker), 3 MB, written out as ONNX; it runs on any processor, about a fifth of real time for two people."""

from __future__ import annotations

import functools
import logging
import subprocess
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

FPS = 25.0
RATE = 16000
SIDE = 112
MODEL = Path(__file__).resolve().parent.parent / "assets" / "speech" / "who_talks.onnx"
#: seconds looked at in one go
CHUNK_S = 12.0


@functools.lru_cache(maxsize=1)
def _session():
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.log_severity_level = 3
    return onnxruntime.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])


@functools.lru_cache(maxsize=1)
def _tables() -> tuple[np.ndarray, np.ndarray]:
    """26 mel filters over 257 bins, and the cosine table with its lifter."""
    points = 700 * (10 ** (np.linspace(0, 2595 * np.log10(1 + RATE / 2 / 700), 28) / 2595) - 1)
    at = np.floor(513 * points / RATE).astype(int)
    bank = np.zeros((26, 257))
    for k in range(26):
        a, b, c = at[k], at[k + 1], at[k + 2]
        bank[k, a:b] = (np.arange(a, b) - a) / (b - a)
        bank[k, b:c] = (c - np.arange(b, c)) / (c - b)
    q, m = np.arange(13)[:, None], np.arange(26)[None]
    cosine = np.cos(np.pi * q * (2 * m + 1) / 52) * np.sqrt(2 / 26)
    cosine[0] *= np.sqrt(0.5)
    return bank, cosine * (1 + 11 * np.sin(np.pi * q / 22))


def sound_marks(sound: np.ndarray, steps: int) -> np.ndarray:
    """13 cepstral numbers every 10 ms (25 ms windows), as the network learned them."""
    bank, cosine = _tables()
    sound = np.append(sound[:1], sound[1:] - 0.97 * sound[:-1])
    sound = np.pad(sound, (0, max(0, (steps - 1) * 160 + 400 - len(sound))))
    frames = np.lib.stride_tricks.sliding_window_view(sound, 400)[::160][:steps]
    power = np.abs(np.fft.rfft(frames, 512)) ** 2 / 512
    out = np.log(np.maximum(power @ bank.T, 1e-12)) @ cosine.T
    out[:, 0] = np.log(np.maximum(power.sum(1), 1e-12))
    return out.astype(np.float32)


def voice(video: Path, start: float, end: float) -> np.ndarray | None:
    """The sound as 16 kHz mono; None when there is none."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(video), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                         capture_output=True, timeout=300, check=False).stdout
    sound = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float64)
    return sound if len(sound) > RATE // 2 and np.abs(sound).max() > 60 else None


def face_crop(grey: np.ndarray, x: float, y: float, half: float) -> np.ndarray:
    """The square the network wants to see: the face from the forehead to under the chin."""
    import cv2

    step = 2.8 * half / SIDE
    place = np.array([[step, 0, x - 1.4 * half], [0, step, y - 1.28 * half]])
    return cv2.warpAffine(grey, place, (SIDE, SIDE), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)


def marks(faces: np.ndarray, sound: np.ndarray) -> np.ndarray:
    """``faces``: people x frames x 112 x 112 at 25 a second. How sure it is that each one is talking, per frame (above 0: yes)."""
    frames = faces.shape[1]
    heard = sound_marks(sound, frames * 4)
    out, chunk, edge = np.zeros(faces.shape[:2], np.float32), int(CHUNK_S * FPS), 12
    for a in range(0, frames, chunk):
        s, e = max(0, a - edge), min(frames, a + chunk + edge)  # a little more on both sides, so no seam
        got = _session().run(None, {"faces": faces[:, s:e].astype(np.float32), "sound": heard[None, s * 4:e * 4]})[0]
        out[:, a:a + chunk] = got[:, a - s:a - s + chunk]
    return out
