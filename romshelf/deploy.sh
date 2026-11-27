#!/bin/bash
# Install ROM Shelf on a Knulli / Batocera handheld over SSH, as a game of the
# "Pygame" system (/userdata/roms/pygame).
#
#   ./romshelf/deploy.sh                 # installs to root@knulli.local
#   KNULLI_HOST=root@192.168.0.192 ./romshelf/deploy.sh
#
# Uses your SSH key if the device has it; otherwise, if sshpass is installed
# and SSHPASS is exported, uses the password from SSHPASS; otherwise ssh asks.
set -euo pipefail

HOST="${KNULLI_HOST:-root@knulli.local}"
NAME=romshelf
DEST="/userdata/roms/pygame/$NAME"
SRC="$(cd "$(dirname "$0")" && pwd)"

SSH=(ssh -o LogLevel=ERROR)
SCP=(scp -q -o LogLevel=ERROR)
if [[ -n "${SSHPASS:-}" ]] && command -v sshpass >/dev/null; then
  SSH=(sshpass -e "${SSH[@]}" -o PubkeyAuthentication=no)
  SCP=(sshpass -e "${SCP[@]}" -o PubkeyAuthentication=no)
fi

echo "==> Copying ROM Shelf to $HOST:$DEST"
"${SSH[@]}" "$HOST" "mkdir -p '$DEST'" || { echo "ERROR connecting over SSH"; exit 1; }
"${SCP[@]}" "$SRC/romshelf.pygame" "$HOST:$DEST/" || { echo "ERROR copying using SCP"; exit 1; }

echo "==> Rendering a cover image and registering the app"
"${SSH[@]}" "$HOST" bash -s <<'REMOTE' || { echo "ERROR creating file using SSH"; exit 1; }
set -e
SYS=/userdata/roms/pygame
cd "$SYS/romshelf"
# Cover: the demo results screen with real box art when the device is online.
python3 romshelf.pygame --screenshot cover.png --demo --screen results --wait 6 \
  >/dev/null 2>&1 || python3 romshelf.pygame --screenshot cover.png --demo --screen results \
  --offline >/dev/null 2>&1 || echo "   (cover image failed, continuing)"

GL="$SYS/gamelist.xml"
[ -f "$GL" ] || printf '<?xml version="1.0"?>\n<gameList>\n</gameList>\n' > "$GL"
if ! grep -q "romshelf.pygame" "$GL"; then
  ENTRY='<game>
  <path>./romshelf/romshelf.pygame</path>
  <name>ROM Shelf</name>
  <desc>Browse the romsgames.net catalogue on the handheld and install games without a PC. Search by name or browse by console, look at the box art, then press A: the ROM is downloaded, unpacked into its console folder, the cover is added and EmulationStation reloads its lists. ROM files come from the Internet Archive no-intro sets. D-pad moves, A selects, B goes back, Start opens the search keyboard.</desc>
  <developer>Claude &amp; you</developer>
  <genre>Utility</genre>
  <players>1</players>
  <image>./romshelf/cover.png</image>
</game>'
  cp "$GL" "$GL.before-romshelf"
  python3 - "$GL" "$ENTRY" <<'PY'
import sys
path, entry = sys.argv[1], sys.argv[2]
s = open(path).read()
i = s.rfind("</gameList>")
if i >= 0:
    open(path, "w").write(s[:i] + entry + "\n" + s[i:])
PY
fi
curl -s -m 5 http://localhost:1234/reloadgames >/dev/null || echo "   (could not ask EmulationStation to reload; use Main Menu > Game Settings > Update Gamelists)"
REMOTE

echo "==> Done. Find 'ROM Shelf' under Pygame."