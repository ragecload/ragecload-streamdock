#!/bin/bash
# Compile Stream Dock pour Linux et crée linux/release/Stream-Dock-Linux-<arch>.tar.gz
#   Sur un Mac ou un PC avec Docker : ./build.sh            (x86_64, le plus courant)
#                                     ARCH=arm64 ./build.sh (Raspberry Pi 4/5, ARM)
#   Directement sur Linux sans Docker : ./build.sh --native
# Compilé sur Debian 11 (glibc 2.31) : marche sur Ubuntu 20.04+, Debian 11+, Fedora, Mint, Arch…
set -e
cd "$(dirname "$0")"
ARCH="${ARCH:-amd64}"

build() {   # exécuté dans le conteneur (ou sur la machine avec --native)
  set -e
  python3 -m pip install -q -r requirements.txt
  rm -rf build dist
  pyinstaller --noconfirm --log-level WARN --name stream-dock \
    --paths ../common --add-data "../common/ui.html:." --add-data "../common/login.html:." \
    --hidden-import plat.linux --hidden-import hidraw \
    --hidden-import pystray._xorg --exclude-module pynput \
    --exclude-module plat.macos --exclude-module plat.windows \
    stream_dock.py
  local arch; arch="$(uname -m)"
  local pkg="dist/Stream-Dock-Linux-$arch"
  mkdir -p "$pkg" release
  mv dist/stream-dock "$pkg/stream-dock"
  cp install.sh 99-streamdock.rules stream-dock.desktop stream-dock.png "$pkg/"
  tar -C dist -czf "release/Stream-Dock-Linux-$arch.tar.gz" "Stream-Dock-Linux-$arch"
  echo "OK : release/Stream-Dock-Linux-$arch.tar.gz"
}

if [ "$1" = "--native" ]; then build; exit; fi

docker run --rm --platform "linux/$ARCH" -v "$(cd .. && pwd)":/src -w /src/linux \
  -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" python:3.12-slim-bullseye bash -c "
    apt-get update -qq && apt-get install -y -qq binutils >/dev/null
    $(declare -f build); build
    chown -R \$HOST_UID:\$HOST_GID build dist release"
