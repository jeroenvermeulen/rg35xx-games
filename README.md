# RG35XX games

Small games and tools for the Anbernic RG35XX-2024 running [Knulli](https://knulli.org).

- **Neon Bricks** - a neon brick-breaker in pygame.
- **ROM Shelf** - browse a ROM catalogue on the handheld and install games, box art included.
- **Pocket Coder** - a coding agent on the handheld, powered by Claude or a server of your own: ask it to explain, fix or change the games here.
- **Pocket Tracker** - a MOD / S3M / XM / IT player with a tracker-style pattern view and scopes; plays songs from Modland.
- **Retrotrivia** - a retrogaming quiz by lbrpdx that comes with Batocera / Knulli, copied from the device.
- **Amber's Quest** - a platform game that Pocket Coder made on the handheld.
- **Teletekst** - a viewer for NOS Teletekst that Pocket Coder made on the handheld.

Everything installs under Knulli's **Pygame** system, ROM Shelf, Pocket Coder and Teletekst included.

Every app takes `--help` (or `-h`) and prints its command line options.

## Setting up a computer

The games, their `--windowed` and `--screenshot` modes, and the tests need pygame. Make a virtualenv in `.venv` with the same Python and pygame as the handheld (Python 3.12, pygame 2.5.2):

```sh
brew install python@3.12        # once; pygame 2.5.2 has no wheels for newer Pythons
./tools/setup_venv.sh           # creates .venv from requirements.txt (--fresh starts over)
source .venv/bin/activate       # then the python3 commands below use it
python3 -m unittest discover -s tests -v
```

## Installing everything onto an SD card

Each app's `deploy.sh` installs it over SSH (or adb). To set up a card without the handheld, for example a freshly flashed one, put the card in the computer. Knulli's data partition mounts as **SHARE** (exFAT) and holds what the device sees as `/userdata`. Then:

```sh
.venv/bin/python tools/install_to_sd.py                     # card at /Volumes/SHARE
.venv/bin/python tools/install_to_sd.py --only neonbricks,amber
diskutil eject /Volumes/SHARE
```

It does what the deploy scripts do: it copies each app to `roms/pygame/<name>`, renders `cover.png` with the computer's pygame, and adds the menu entries to the `gamelist.xml` files, backing each one up as `gamelist.xml.before-<name>` first. Retrotrivia ships with Knulli, so it's only copied when the card lacks it. A card that still has ROM Shelf, Pocket Coder or Teletekst under **Tools** gets them moved to Pygame, as `deploy.sh` does on the device. Running the script again only renders the covers again: it doesn't add menu entries twice or copy unchanged files.

- **Files changed on the device.** A file on the card that differs from the repo copy (Pocket Coder may have changed it) is moved to `system/backups/sd-install-<time>/` before it's replaced, and the script names it. Copy such changes into the repo first (see `AGENTS.md`).
- **macOS `._` files.** macOS writes `._name` metadata files next to files on exFAT, and EmulationStation would list `._game.pygame` as a game. The script deletes them in `roms/pygame` and `roms/tools`. If you copy anything onto the card with Finder, run it again (or `dot_clean -m /Volumes/SHARE/roms`) before ejecting.
- Pocket Tracker's cover is rendered from the repo folder, where it finds the libxmp that `setup_venv.sh` builds. Without it, the cover shows the "libxmp is missing" screen.

## Neon Bricks

A neon brick-breaker written in Python with pygame. It installs as a game of Knulli's **Pygame** system, which already includes pygame, so there's nothing to compile.

- 8 hand-made levels, then endless generated ones
- Bricks: cyan = 1 hit, pink = 2 hits, gold = 3 hits, steel can't be broken, red explosive bricks chain-react
- Combos raise a score multiplier (x2 to x5)
- Power-ups: **W**ide, **M**ulti-ball, **L**aser, **C**atch, **S**low, **+** extra life
- Extra life every 10,000 points; the high score is saved on the device
- Background music, switched on or off from the title and pause menus (the setting is saved). Each level has its own track; after level 8 they start over. All are CC0 from OpenGameArt:
  - Title screen: "80s Mysterywave" by desertdev
  - Levels 1-8: "Midnight Drive" by congusbongus ([OpenGameArt](https://opengameart.org/content/midnight-drive)), "Space City" by mintodog, "Slampe" by fupi, "Cyber Runner" by ansimuz, "Lost in the Snow Wave" by hatmix, "Ganymede" by congusbongus, "All the Fight Left" by holizna, "Boss Fight 2" by ansimuz
  - A missing track is skipped and the current one keeps playing. Without `midnight_drive.ogg` a synthesized tune plays instead
- All sound effects are generated at startup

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

The script copies the game and its music (`midnight_drive.ogg` and the `music` folder) to `/userdata/roms/pygame/neonbricks/`. It then renders a cover image, adds the game to the Pygame `gamelist.xml` (backing it up to `gamelist.xml.before-neonbricks` first) and asks EmulationStation to reload its game list. Look for the game under **Pygame**.

Knulli's Pygame system also turns controller buttons into key presses (Select becomes Space, Start becomes Enter, and so on). While a controller is connected the game ignores the keyboard, except for Alt+F4, Knulli's exit hotkey, so presses don't count twice.

If the device doesn't have your SSH key, the script asks for the password. To use `sshpass` instead, run `export SSHPASS=...` first.

### Develop

```sh
python3 neonbricks/neonbricks.pygame --windowed                             # needs pygame 2
python3 neonbricks/neonbricks.pygame --headless --autoplay --frames 20000   # smoke test, no display needed
python3 neonbricks/neonbricks.pygame --screenshot shot.png
```

When the game is started from EmulationStation, its errors go to `/userdata/system/logs/es_launch_stderr.log` on the device.

## ROM Shelf

An on-device browser for the [romspedia.com](https://www.romspedia.com), [emu-land.net](https://www.emu-land.net), [romsgames.net](https://www.romsgames.net) and [planetemu.net](https://www.planetemu.net/en/) catalogues. Search by name or browse by console, look at box art, and press **A** to download a game: the ROM is unpacked into the right console folder, the cover goes into the menu, and EmulationStation is asked to reload its lists. No PC involved.

Only consoles this RG35XX has an emulator for are shown. ROM Shelf reads Knulli's own `/usr/share/emulationstation/es_systems.cfg`, which only lists a system when the image actually contains one of its emulators, and drops the systems the H700 cannot emulate (PS2, GameCube, Wii, Xbox, 3DS and friends).

### Sources

The catalogue you browse is the **source**. It is a first-class part of the app: the home screen has a **SOURCE** tile that names the active one, and **A** on it opens the **sources** screen, where every catalogue is listed with a short description and the active one is marked. From the home or consoles screen, **X** opens the same picker and **L1/R1** switches source in place. The choice applies to search, the console list and the details, and the detail screen names the source the box art and description came from.

ROM Shelf remembers the source and the text in the search bar between runs (in `/userdata/roms/.romshelf/settings.json`); `--source` on the command line overrides the saved source.

The **archive.org** source browses the Internet Archive sets themselves, so it lists every system ROM Shelf has a set for: about 80, including many no store covers (Famicom Disk System, Satellaview, Pokémon Mini, Neo Geo Pocket, Vectrex, Odyssey 2, Channel F, Supervision, Mega Duck, Atari 800, ZX Spectrum, Amstrad CPC, Apple II and more). Its file names are the games' titles, and box art comes from libretro-thumbnails. Searching needs every console's file list, so while archive.org is the active source ROM Shelf downloads them in the background (lists already on the card first, the three biggest last; ZX Spectrum's 17,000 games take about half a minute). A search covers whatever is loaded so far and says so (*searched 52 of 84 consoles*); after the first run the lists are on the card for 14 days and every search covers everything. Arcade systems (MAME, FBNeo, Neo Geo) aren't included: their ROM sets must match the emulator version exactly. Many of the smaller systems need a BIOS in `/userdata/bios` (for MAME-run ones, the machine's own `.zip`); ROM Shelf names the missing file when you install.

### Which part comes from where

- **Titles, covers, descriptions, regions, sizes and ratings** come from the source's public catalogue pages (the same ones their own search boxes read). emu-land and planetemu show a screenshot where the others have box art, and emu-land serves its pages behind an [Anubis](https://github.com/TecharoHQ/anubis) browser check; the app's non-browser user agent is allowed through, and the app says so in its log if that ever changes. When a store renames a game, the no-intro match still works: emu-land's alternate titles are tried as well, and titles that use the same words in another order (e.g. *Adventures of Captain Comic, The* vs the no-intro *Captain Comic - The Adventure*) are accepted.
- **planetemu.net** lists its games under their No-Intro names (so *Super Mario World (USA)* matches the archive.org file exactly) and gives the file name and size. Its covers are AVIF screenshots, which some pygame builds cannot decode; when they cannot, the app shows no cover for that game.
- **The cover in the menu** comes from [libretro-thumbnails](https://github.com/libretro-thumbnails) when it has box art for the exact No-Intro / Redump file that was downloaded, and from the source otherwise. The store covers aren't always the box's real shape: romspedia.com stretches every cover to the same portrait size, so a landscape SNES or N64 box looks squashed from the sides. When libretro has no art for a game, a cover in that stretched shape is put back in the console's box shape (wide for SNES and N64, square for PlayStation, Dreamcast and GBA, tall for PSP).
- **The ROM file** comes from the Internet Archive's no-intro sets (for PSP, a Redump set: disc images are catalogued by Redump, not No-Intro, under the same naming style). The stores hand out their own download links only after an invisible reCAPTCHA (or, for emu-land, a JavaScript download button), and their `robots.txt` disallows those download paths; an app on a handheld can neither solve that challenge nor should work around it. Archive.org serves the no-intro sets directly, one archive per game, so the download button does the same job without touching anyone's access control.

Supported consoles (the rest are still browsable, marked **browse only**). Only systems this handheld has an emulator for are listed at all:

| Console | Knulli folder | Archive item(s) | Archive |
|---|---|---|---|
| SNES | `snes` | `No-Intro_Super_Nintendo_SNES` | zip |
| NES | `nes` | `No-Intro_NES` | zip |
| Game Boy | `gb` | `nointro-nintendo-gameboy` | zip |
| Game Boy Color | `gbc` | `No-Intro_GBC` | 7z* |
| Game Boy Advance | `gba` | `No-Intro_GBA` | 7z* |
| Nintendo DS | `nds` | `No-Intro_DS_Collection`, `..._Part_2` | zip |
| Nintendo 64 | `n64` | `No-Intro_N64_Collection` | zip |
| Genesis / Mega Drive | `megadrive` | `no-intro_md` | zip |
| Master System | `mastersystem` | `no-intro_sms` | zip |
| Game Gear | `gamegear` | `no-intro_gg` | zip |
| Sega CD | `segacd` | `sega-mega-sega-cd-redump-collection` (Redump) | chd |
| 32X | `sega32x` | `nointro.32x` | 7z* |
| Atari 2600 | `atari2600` | `nointro-2600` | zip |
| Atari 5200 | `atari5200` | `nointro.atari-5200` | 7z* |
| Atari 7800 | `atari7800` | `nointro.atari-7800` | 7z* |
| Atari Lynx | `lynx` | `No-Intro_AAL-LYX` | 7z* |
| Atari Jaguar | `jaguar` | `No-Intro_AAJ-J` | 7z* |
| Atari ST | `atarist` | `No-Intro_AAS` | 7z* |
| Commodore 64 | `c64` | `nointro.c64` | 7z* |
| MSX | `msx1` | `No-Intro_M-MSX` | 7z* |
| MSX2 | `msx2` | `No-Intro_M-MSX2` | 7z* |
| PC Engine / TurboGrafx-16 | `pcengine` | `nointro.tg-16` | 7z* |
| Virtual Boy | `virtualboy` | `NoIntroVirtualBoy` | zip |
| WonderSwan | `wswan` | `nointro.ws` | 7z* |
| WonderSwan Color | `wswanc` | `nointro.wsc` | 7z* |
| ColecoVision | `colecovision` | `NoIntro-Coleco` | zip |
| Intellivision | `intellivision` | `No-Intro_M-I` | 7z* |
| PSP | `psp` | `ef_sony_psp_part_1of3`, `..._2of3`, `..._3of3` (Redump) | zip |
| PlayStation | `psx` | `ef_Sony_PlayStation1_Redump_Collection_1of4` … `_4of4` (Redump) | zip |
| Saturn | `saturn` | `sega-saturn-redump-collection` (Redump) | chd |
| Dreamcast | `dreamcast` | `sega-dreamcast-redump-collection` (Redump) | chd |
| 3DO | `3do` | `3do-redump-collection` (Redump) | chd |
| PC Engine CD | `pcenginecd` | `nec-pc-engine-cd-turbografx-cd-redump-collection` (Redump) | chd |
| Neo Geo CD | `neogeocd` | `snk-neo-geo-cd-redump-collection` (Redump) | chd |
| CD-i | `cdi` | `philips-cd-i-redump-collection` (Redump) | chd |

A `chd` set holds one compressed disc image per game, which the emulators load as it is: it is saved straight into the console folder, nothing is unpacked.

\* These sets only exist as one `.7z` per game in the archive. They are hidden automatically when the device has no `7z`/`bsdtar` to unpack them; the zip sets are unpacked in Python and need nothing extra.

### Install

```sh
./romshelf/deploy.sh                                  # root@knulli.local
./romshelf/deploy.sh --adb                            # over USB instead
KNULLI_HOST=root@192.168.0.192 ./romshelf/deploy.sh   # or use a specific host
```

The script copies the app to `/userdata/roms/pygame/romshelf/romshelf.pygame`, renders `cover.png`, adds the app to the Pygame `gamelist.xml` (backing it up to `gamelist.xml.before-romshelf`) and asks EmulationStation to reload. Look for **ROM Shelf** under **Pygame**. `tools/install_in_pygame.py` does the menu part, for Pocket Coder too.

For a while ROM Shelf and Pocket Coder were installed under **Tools**, as `/userdata/roms/tools/<name>/` with a launcher `<name>.sh`. Deploying again moves them back. The Tools menu entry and the launcher go away, and the play count and play time come along. The old folder goes too: it's deleted when it matches the new copy, and otherwise moved to `/userdata/system/backups/tools-<name>-<time>/`, with the files that differ named.

### Controls

| Action | Handheld |
|---|---|
| Move / scroll (hold to keep scrolling) | D-pad / stick |
| Select / type a letter | A |
| Back / delete a letter (from results: to where the search started) | B |
| Space (in the on-screen keyboard) | X |
| Clear the query | Y |
| Page up / page down | L1 / R1 |
| Open the search keyboard | Start |
| Open the source picker | X (home or consoles) |
| Switch source in place | L1 / R1 (home or consoles) |
| Refresh the menu & exit (home / done screen) | Y |
| Remove a game (remove screen) | hold A |
| Keep / delete its saves (remove screen) | X |
| Quit immediately | Select + Start (or Knulli's exit hotkey) |

The on-screen keyboard is QWERTY with the number row on top, the same order as Knulli's own keyboard. **A** types the highlighted key, **B** deletes, **X** types a space, **Y** clears the query, **START** searches and **SELECT** closes the keyboard.

The **SOURCE** tile on the home screen (and **X** from the home or consoles screen) opens the source picker, where **A** applies a source, **B** leaves it unchanged and **L1/R1** move the highlight. On the home and consoles screens **L1/R1** switch source without opening the picker.

Consoles are shown as a two-column grid: the D-pad moves across and down it.

From a search result list, **B** (or **SELECT**) returns to where you opened the search: the home screen, or the console list if you started searching from there. **START** on the results reopens the keyboard with your query so you can refine it.

When you browse a console on emu-land or planetemu, **L1/R1** step through its A–Z groups (plus **Top** for emu-land), because that is how those catalogues list their games.

### What an install does

1. Finds the matching file in the console's no-intro or Redump set (same title handling as `tools/fetch_images.py`: region tags, `Title, The`, `&` vs `_`, no sequels; plus alternate titles and same-words-in-another-order titles, so a store rename still installs; and a brand in front is ignored, so *Toy Story 3* finds Redump's *Disney-Pixar Toy Story 3*).
2. Downloads the archive to `/userdata/roms/.romshelf/tmp` and checks free space first. A dropped connection resumes where it stopped instead of starting over, which matters for PSP images of up to 1.8 GB.
   Before unpacking, the unpacked size is checked against the free space too, because a disc image can be several times bigger than its zip.
3. Unpacks it into `/userdata/roms/<system>/`. Single-file systems keep one ROM; disc systems (cue + bin) get a subfolder. Paths in the archive are flattened, so a zip cannot write outside the folder.
4. Saves the box art to `/userdata/roms/<system>/images/<rom>-image.jpg` (`.png` when the source has transparency, `.webp` when the catalogue serves WebP) - the same place Knulli's scraper uses.
5. Adds a `<game>` entry to that system's `gamelist.xml`, after backing it up to `gamelist.xml.before-romshelf-<timestamp>`.
6. Schedules EmulationStation's menu reload for when you leave ROM Shelf. ES blocks its reload while a game is running, so a helper waits for the app to exit and only then refreshes the lists. The done screen tells you what to look for and under which console.

If the ROM is already in the folder, nothing is downloaded again: the file is kept, its box art and menu entry are refreshed, and the app reports **Already on disk** instead of stopping.

### Removing a game

**MY GAMES** on the home screen lists the console folders that have games, with how many and how much space they take. Open one to see its games with their box art, pick a game and press **A**. The confirm screen lists everything that will go, and you **hold A** to remove it. A tap does nothing, so the press that opened the screen can't delete anything. It removes:

- the ROM and every file it names: a `.cue`'s tracks, an `.m3u`'s discs and their tracks. A game in its own folder (a disc game ROM Shelf installed) takes the folder with it.
- its art, video and manual in `images/`, `videos/` and `manuals/`, both the files its menu entry names and the usual `<rom>-image.png`, `-thumb`, `-marquee`, `-video.mp4` names.
- its `<game>` entry in `gamelist.xml` (with its play count and favourite), after a `.before-romshelf-<timestamp>` backup.
- its saves in `/userdata/saves/<system>/`: battery saves, memory cards, save states and their screenshots. Press **X** to keep them.
- its per-game settings in `/userdata/system/knulli.conf` (lines like `snes["Game.sfc"].core=...`) and its line in any custom collection.

Another game's files are never touched. A game whose name starts the same way (*Super Mario World 2*) keeps its art and saves, and when two ROMs share a name (`Game.sfc` and `Game.smc`), the art and saves both use stay. Menu entries whose ROM is already gone show up as *ROM gone - leftovers only*, so their art, saves and entry can be cleaned up the same way. The Pygame, Ports and Tools folders aren't listed, so the apps themselves can't be removed from here. The menu updates when you leave ROM Shelf.

### Disc games

- **Multi-disc games.** Redump keeps every disc as its own file. When the match is one disc of a set, ROM Shelf downloads all of them. On systems whose menu shows `.m3u` playlists (read from `es_systems.cfg`; on the RG35XX: PlayStation, Saturn, Sega CD and Dreamcast) it also writes `<game>.m3u` and adds only that to the menu: EmulationStation hides the discs a playlist lists, and the emulator swaps discs from its menu. On the other systems each disc gets its own menu entry, *Game (Disc 1)*, *Game (Disc 2)*.
- **BIOS files.** 3DO (`panafz10.bin`), PC Engine CD (`syscard3.pce`), Neo Geo CD (`neocd/front-sp1.bin` or another Neo Geo CD BIOS) and CD-i (`cdimono1.zip`) only start with a BIOS in `/userdata/bios`. ROM Shelf never downloads one; the details and done screens say which file is missing. PlayStation, Saturn and Dreamcast run without one (their emulators ship a replacement).
- **Names.** Redump titles some games "Japanese title ~ English title" (*Ryuuko no Ken 2 ~ Art of Fighting 2*); either half matches. A store's own disc label (*Resident Evil 2 - Disc #1*, *Disc 1 of 2*) is ignored, since every disc is fetched anyway.
- **Space.** A CHD needs only its own size free; a zip needs room for the zip and what it unpacks to, which is checked again before unpacking.

### When something is not in the set

Archive.org items come and go, and no-intro sets do not always contain every title the store lists. Drop a `sources.json` in `/userdata/roms/.romshelf/` to point a console at another item (one or more identifiers, as shown on the item's archive.org page):

```json
{
  "snes": ["No-Intro_Super_Nintendo_SNES"],
  "psx": ["my-playstation-zip-set"]
}
```

Any item works as long as it has **one archive per game** (`.zip`, `.7z` or `.rar`, or the bare ROM file) and the usual no-intro names. An entry can also name a folder in the item (`"item/Games/"`) or the files inside one big zip in it (`"item/set.zip/folder/"`): archive.org lists a zip's contents and serves single files out of it, so one game is still one small download. The app reads the item's file list once per launch and caches it for 14 days in `/userdata/roms/.romshelf/meta/`.

### Notes and troubleshooting

- The device needs Wi-Fi for the catalogue, the covers and the download. The catalogue and file list are read again only when their cache expires, so browsing is quick afterwards.
- Cover images are cached in `/userdata/roms/.romshelf/covers/`, so going back to a page does not download them twice.
- Every install, error and stack trace is appended to `/userdata/roms/.romshelf/romshelf.log`. The **Not installed** screen shows the short version.
- If a game doesn't show up in the menu, quit ROM Shelf: the app asks EmulationStation to reload the lists as it exits. Restarting EmulationStation always picks it up too.
- The app is a game itself, so it cannot reload the menu while it is on screen; that is why the reload is deferred to the exit.
- To undo a gamelist change, with EmulationStation stopped (`/etc/init.d/S31emulationstation stop`, then `start`) copy the `.before-romshelf-*` backup over `gamelist.xml`.
- If the screen stays black after a scripted restart, start EmulationStation again: `setsid -f sh -c '/etc/init.d/S31emulationstation start' </dev/null >/dev/null 2>&1`.
- **Only download games you own.** That is what the notice on the home screen is for.

### Develop

```sh
# on a computer with pygame 2 (and 7z or bsdtar for .7z items)
python3 romshelf/romshelf.pygame --windowed --roms /tmp/test-roms
python3 romshelf/romshelf.pygame --windowed --source emuland --roms /tmp/test-roms
python3 romshelf/romshelf.pygame --headless --demo --screen results \
    --roms /tmp/test-roms --screenshot results.png --wait 6   # render a screen
python3 -m unittest discover -s tests -v                      # tests
```

`--screen` accepts `home`, `keyboard`, `results`, `detail`, `consoles`, `sources`, `install`, `done`, `error`, `library`, `games` and `remove` (the last three read the real folders under `--roms` unless `--demo` is given); `--source` picks `romspedia`, `emuland`, `romsgames`, `planetemu` or `archive` (default: the one used last); `--offline` keeps every request off the network. Set `ROMSHELF_FONT_DIR` to a folder with `DejaVuSans.ttf` and `DejaVuSans-Bold.ttf` so desktop screenshots use the device's font. The app writes its cache and log under `--roms`, so a desktop run never touches a real device.

## Pocket Coder

A coding agent that runs on the handheld itself. Ask it to explain, fix or change the games in the Pygame folder, or to make a new one. You type with the on-screen keyboard or pick a ready-made prompt ("Make neonbricks a little harder."). The answer streams onto the screen, and nothing changes on the device until you approve it with A.

It's a small agent written for the device, not Claude Code. Claude Code is a terminal app made for a real keyboard, while this one is built around a gamepad and a 640×480 screen. It talks to a language model using only Python's standard library, so nothing has to be installed on the device. Coding runs on the [Claude API](https://platform.claude.com), on OpenAI, or on an OpenAI-compatible server of your own (LM Studio, Ollama, vLLM, ...): the menu's **Coding API** screen picks a provider, and its API key field holds that provider's key. Word guesses work the same way (**Word-guess API**). The two screens can run on different providers, and each keeps its own model per provider. With Claude it needs Wi-Fi and an API key, and usage is billed to that key; the top bar shows what the current chat has cost so far. A server of your own needs no key and doesn't bill.

### Install

```sh
./pocketcoder/deploy.sh                       # copies the app and adds it to the menu
./pocketcoder/deploy.sh --adb                 # over USB instead
```

The script copies the app to `/userdata/roms/pygame/pocketcoder/` and adds it to the Pygame `gamelist.xml`, as for ROM Shelf. Look for **Pocket Coder** under **Pygame**. An install under **Tools** from a while ago is moved back, as described for ROM Shelf.

The script checks that the device can reach `api.anthropic.com` over verified HTTPS (only needed when coding runs on Claude). It installs no key: Pocket Coder starts without one, and you type a Claude key into the menu's **Coding API** screen, where it is kept in `settings.json`. With a server of your own, skip the key entirely.

### Controls

| | handheld | keyboard |
|---|---|---|
| write a message | A / Start | Enter |
| scroll / page | D-pad, L1 / R1 | arrows, Q / E |
| jump to the newest line | X | C |
| stop the agent | B | X |
| menu: new chat, effort, auto-approve | Menu or Select (Menu also on the keyboard screen) | Backspace |
| quit | Select + Start | Backspace + Enter |

On the keyboard screen, A types the highlighted key, B deletes (hold it and, after a second, it deletes whole words), X adds a space and Y takes the best suggestion. Left and right wrap around a row, so `q` to `p` is one press. The keyboard is meant to feel like a phone's:

- **The suggestion bar** above the keys has three slots, the best in the middle. Y (Tab on a desktop keyboard) takes the middle one and adds a space. To pick another, press up from the number row and pick it with A. While you type a word, the bar offers ways to finish it, ranked by how common the word is, how often you sent it, the chat, and how well it follows the words before it. Between words (after a space, a comma or a full stop, and at the start) it guesses the next word.
- **Phrases.** Pocket Coder remembers the messages you send. When the last words you typed match something you sent before, the right-hand slot (in blue) offers the next few words of that sentence, ending with its full stop if the sentence ended there. Taking it inserts them all. Those sentences also make the next-word guesses follow what you wrote. Two very common words like "of the" don't start a phrase.
- **Autocorrect.** When the word you typed isn't a word and one likely typo away is, the bar shows `"what you typed" | fix | another word`, with the fix outlined in gold. A space or `.,?!` then puts the fix in. B right after that undoes it, and Pocket Coder treats that word as a word from then on (so does picking `"what you typed"`). Keys next to each other on the keyboard, and a key pressed twice, count as the likeliest typos, because that is how a d-pad misses. `dont` becomes `don't` and `i` becomes `I`. It leaves alone words you have sent twice, words in the chat, words that are the start of a longer word, and anything that looks like code: capitals or digits inside a word, `_`, or a word right after `/`, `.` or `` ` ``. **Autocorrect** in the menu turns it off.
- **Capitals** come by themselves at the start of the message and after `. ` `! ` `? ` or a new line, like on a phone. SHIFT on the keyboard capitalizes the next letter; pressed twice quickly it locks capitals (the key then says CAPS) until you press it again. When the bar is empty, Y toggles shift.
- **Punctuation**: two spaces after a word make `. `, and a full stop, comma, `?`, `!`, `:` or `;` typed right after a suggestion's space goes before that space (`level, `).
- **L1 / R1** step through your last messages, newest first, and then the ready-made prompts.

What you send is kept in `words.json` in the config folder (its words, which word follows which, and the last 200 messages), so it carries over to new chats.

**Language** in the settings picks the language of Pocket Coder: English or Dutch (Nederlands). It's English until you change it. In Dutch:

- The suggestions, next-word guesses, autocorrect and ready-made prompts are Dutch, and the word guesser is told to guess in Dutch. English words still count as words, so "game over" isn't "fixed", but they rank below the Dutch ones. Two common words written as one ("balsnelheid") are left alone too.
- The agent answers in Dutch, and gives a new game Dutch text on its screens. It keeps the language of a game that already exists.
- The keyboard gets an **éë** key next to `#+=`, which opens a page of accented letters. You rarely need it: typing a word without its accents finds it ("ideee" offers "ideeën"), and autocorrect puts them in ("geinstalleerd" becomes "geïnstalleerd"). "een" stays as it is, with "één" on the bar. A capital ij becomes IJ ("IJs").
- Pocket Coder learns from your Dutch messages separately, in `words-nl.json`.
- The menus, settings, approval cards, button hints and status line are Dutch too. Error messages, such as those from an API, stay in English, and so does what the agent's tools report to the model.

The texts are in `UI_NL` in `pocketcoder.pygame`. A new text on a screen goes through `tr("...")` and needs a line there; a test names the ones that are missing.

When the cursor rests between words for a moment, Pocket Coder also asks the word guesser for the next word, sending the draft and the last few thousand characters of the chat. By default that's Claude Haiku 5.5; **Word-guess API** below points it at a server of your own. Its guesses go first on the bar when they arrive (usually after about a second), so they follow the whole sentence and the conversation, and they still count as you start typing that word. While the bar is highlighted it doesn't change under you until the draft does. With Claude Haiku these requests cost little ($0.10 / $0.50 per million tokens; roughly a third of a cent per message) and are added to the cost in the top bar. **Word guesses** in the menu turns them off. Both switches are kept in `settings.json`.

**Word-guess API** in the menu picks where the guesses come from. Its first row is the **Provider**: Claude, OpenAI, or one of five custom slots for a server of your own. The **API key** field holds that provider's key (Claude's key, or the server's Bearer token), and a custom provider also has a **Server URL** (for example `http://127.0.0.1:8000/v1`) you type with the on-screen keyboard (START finishes a field, SELECT cancels it). The server is asked with the OpenAI-compatible chat completions API: `POST {url}/chat/completions` with `Authorization: Bearer <key>`. The **Model** row is this screen's model for the picked provider; for a custom provider A opens the list the server reports at `GET /models` to pick from (for OpenRouter, the 10 most used models of the week come first and the rest follow by name), and when the list can't be had, A types the name by hand. The key is shared with the **Coding API** screen (one key per provider), but each screen keeps its own model per provider. Everything is kept in `settings.json` like the other switches, a plain JSON file you can edit by hand over SSH or on the SD card (the key sits there in plain text, like the chat does).

**Coding API** in the menu does the same for the coding itself: the same **Provider** row (Claude, OpenAI, or a custom server — LM Studio, Ollama, vLLM, anything that speaks the OpenAI-compatible chat completions API with streaming and tool calls), the same **API key** and **Server URL** fields and the same model list from `GET /models`; the request is the same `POST {url}/chat/completions` with `Authorization: Bearer <key>`, with the agent's tools mapped onto OpenAI tool calls. The key is the one the **Word-guess API** screen uses for that provider, but the model is this screen's own. With a custom provider and a URL set, Pocket Coder needs no Anthropic key at all, and the cost in the top bar stays at $0.00 because your own server doesn't bill. A change takes over at once, unless the agent is mid-turn (then stop it with B first). Like everything else it is kept in `settings.json`.

The big word lists are `pocketcoder/words.txt` (English) and `pocketcoder/words-nl.txt` (Dutch), most frequent words first, which `deploy.sh` copies next to the app; without them only a few hundred built-in words are known. `tools/make_wordlist.py` makes them from [wordfreq](https://github.com/rspeer/wordfreq) (word data CC BY-SA 4.0); its header says how to run it. L2 / R2 move the text cursor left and right (Home / End on a desktop keyboard), so you can fix a typo mid-sentence: typing and deleting happen at the cursor. Start sends, and Select goes back with the draft kept. On the approval card, A allows, B says no (the agent stops and waits for you), and Y allows every edit, or every command, from then on (the menu has the same switches, **Allow all edits** and **Allow all commands**, to turn them off again). Like **Word guesses**, they are kept in `settings.json` in the config folder, so they stay as you left them when you quit, come back or start a new chat.

### What the agent can and can't do

- **Read** files under `/userdata`, with one exception: Pocket Coder's own folder, `/userdata/system/.pocketcoder`, which holds the key.
- **Write** only inside `/userdata/roms/pygame`: the games, ROM Shelf and Pocket Coder itself. An edit to Pocket Coder's own code that wouldn't compile is refused before you're asked, so a typo can't stop it from starting; other mistakes can, and then `./pocketcoder/deploy.sh` or the backup below puts it right. Changes to Pocket Coder take effect the next time you start it. Paths are resolved (including `..` and symlinks) before that check. Every edit asks first. The original file is copied to `/userdata/system/.pocketcoder/backups/<time>/` before the first change in a chat.
- **Run commands** in the Pygame folder with a 60 second limit. A short list of read-only commands runs without asking: `ls`, `cat`, `grep`, `find`, `head`, `tail`, `wc` and a few more. They must be plain words, with no pipes, redirects, `$`, unquoted globs or paths into the key folder, and a recursive `grep` must stay inside the workspace. Any other command asks first. Commands get no screen (SDL's dummy video and audio drivers), so a game started from a command can't take over the display. The API key is removed from their environment.

With Claude, the coding model is Claude Opus 5.5 with adaptive thinking; the menu sets the effort (`low` to `xhigh`, default `medium`). A server of your own runs whatever model you pick. The chat is saved after every turn in `/userdata/system/.pocketcoder/chat.json` and comes back the next time you start the app. "New chat" clears it. Errors go to `pocketcoder.log` in the same folder.

### Develop

```sh
python3 pocketcoder/pocketcoder.pygame --windowed --workspace /tmp/pc/ws \
    --read-root /tmp/pc --config /tmp/pc/cfg         # starts without a key; set one
                                                     # in the app's Coding API screen
python3 pocketcoder/pocketcoder.pygame --demo --screen approve --screenshot approve.png \
    --config /tmp/pc/cfg                             # render a screen
python3 -m unittest tests.test_pocketcoder -v        # tests; uses a local fake of the API
```

`--screen` accepts `chat`, `compose`, `approve`, `menu` and `setup`. On a desktop with no controller, the keyboard types straight into the message box. Set `POCKETCODER_FONT_DIR` to a folder with the DejaVu fonts so screenshots look like they do on the device.

## Pocket Tracker

A music module player that looks like the trackers the songs were written in. While a MOD, S3M, XM or IT plays, the pattern scrolls past a cursor row, every channel has an oscilloscope and a VU meter, and the instrument list lights up as instruments are played. The position, pattern, row, speed and BPM boxes follow the song. It plays modules; it doesn't edit them.

- **Playback** is done by [libxmp](https://xmp.sourceforge.net), which Knulli already ships (`/usr/lib/libxmp.so.4`, the library SDL_mixer uses for modules). Pocket Tracker loads it with ctypes and renders one tick at a time on a thread of its own, which keeps 0.2 s of sound queued on an SDL audio device (`SDL_QueueAudio`). SDL's audio thread only reads that queue, so the sound doesn't wait for the screen. pygame's mixer is only a fallback: its `Channel.queue` needs Python's GIL at the end of every chunk, and while the main loop holds it the player can skip part of a chunk. libxmp also hands over the pattern data and each channel's sample, volume and position, which is what the display is drawn from. Every tick is timestamped, so the screen shows the row you hear.
- **Scopes** draw each channel's actual sample data at its playback rate. The **VU meters** follow the sample's level times the channel volume.
- **Notes and effects** are written the FastTracker 2 way for every format: FT2 octaves, hex rows and instruments, and FT2 effect letters (an S3M `A06` shows as `F06`).
- **Up to 64 channels.** With 4 channels each cell shows note, instrument, volume and effect, with the instrument list beside the pattern. More channels get narrower cells. Above 16, the view shows 12 channels at a time and follows the selected one.

### Where the music comes from

- **Three sample songs** come with the app, in `pockettracker/samples/`. They are original tunes made for this repo and released under CC0, so they can be shared freely. `tools/make_sample_mods.py` writes them, synthesizing every instrument (pulse and saw leads, a plucked string, a bell, a detuned pad and a drum kit), so the songs depend on nothing else:
  - *Pocket Overture*: 4-channel MOD in A minor with arpeggio chords, 57 s.
  - *Cartridge Funk*: 4-channel MOD that swings by setting speed 7 and 5 on alternate rows (watch the Speed box), 50 s.
  - *Stardust Drift*: 8-channel S3M with slow pads and a bell answered by an echo channel, 77 s.
- **[Modland](https://ftp.modland.com)**, a free public archive of over 500,000 modules. The first visit downloads its file list (`allmods.zip`, about 6 MB) and keeps the ProTracker, Scream Tracker 3, FastTracker 2 and Impulse Tracker entries, about 160,000 songs, in `cache/modland_index.txt`. Browse by format and artist, search all four formats by words in the path (title, file name or artist), or pick a random song. Songs download one at a time into `downloads/<format>/<artist>/`. Modland has no robots.txt restrictions and serves plain files. (The Mod Archive was considered, but its robots.txt disallows both search and downloads for automated clients.)
- **Modules in `/userdata/music`** are listed too, if there are any.

### Install

```sh
./pockettracker/deploy.sh          # over SSH to root@knulli.local
./pockettracker/deploy.sh --adb    # over USB
```

The script copies the app and the sample songs to `/userdata/roms/pygame/pockettracker/`, checks that libxmp is there, renders `cover.png` and adds the app to the Pygame `gamelist.xml` (backing it up to `gamelist.xml.before-pockettracker`). Downloads, the Modland index and `settings.json` on the device are left alone. Look for **Pocket Tracker** under **Pygame**.

### Controls

| Action | Handheld | Keyboard |
|---|---|---|
| Play / pause | A | Space / Z |
| Back to the lists (the music keeps playing) | B | X |
| Previous / next pattern in the song | D-pad left / right | arrows |
| Pick a channel | D-pad up / down | arrows |
| Mute the channel | X | C |
| Solo the channel (again: all on) | Y | V |
| Previous / next song | L1 / R1 | Q / E |
| Mode: play all, repeat song, shuffle | Select | Backspace / Tab |
| Help | Start | Enter |
| Quit | Select + Start (or Knulli's exit hotkey) | Backspace + Enter |

In the lists, A plays, B goes back, L1/R1 page and Start opens the player. In the Modland lists, X downloads without playing. In the artist list, left/right jump to the next initial. In My modules, Y twice deletes a downloaded song. **Random** on the home screen (left/right picks the format) downloads a random song, then another when it ends, like a radio. A song from a list is followed by the next one in that list, or a random one from it in shuffle mode.

### Develop

```sh
./tools/setup_venv.sh                                 # builds libxmp into .venv/lib (needs cmake)
python3 pockettracker/pockettracker.pygame --windowed
python3 pockettracker/pockettracker.pygame --screenshot shot.png \
    --play pockettracker/samples/stardust_drift.s3m --at 20   # the player 20 s in
python3 tools/make_sample_mods.py                     # rewrite the sample songs
```

Without libxmp the app still starts and says it can't play, and the player tests are skipped. The app looks for libxmp in the usual system places, in `.venv/lib`, and at `$POCKETTRACKER_LIBXMP`. `--data DIR` keeps downloads, the index and settings somewhere other than next to the app. Errors go to `cache/pockettracker.log`.

On the RG35XX a player frame takes about 10 ms (the budget is 16.7). Each pattern is rendered once and scrolled, the next one a few rows per frame before it shows (all at once, a long XM pattern takes over 100 ms), the panels are cached, and libxmp needs 1-2% of the CPU to mix even 24-channel IT files. If the speaker ever runs dry, `cache/pockettracker.log` says how often per song ("N audio dropouts").

## Retrotrivia

A trivia game about retro games, by [lbrpdx](https://github.com/lbrpdx/retrotrivia). It comes preinstalled with Batocera / Knulli. This copy was taken from the handheld's `/userdata/roms/pygame/retrotrivia`. It's LGPL v3, and [retrotrivia/README.md](retrotrivia/README.md) is the author's own and must stay unchanged.

`retrotrivia/media/` holds the menu image and manual, which live outside the game folder on the device: `/userdata/roms/pygame/images/retrotrivia.png` and `/userdata/roms/pygame/manuals/retrotrivia-manual.pdf`. The game's `gamelist.xml` entry points at them.

## Amber's Quest

A platform game that Pocket Coder wrote on the handheld. Amber runs and jumps through eight worlds, finds colored keys for the doors of the same color, collects coins (100 = extra life) and shoots magic sparks at slimes, bats and spiky hedgehogs. Slimes and bats can be stomped; hedgehogs can't. D-pad runs, A or B jumps (hold for higher), Y, X or R1 shoots, Start pauses, Select+Start quits.

The sound effects are synthesized at startup. The music is rendered once into `music.wav` next to the game, and the high score and music setting go to `save.json`; neither is in the repo.

There's no deploy script yet. On the device it lives in `/userdata/roms/pygame/amber/`, with an entry in the Pygame `gamelist.xml`. To try it on a computer:

```sh
.venv/bin/python amber/amber.pygame --windowed
.venv/bin/python amber/amber.pygame --screenshot cover.png --title   # the menu image
```

## Maple Hop

A road-and-river crossing game that Pocket Coder wrote on game-joppe (it started out as "crossyroad"). A red panda hops through an autumn forest: dodge the cars, ride the logs across the rivers, and wait when the red lights flash and the train horn sounds. D-pad hops, up and down move through the menus, A picks, B goes back, Start pauses, Y turns the music on or off while paused, and Select+Start or Menu+Start quits. The menu entry's description is in Dutch; the game itself is in English. `--help` lists the controls.

The sound effects are synthesized at startup. The music is `music.mp3` (Kevin MacLeod, CC BY 4.0, see `CREDITS.txt`), and the best score goes to a file named `record` next to the game, which isn't in the repo. `cover.png` was rendered on the device and is kept in the repo (`git add -f`), because the game has no screenshot mode; `tools/update_cover.sh maplehop` renders it again.

There's no deploy script yet. On the device it lives in `/userdata/roms/pygame/maplehop/`, with an entry in the Pygame `gamelist.xml`.
To install a new version, copy `maplehop.pygame` over the one on the device, after checking that the device copy hasn't changed (see `AGENTS.md`). To try it on a computer, in a window, with the keyboard (arrow keys hop, Space picks, Enter or Esc pauses, M turns the music on or off while paused, Backspace+Enter quits):

```sh
.venv/bin/python maplehop/maplehop.pygame --windowed
```

The keyboard only counts when no controller is connected, because Knulli also sends every controller button as a key press. Off the handheld, the text uses DejaVu Sans, Verdana or Arial, whichever the computer has.

## Teletekst

A viewer for NOS Teletekst that Pocket Coder wrote on the handheld. It loads pages live from `teletekst-data.nos.nl` over Wi-Fi and draws them in the teletext colours and block graphics, 40x25 cells on the 640x480 screen. A page stays cached for a minute and the page on screen reloads itself every minute.

D-pad left/right flips pages, up/down shows subpages, L1/R1 picks a link or colour key and A opens it, B goes back, X types a page number (up/down changes a digit), Y reloads, Start goes to page 100, Menu shows help, Select+Start quits. On a computer, digit keys type a page number and Escape quits.

```sh
./teletekst/deploy.sh          # over SSH
./teletekst/deploy.sh --adb    # over USB
.venv/bin/python teletekst/teletekst.pygame --windowed            # on a computer
.venv/bin/python teletekst/teletekst.pygame --screenshot cover.png  # the menu image
```

`--screenshot FILE` renders page 100 (or `--page N`) to a PNG and exits, without opening a display, since Knulli's SDL has no headless video driver. Without a connection, or with `--offline`, it renders a built-in sample index page instead, marked "voorbeeldpagina, geen verbinding". The deploy script makes the menu image this way on the handheld, so the cover shows page 100 as it was at install time. Off the handheld, where DejaVu Sans Mono is missing, it uses another monospace font (Menlo or Courier).

Pocket Coder made it under **Tools**, as `tools/teletekst` with the launcher `tools/teletekst.sh`. The deploy script moves it to Pygame the way it moved ROM Shelf and Pocket Coder back: the Tools entry and launcher go, and the old folder is deleted (or kept in `/userdata/system/backups` if it differs).

## Menu images for the Pygame games

[tools/update_cover.sh](tools/update_cover.sh) makes a new menu image for a game that's already on the handheld, for example one made or changed with Pocket Coder. It works over SSH:

```sh
KNULLI_HOST=root@game-joppe.local SSHPASS="$(cat ~/.config/knulli/sshpass-225)" \
    ./tools/update_cover.sh maplehop       # the title screen, 1 second in
./tools/update_cover.sh neonsnake 4.5      # 4.5 seconds in
./tools/update_cover.sh neonsnake 20 "--demo --mode 1p"   # with arguments for the game
```

It runs a temporary copy of the game on the device with [pocketcoder/headless.py](pocketcoder/headless.py), so nothing shows on the screen and the saves stay as they are. It then replaces `cover.png`, adds the image to the menu entry if it had none, and reloads the menu.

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

## Making a handheld feel new

Before giving a handheld away, [tools/fresh_start.sh](tools/fresh_start.sh) clears what the last owner left behind and keeps the games and apps. It removes play counts, last played, play time and favorites from the menus, game saves, screenshots, the apps' high scores and settings, Pocket Tracker's downloads, ROM Shelf's last search, Pocket Coder's chats and learned words, RetroArch's history, and logs. [tools/fresh_start_device.py](tools/fresh_start_device.py) does the work on the device, and its `--help` gives the full list.

```sh
export KNULLI_HOST=root@192.168.1.225 SSHPASS="$(cat ~/.config/knulli/sshpass-225)"
./tools/fresh_start.sh                         # list what would go, changes nothing
./tools/fresh_start.sh --apply                 # back up, then clear
./tools/fresh_start.sh --apply --adb           # over USB instead
```

- **Backup.** `--apply` first copies everything it will change to `~/knulli-backups/<host>-<time>.tar.gz` on the computer. To undo, unpack it on the device from `/` with EmulationStation stopped.
- **Options.** `--keep-saves`, `--keep-favorites`, `--keep-chats` (keep Pocket Coder's chats, for example as a demo of how a game was made), and `--forget-api-key` (also delete Pocket Coder's `settings.json`, which holds the API keys; without it, the keys stay and are never copied into the backup).
- **Only reported.** Wi-Fi networks, the hostname and RetroAchievements or scraper logins are listed (passwords as "(set)") but not changed. Change them in the device's own menus. Forget Wi-Fi last, because it ends the SSH connection.
- **Pygame apps.** In each app's folder it removes files named like `save.json`, `settings.json`, `hiscore.txt`, `record` or `highscores.json`, plus `downloads/`. Check the dry-run list for a new game that keeps something else under one of those names. Pocket Coder's API keys (`settings.json`) and its `fallback/` copy of itself stay.
- **Half-removed apps.** A folder in `roms/pygame` or `roms/tools` with no `.pygame`, `.py` or `.sh` file in it is deleted. So are the menu entries of apps whose file is gone, along with menu images that only they used.
