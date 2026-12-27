"""The thumbnail made by itself (0.10.0): the best moment of a clip, a headline out of its own words, and a design that suits both.
It gives back a project like one made by hand, so everything can still be changed."""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..media import sense, thumbnails
from ..media import textutils as tu
from . import templates

log = logging.getLogger(__name__)


@dataclass
class Moment:
    t: float
    score: float
    face: tuple[float, float, float, float] | None
    faces: int
    look: str  # what is good about it, in plain words


def _landmarker():
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions

    from ..media import models

    return FaceLandmarker.create_from_options(FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(models.ensure("face_landmarker"))), num_faces=4, output_face_blendshapes=True,
                                                                    min_face_detection_confidence=0.4, min_face_presence_confidence=0.4))


def _face(landmarker, mp, im: np.ndarray) -> tuple[list[tuple[float, float, float, float]], float, float, str]:
    """(faces, the largest first; how open the eyes are 0-1; how much the face says 0-1; what it says)"""
    got = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(im)))
    boxes = []
    for n, marks in enumerate(got.face_landmarks):
        xs, ys = [p.x for p in marks], [p.y for p in marks]
        h = max(ys) - min(ys)
        boxes.append(((min(xs), max(0.0, min(ys) - 0.22 * h), max(xs), max(ys)), (max(xs) - min(xs)) * h, n))
    if not boxes:
        return [], 0.0, 0.0, ""
    boxes.sort(key=lambda b: -b[1])
    shapes = {s.category_name: s.score for s in got.face_blendshapes[boxes[0][2]]} if got.face_blendshapes else {}
    open_eyes = 1 - max(0.0, min(1.0, (shapes.get("eyeBlinkLeft", 0) + shapes.get("eyeBlinkRight", 0)) / 2 * 1.3))
    smile = (shapes.get("mouthSmileLeft", 0) + shapes.get("mouthSmileRight", 0)) / 2
    surprise = 0.6 * shapes.get("browInnerUp", 0) + 0.5 * shapes.get("jawOpen", 0) + 0.4 * (shapes.get("eyeWideLeft", 0) + shapes.get("eyeWideRight", 0))
    angry = (shapes.get("browDownLeft", 0) + shapes.get("browDownRight", 0)) / 2
    says = max((smile, "a smile"), (min(1.0, surprise), "a surprised face"), (angry * 0.8, "a strong look"))
    away = abs(shapes.get("eyeLookOutLeft", 0) - shapes.get("eyeLookInLeft", 0)) * 0.3
    return [b[0] for b in boxes], open_eyes, max(0.0, float(says[0]) - away), says[1] if says[0] > 0.35 else ""


