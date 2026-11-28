#!/bin/bash
# Create .venv in the repo with the same Python and pygame as the handheld, so
# the games and tests run on a computer the way they do on the device.
#
#   ./tools/setup_venv.sh            # create or update .venv
#   ./tools/setup_venv.sh --fresh    # delete .venv and start over
#   source .venv/bin/activate        # then python3 / python -m unittest use it
#
# Knulli runs Python 3.12 with pygame 2.5.2. pygame 2.5.2 has no wheels for
# newer Pythons, so this needs python3.12 (macOS: brew install python@3.12).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$ROOT/.venv"
PY="${PYTHON:-python3.12}"

if ! command -v "$PY" >/dev/null; then
  echo "ERROR: $PY not found. Install Python 3.12 (brew install python@3.12)," \
       "or set PYTHON=/path/to/python3.12"
  exit 1
fi

if [[ "${1:-}" == "--fresh" ]]; then
  rm -rf "$VENV"
fi

if [[ ! -x "$VENV/bin/python" ]]; then
  echo "==> Creating $VENV with $("$PY" --version)"
  "$PY" -m venv "$VENV"
fi

echo "==> Installing requirements.txt"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet -r "$ROOT/requirements.txt"
PYGAME_HIDE_SUPPORT_PROMPT=1 "$VENV/bin/python" -c \
  'import sys, pygame; print("   Python", sys.version.split()[0], "/ pygame", pygame.version.ver)'

# Pocket Tracker plays music with libxmp (Knulli ships libxmp 4.6.0). pip has
# no package for it, so build the same release into .venv/lib, where the app
# looks for it. Needs cmake and a C compiler; without them the tests that play
# music are skipped.
XMP_VER=4.6.0
XMP_SHA256=2d3c45fe523b50907e89e60f9a3b7f4cc9aab83ec9dbba7743eaffbcdcb35ea6
if ls "$VENV"/lib/libxmp.{dylib,so.4} >/dev/null 2>&1; then
  echo "==> libxmp already in $VENV/lib"
elif ! command -v cmake >/dev/null || ! command -v cc >/dev/null; then
  echo "==> Skipping libxmp: needs cmake and a C compiler (macOS: brew install cmake)"
else
  echo "==> Building libxmp $XMP_VER into $VENV/lib"
  BUILD="$(mktemp -d)"
  trap 'rm -rf "$BUILD"' EXIT
  curl -fsSL -o "$BUILD/libxmp.tar.gz" \
    "https://github.com/libxmp/libxmp/releases/download/libxmp-$XMP_VER/libxmp-$XMP_VER.tar.gz"
  echo "$XMP_SHA256  $BUILD/libxmp.tar.gz" | shasum -a 256 -c --quiet
  tar xzf "$BUILD/libxmp.tar.gz" -C "$BUILD"
  cmake -S "$BUILD/libxmp-$XMP_VER" -B "$BUILD/build" -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_STATIC=OFF -DBUILD_SHARED=ON -DCMAKE_INSTALL_PREFIX="$VENV" \
    -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_INSTALL_NAME_DIR="$VENV/lib" \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 >/dev/null
  cmake --build "$BUILD/build" -j 4 >/dev/null
  cmake --install "$BUILD/build" >/dev/null
  ls "$VENV"/lib/libxmp.* | sed 's/^/   /'
fi

echo "==> Done. Run: source .venv/bin/activate"
