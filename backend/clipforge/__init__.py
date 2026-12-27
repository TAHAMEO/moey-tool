"""CLIPFORGE AI backend."""

import os

from .winconsole import hide_console_windows

# On Windows, programs started by CLIPFORGE (FFmpeg, yt-dlp helpers…) never open console windows.
hide_console_windows()
# The library that runs the voices and the ears (onnxruntime) reports its use to Microsoft unless it is told not to. Nothing leaves this PC.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
