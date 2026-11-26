# RG35XX games

Small games for the Anbernic RG35XX-2024 running [Knulli](https://knulli.org).

## Neon Bricks

A neon brick-breaker written in Python with pygame. It installs as a game of Knulli's **Pygame** system, which already includes pygame, so there's nothing to compile.

- 8 hand-made levels, then endless generated ones
- Bricks: cyan = 1 hit, pink = 2 hits, gold = 3 hits, steel can't be broken, red explosive bricks chain-react
- Combos raise a score multiplier (x2 to x5)
- Power-ups: **W**ide, **M**ulti-ball, **L**aser, **C**atch, **S**low, **+** extra life
- Extra life every 10,000 points; the high score is saved on the device
- All sound effects are generated at startup, so there are no asset files

| Action | Handheld | Keyboard |
|---|---|---|
| Move paddle | D-pad / stick | Arrow keys |
| Move faster | Hold L1 / R1 | Hold Shift |
| Launch ball / fire laser / confirm | A | Space / Z |
| Pause menu | Start | Enter / Esc |
| Quit | Select + Start (or Knulli's exit hotkey) | Backspace + Enter |

### Install

With SSH enabled on the device (Knulli: Network Settings):

```sh
./deploy.sh                                  # root@knulli.local
KNULLI_HOST=root@192.168.0.192 ./deploy.sh   # or use a specific host
```

The script copies the game to `/userdata/roms/pygame/neonbricks/neonbricks.pygame`. It then renders a cover image, adds the game to the Pygame `gamelist.xml` (backing it up to `gamelist.xml.before-neonbricks` first) and asks EmulationStation to reload its game list. Look for the game under **Pygame**.

Knulli's Pygame system also turns controller buttons into key presses (Select becomes Space, Start becomes Enter, and so on). While a controller is connected the game ignores the keyboard, except for Alt+F4, Knulli's exit hotkey, so presses don't count twice.

If the device doesn't have your SSH key, the script asks for the password. To use `sshpass` instead, run `export SSHPASS=...` first.

### Develop

```sh
python3 neonbricks/neonbricks.pygame --windowed                             # needs pygame 2
python3 neonbricks/neonbricks.pygame --headless --autoplay --frames 20000   # smoke test, no display needed
python3 neonbricks/neonbricks.pygame --screenshot shot.png
```

When the game is started from EmulationStation, its errors go to `/userdata/system/logs/es_launch_stderr.log` on the device.

## Menu images for your ROMs

[tools/fetch_images.py](tools/fetch_images.py) adds box art to games that show up in the menu without a picture. It runs on your computer. The device only needs to be connected; it doesn't need Wi-Fi.

```sh
brew install android-platform-tools        # once, for adb
pip install pillow                         # once
# Knulli: enable ADB, then connect the handheld by USB (use a data cable, and the OTG port)
adb devices                                # should list the device

python3 tools/fetch_images.py --dry-run    # see what would match, changes nothing
python3 tools/fetch_images.py              # download and install
python3 tools/fetch_images.py --systems snes,gba
python3 tools/fetch_images.py --ssh root@knulli.local   # over the network instead of USB
```

Run it again after adding ROMs: games that already have an image are skipped, and downloads are cached in `~/.cache/knulli-images`.

How it works:

- **Source.** Images come from [libretro-thumbnails](https://github.com/libretro-thumbnails), one GitHub repo per system. The script tries box art, then a screenshot, then a title screen (`--art` changes the order). It reads each repo's file list with a blobless `git clone`, so there's no GitHub API rate limit. thumbnails.libretro.com was empty when this was written, so files are fetched from `raw.githubusercontent.com`.
- **Matching.** Most ROMs use No-Intro names (`Super Metroid (Japan, USA) (En,Ja).sfc`), which libretro also uses. When the name differs, the script compares titles without the (region) tags and picks the closest region. It also handles GoodTools tags like `(U) [!]`, "Title, The", `&` vs `_`, and `II` vs `2`. A last pass allows tiny spelling differences, but never a different number, so Madden '96 can't get the '95 cover. Arcade short names (`005.zip`) are translated with the device's own `/usr/share/emulationstation/resources/arcaderoms.xml`. PICO-8 carts get the label picture stored inside the `.p8` file.
- **Check the result.** Every match and every miss is listed in `~/.cache/knulli-images/work/matches.log` (`system`, how it matched: `exact` / `title` / `prefix` / `fuzzy` / `NONE`, ROM, image). `prefix` and `fuzzy` are the ones worth a glance.
- **Install.** Images are resized to fit 480×480 (JPEG unless they have transparency) and go to `<system>/images/<rom>-image.jpg`, the same place Knulli's own scraper uses. EmulationStation is stopped while the gamelists are edited, because it rewrites them when it exits. Each changed `gamelist.xml` is first backed up to `gamelist.xml.before-images-<timestamp>`.
- **Adding a system.** Add the Knulli folder name and its libretro repo name(s) to `SYSTEMS` at the top of the script. Folders with no mapping are reported as skipped.
- **Undo.** On the device, copy the `.before-images-*` backup over `gamelist.xml` (with EmulationStation stopped: `/etc/init.d/S31emulationstation stop`, then `start`).

Notes on this device (Knulli, Batocera 42, RG35XX): over USB, `adb devices` shows it as serial `0123456789`, model `Nexus_4`. Those are Knulli's placeholder USB values. `adb exec-out` doesn't work, so read binary files with `adb shell base64 FILE`. Anything started from `adb shell` is killed when the session closes, so EmulationStation is restarted with `setsid -f sh -c '/etc/init.d/S31emulationstation start' </dev/null >/dev/null 2>&1; sleep 2`. If the screen stays black after a run, run that command. Knulli's built-in scraper (TheGamesDB / ArcadeDB) found almost nothing for these ROM sets, which is why this script exists.
