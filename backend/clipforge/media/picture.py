"""What the picture of a clip is (0.8.3), so the edit fits it and not only the words.

The analysis already looks at the video twice a second (faces, movement, brightness). ``read`` turns the
seconds a clip keeps into one of:

``speaker``  someone is on screen most of the time: the usual edit;
``scenery``  pictures that change by themselves (a documentary, a tour, a game): they are the show, so little
             is drawn over them;
``still``    nobody in view and nothing moves (a slide, a dark stage, a logo): the picture gives the viewer
             nothing, so animated scenes carry the clip;
``screen``   a screen recording or slides with something to read: the camera goes to where things happen
             (media/screen_focus.py), and only the clearest thoughts get a scene;
``mixed``    a bit of everything.
"""

from __future__ import annotations

import itertools
from dataclasses import asdict, dataclass

#: ``motion`` in the analysis is the mean change between two looks, of 255.
MOVING, QUIET = 6.0, 3.0
#: Letters and windows make many hard edges (a slide about 2,000, a dark hall about 50).
DETAILED = 500.0


@dataclass
class Picture:
    kind: str = "speaker"
    face_share: float = 0.0     # of the looks, how many had a face big enough to matter
    motion: float = 0.0         # the middle one of the changes between looks
    brightness: float = 0.0
    cuts_per_min: float = 0.0   # of the source itself
    pair_share: float = 0.0     # 0.8.5: of the looks, how many showed two people or more (a call, an interview)

    def to_dict(self) -> dict:
        return {k: round(v, 3) if isinstance(v, float) else v for k, v in asdict(self).items()}


def _middle(values: list[float]) -> float:
    values = sorted(values)
    return values[len(values) // 2] if values else 0.0


def _frozen(looks: list[dict]) -> bool:
    """A "face" that never moves by a hair is not somebody talking: a shape on a screen, a photo on a slide.
    (People move 1-4 % of the picture between two looks, also when they sit still.)"""
    at = [max(v["faces"], key=lambda f: f.get("area", 0)) for v in looks if v.get("faces")]
    steps = [abs(a.get("cx", 0) - b.get("cx", 0)) + abs(a.get("cy", 0) - b.get("cy", 0)) for a, b in itertools.pairwise(at)]
    return len(steps) >= 5 and _middle(steps) < 0.002


def _two(faces: list[dict]) -> bool:
    """Two people of about the same size beside or above each other (a badge or a poster is much smaller,
    and four or more "faces" at once are mostly folds and cables taken for faces, or a crowd)."""
    sizes = sorted((f.get("area", 0) for f in faces), reverse=True)
    return 2 <= len([a for a in sizes if a >= 0.004]) <= 3 and sizes[1] >= max(0.004, sizes[0] * 0.3)


def read(visual: list[dict] | None, keep: list[tuple[float, float]], scene_cuts: list[float] | None = None) -> Picture | None:
    """None when the video was not looked at (then the edit is made as before)."""
    looks = [v for v in visual or [] if isinstance(v, dict) and any(a <= v.get("t", -1) <= b for a, b in keep)]
    seconds = sum(b - a for a, b in keep)
    if len(looks) < 6 or seconds < 3:
        return None
    # a face that is found once in a while on a slide or a wall is a mistake: it has to be there a third of the time
    faces = sum(any(f.get("area", 0) >= 0.004 for f in v.get("faces") or []) for v in looks) / len(looks)
    motion = _middle([float(v.get("motion") or 0.0) for v in looks])
    if faces and motion < 1.0 and _frozen(looks):
        faces = 0.0
    cuts = sum(any(a < c < b for a, b in keep) for c in scene_cuts or []) / seconds * 60
    if faces >= 0.55:
        kind = "speaker"
    elif faces < 0.35 and cuts < 2 and motion < QUIET:
        kind = "screen" if _middle([float(v.get("sharpness") or 0.0) for v in looks]) >= DETAILED else "still"
    elif faces < 0.35 and (cuts >= 6 or motion >= MOVING):
        kind = "scenery"
    else:
        kind = "mixed"
    pairs = sum(_two(v.get("faces") or []) for v in looks) / len(looks) if faces else 0.0
    return Picture(kind, faces, motion, _middle([float(v.get("brightness") or 0.0) for v in looks]), cuts, pairs)
