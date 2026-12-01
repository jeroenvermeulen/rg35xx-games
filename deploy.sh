#!/bin/bash
# Install Neon Bricks on a Knulli / Batocera handheld over SSH,
# as a game of the "Pygame" system (/userdata/roms/pygame).
#
#   ./deploy.sh                 # installs to root@knulli.local
#   KNULLI_HOST=root@192.168.0.192 ./deploy.sh
#
# Uses your SSH key if the device has it; otherwise, if sshpass is installed
# and SSHPASS is exported, uses the password from SSHPASS; otherwise ssh asks.
set -euo pipefail

HOST="${KNULLI_HOST:-root@knulli.local}"
DEST=/userdata/roms/pygame/neonbricks
SRC="$(cd "$(dirname "$0")" && pwd)/neonbricks"

SSH=(ssh -o LogLevel=ERROR)
SCP=(scp -q -o LogLevel=ERROR)
if [[ -n "${SSHPASS:-}" ]] && command -v sshpass >/dev/null; then
  SSH=(sshpass -e "${SSH[@]}" -o PubkeyAuthentication=no)
  SCP=(sshpass -e "${SCP[@]}" -o PubkeyAuthentication=no)
fi

echo "==> Copying game to $HOST:$DEST"
"${SSH[@]}" "$HOST" "mkdir -p '$DEST'"
"${SCP[@]}" "$SRC/neonbricks.pygame" "$HOST:$DEST/"
if [[ -f "$SRC/midnight_drive.ogg" ]]; then     # the background music
  "${SCP[@]}" "$SRC/midnight_drive.ogg" "$HOST:$DEST/"
fi
if [[ -d "$SRC/music" ]]; then                  # a track per level and the title track
  "${SCP[@]}" -r "$SRC/music" "$HOST:$DEST/"
fi

echo "==> Rendering cover image and registering with EmulationStation"
"${SSH[@]}" "$HOST" bash -s <<'REMOTE'
set -e
SYS=/userdata/roms/pygame
cd "$SYS/neonbricks"
python3 neonbricks.pygame --screenshot cover.png >/dev/null 2>&1 || echo "   (cover image failed, continuing)"

GL="$SYS/gamelist.xml"
[ -f "$GL" ] || printf '<?xml version="1.0"?>\n<gameList>\n</gameList>\n' > "$GL"
if ! grep -q "neonbricks.pygame" "$GL"; then
  ENTRY='<game>
  <path>./neonbricks/neonbricks.pygame</path>
  <name>Neon Bricks</name>
  <desc>A neon brick-breaker. Clear every level with your paddle and ball: multi-hit bricks, steel, explosive chain reactions, combos and power-ups (Wide, Multi-ball, Laser, Catch, Slow, Extra life). D-pad moves, A launches / fires, Start pauses, Select+Start quits.</desc>
  <developer>Claude &amp; you</developer>
  <genre>Arcade / Breakout</genre>
  <players>1</players>
  <image>./neonbricks/cover.png</image>
</game>'
  cp "$GL" "$GL.before-neonbricks"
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

echo "==> Done. Find 'Neon Bricks' under Pygame."
