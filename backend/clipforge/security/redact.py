"""What an error may show (0.8): never a traceback, never a folder.

Job failures keep their full detail in the log files (the error report reads them); what the API
sends — a job's error, its log lines, an error response — is the message alone, with every file path
cut down to the file's name ("…/sources/12/asr.wav" → "asr.wav"), so the layout of the disk, the
user name in it and the program's own files are not shown in the app or passed on from it.
"""

from __future__ import annotations

import re
from typing import Any

#: The parts of a job's error the app may show; everything else (a traceback, a tool's raw output)
#: stays in the database and the logs.
PUBLIC_ERROR_KEYS = ("message", "code", "state")

_TRACEBACK = re.compile(r"Traceback \(most recent call last\):.*?(?=\n\S|\Z)", re.DOTALL)
_FRAME = re.compile(r'\s*File "[^"]+", line \d+[^\n]*')
# Windows (C:\…, \\server\share\…) and POSIX (/home/…) absolute paths, up to a space, quote or bracket.
# Folder names may hold spaces ("Program Files", "John Smith"); a colon or semicolon ends the path.
_WINDOWS_PATH = re.compile(r"(?<![\w/])(?:[A-Za-z]:\\|\\\\[^\\\s]+\\)(?:[^\\\n\"'<>|:;*?]*\\)*"
                           r"[^\\\s\"'<>|:;*?()\[\]{}]*")
_POSIX_PATH = re.compile(r"(?<![\w:/.~-])/(?:[^/\s\"'<>|()\[\]{}:]+/)+[^/\s\"'<>|()\[\]{},;:]*")


def _name(match: re.Match[str]) -> str:
    text = match.group(0).rstrip(".,;:")
    tail = match.group(0)[len(text):]
    name = re.split(r"[\\/]", text.rstrip("\\/"))[-1]
    return (name or "…") + tail


def scrub(text: str | None) -> str:
    """``text`` without tracebacks and with every absolute path cut down to its file name."""
    if not text:
        return text or ""
    text = _TRACEBACK.sub("", str(text))
    text = _FRAME.sub("", text)
    text = _WINDOWS_PATH.sub(_name, text)
    text = _POSIX_PATH.sub(_name, text)
    return text.strip()


def public_error(error: dict[str, Any] | None) -> dict[str, Any] | None:
    """A job's error as the app may show it: the message (scrubbed), its code and access state."""
    if not error:
        return None
    shown = {key: error[key] for key in PUBLIC_ERROR_KEYS if key in error}
    if isinstance(shown.get("message"), str):
        shown["message"] = scrub(shown["message"])
    return shown
