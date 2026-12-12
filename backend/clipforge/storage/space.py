"""Free disk space before heavy work (0.8).

A project needs about 2.5 times its source video on disk: the source itself, the edit copy (none when
the original is used as it is), the analysis proxy and speech audio, and the rendered Shorts with
their covers. Work that cannot fit stops at once with a clear message — before a download, before
preparing, and when an upload starts — instead of failing halfway through with a full disk.
Messages name no folder (error text never carries paths).
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from ..config import get_settings

log = logging.getLogger(__name__)

#: Disk a project takes, in multiples of its source.
FACTOR = 2.5
#: Kept free on top, for the database, the system and other programs.
MARGIN_BYTES = 512 * 1024 * 1024


class NotEnoughSpace(RuntimeError):
    def __init__(self, message: str, *, needed: int, free: int):
        super().__init__(message)
        self.needed = needed
        self.free = free


def _gb(n: float) -> str:
    return f"{n / 1024 ** 3:.1f} GB"


def _drive(path: Path) -> tuple[int | None, int | None]:
    """(drive id, free bytes) for the drive holding ``path`` (its nearest existing folder)."""
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        return probe.stat().st_dev, shutil.disk_usage(probe).free
    except OSError as exc:
        log.debug("Free space unknown for %s: %s", probe, exc)
        return None, None


def free_bytes(path: Path) -> int | None:
    """Free bytes on the drive holding ``path``; None when unknown."""
    return _drive(path)[1]


def _places() -> list[Path]:
    settings = get_settings()
    media = settings.data_dir / "cache" / "s3" if settings.storage_backend == "s3" else settings.media_dir
    return [media, settings.work_dir]


def needed_bytes(source_bytes: int, *, stored: bool = False) -> int:
    """Free space a project of this source needs (``stored``: the source already is on this drive)."""
    return int(source_bytes * (FACTOR - (1.0 if stored else 0.0))) + MARGIN_BYTES


def problem(source_bytes: int, *, stored: bool = False) -> NotEnoughSpace | None:
    """Why a source this big can't be worked on here (None: it fits, or the size or space is unknown)."""
    if source_bytes <= 0:
        return None
    need = needed_bytes(source_bytes, stored=stored)
    seen: set[int] = set()
    for place in _places():
        drive, free = _drive(place)
        if drive is None or free is None or drive in seen:
            continue  # unknown, or a drive already checked (media and work folders usually share one)
        seen.add(drive)
        if free < need:
            return NotEnoughSpace(
                f"Not enough free disk space: this video needs about {_gb(need)} free on the drive CLIPFORGE "
                f"keeps its videos on, and {_gb(free)} is free. Free up some space (removing old projects in "
                f"My Videos helps), then start it again.", needed=need, free=free)
    return None


def check(source_bytes: int, *, stored: bool = False) -> None:
    """Raise :class:`NotEnoughSpace` when a source this big can't be worked on here."""
    found = problem(source_bytes, stored=stored)
    if found is not None:
        raise found
