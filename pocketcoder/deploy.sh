#!/bin/bash
# Install Pocket Coder on a Knulli / Batocera handheld, as a game of the
# "Pygame" system (/userdata/roms/pygame).
#
#   ./pocketcoder/deploy.sh                  # over SSH to root@knulli.local
#   ./pocketcoder/deploy.sh --adb            # over USB with adb instead
#   ./pocketcoder/deploy.sh --install-key    # ...and copies $ANTHROPIC_API_KEY over
#                                            # (only needed when coding runs on Claude)
#   KNULLI_HOST=root@192.168.0.192 ./pocketcoder/deploy.sh
#
# SSH uses your key if the device has it; otherwise, if sshpass is installed and
# SSHPASS is exported, the password from SSHPASS; otherwise ssh asks.
# The API key never goes on a command line: over SSH it travels on stdin; with
# adb it goes through a private temporary file that is deleted right after.
#
# For a while Pocket Coder was installed under Tools. This moves it back: the Tools
# menu entry and launcher go (its play stats come along) and so does the old
# folder: deleted if it matches the new copy, else moved to /userdata/system/backups.
set -euo pipefail

HOST="${KNULLI_HOST:-root@knulli.local}"
NAME=pocketcoder
DEST="/userdata/roms/pygame/$NAME"
CONF=/userdata/system/.pocketcoder
SRC="$(cd "$(dirname "$0")" && pwd)"
HELPER="$SRC/../tools/install_in_pygame.py"
INSTALL_KEY=0
USE_ADB=0
for arg in "$@"; do
  case "$arg" in
    --install-key) INSTALL_KEY=1 ;;
    --adb) USE_ADB=1 ;;
    *) echo "unknown option: $arg"; exit 1 ;;
  esac
done
if [[ $INSTALL_KEY == 1 && -z "${ANTHROPIC_API_KEY:-}" ]]; then
  echo "ERROR: --install-key needs ANTHROPIC_API_KEY set in this shell"; exit 1
fi

SSH=(ssh -o LogLevel=ERROR)
SCP=(scp -q -o LogLevel=ERROR)
if [[ -n "${SSHPASS:-}" ]] && command -v sshpass >/dev/null; then
  SSH=(sshpass -e "${SSH[@]}" -o PubkeyAuthentication=no)
  SCP=(sshpass -e "${SCP[@]}" -o PubkeyAuthentication=no)
fi

FILES=("$SRC/pocketcoder.pygame" "$SRC/headless.py")
[[ -f "$SRC/words.txt" ]] && FILES+=("$SRC/words.txt")   # the word list for suggestions (optional)

# what runs on the device once the files are there
REMOTE=$(cat <<'REMOTE'
set -e
cd /userdata/roms/pygame/pocketcoder

# Can Python reach the Claude API over verified HTTPS? (Any HTTP answer is fine.)
python3 - <<'PY' || true
import ssl, urllib.request, urllib.error
try:
    urllib.request.urlopen("https://api.anthropic.com/v1/messages", timeout=10)
    print("   api.anthropic.com: reachable")
except urllib.error.HTTPError:
    print("   api.anthropic.com: reachable")
except Exception as e:
    print(f"   api.anthropic.com: NOT reachable ({e}); check Wi-Fi and the clock")
PY
if [ -s /userdata/system/.pocketcoder/api_key ]; then
  echo "   API key: present"
else
  echo "   API key: missing (only needed for Claude: run deploy.sh --install-key, or set one in the app's Coding API screen)"
fi

SCRATCH=$(mktemp -d)
python3 pocketcoder.pygame --screenshot cover.png --demo --screen chat \
  --config "$SCRATCH" >/dev/null 2>&1 || echo "   (cover image failed, continuing)"
rm -rf "$SCRATCH"

ENTRY='<game>
  <path>./pocketcoder/pocketcoder.pygame</path>
  <name>Pocket Coder</name>
  <desc>A coding agent on the handheld, powered by Claude. Ask it to explain, fix or change the games in the Pygame folder, or to make a new one, with the on-screen keyboard or a ready-made prompt. You approve every file change and command with A. Needs Wi-Fi and a Claude API key in /userdata/system/.pocketcoder/api_key. A writes a message, B stops Claude, Select opens the menu.</desc>
  <developer>Claude &amp; you</developer>
  <genre>Utility</genre>
  <players>1</players>
  <image>./pocketcoder/cover.png</image>
</game>'
python3 /tmp/install_in_pygame.py pocketcoder "$ENTRY"
rm -f /tmp/install_in_pygame.py
curl -s -m 5 http://localhost:1234/reloadgames >/dev/null || echo "   (could not ask EmulationStation to reload; use Main Menu > Game Settings > Update Gamelists)"
REMOTE
)
SETUP_MSG="==> Checking the device, rendering a cover image and adding Pocket Coder to the Pygame menu"

if [[ $USE_ADB == 1 ]]; then
  echo "==> Copying Pocket Coder over adb to $DEST"
  adb get-state >/dev/null || { echo "ERROR: no device on adb"; exit 1; }
  adb shell "mkdir -p '$DEST' '$CONF'"
  for f in "${FILES[@]}"; do adb push "$f" "$DEST/" >/dev/null; done
  adb push "$HELPER" /tmp/install_in_pygame.py >/dev/null
  if [[ $INSTALL_KEY == 1 ]]; then
    echo "==> Installing the API key in $CONF/api_key"
    KEYTMP=$(mktemp)                       # mktemp makes it readable by you only
    trap 'rm -f "$KEYTMP"' EXIT
    printf '%s\n' "$ANTHROPIC_API_KEY" > "$KEYTMP"
    adb push "$KEYTMP" "$CONF/api_key" >/dev/null
    rm -f "$KEYTMP"
    adb shell "chmod 600 '$CONF/api_key' 2>/dev/null || true"
  fi
  echo "$SETUP_MSG"
  TMP=$(mktemp)
  printf '%s\n' "$REMOTE" > "$TMP"
  adb push "$TMP" /tmp/pocketcoder-setup.sh >/dev/null
  rm -f "$TMP"
  adb shell "bash /tmp/pocketcoder-setup.sh; rm -f /tmp/pocketcoder-setup.sh"
else
  echo "==> Copying Pocket Coder to $HOST:$DEST"
  "${SSH[@]}" "$HOST" "mkdir -p '$DEST' '$CONF'" || { echo "ERROR connecting over SSH"; exit 1; }
  "${SCP[@]}" "${FILES[@]}" "$HOST:$DEST/" || { echo "ERROR copying using SCP"; exit 1; }
  "${SCP[@]}" "$HELPER" "$HOST:/tmp/install_in_pygame.py" || { echo "ERROR copying using SCP"; exit 1; }
  if [[ $INSTALL_KEY == 1 ]]; then
    echo "==> Installing the API key in $CONF/api_key"
    printf '%s\n' "$ANTHROPIC_API_KEY" | "${SSH[@]}" "$HOST" \
      "umask 077; cat > '$CONF/api_key'; chmod 600 '$CONF/api_key' 2>/dev/null || true"
  fi
  echo "$SETUP_MSG"
  printf '%s\n' "$REMOTE" | "${SSH[@]}" "$HOST" bash -s || { echo "ERROR setting up the app over SSH"; exit 1; }
fi

echo "==> Done. Find 'Pocket Coder' under Pygame."
