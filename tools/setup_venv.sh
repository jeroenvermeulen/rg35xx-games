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

echo "==> Done. Run: source .venv/bin/activate"