def moments(video: Path, spans: Sequence[tuple[float, float]], *, most: int = 6, looks: int = 90, free_bottom: float = 0.0) -> list[Moment]:
    """The best pictures of these stretches, each different from the others. ``free_bottom``: share of the picture at the bottom that
    has captions burnt in and doesn't count."""
    from ..media import ffmpeg_tools

    total = sum(b - a for a, b in spans)
    if total <= 0:
        return []
    fps = max(0.2, min(4.0, looks / total))
    landmarker = mp = None
    try:
        import mediapipe as mp

        landmarker = _landmarker()
    except Exception as exc:  # noqa: BLE001 - without the model light and sharpness still decide
        log.warning("Faces can't be read for the thumbnail: %s", exc)
    found: list[tuple[Moment, np.ndarray]] = []
    last = None
    try:
        for a, b in spans:
            for t, im in ffmpeg_tools.sample_frames(video, fps=fps, width=640, start_s=a + min(0.15, (b - a) / 5), end_s=b):
                if free_bottom:
                    im = im[: int(im.shape[0] * (1 - free_bottom))]
                grey = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
                tiny = cv2.resize(im, (16, 16), interpolation=cv2.INTER_AREA).astype(np.float32)
                moving = 0.0 if last is None else float(np.abs(tiny - last).mean())
                last = tiny
                faces, eyes, says, what = _face(landmarker, mp, im) if landmarker is not None else ([], 0.0, 0.0, "")
                y0, y1, x0, x1 = 0, im.shape[0], 0, im.shape[1]
                if faces:
                    fx0, fy0, fx1, fy1 = faces[0]
                    y0, y1, x0, x1 = max(0, int(fy0 * im.shape[0])), max(1, int(fy1 * im.shape[0])), max(0, int(fx0 * im.shape[1])), max(1, int(fx1 * im.shape[1]))
                part = grey[y0:y1, x0:x1]
                if part.size < 100:
                    part = grey
                sharp = min(1.0, math.log10(max(1.0, cv2.Laplacian(part, cv2.CV_64F).var())) / 2.9)
                light = 1 - min(1.0, abs(float(np.median(part)) - 125) / 125)
                rich = min(1.0, float(np.std(im)) / 62)
                burnt = float((grey > 250).mean()) + float((grey < 6).mean())
                score = 0.30 * sharp + 0.12 * light + 0.10 * rich - 0.25 * max(0.0, burnt - 0.15) - 0.12 * min(1.0, moving / 40)
                if faces:
                    size = min(1.0, (faces[0][3] - faces[0][1]) / 0.42)
                    whole = 1.0 if faces[0][0] > 0.01 and faces[0][2] < 0.99 and faces[0][3] < 0.99 else 0.5
                    score += 0.22 * size * whole + 0.22 * eyes + 0.26 * says - (0.25 if eyes < 0.45 else 0)
                    why = what or ("a clear face, eyes open" if eyes > 0.6 else "a face")
                else:
                    why = "a sharp, rich picture"
                scaled = [(f[0], f[1] * im.shape[0] / (im.shape[0] / (1 - free_bottom)), f[2], f[3] * (1 - free_bottom)) for f in faces]
                found.append((Moment(round(t, 3), round(score, 4), scaled[0] if scaled else None, len(faces), why), tiny))
    finally:
        if landmarker is not None:
            landmarker.close()
    found.sort(key=lambda f: -f[0].score)
    out: list[tuple[Moment, np.ndarray]] = []
    for apart in (22.0, 9.0, 0.0):  # as different as possible first
        for one in found:
            if len(out) >= most:
                break
            if one not in out and all(np.abs(one[1] - o[1]).mean() > apart and abs(one[0].t - o[0].t) > 0.4 for o in out):
                out.append(one)
    return [m for m, _ in out]


# ------------------------------------------------------------------ the words
_JUNK = re.compile(r"[#@]\w+|https?://\S+|[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")


_FILLER = re.compile(r"\b(?:yeah|i think|kind of|sort of|you know|i mean|i guess|basically|matlab|like,)\b", re.IGNORECASE)
_STARTS = {"i", "he", "she", "we", "they", "you", "nobody", "everyone", "everybody", "why", "how", "what", "never", "stop", "don't", "this", "the", "my", "your", "his", "her"}


def _parts(text: str, most: int) -> list[str]:
    """Pieces of a line that may stand alone on a picture."""
    out = [text, *re.split(r"\s*[|:.!?–—]\s+|\s+-\s+|,\s+", text), *re.split(r"\s+(?:and|but|because|so)\s+", text)]
    words = text.split()
    if len(words) > most:  # a long sentence: from a word that can open a line to where the sentence or a thought ends
        for i, w in enumerate(words):
            if w.lower().strip(",") in _STARTS:
                for j in range(i + 4, min(len(words), i + most + 2) + 1):
                    if j == len(words) or words[j].lower() in ("and", "but", "because", "so", "in", "for", "when", "with", "at", "to") or words[j - 1].endswith(","):
                        out.append(" ".join(words[i:j]))
    return out


def headline(*texts: str, most: int = 7) -> str:
    """Few words that make people want to know more, from the clip's own title or opening line; the word that carries it gets stars."""
    best, high = "", -9.0
    for rank, text in enumerate(texts):
        text = " ".join(_JUNK.sub(" ", text or "").replace("*", "").split()).strip(" .,;:-|\"'")
        if not text:
            continue
        for part in dict.fromkeys(_parts(text, most)):
            part = thumbnails.cover_text(part).strip(" .,;:-|\"'")
            words = part.split()
            if not 1 <= len(words) <= most + 2 or len(tu.content_words(part)) < 1 and len(words) < 2:
                continue
            made = sense.line(part)
            score = 1.0 - 0.25 * rank + 0.22 * len(made.kinds) + 0.25 * bool(re.search(r"\d", part)) - 0.5 * made.leans * (len(words) < 5) - 0.07 * max(0, len(words) - 6)
            score -= 0.6 * (len(words) < 3) + 0.5 * (made.hangs >= 0.75) + 0.7 * bool(_FILLER.search(part)) + 0.7 * (re.sub(r"[^\w']", "", words[-1].lower()) in thumbnails._DANGLING)
            score += 0.2 * (part == text) + 0.02 * min(5, len(tu.content_words(part)))
            if score > high:
                best, high = part, score
    if not best:
        words = thumbnails.cover_text(" ".join(_JUNK.sub(" ", next((t for t in texts if t), "")).split())).split()[:most]
        while len(words) > 2 and re.sub(r"[^\w']", "", words[-1].lower()) in thumbnails._DANGLING:
            words.pop()
        best = " ".join(words)
    return star(best)


