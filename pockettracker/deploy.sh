#!/bin/bash
# Install Pocket Tracker on a Knulli / Batocera handheld, as a game of the
# "Pygame" system (/userdata/roms/pygame).
#
#   ./pockettracker/deploy.sh            # over SSH to root@knulli.local
#   ./pockettracker/deploy.sh --adb      # over USB with adb instead
#   KNULLI_HOST=root@192.168.0.192 ./pockettracker/deploy.sh
#
# SSH uses your key if the device has it; otherwise, if sshpass is installed and
# SSHPASS is exported, the password from SSHPASS; otherwise ssh asks.
# Only the app and the sample songs are copied: downloads/, cache/ (the Modland
# index) and settings.json on the device are left alone.
set -euo pipefail

HOST="${KNULLI_HOST:-root@knulli.local}"
NAME=pockettracker
DEST="/userdata/roms/pygame/$NAME"
SRC="$(cd "$(dirname "$0")" && pwd)"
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
SYS=/userdata/roms/pygame
cd "$SYS/pockettracker"
if [ -e /usr/lib/libxmp.so.4 ] || ls /usr/lib/libxmp.so* >/dev/null 2>&1; then
  echo "   libxmp: present"
else
  echo "   libxmp: MISSING - modules won't play (Knulli normally ships /usr/lib/libxmp.so.4)"
fi
SCRATCH=$(mktemp -d)
python3 pockettracker.pygame --screenshot cover.png --play samples/pocket_overture.mod \
  --at 41.5 --data "$SCRATCH" >/dev/null 2>&1 || echo "   (cover image failed, continuing)"
rm -rf "$SCRATCH"

GL="$SYS/gamelist.xml"
[ -f "$GL" ] || printf '<?xml version="1.0"?>\n<gameList>\n</gameList>\n' > "$GL"
if ! grep -q "pockettracker.pygame" "$GL"; then
  ENTRY='<game>
  <path>./pockettracker/pockettracker.pygame</path>
  <name>Pocket Tracker</name>
  <desc>A music module player in the style of the DOS trackers: scrolling patterns, channel scopes and VU meters while MOD, S3M, XM and IT songs play. Comes with three sample songs; browse, search or pick at random from Modland, the free module archive, and the songs download straight to the handheld (needs Wi-Fi). A plays and pauses, the D-pad jumps between patterns and picks channels, X mutes, Y solos, L1/R1 change song, Start shows help, Select+Start quits.</desc>
  <developer>Claude &amp; you</developer>
  <genre>Music</genre>
  <players>1</players>
  <image>./pockettracker/cover.png</image>
</game>'
  cp "$GL" "$GL.before-pockettracker"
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
)

if [[ $USE_ADB == 1 ]]; then
  echo "==> Copying Pocket Tracker over adb to $DEST"
  adb get-state >/dev/null || { echo "ERROR: no device on adb"; exit 1; }
  adb shell "mkdir -p '$DEST/samples'"
  adb push "$SRC/$NAME.pygame" "$DEST/" >/dev/null
  for f in "$SRC"/samples/*; do adb push "$f" "$DEST/samples/" >/dev/null; done
  echo "==> Rendering a cover image and registering the app"
  TMP=$(mktemp)
  printf '%s\n' "$REMOTE" > "$TMP"
  adb push "$TMP" /tmp/pockettracker-setup.sh >/dev/null
  rm -f "$TMP"
  adb shell "bash /tmp/pockettracker-setup.sh; rm -f /tmp/pockettracker-setup.sh"
else
  echo "==> Copying Pocket Tracker to $HOST:$DEST"
  "${SSH[@]}" "$HOST" "mkdir -p '$DEST/samples'" || { echo "ERROR connecting over SSH"; exit 1; }
  "${SCP[@]}" "$SRC/$NAME.pygame" "$HOST:$DEST/" || { echo "ERROR copying using SCP"; exit 1; }
  "${SCP[@]}" "$SRC"/samples/* "$HOST:$DEST/samples/" || { echo "ERROR copying using SCP"; exit 1; }
  echo "==> Rendering a cover image and registering the app"
  printf '%s\n' "$REMOTE" | "${SSH[@]}" "$HOST" bash -s || { echo "ERROR setting up over SSH"; exit 1; }
fi

echo "==> Done. Find 'Pocket Tracker' under Pygame."
