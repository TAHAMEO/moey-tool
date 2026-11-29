"""No console windows on Windows.

CLIPFORGE's workers run without a console of their own (the Windows app starts them hidden). When a
process without a console starts a console program — FFmpeg, ffprobe, yt-dlp's helpers, Deno — Windows
gives that program a *new* console window, so a black window flashed up for every render step.

:func:`hide_console_windows` makes every program started through :mod:`subprocess` in this process
(by CLIPFORGE or by a library) start with ``CREATE_NO_WINDOW``, unless the caller explicitly asked for
a console (``CREATE_NEW_CONSOLE``) or a detached process. It does nothing on other systems.
"""

from __future__ import annotations

import subprocess
import sys

CREATE_NO_WINDOW = 0x08000000
_CREATE_NEW_CONSOLE = 0x00000010
_DETACHED_PROCESS = 0x00000008


def flags_for(creationflags: int) -> int:
    """The creation flags a child process gets: CREATE_NO_WINDOW added unless a console or a
    detached process was asked for (Windows ignores CREATE_NO_WINDOW with DETACHED_PROCESS)."""
    if creationflags & (_CREATE_NEW_CONSOLE | _DETACHED_PROCESS):
        return creationflags
    return creationflags | CREATE_NO_WINDOW


def hide_console_windows(*, platform: str | None = None, popen: type | None = None) -> bool:
    """Patch ``Popen`` (``subprocess.Popen`` unless another class is given, for tests) once per
    process. Returns True when the patch is active."""
    if (platform or sys.platform) != "win32":
        return False
    cls = popen or subprocess.Popen
    if getattr(cls, "_clipforge_no_window", False):
        return True
    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        # creationflags is Popen's 14th parameter: it is free to set unless 14+ arguments were
        # passed by position (never done in practice).
        if len(args) < 14:
            kwargs["creationflags"] = flags_for(int(kwargs.get("creationflags") or 0))
        original_init(self, *args, **kwargs)

    cls.__init__ = __init__
    cls._clipforge_no_window = True
    return True
