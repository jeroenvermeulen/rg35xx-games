#!/bin/bash
# Install Teletekst on a Knulli / Batocera handheld, as a game of the "Pygame"
# system (/userdata/roms/pygame).
#
#   ./teletekst/deploy.sh                # over SSH to root@knulli.local
#   ./teletekst/deploy.sh --adb          # over USB with adb instead
#   KNULLI_HOST=root@192.168.0.192 ./teletekst/deploy.sh
#
# SSH uses your key if the device has it; otherwise, if sshpass is installed and
# SSHPASS is exported, the password from SSHPASS; otherwise ssh asks.
#
# Pocket Coder made Teletekst under Tools. This moves it to Pygame: the Tools
# menu entry and launcher go (its play stats come along) and so does the old
# folder: deleted if it matches the new copy, else moved to /userdata/system/backups.
set -euo pipefail

HOST="${KNULLI_HOST:-root@knulli.local}"
NAME=teletekst
DEST="/userdata/roms/pygame/$NAME"
SRC="$(cd "$(dirname "$0")" && pwd)"
HELPER="$SRC/../tools/install_in_pygame.py"
USE_ADB=0
[[ "${1:-}" == "--adb" ]] && USE_ADB=1

SSH=(ssh -o LogLevel=ERROR)
SCP=(scp -q -o LogLevel=ERROR)
if [[ -n "${SSHPASS:-}" ]] && command -v sshpass >/dev/null; then
  SSH=(sshpass -e "${SSH[@]}" -o PubkeyAuthentication=no)
  SCP=(sshpass -e "${SCP[@]}" -o PubkeyAuthentication=no)
fi

# what runs on the device once the files are there
REMOTE=$(cat <<'REMOTE'
set -e
cd /userdata/roms/pygame/teletekst
# Cover: page 100 as it is now, or the built-in sample page when offline.
python3 teletekst.pygame --screenshot cover.png >/dev/null || echo "   (cover image failed, continuing)"
ENTRY='<game>
  <path>./teletekst/teletekst.pygame</path>
  <name>Teletekst</name>
  <desc>Read NOS Teletekst live over Wi-Fi, with the original colours and block graphics. D-pad left/right flips pages, up/down shows subpages, L1/R1 picks a link or colour key and A opens it, B goes back, X types a page number, Y reloads, Start goes to page 100, Menu shows help. Select/Menu+Start quits.</desc>
  <developer>Claude &amp; you</developer>
  <genre>Utility</genre>
  <players>1</players>
  <image>./teletekst/cover.png</image>
</game>'
python3 /tmp/install_in_pygame.py teletekst "$ENTRY"
rm -f /tmp/install_in_pygame.py
curl -s -m 5 http://localhost:1234/reloadgames >/dev/null || echo "   (could not ask EmulationStation to reload; use Main Menu > Game Settings > Update Gamelists)"
REMOTE
)

if [[ $USE_ADB == 1 ]]; then
  echo "==> Copying Teletekst over adb to $DEST"
  adb get-state >/dev/null || { echo "ERROR: no device on adb"; exit 1; }
  adb shell "mkdir -p '$DEST'"
  adb push "$SRC/$NAME.pygame" "$DEST/" >/dev/null
  adb push "$HELPER" /tmp/install_in_pygame.py >/dev/null
  echo "==> Rendering a cover image and adding Teletekst to the Pygame menu"
  TMP=$(mktemp)
  printf '%s\n' "$REMOTE" > "$TMP"
  adb push "$TMP" /tmp/teletekst-setup.sh >/dev/null
  rm -f "$TMP"
  adb shell "bash /tmp/teletekst-setup.sh; rm -f /tmp/teletekst-setup.sh"
else
  echo "==> Copying Teletekst to $HOST:$DEST"
  "${SSH[@]}" "$HOST" "mkdir -p '$DEST'" || { echo "ERROR connecting over SSH"; exit 1; }
  "${SCP[@]}" "$SRC/$NAME.pygame" "$HOST:$DEST/" || { echo "ERROR copying using SCP"; exit 1; }
  "${SCP[@]}" "$HELPER" "$HOST:/tmp/install_in_pygame.py" || { echo "ERROR copying using SCP"; exit 1; }
  echo "==> Rendering a cover image and adding Teletekst to the Pygame menu"
  printf '%s\n' "$REMOTE" | "${SSH[@]}" "$HOST" bash -s || { echo "ERROR setting up over SSH"; exit 1; }
fi

echo "==> Done. Find 'Teletekst' under Pygame."
