"""This PC, measured once: memory, processor and free disk, and how CLIPFORGE fits itself to them (0.7.60).

The same release runs on an 8 GB laptop and a 64 GB workstation. Instead of one fixed set of numbers,
the work is sized from what this computer has, so a small PC does not run out of memory or stutter and
a big one is not left idle. Quality never changes with the tier: the same encoder settings, models and
resolution are used everywhere; only *how much runs at once* changes.

========  ===============================  ==========================================================
Tier      This PC                          What changes
========  ===============================  ==========================================================
light     under 7.5 GB memory or 2 cores   one thing at a time, FFmpeg on at most 4 threads, fewer
                                           cut inputs per encode, the speech model on fewer threads
standard  under 15 GB or under 8 threads    as before
strong    15 GB+ and 8+ threads            two Shorts rendered side by side, speech on every core
studio    31 GB+ and 16+ threads           three Shorts side by side
========  ===============================  ==========================================================

Before a heavy step the free memory is checked again (:func:`wait_for_memory`): if other programs
have taken it, the step waits a little for it to come back instead of failing half-way, and a step
that needs disk space checks that first (:func:`check_disk`) and says what to free.
"""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

GB = 1024 ** 3


class NotEnoughDisk(RuntimeError):
    """A step needs more free disk space than the drive has."""


@dataclass(frozen=True)
class Machine:
    ram_gb: float
    cores: int              # logical processors
    physical_cores: int
    tier: str               # light / standard / strong / studio
    #: what the tier decides
    ffmpeg_threads: int     # 0 = FFmpeg's own choice
    speech_threads: int
    render_lanes: int       # Shorts rendered at the same time
    piece_input_limit: int  # most cut inputs in one encode (each opens a decoder)
    piece_group: int        # 0.9.0: shots whose pictures are made together (memory: about 70 MB each)
    face_samples: int       # most frames looked at when finding faces in a clip

    def to_dict(self) -> dict:
        return asdict(self)

    def summary(self) -> str:
        return (f"{self.ram_gb:.0f} GB memory, {self.cores} processor threads ({self.physical_cores} cores): "
                f"{self.tier} profile — {self.render_lanes} Short(s) at a time, speech on {self.speech_threads} threads")


def total_memory_gb() -> float:
    """Installed memory in GB (0 when it cannot be read)."""
    try:
        if sys.platform == "win32":
            class _Status(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = _Status()
            status.dwLength = ctypes.sizeof(_Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))  # type: ignore[attr-defined]
            return status.ullTotalPhys / GB
        if sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5, check=False).stdout
            return int(out.strip()) / GB
        return _meminfo("MemTotal") / GB
    except Exception:  # noqa: BLE001 - unknown memory means "standard"
        return 0.0


def free_memory_gb() -> float | None:
    """Memory available to new work right now, in GB (None when it cannot be read)."""
    try:
        if sys.platform == "win32":
            class _Status(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = _Status()
            status.dwLength = ctypes.sizeof(_Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))  # type: ignore[attr-defined]
            return status.ullAvailPhys / GB
        if sys.platform == "darwin":
            return None
        return _meminfo("MemAvailable") / GB
    except Exception:  # noqa: BLE001
        return None


