"""Give memory back to the computer when a piece of work is done."""

from __future__ import annotations

import ctypes
import gc
import sys


def give_back() -> None:
    """0.9.0: Linux keeps what a job has freed for the next one: a worker held 3 GB after a morning of videos."""
    gc.collect()
    if sys.platform.startswith("linux"):
        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except (OSError, AttributeError):
            pass  # another C library
