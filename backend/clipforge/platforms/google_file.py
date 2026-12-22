"""Finds the sign-in file Google Cloud downloads ("client_secret_….json") in this computer's Downloads folder
(0.8.1), so nothing has to be copied. Windows app only, only while the set-up window is open, only files newer
than that, and nothing is used before the owner says yes."""

from __future__ import annotations

import os
from pathlib import Path

from . import apps

MAX_BYTES = 20_000
DOWNLOADS_ID = "{374DE290-123F-4565-9164-39C4925E467B}"


def downloads() -> Path | None:
    folder = None
    try:
        import winreg  # Windows only: the folder may have been moved to another drive

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            folder = Path(os.path.expandvars(str(winreg.QueryValueEx(key, DOWNLOADS_ID)[0])))
    except (ImportError, OSError):
        pass
    folder = folder if folder is not None and folder.is_dir() else Path.home() / "Downloads"
    return folder if folder.is_dir() else None


def look(since: float) -> dict | None:
    """The newest Google sign-in file saved after ``since`` (seconds since 1970)."""
    folder = downloads()
    if folder is None:
        return None
    files = []
    try:
        for path in folder.glob("*.json"):
            info = path.stat()
            if path.is_file() and info.st_size <= MAX_BYTES and info.st_mtime >= since - 2:
                files.append((info.st_mtime, path))
    except OSError:
        return None
    for _at, path in sorted(files, reverse=True)[:20]:
        try:
            client = apps.read_google_file(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        return {"name": path.name, "kind": client["kind"], "project": client["client_id"].split("-")[0]}
    return None


def read(name: str) -> str:
    folder = downloads()
    path = folder / name if folder is not None else None
    if path is None or Path(name).name != name or path.suffix.lower() != ".json" or not path.is_file() \
            or path.stat().st_size > MAX_BYTES:
        raise ValueError("That file is no longer in Downloads. Choose it yourself, or download it again.")
    return path.read_text(encoding="utf-8")