def star(text: str) -> str:
    """Stars around the word that carries the line."""
    if "*" in text or not text:
        return text
    words = text.split()

    def weight(i: int) -> float:
        w = re.sub(r"[^\w%$€£₹]", "", words[i].lower())
        if not w or w in tu.STOPWORDS:
            return 0.0
        strong = sum(bool(rx.search(words[i])) for rx in sense.INTEREST.values())
        return 1 + 1.6 * strong + 1.5 * bool(re.search(r"\d", w)) + 0.06 * min(10, len(w)) + 0.25 * (i / max(1, len(words) - 1))

    i = max(range(len(words)), key=weight)
    if weight(i) <= 0 or len(words) < 2:
        return text
    j = i + 1 if re.search(r"\d", words[i]) and i + 1 < len(words) and re.sub(r"\W", "", words[i + 1].lower()) not in tu.STOPWORDS else i
    words[i] = "*" + words[i]
    words[j] += "*"
    return " ".join(words)


def choose(text: str, photo: templates.Photo, *, faces: int, kinds: Sequence[str] = (), game: bool = False) -> list[str]:
    """Designs that suit these words and this picture, the best first."""
    plain, out = text.replace("*", ""), []
    kinds = [*sense.line(plain).kinds, *kinds]
    cut = photo.person > 0.10 and faces == 1 and photo.face is not None and (photo.face[3] - photo.face[1]) > 0.14
    if re.match(r"\D{0,12}\d{1,2}\s+\w+", plain) and "money" not in kinds:
        out.append("number")
    if plain.rstrip().endswith("?") or re.match(r"(?:why|how|what|who|kya|kyun|kaise)\b", plain, re.IGNORECASE):
        out.append("question" if cut else "strips")
    if game:
        out.append("neon")
    if "money" in kinds:
        out.append("money")
    if "stakes" in kinds:
        out.append("secret" if photo.face else "impact")
    if "story" in kinds:
        out.append("story")
    out += (["behind"] if cut and photo.face[1] > 0.24 else []) + (["sticker"] if cut else [])
    out += ["impact", "strips", "poster", "minimal"]
    return list(dict.fromkeys(out))


def is_game(about: str) -> bool:
    return bool(re.search(r"\b(?:game|games|gaming|gamer|gameplay|playthrough|speedrun|boss fight|esports|ps5|xbox|nintendo|steam|gta|minecraft|fortnite|valorant|pubg|bgmi|free fire|roblox|call of duty|league of legends)\b", about, re.IGNORECASE))


def accent_for(im: np.ndarray) -> str:
    """The signal colour that stands out most from this picture."""
    small = cv2.cvtColor(cv2.resize(im, (48, 48), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2HSV).reshape(-1, 3).astype(np.float32)
    strong = small[(small[:, 1] > 70) & (small[:, 2] > 60)]
    if len(strong) < 60:
        return "#FFD400"
    ang = strong[:, 0] * 2 * np.pi / 180
    main = math.degrees(math.atan2(float(np.sin(ang).mean()), float(np.cos(ang).mean()))) % 360
    options = {"#FFD400": 50, "#FF3B30": 4, "#22D3EE": 188, "#39FF14": 111, "#FF7A1A": 25}
    far = {c: min(abs(main - h), 360 - abs(main - h)) for c, h in options.items()}
    return "#FFD400" if far["#FFD400"] > 45 else max(far, key=far.get)


def person_share(im: np.ndarray, sources: Any) -> float:
    mask = sources.person(("share", id(im)), im)
    return float((mask > 0.5).mean()) if mask is not None else 0.0
