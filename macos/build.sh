#!/bin/bash
# Compile l'app macOS (Apple Silicon) et met à jour macos/release/Stream-Dock-macOS.zip
set -e
cd "$(dirname "$0")"
PY=../.venv/bin/python
[ -x "$PY" ] || { python3 -m venv ../.venv; PY=../.venv/bin/python; }
$PY -m pip install -q -r requirements.txt
rm -rf build dist
$PY setup.py py2app
rm -f release/Stream-Dock-macOS.zip
ditto -c -k --sequesterRsrc --keepParent "dist/Stream Dock.app" release/Stream-Dock-macOS.zip
echo "OK : dist/Stream Dock.app et release/Stream-Dock-macOS.zip"
