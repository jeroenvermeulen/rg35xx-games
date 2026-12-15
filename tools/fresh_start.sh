#!/bin/bash
# Make a Knulli handheld feel new (before giving it away): clear play history,
# favorites, saves, screenshots, high scores, app histories and logs; keep the
# games and apps. tools/fresh_start_device.py on the device does the work; its
# docstring lists exactly what goes.
#
#   ./tools/fresh_start.sh                     # list what would go (changes nothing)
#   ./tools/fresh_start.sh --apply             # back up, then clear
#   ./tools/fresh_start.sh --apply --adb       # over USB instead of SSH
#   KNULLI_HOST=root@192.168.1.225 SSHPASS="$(cat ~/.config/knulli/sshpass-225)" \
#       ./tools/fresh_start.sh --apply
#
# Other options are passed on: --keep-saves, --keep-favorites, --keep-chats,
# --forget-api-key.
# With --apply, everything that changes is first saved to
# ~/knulli-backups/<host>-<time>.tar.gz on this computer (never Pocket Coder's
# settings.json with the API keys), and EmulationStation is stopped while the
# menus are edited, so it can't write the old history back when it exits.
set -euo pipefail

HOST="${KNULLI_HOST:-root@knulli.local}"
SRC="$(cd "$(dirname "$0")" && pwd)"
USE_ADB=0
APPLY=0
PASS=()
for arg in "$@"; do
  case "$arg" in
    --adb) USE_ADB=1 ;;
    --apply) APPLY=1 ;;
    --keep-saves|--keep-favorites|--keep-chats|--forget-api-key) PASS+=("$arg") ;;
    -h|--help) sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $arg"; exit 1 ;;
  esac
done

SSH=(ssh -o LogLevel=ERROR)
SCP=(scp -q -o LogLevel=ERROR)
if [[ -n "${SSHPASS:-}" ]] && command -v sshpass >/dev/null; then
  SSH=(sshpass -e "${SSH[@]}" -o PubkeyAuthentication=no)
  SCP=(sshpass -e "${SCP[@]}" -o PubkeyAuthentication=no)
fi

run()  { if ((USE_ADB)); then adb shell "$1"; else "${SSH[@]}" "$HOST" "$1"; fi; }
push() { if ((USE_ADB)); then adb push "$1" "$2" >/dev/null; else "${SCP[@]}" "$1" "$HOST:$2"; fi; }
pull() { if ((USE_ADB)); then adb pull "$1" "$2" >/dev/null; else "${SCP[@]}" "$HOST:$1" "$2"; fi; }

SCRIPT=/tmp/fresh_start_device.py
push "$SRC/fresh_start_device.py" "$SCRIPT"

if ((APPLY == 0)); then
  run "python3 $SCRIPT ${PASS[*]:-}; rm -f $SCRIPT"
  exit 0
fi

name="$( ((USE_ADB)) && echo adb || echo "${HOST#*@}")"
BACKUP="$HOME/knulli-backups/$name-$(date +%Y%m%d-%H%M%S).tar.gz"
mkdir -p "$(dirname "$BACKUP")"

echo "== backing up what will change"
run "python3 $SCRIPT ${PASS[*]:-} --list-file /tmp/fresh-start.list >/dev/null &&
     tar czf /tmp/fresh-start.tar.gz -T /tmp/fresh-start.list 2>/dev/null; ls -l /tmp/fresh-start.tar.gz"
pull /tmp/fresh-start.tar.gz "$BACKUP"
tar tzf "$BACKUP" >/dev/null        # a backup we can't read is no backup
echo "   saved $BACKUP"

echo "== clearing (EmulationStation stops for a moment)"
run "rm -f /tmp/fresh-start.tar.gz /tmp/fresh-start.list
     /etc/init.d/S31emulationstation stop >/dev/null 2>&1; sleep 2
     python3 $SCRIPT ${PASS[*]:-} --apply; rm -f $SCRIPT
     setsid -f sh -c '/etc/init.d/S31emulationstation start' </dev/null >/dev/null 2>&1; sleep 2"
echo "== done; the menu is back on the handheld"
