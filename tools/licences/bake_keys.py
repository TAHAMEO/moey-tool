#!/usr/bin/env python3
"""Writes the seller's public keys into a copy that is about to be packed (installer/windows/build.sh):

    bake_keys.py public-keys.json <payload>/backend/clipforge/licensing/keys.py
"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

SIZES = {"ed25519": ("ED25519_PUBLIC", 32), "ml_dsa_65": ("ML_DSA_65_PUBLIC", 1952)}


def main(source: str, target: str) -> int:
    public = json.loads(Path(source).read_text(encoding="utf-8"))
    if set(public) != set(SIZES):
        raise SystemExit(f"{source} isn't the public-keys.json of the licence desk")
    lines = ['"""The seller\'s public licence keys (written by tools/licences/bake_keys.py)."""', ""]
    for name, (constant, size) in SIZES.items():
        if len(base64.b64decode(public[name], validate=True)) != size:
            raise SystemExit(f"{source}: the {name} key doesn't have {size} bytes")
        lines.append(f'{constant} = "{public[name]}"')
    if not Path(target).is_file():
        raise SystemExit(f"{target} doesn't exist: is this a packed copy of CLIPFORGE?")
    Path(target).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:3]))
