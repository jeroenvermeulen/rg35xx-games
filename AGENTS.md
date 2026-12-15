# Notes for coding agents

## The device may have newer code than this repo

Pocket Coder (`pocketcoder/`) is a coding agent that runs on the handheld. It can
edit any file under `/userdata/roms/pygame` on the device (so ROM Shelf and
Pocket Coder itself too), and create new games there. Those edits exist only on
the device until someone copies them back.

So the copy in this repo may be out of date, and every `deploy.sh` overwrites the
device copy. Deploying without checking first throws away the on-device edits.

### Before you edit a game or app

1. Fetch the device copy of the files you're about to change:

   | Repo | Device |
   |---|---|
   | `neonbricks/neonbricks.pygame` | `/userdata/roms/pygame/neonbricks/neonbricks.pygame` |
   | `romshelf/romshelf.pygame` | `/userdata/roms/pygame/romshelf/romshelf.pygame` |
   | `pocketcoder/pocketcoder.pygame` | `/userdata/roms/pygame/pocketcoder/pocketcoder.pygame` |
   | `pocketcoder/words.txt` | `/userdata/roms/pygame/pocketcoder/words.txt` |
   | `pocketcoder/words-nl.txt` | `/userdata/roms/pygame/pocketcoder/words-nl.txt` |
   | `pockettracker/pockettracker.pygame` | `/userdata/roms/pygame/pockettracker/pockettracker.pygame` |
   | `retrotrivia/*` | `/userdata/roms/pygame/retrotrivia/*` (no deploy script yet) |
   | `amber/amber.pygame` | `/userdata/roms/pygame/amber/amber.pygame` (no deploy script yet) |
| `maplehop/*` | `/userdata/roms/pygame/maplehop/*` (no deploy script yet) |
   | `teletekst/teletekst.pygame` | `/userdata/roms/pygame/teletekst/teletekst.pygame` |

   For a while ROM Shelf and Pocket Coder were installed under Tools, and
   Pocket Coder could change that folder too (it made Teletekst there). If
   `/userdata/roms/tools/romshelf`, `/userdata/roms/tools/pocketcoder` or
   `/userdata/roms/tools/teletekst` still exists, diff that copy too:
   the next deploy takes it away (into `/userdata/system/backups` when it
   differs from what's deployed).

   Over USB (adb):

   ```sh
   adb pull /userdata/roms/pygame/neonbricks/neonbricks.pygame /tmp/device-neonbricks.pygame
   # if adb pull fails: adb shell base64 FILE | base64 -d > OUT   (adb exec-out doesn't work)
   ```

   Over SSH:

   ```sh
   SSHPASS="$(cat ~/.config/knulli/sshpass)" sshpass -e scp -o PubkeyAuthentication=no \
       root@knulli.local:/userdata/roms/pygame/neonbricks/neonbricks.pygame /tmp/device-neonbricks.pygame
   ```

2. Diff it against the repo copy. If they differ, the device has changes that
   aren't in the repo. Copy the device version into the repo and commit it on
   its own (for example "Neon Bricks: changes made on the device with Pocket
   Coder") before you start your own edits. That way your work builds on what's
   on the device, and the history shows which changes came from where. If the
   repo also has changes the device lacks (an older deploy), merge the two
   rather than picking one side.

3. Look for games Pocket Coder created: list `/userdata/roms/pygame` (and
   `/userdata/roms/tools`, from when it could write there) and compare with the
   folders here. A new game or tool the user wants to keep belongs in the repo
   as its own folder.

4. Then make your edits, run the tests for the program you changed, and
   deploy. The programs don't depend on each other, so run only that
   program's test file, not the whole suite. The system `python3` has no
   pygame: use the venv (create it with `./tools/setup_venv.sh` if it's
   missing):

   ```sh
   .venv/bin/python -m unittest tests.test_romshelf -v
   ```

   | You changed | Test module |
   |---|---|
   | `romshelf/` | `tests.test_romshelf` |
   | `pocketcoder/` | `tests.test_pocketcoder` |
   | `pockettracker/` | `tests.test_pockettracker` |
   | `teletekst/` | `tests.test_teletekst` |
   | `tools/install_in_pygame.py` | `tests.test_install_in_pygame` |

   A program with no test file (Neon Bricks, Neon Snake, Retro Trivia, Amber,
   Maple Hop) has no
   tests to run.

If the device can't be reached (it's often not on Wi-Fi, and may not be plugged
in), say so before editing, and don't deploy over the device copy without
checking it first.

### Pocket Coder backups

Before its first change to a file in a chat, Pocket Coder saves the original in
`/userdata/system/.pocketcoder/backups/<time>/<path>`. These show what a file
looked like before an on-device edit, which helps when you merge. Don't read or
copy anything else from `/userdata/system/.pocketcoder`: the `settings.json` there
holds the user's API keys.

## Every app supports --help

Every app in this repo must accept `--help` (or `-h`): print the module
docstring, which lists all command line options, and exit before opening a
window or starting audio. When you add or change a command line option, add
it to the app's docstring too, so `--help` stays complete. New apps follow
the same pattern from the start.

## Every app quits on Menu+Start

Every app must let the user force-quit it with Menu+Start (Select+Start works
too), in either press order, from any screen. The check runs before the app's
own handling of Menu and Start, so the combo wins over, say, Pocket Coder's
menu or Teletekst's help. New apps follow this from the start, and document
the combo in their help or hints ("Select/Menu+Start quit").

Buttons on this device: Select=9, Start=10, Menu=11. Two patterns, depending
on how the app reads input:

- An `Input` class that polls events (Neon Bricks, ROM Shelf, Pocket Coder,
  PocketTracker, Amber): a `quit_combo()` checked in the main loop right
  after `input.poll()`:

  ```python
  def quit_combo(self):
      return ((self.down("select", "menu") and self.hit("start"))
              or (self.down("start") and self.hit("select", "menu")))
  ```

- An app that handles `JOYBUTTONDOWN` events directly (Snake, Teletekst):
  a `held` set, checked on every button down:

  ```python
  if "START" in self.held and ({"SELECT", "MENU"} & self.held):
      self.running = False
  ```

## Reaching the device

The RG35XX-2024 runs Knulli. Use adb when it's plugged in over USB. SSH needs a
password: put `SSHPASS="$(cat ~/.config/knulli/sshpass)"` in front of a
`deploy.sh` call, and never print the password. See `README.md` for each app's
install steps.

There may be more than one device, each with its own password file:

| Device | Password file |
|---|---|
| `knulli.local` | `~/.config/knulli/sshpass` |
| `game-joppe.local` | `~/.config/knulli/sshpass-225` |

Point the deploy scripts at the right device with `KNULLI_HOST=root@<host>` and
set `SSHPASS` from the matching file, for example:

```sh
SSHPASS="$(cat ~/.config/knulli/sshpass-225)" KNULLI_HOST=root@game-joppe.local \
    ./pocketcoder/deploy.sh
```

Check what's actually installed on the device before deploying (list
`/userdata/roms/pygame` over SSH); the two devices don't necessarily have the
same games.