def _meminfo(key: str) -> float:
    with open("/proc/meminfo", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith(key + ":"):
                return float(line.split()[1]) * 1024
    return 0.0


def physical_cores(logical: int) -> int:
    """Real cores (hyper-threads not counted); an estimate when the system does not say."""
    try:
        if sys.platform.startswith("linux"):
            seen = set()
            phys = core = None
            with open("/proc/cpuinfo", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("physical id"):
                        phys = line.split(":")[1].strip()
                    elif line.startswith("core id"):
                        core = line.split(":")[1].strip()
                    elif not line.strip() and core is not None:
                        seen.add((phys, core))
                        phys = core = None
            if core is not None:
                seen.add((phys, core))
            if seen:
                return len(seen)
        elif sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "hw.physicalcpu"], capture_output=True, text=True, timeout=5, check=False).stdout
            return max(1, int(out.strip()))
    except Exception as exc:  # noqa: BLE001
        log.debug("Core count not read (%s); estimated", exc)
    # Windows and anything else: desktop processors with 8+ threads almost always run two per core
    return max(1, logical // 2) if logical >= 8 else logical


def classify(ram_gb: float, cores: int, physical: int | None = None) -> Machine:
    """The tier and its decisions for a PC with this much memory and this many processor threads."""
    physical = physical or cores
    if ram_gb and ram_gb < 7.5 or cores <= 2:
        tier = "light"
    elif not ram_gb or ram_gb < 15 or cores < 8:
        tier = "standard"
    elif ram_gb < 31 or cores < 16:
        tier = "strong"
    else:
        tier = "studio"
    return Machine(
        ram_gb=round(ram_gb, 1), cores=cores, physical_cores=physical, tier=tier,
        ffmpeg_threads=min(cores, 4) if tier == "light" else 0,
        speech_threads=max(1, min(physical if tier != "light" else max(1, physical - 1), 16)),
        render_lanes={"light": 1, "standard": 1, "strong": 2, "studio": 3}[tier],
        piece_input_limit={"light": 60, "standard": 150, "strong": 150, "studio": 150}[tier],
        piece_group={"light": 12, "standard": 20, "strong": 28, "studio": 40}[tier],
        face_samples={"light": 45, "standard": 90, "strong": 90, "studio": 120}[tier],
    )


@lru_cache(maxsize=1)
def profile() -> Machine:
    """This PC's profile (measured once per start). ``CLIPFORGE_MACHINE_TIER`` forces a tier (tests)."""
    cores = os.cpu_count() or 4
    machine = classify(total_memory_gb(), cores, physical_cores(cores))
    forced = os.environ.get("CLIPFORGE_MACHINE_TIER")
    if forced in ("light", "standard", "strong", "studio"):
        ram = {"light": 6.0, "standard": 12.0, "strong": 16.0, "studio": 32.0}[forced]
        threads = {"light": 2, "standard": 4, "strong": 8, "studio": 16}[forced]
        machine = classify(ram, max(cores, threads) if forced != "light" else 2, None)
    log.info("This PC: %s", machine.summary())
    return machine


#: Memory a render or a speech pass wants free before it starts (GB). Below it the step waits a
#: little for other programs (or another render) to release memory instead of failing half-way.
MEMORY_FOR_RENDER_GB = 1.5


def wait_for_memory(need_gb: float = MEMORY_FOR_RENDER_GB, *, timeout_s: float = 90.0, cancelled=None) -> bool:
    """Wait (up to ``timeout_s``) until ``need_gb`` of memory is free. True when it is (or cannot be told)."""
    deadline = time.monotonic() + timeout_s
    while True:
        free = free_memory_gb()
        if free is None or free >= need_gb:
            return True
        if time.monotonic() >= deadline or (cancelled is not None and cancelled()):
            log.warning("Only %.1f GB of memory free (wanted %.1f GB); going ahead", free, need_gb)
            return False
        time.sleep(3.0)


def free_disk_gb(path: Path) -> float | None:
    probe = Path(path)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return shutil.disk_usage(probe).free / GB
    except OSError:
        return None


def check_disk(path: Path, need_gb: float, *, what: str) -> None:
    """Raise :class:`NotEnoughDisk` with a plain message when ``path``'s drive has less than ``need_gb`` free."""
    free = free_disk_gb(path)
    if free is not None and free < need_gb:
        drive = Path(path).anchor or str(path)
        raise NotEnoughDisk(f"Not enough free disk space for {what}: {free:.1f} GB free on {drive}, about "
                            f"{need_gb:.1f} GB needed. Free some space or choose another drive in Settings, Storage, and press Try again.")


def reset_for_tests() -> None:
    profile.cache_clear()
