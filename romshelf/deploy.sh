#!/bin/bash
# Install ROM Shelf on a Knulli / Batocera handheld over SSH, as a game of the
# "Pygame" system (/userdata/roms/pygame).
#
#   ./romshelf/deploy.sh                 # installs to root@knulli.local
#   KNULLI_HOST=root@192.168.0.192 ./romshelf/deploy.sh
#
# Uses your SSH key if the device has it; otherwise, if sshpass is installed
# and SSHPASS is exported, uses the password from SSHPASS; otherwise ssh asks.
#
# For a while ROM Shelf was installed under Tools. This moves it back: the Tools
# menu entry and launcher go (its play stats come along) and so does the old
# folder: deleted if it matches the new copy, else moved to /userdata/system/backups.
set -euo pipefail

HOST="${KNULLI_HOST:-root@knulli.local}"
NAME=romshelf
DEST="/userdata/roms/pygame/$NAME"
SRC="$(cd "$(dirname "$0")" && pwd)"
HELPER="$SRC/../tools/install_in_pygame.py"

SSH=(ssh -o LogLevel=ERROR)
SCP=(scp -q -o LogLevel=ERROR)
if [[ -n "${SSHPASS:-}" ]] && command -v sshpass >/dev/null; then
  SSH=(sshpass -e "${SSH[@]}" -o PubkeyAuthentication=no)
  SCP=(sshpass -e "${SCP[@]}" -o PubkeyAuthentication=no)
fi

echo "==> Copying ROM Shelf to $HOST:$DEST"
"${SSH[@]}" "$HOST" "mkdir -p '$DEST'" || { echo "ERROR connecting over SSH"; exit 1; }
"${SCP[@]}" "$SRC/romshelf.pygame" "$HOST:$DEST/" || { echo "ERROR copying using SCP"; exit 1; }
"${SCP[@]}" "$HELPER" "$HOST:/tmp/install_in_pygame.py" || { echo "ERROR copying using SCP"; exit 1; }

echo "==> Rendering a cover image and adding ROM Shelf to the Pygame menu"
"${SSH[@]}" "$HOST" bash -s <<'REMOTE' || { echo "ERROR setting up the app over SSH"; exit 1; }
set -e
cd /userdata/roms/pygame/romshelf
# Cover: the demo results screen with real box art when the device is online.
python3 romshelf.pygame --screenshot cover.png --demo --screen results --wait 6 \
  >/dev/null 2>&1 || python3 romshelf.pygame --screenshot cover.png --demo --screen results \
  --offline >/dev/null 2>&1 || echo "   (cover image failed, continuing)"

ENTRY='<game>
  <path>./romshelf/romshelf.pygame</path>
  <name>ROM Shelf</name>
  <desc>Browse the romsgames.net catalogue on the handheld and install games without a PC. Search by name or browse by console, look at the box art, then press A: the ROM is downloaded, unpacked into its console folder, the cover is added and EmulationStation reloads its lists. ROM files come from the Internet Archive no-intro sets. D-pad moves, A selects, B goes back, Start opens the search keyboard.</desc>
  <developer>Claude &amp; you</developer>
  <genre>Utility</genre>
  <players>1</players>
  <image>./romshelf/cover.png</image>
</game>'
python3 /tmp/install_in_pygame.py romshelf "$ENTRY"
rm -f /tmp/install_in_pygame.py
curl -s -m 5 http://localhost:1234/reloadgames >/dev/null || echo "   (could not ask EmulationStation to reload; use Main Menu > Game Settings > Update Gamelists)"
REMOTE

echo "==> Done. Find 'ROM Shelf' under Pygame."
