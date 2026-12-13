#!/usr/bin/env bash
# Builds the Windows installer (ClipForge-Setup-<version>.exe) with NSIS 3 — on Linux:
#   sudo apt-get install -y nsis nodejs npm     then     installer/windows/build.sh [version]
# (the version defaults to the VERSION file at the repository root).
# The payload is CLIPFORGE's backend (without its tests and the clip evaluation set, which are for
# development), the Windows scripts and docs (files tracked by git: no local .env, data or build
# output), the web app built as a standalone Node.js server, plus config/oauth-apps.json if you
# created one to build one-click Connect in (docs/ONE_CLICK_CONNECT.md).
# Python, PostgreSQL, FFmpeg and Node.js are not packed in: setup downloads them, pinned by checksum.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd ../.. && pwd)"
VERSION="${1:-$(cat "$ROOT/VERSION")}"  # VERSION at the repository root, unless given
BUILD="$PWD/build"
PAYLOAD="$BUILD/payload"
rm -rf "$PAYLOAD"
mkdir -p "$PAYLOAD"
( cd "$ROOT" && git ls-files -z --cached --others --exclude-standard -- backend installer/windows/scripts docs config deploy/oauth-relay \
    README.md LICENSE* THIRD_PARTY_NOTICES* | grep -zvE '^backend/(tests|eval)/' | tar --null -T - -cf - ) | tar -xf - -C "$PAYLOAD"
if [[ -f "$ROOT/config/oauth-apps.json" ]]; then
  echo "Including config/oauth-apps.json (one-click Connect for everyone using this build)"
  cp "$ROOT/config/oauth-apps.json" "$PAYLOAD/config/oauth-apps.json"
fi
echo "$VERSION" > "$PAYLOAD/VERSION"  # shown in the error report (Settings → Data → Error report)
"$PWD/build-web.sh" "$PAYLOAD/web"
command -v makensis >/dev/null || { echo "makensis not found: sudo apt-get install -y nsis" >&2; exit 1; }
makensis -V3 -INPUTCHARSET UTF8 -DVERSION="$VERSION" -DPAYLOAD="$PAYLOAD" -DOUTFILE="$BUILD/ClipForge-Setup-$VERSION.exe" clipforge.nsi
ls -la "$BUILD/ClipForge-Setup-$VERSION.exe"
sha256sum "$BUILD/ClipForge-Setup-$VERSION.exe" | tee "$BUILD/ClipForge-Setup-$VERSION.exe.sha256"
# The release manifest the app's "new version" check reads (Settings → Advanced; services/updates.py):
# copy it to dist/windows/latest.json together with the installer. Notes: CLIPFORGE_RELEASE_NOTES.
python3 - "$VERSION" "$(cut -d' ' -f1 "$BUILD/ClipForge-Setup-$VERSION.exe.sha256")" "${CLIPFORGE_RELEASE_NOTES:-}" \
  > "$BUILD/latest.json" <<'PY'
import json, sys
version, sha, notes = sys.argv[1:4]
print(json.dumps({"version": version, "installer": f"ClipForge-Setup-{version}.exe", "sha256": sha,
                  "notes": notes or None}, indent=2, ensure_ascii=False))
PY
echo "Release manifest: $BUILD/latest.json"
