"""One version everywhere: VERSION at the repository root is the source, and every copy of it agrees."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_every_copy_of_the_version_agrees(app):
    from clipforge.services.error_report import app_version

    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+", version), version
    pyproject = tomllib.loads((ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == version
    assert f'name = "clipforge"\nversion = "{version}"' in (ROOT / "backend" / "uv.lock").read_text(encoding="utf-8")
    package = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    assert package["version"] == lock["version"] == lock["packages"][""]["version"] == version
    assert f'!define VERSION "{version}"' in (ROOT / "installer" / "windows" / "clipforge.nsi").read_text(encoding="utf-8")
    assert app_version() == version  # Settings → About and the error report
    assert app.version == version  # the API's own
