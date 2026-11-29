"""CLIPFORGE AI backend."""

from .winconsole import hide_console_windows

# On Windows, programs started by CLIPFORGE (FFmpeg, yt-dlp helpers…) never open console windows.
hide_console_windows()
