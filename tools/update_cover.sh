#!/bin/bash
# Make a new menu image (cover.png) for a game that's on the handheld already,
# without touching the game, its saves or its other files.
#
#   ./tools/update_cover.sh maplehop             # title screen, 1 second in
#   ./tools/update_cover.sh neonsnake 4.5        # 4.5 seconds in
#   ./tools/update_cover.sh neonsnake 20 "--demo --mode 1p"  # with game arguments
#   KNULLI_HOST=root@game-joppe.local SSHPASS=... ./tools/update_cover.sh maplehop
#
# NAME is the folder in /userdata/roms/pygame. A copy of the game runs without a
# screen in Pocket Coder's headless.py, so saves and high scores stay as they are
# (the screenshot shows none). If the game's menu entry has no image yet, it gets
# one (backup: gamelist.xml.before-NAME-cover).
#
# SSH uses SSHPASS with sshpass when both are there, like the deploy scripts.
set -euo pipefail

if [[ $# -lt 1 || "$1" == "-h" || "$1" == "--help" ]]; then
  sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p;}' "$0"
  exit 0
fi
NAME="$1"; AT="${2:-1}"; GAME_ARGS="${3:-}"
[[ "$NAME" =~ ^[A-Za-z0-9_-]+$ ]] || { echo "ERROR: bad game name '$NAME'"; exit 1; }
[[ "$AT" =~ ^[0-9]+(\.[0-9]+)?$ ]] || { echo "ERROR: bad time '$AT'"; exit 1; }

HOST="${KNULLI_HOST:-root@knulli.local}"
TOOLS="$(cd "$(dirname "$0")" && pwd)"
SSH=(ssh -o LogLevel=ERROR)
SCP=(scp -q -o LogLevel=ERROR)
if [[ -n "${SSHPASS:-}" ]] && command -v sshpass >/dev/null; then
  SSH=(sshpass -e "${SSH[@]}" -o PubkeyAuthentication=no)
  SCP=(sshpass -e "${SCP[@]}" -o PubkeyAuthentication=no)
fi

REMOTE=$(cat <<'REMOTE'
set -e
ROMS=/userdata/roms/pygame
trap 'rm -rf "$WORK"' EXIT
[ -f "$ROMS/$NAME/$NAME.pygame" ] || { echo "ERROR: $NAME isn't installed"; exit 1; }
mkdir "$WORK/game"
# everything but music and saves: those aren't in the picture
for f in "$ROMS/$NAME"/*; do
  case "${f##*/}" in
    (*.ogg|*.mp3|*.wav|save*|record|hiscore*|cover.png|__pycache__) ;;
    (*) cp -r "$f" "$WORK/game/" ;;
  esac
done
python3 "$WORK/headless.py" "$WORK/game/$NAME.pygame" -s "$AT" -o "$WORK/shots" \
  --game-args="$GAME_ARGS" >"$WORK/log" 2>&1 || { cat "$WORK/log"; exit 1; }
[ -s "$WORK/shots/shot_end.png" ] || { cat "$WORK/log"; echo "ERROR: no screenshot"; exit 1; }
cp "$WORK/shots/shot_end.png" "$ROMS/$NAME/cover.png"
python3 - "$NAME" "$ROMS/gamelist.xml" "$WORK" <<'PY'
import sys
name, gamelist, work = sys.argv[1:]
sys.path.insert(0, work)
import install_in_pygame as ip
text = ip.read_gamelist(gamelist)
block = ip.game_block(text, f"./{name}/{name}.pygame")
if not block:
    print(f"   {name} has no entry in gamelist.xml, so only cover.png was made")
else:
    new = ip.add_image(text, block, f"<image>./{name}/cover.png</image>")
    if new:
        ip.write_with_backup(gamelist, new, f"{gamelist}.before-{name}-cover")
        print("   added the image to the menu entry")
PY
curl -s -m 5 http://localhost:1234/reloadgames >/dev/null || echo "   (could not ask EmulationStation to reload; use Main Menu > Game Settings > Update Gamelists)"
REMOTE
)

echo "==> Making a menu image for $NAME on $HOST"
WORK=$("${SSH[@]}" "$HOST" "mktemp -d /tmp/cover.XXXXXX")
"${SCP[@]}" "$TOOLS/../pocketcoder/headless.py" "$TOOLS/install_in_pygame.py" "$HOST:$WORK/"
{ printf 'NAME=%q AT=%q GAME_ARGS=%q WORK=%q\n' "$NAME" "$AT" "$GAME_ARGS" "$WORK"
  printf '%s\n' "$REMOTE"; } | "${SSH[@]}" "$HOST" bash -s
echo "==> Done."
