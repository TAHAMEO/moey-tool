"""Processor use for the heavy work (0.8): speech threads, a lower priority, one core left for the app.

* **Speech threads** — faster-whisper uses 4 threads unless told otherwise, whatever the PC has. With
  Settings → Clips → "Speech threads" on ``auto`` it uses the physical cores less one, but never fewer
  than those 4 (nor more than the cores it may run on): a big PC is used fully, and a small one is not
  made slower. Measured on a 4-core PC (docs/TEST_RESULTS.md, 0.8.0): 3 threads took 30% longer than
  4 for the same words, so "cores less one" alone would have slowed every 4-core PC down.
* **Priority** — the media worker runs below normal priority (Windows ``BELOW_NORMAL_PRIORITY_CLASS``,
  ``nice 10`` elsewhere). Every program it starts (FFmpeg, yt-dlp) inherits it, so clicks and typing
  in the app win over a render that is running.
* **One core for the app** — on PCs with at least 6 cores the media worker (and so FFmpeg and Whisper)
  runs on every core but the first. With fewer, a whole core is too large a share to give up; the
  lower priority keeps the app quick there.

Each is a setting (``clips.speech_threads``, ``clips.lower_priority``, ``clips.leave_one_core``); when one
cannot be applied it is logged and the work runs as before.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)


def logical_cores() -> int:
    if hasattr(os, "sched_getaffinity"):
        try:
            return max(1, len(os.sched_getaffinity(0)))
        except OSError:
            pass
    return os.cpu_count() or 1


def physical_cores() -> int:
    """Real cores (hyper-threads not counted)."""
    try:
        import psutil

        count = psutil.cpu_count(logical=False)
        if count:
            return int(count)
    except Exception as exc:  # noqa: BLE001 - psutil missing or unable to tell
        log.debug("psutil could not count the physical cores: %s", exc)
    pairs: set[tuple[str, str]] = set()
    for topology in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/topology"):
        try:
            pairs.add(((topology / "physical_package_id").read_text().strip(), (topology / "core_id").read_text().strip()))
        except OSError:
            continue
    if pairs:
        return len(pairs)
    return logical_cores()


#: faster-whisper's own thread count (``cpu_threads=0``): ``auto`` never goes below it.
WHISPER_DEFAULT_THREADS = 4
#: Fewer cores than this and none is kept free for the app (the lower priority does that job there).
LEAVE_ONE_CORE_MIN = 6


def speech_threads(choice: str | int | None) -> int:
    """Threads for faster-whisper on the processor: a number as chosen (at most the cores there are), or for
    ``auto`` the physical cores less one but at least faster-whisper's own 4 — never more than the cores
    this process may use (one may be kept for the app), and at least one."""
    usable = logical_cores()
    if isinstance(choice, int) and not isinstance(choice, bool) and choice > 0:
        return min(choice, usable)
    if isinstance(choice, str) and choice.strip().isdigit() and int(choice) > 0:
        return min(int(choice), usable)
    return max(1, min(usable, max(physical_cores() - 1, WHISPER_DEFAULT_THREADS)))


def lower_priority() -> str:
    """This process and the programs it starts run below normal priority. Returns what was done."""
    try:
        if sys.platform == "win32":
            import psutil

            psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
            return "below normal"
        current = os.nice(0)
        if current < 10:
            os.nice(10 - current)
        return "nice 10"
    except Exception as exc:  # noqa: BLE001 - not allowed here (a container, a policy): keep going as before
        log.info("Could not lower the media worker's priority: %s", exc)
        return "unchanged"


def leave_one_core(minimum: int = LEAVE_ONE_CORE_MIN) -> list[int] | None:
    """Run this process (and the programs it starts) on every core but the first, so the app keeps one.
    ``None`` when the PC has fewer than ``minimum`` cores or the system does not allow it."""
    try:
        if hasattr(os, "sched_setaffinity"):
            cpus = sorted(os.sched_getaffinity(0))
            if len(cpus) < minimum:
                return None
            keep = cpus[1:]
            os.sched_setaffinity(0, keep)
            return keep
        import psutil

        process = psutil.Process()
        cpus = sorted(process.cpu_affinity())
        if len(cpus) < minimum:
            return None
        keep = cpus[1:]
        process.cpu_affinity(keep)
        return keep
    except Exception as exc:  # noqa: BLE001 - not allowed here: keep every core
        log.info("Could not keep a core free for the app: %s", exc)
        return None


def apply_to_media_worker() -> dict:
    """Settings → Clips → priority and core choices, applied once when a media worker starts."""
    lower, leave = True, True
    try:
        from ..db.base import session_scope
        from ..services import app_settings

        with session_scope() as db:
            clips = app_settings.get_section(db, "clips")
            lower, leave = clips.lower_priority, clips.leave_one_core
    except Exception as exc:  # noqa: BLE001 - no database yet: the defaults
        log.info("Media worker: settings not readable (%s); using the defaults", exc)
    done = {"priority": lower_priority() if lower else "unchanged",
            "cores": leave_one_core() if leave else None}
    log.info("Media worker: priority %s, cores %s", done["priority"], done["cores"] or "all")
    return done
