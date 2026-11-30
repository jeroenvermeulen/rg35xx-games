#!/usr/bin/env python3
"""Fetch missing menu images for a Knulli / Batocera handheld.

Runs on your computer, not on the device. The device only needs a USB (adb)
or SSH connection; the images are downloaded by this computer.

  python3 tools/fetch_images.py                      # all systems, via adb
  python3 tools/fetch_images.py --systems snes,gba   # only some systems
  python3 tools/fetch_images.py --dry-run            # match only, change nothing
  python3 tools/fetch_images.py --ssh root@knulli.local

What it does:
  1. Copies every /userdata/roms/*/gamelist.xml from the device and finds
     games with no <image> (or whose image file is missing).
  2. Matches each game against the libretro-thumbnails collection
     (github.com/libretro-thumbnails): box art first, then a screenshot,
     then a title screen. Arcade short names (005.zip) are translated with
     EmulationStation's own arcaderoms.xml. PICO-8 carts get their built-in
     label picture instead.
  3. Downloads the matches (cached in ~/.cache/knulli-images, so a second run
     only downloads what's new), shrinks them to fit the 640x480 screen.
  4. Stops EmulationStation, backs up each gamelist.xml it changes to
     gamelist.xml.before-images-<timestamp>, adds the <image> entries,
     copies the images to <system>/images/, and starts EmulationStation again.

Needs: Python 3.9+, Pillow (pip install pillow), git, and adb or ssh/scp.
"""

import argparse
import base64
import concurrent.futures as cf
import difflib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    sys.exit("Pillow is missing: pip install pillow")

ROMS = "/userdata/roms"
ARCADE_NAMES = "/usr/share/emulationstation/resources/arcaderoms.xml"
ES_INIT = "/etc/init.d/S31emulationstation"
THUMBS = "https://github.com/libretro-thumbnails/{repo}.git"
RAW = "https://raw.githubusercontent.com/libretro-thumbnails/{repo}/{branch}/{path}"

# Knulli system folder -> libretro-thumbnails repositories to search, in order.
SYSTEMS = {
    "3do": ["The_3DO_Company_-_3DO"],
    "advision": ["Entex_-_Adventure_Vision"],
    "amigacd32": ["Commodore_-_CD32"],
    "amigacdtv": ["Commodore_-_CDTV"],
    "amstradcpc": ["Amstrad_-_CPC"],
    "arcadia": ["Emerson_-_Arcadia_2001"],
    "arduboy": ["Arduboy_Inc_-_Arduboy"],
    "atari2600": ["Atari_-_2600"],
    "atari5200": ["Atari_-_5200"],
    "atari7800": ["Atari_-_7800"],
    "atari800": ["Atari_-_8-bit_Family"],
    "atarist": ["Atari_-_ST"],
    "atomiswave": ["Atomiswave"],
    "c20": ["Commodore_-_VIC-20"],
    "c64": ["Commodore_-_64"],
    "cavestory": ["Cave_Story"],
    "cdi": ["Philips_-_CD-i"],
    "channelf": ["Fairchild_-_Channel_F"],
    "colecovision": ["Coleco_-_ColecoVision"],
    "crvision": ["VTech_-_CreatiVision"],
    "dreamcast": ["Sega_-_Dreamcast"],
    "fbneo": ["FBNeo_-_Arcade_Games", "MAME"],
    "fds": ["Nintendo_-_Family_Computer_Disk_System"],
    "gameandwatch": ["Handheld_Electronic_Game"],
    "gamecom": ["Tiger_-_Game.com"],
    "gamegear": ["Sega_-_Game_Gear"],
    "gb": ["Nintendo_-_Game_Boy"],
    "gba": ["Nintendo_-_Game_Boy_Advance"],
    "gbc": ["Nintendo_-_Game_Boy_Color", "Nintendo_-_Game_Boy"],
    "gmaster": ["Hartung_-_Game_Master"],
    "gp32": ["GamePark_-_GP32"],
    "gx4000": ["Amstrad_-_GX4000"],
    "intellivision": ["Mattel_-_Intellivision"],
    "jaguar": ["Atari_-_Jaguar"],
    "lynx": ["Atari_-_Lynx"],
    "mame": ["MAME", "FBNeo_-_Arcade_Games"],
    "mastersystem": ["Sega_-_Master_System_-_Mark_III"],
    "megadrive": ["Sega_-_Mega_Drive_-_Genesis"],
    "msx1": ["Microsoft_-_MSX", "Microsoft_-_MSX2"],
    "msx2": ["Microsoft_-_MSX2", "Microsoft_-_MSX"],
    "msx2+": ["Microsoft_-_MSX2", "Microsoft_-_MSX"],
    "n64": ["Nintendo_-_Nintendo_64"],
    "naomi": ["Sega_-_Naomi", "MAME"],
    "naomi2": ["Sega_-_Naomi_2", "MAME"],
    "nds": ["Nintendo_-_Nintendo_DS"],
    "neogeo": ["SNK_-_Neo_Geo", "FBNeo_-_Arcade_Games"],
    "neogeocd": ["SNK_-_Neo_Geo_CD"],
    "nes": ["Nintendo_-_Nintendo_Entertainment_System"],
    "ngp": ["SNK_-_Neo_Geo_Pocket"],
    "ngpc": ["SNK_-_Neo_Geo_Pocket_Color"],
    "o2em": ["Magnavox_-_Odyssey2"],
    "pcengine": ["NEC_-_PC_Engine_-_TurboGrafx_16", "NEC_-_PC_Engine_SuperGrafx"],
    "pcenginecd": ["NEC_-_PC_Engine_CD_-_TurboGrafx-CD"],
    "pico": ["Sega_-_PICO"],
    "pokemini": ["Nintendo_-_Pokemon_Mini"],
    "psp": ["Sony_-_PlayStation_Portable"],
    "psx": ["Sony_-_PlayStation"],
    "pv1000": ["Casio_-_PV-1000"],
    "quake": ["Quake"],
    "satellaview": ["Nintendo_-_Satellaview"],
    "saturn": ["Sega_-_Saturn"],
    "scv": ["Epoch_-_Super_Cassette_Vision"],
    "sega32x": ["Sega_-_32X"],
    "segacd": ["Sega_-_Mega-CD_-_Sega_CD"],
    "sg1000": ["Sega_-_SG-1000"],
    "snes": ["Nintendo_-_Super_Nintendo_Entertainment_System"],
    "spectravideo": ["Spectravideo_-_SVI-318_-_SVI-328"],
    "sufami": ["Nintendo_-_Sufami_Turbo"],
    "supergrafx": ["NEC_-_PC_Engine_SuperGrafx", "NEC_-_PC_Engine_-_TurboGrafx_16"],
    "supervision": ["Watara_-_Supervision"],
    "supracan": ["Funtech_-_Super_Acan"],
    "thomson": ["Thomson_-_MOTO"],
    "tic80": ["TIC-80"],
    "vectrex": ["GCE_-_Vectrex"],
    "videopacplus": ["Philips_-_Videopac", "Magnavox_-_Odyssey2"],
    "virtualboy": ["Nintendo_-_Virtual_Boy"],
    "vsmile": ["VTech_-_V.Smile"],
    "wswan": ["Bandai_-_WonderSwan", "Bandai_-_WonderSwan_Color"],
    "wswanc": ["Bandai_-_WonderSwan_Color", "Bandai_-_WonderSwan"],
    "xegs": ["Atari_-_8-bit_Family"],
    "xrick": ["Rick_Dangerous"],
    "zxspectrum": ["Sinclair_-_ZX_Spectrum"],
}
# Folders whose ROMs are named by MAME short name (005.zip).
ARCADE = {"mame", "fbneo", "naomi", "naomi2", "atomiswave", "neogeo"}
KINDS = {"boxart": "Named_Boxarts", "snap": "Named_Snaps", "title": "Named_Titles"}

# ---------------------------------------------------------------- device


class Device:
    """Runs commands on the handheld over adb (default) or ssh."""

    def __init__(self, ssh_host=None):
        self.ssh = ssh_host
        if not ssh_host and not shutil.which("adb"):
            sys.exit("adb not found (brew install android-platform-tools), or use --ssh HOST")

    def sh(self, cmd, check=True):
        argv = ["ssh", "-o", "LogLevel=ERROR", self.ssh, cmd] if self.ssh else ["adb", "shell", cmd]
        r = subprocess.run(argv, capture_output=True)
        if check and r.returncode != 0:
            sys.exit(f"device command failed: {cmd}\n{r.stderr.decode(errors='replace')}")
        return r.stdout

    def read(self, remote):
        """A file's bytes. Sent as base64: adb shell can mangle binary data, and this
        device's adbd doesn't support 'adb exec-out'."""
        quoted = "'" + remote.replace("'", "'\\''") + "'"
        return base64.b64decode(self.sh(f"base64 {quoted}", check=False))

    def start_es(self):
        """Start EmulationStation detached; a plain start dies when the adb/ssh session ends."""
        self.sh(f"setsid -f sh -c '{ES_INIT} start >/tmp/es-start.log 2>&1' </dev/null >/dev/null 2>&1; sleep 2",
                check=False)  # the sleep lets it detach before the session closes and kills it
        for _ in range(15):
            time.sleep(2)
            if self.sh("pidof emulationstation", check=False).strip():
                return True
        return False

    def pull(self, remote, local):
        argv = (["scp", "-q", "-o", "LogLevel=ERROR", f"{self.ssh}:{remote}", str(local)]
                if self.ssh else ["adb", "pull", remote, str(local)])
        subprocess.run(argv, check=True, capture_output=True)

    def push(self, local, remote):
        argv = (["scp", "-q", "-o", "LogLevel=ERROR", str(local), f"{self.ssh}:{remote}"]
                if self.ssh else ["adb", "push", str(local), remote])
        subprocess.run(argv, check=True, capture_output=True)

    def snapshot(self, work):
        """Copy all gamelists and a list of existing files to `work`."""
        self.sh(f"cd {ROMS} && find . -mindepth 2 -maxdepth 3 -type f > /tmp/fi-files.txt "
                f"&& tar cf /tmp/fi-gl.tar */gamelist.xml /tmp/fi-files.txt 2>/dev/null; true")
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True)
        self.pull("/tmp/fi-gl.tar", work / "gl.tar")
        with tarfile.open(work / "gl.tar") as t:
            t.extractall(work, filter="data")
        files = (work / "tmp/fi-files.txt").read_text(errors="replace").splitlines()
        return {f[2:] for f in files}  # strip "./"


# ---------------------------------------------------------------- names


def strip_ext(name):
    return re.sub(r"\.[A-Za-z0-9]{1,5}$", "", name)


def tags(name):
    return [t.strip().lower() for g in re.findall(r"[(\[]([^)\]]*)[)\]]", name) for t in g.split(",")]


GOODTOOLS = {"u": "usa", "e": "europe", "j": "japan", "w": "world", "ue": "usa", "ju": "usa",
             "f": "france", "g": "germany", "s": "spain", "i": "italy", "k": "korea"}


def title(name):
    """The name without (tags) [tags], with ', The' moved back to the front."""
    s = re.sub(r"\s*[(\[][^)\]]*[)\]]", "", strip_ext(name)).strip()
    s = re.sub(r"^(SS|DC|PS|PSX|SCD|MD)[-_ ]+(?=[A-Z])", "", s)  # 'SS-Clockwork Knight'
    m = re.match(r"^(.*?), (The|A|An)\b(.*)$", s)
    if m:
        s = f"{m.group(2)} {m.group(1)}{m.group(3)}"
    return s


ROMAN = {r: str(i) for i, r in enumerate(
    "ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi xvii xviii xix xx".split(), 2)}


def norm(name):
    """Lower-case words only, for comparing titles: 'Ghouls 'n Ghosts II' -> 'ghouls n ghosts 2'.
    libretro writes & : / etc. as _, so all punctuation becomes a space."""
    s = re.sub(r"[^a-z0-9]+", " ", title(name).lower()).split()
    s = [ROMAN.get(w, w) for w in s]
    return " ".join(s[1:] if s[:1] == ["the"] else s)


def numbers(text):
    """Numbers in a normalized title, so 'Madden NFL 96' never matches 'Madden NFL 95'."""
    return sorted(float(n) for n in re.findall(r"\d+", text))


def libretro_safe(name):
    return "".join("_" if c in '&*/:`<>?\\|"' else c for c in name)


def candidate_score(rom_name, cand):
    """Higher is better: same region / revision tags as the ROM, no betas."""
    want = {GOODTOOLS.get(t, t) for t in tags(rom_name)}
    have = set(tags(cand))
    score = 3 * len(want & have)
    for region, bonus in (("usa", 3), ("world", 3), ("europe", 2), ("japan", 1)):
        if region in have:
            score += bonus
            break
    if any(re.search(r"beta|proto|demo|sample|hack|pirate|unl", t) for t in have - want):
        score -= 6
    return score - len(cand) / 200


# ---------------------------------------------------------------- index


class Index:
    """File list of one libretro-thumbnails repo, without downloading images."""

    def __init__(self, repo, cache):
        self.repo = repo
        d = cache / "repos" / repo
        stamp = d / ".fetched"
        if not stamp.exists() or time.time() - stamp.stat().st_mtime > 30 * 86400:
            if d.exists():
                shutil.rmtree(d)
            r = subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout",
                                "--depth", "1", THUMBS.format(repo=repo), str(d)], capture_output=True)
            if r.returncode != 0:
                print(f"   ! could not fetch index of {repo}")
                self.branch, self.files = "master", {}
                return
            stamp.touch()
        self.branch = subprocess.run(["git", "-C", str(d), "rev-parse", "--abbrev-ref", "HEAD"],
                                     capture_output=True, text=True).stdout.strip()
        out = subprocess.run(["git", "-C", str(d), "-c", "core.quotePath=false", "ls-tree", "-r",
                              "--name-only", "HEAD"], capture_output=True, text=True).stdout
        self.files = {}   # kind -> {stem: path}
        self.norms = {}   # kind -> {norm: [stem]}
        self.firsts = {}  # kind -> {first word: [norm]}  (speeds up fuzzy search)
        for path in out.splitlines():
            kind, _, fname = path.partition("/")
            if kind not in KINDS.values() or not fname.lower().endswith(".png"):
                continue
            stem = fname[:-4]
            self.files.setdefault(kind, {})[stem] = path
            n = norm(stem)
            if n not in self.norms.setdefault(kind, {}):
                self.firsts.setdefault(kind, {}).setdefault(n.split(" ")[0], []).append(n)
            self.norms[kind].setdefault(n, []).append(stem)

    def find(self, kind, names, fuzzy):
        """Return (path, how) for the best match of any of `names`, or None."""
        files = self.files.get(kind, {})
        norms = self.norms.get(kind, {})
        for n in names:                                   # 1. exact libretro name
            stem = libretro_safe(strip_ext(n))
            if stem in files:
                return files[stem], "exact"
        for n in names:                                   # 2. same title, best region
            hits = norms.get(norm(n))
            if hits:
                return files[max(hits, key=lambda c: candidate_score(n, c))], "title"
        firsts = self.firsts.get(kind, {})
        for n in names:                                   # 3. title + subtitle / truncated name
            key, t = norm(n), title(n)
            if len(key) < 4:
                continue
            words = key.split(" ")
            sep = r"\s*(-|_|:)\s" if len(words) > 1 else r"\s+-\s"  # 'Sonic' must not match 'Sonic _ Knuckles'
            longer = [m for m in firsts.get(words[0], []) if m.startswith(key + " ")
                      and not m[len(key) + 1:].split(" ")[0].isdigit()]  # 'Soccer' is not 'Soccer 2'
            if len(words) == 1 and len(longer) > 1:
                longer = []  # 'Sonic' is a series, not one game
            hits = [s for m in longer for s in norms[m]
                    if len(t) >= 25 or re.match(re.escape(libretro_safe(t)) + sep, s, re.I)]
            # ...or the other way round: ROM 'Ristar - The Shooting Star', image 'Ristar'.
            # Not when other games share that short name ('Mickey Mouse', 'Tiny Toon Adventures').
            for m in firsts.get(words[0], []):
                if key.startswith(m + " ") and numbers(m) == numbers(key) and \
                        sum(o.startswith(m + " ") for o in firsts[words[0]]) <= 1:
                    hits += [s for s in norms[m] if re.match(
                        re.escape(libretro_safe(title(s))) + r"\s+-\s", libretro_safe(t), re.I)]
            if hits:
                return files[max(hits, key=lambda c: candidate_score(n, c) - len(c) / 20)], "prefix"
        if fuzzy:                                         # 4. near-identical spelling
            for n in names:
                key = norm(n)
                if len(key) < 6:
                    continue
                pool = [m for m in firsts.get(key.split(" ")[0], []) if numbers(m) == numbers(key)]
                close = difflib.get_close_matches(key, pool, n=1, cutoff=0.9)
                if close:
                    hits = norms[close[0]]
                    return files[max(hits, key=lambda c: candidate_score(n, c))], "fuzzy"
        return None


# ---------------------------------------------------------------- images


def open_image(data):
    """Open image bytes. Some libretro PNGs have broken extra chunks (e.g. two colour
    profiles) that Pillow rejects; retry with only the chunks needed to draw the picture."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
        return img
    except Exception:
        if not data.startswith(b"\x89PNG"):
            raise
    out, i = [data[:8]], 8
    while i + 8 <= len(data):
        n = int.from_bytes(data[i:i + 4], "big")
        if data[i + 4:i + 8] in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
            out.append(data[i:i + 12 + n])
        i += 12 + n
    img = Image.open(io.BytesIO(b"".join(out)))
    img.load()
    return img


def fit(img, max_size):
    img.thumbnail((max_size, max_size), Image.LANCZOS)
    return img


def save(img, dest_noext):
    """Save as JPEG when the image has no transparency (much smaller), else PNG."""
    if img.mode in ("RGBA", "LA", "P") and img.convert("RGBA").getextrema()[3][0] < 255:
        out = dest_noext.with_suffix(".png")
        img.convert("RGBA").save(out, optimize=True)
    else:
        out = dest_noext.with_suffix(".jpg")
        img.convert("RGB").save(out, quality=88, optimize=True)
    return out


def download(repo, branch, path, cache):
    """Download one thumbnail (cached). Follows git symlinks. Returns local path or None."""
    local = cache / "img" / repo / path
    if local.exists():
        return local
    for _ in range(3):  # a path may be a git symlink to another file in the repo
        url = RAW.format(repo=repo, branch=branch, path=urllib.parse.quote(path))
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    url, headers={"User-Agent": "knulli-fetch-images"}), timeout=60) as r:
                data = r.read()
        except Exception:
            return None
        if data.startswith(b"\x89PNG") or data[:3] == b"\xff\xd8\xff":
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(data)
            return local
        if len(data) < 512:  # symlink target text
            path = os.path.normpath(os.path.join(os.path.dirname(path), data.decode().strip()))
            continue
        return None
    return None


PICO8 = ["000000", "1d2b53", "7e2553", "008751", "ab5236", "5f574f", "c2c3c7", "fff1e8",
         "ff004d", "ffa300", "ffec27", "00e436", "29adff", "83769c", "ff77a8", "ffccaa",
         "291814", "111d35", "422136", "125359", "742f29", "49333b", "a28879", "f3ef7d",
         "be1250", "ff6c24", "a8e72e", "00b543", "065ab5", "754665", "ff6e59", "ff9d81"]


def pico8_label(text):
    """Render the 128x128 __label__ picture that .p8 carts carry, or None."""
    m = re.search(r"^__label__\n((?:[0-9a-v]{128}\n?){128})", text, re.M)
    if not m:
        return None
    img = Image.new("RGB", (128, 128))
    px = img.load()
    for y, row in enumerate(m.group(1).split()):
        for x, c in enumerate(row):
            px[x, y] = tuple(bytes.fromhex(PICO8[int(c, 32)]))
    return img.resize((384, 384), Image.NEAREST)


# ---------------------------------------------------------------- gamelists


def missing_images(gl_path, system, files):
    """Games in a gamelist with no image, or an image path that doesn't exist."""
    out = []
    for g in ET.parse(gl_path).getroot().iter("game"):
        p = (g.findtext("path") or "").strip()
        if not p:
            continue
        img = (g.findtext("image") or "").strip()
        if img.startswith(ROMS + "/"):
            img = img[len(ROMS) + 1:]
        else:
            img = f"{system}/{os.path.normpath(img)}"
        if img in files:
            continue
        out.append((p, (g.findtext("name") or "").strip()))
    return out


def add_images(gl_path, images):
    """Set <image> for each path in `images` ({gamelist path: image path}). Returns count."""
    tree = ET.parse(gl_path)
    n = 0
    for g in tree.getroot().iter("game"):
        p = (g.findtext("path") or "").strip()
        if p in images:
            el = g.find("image")
            if el is None:
                el = ET.Element("image")
                name = g.find("name")
                g.insert(list(g).index(name) + 1 if name is not None else len(g), el)
            el.text = images[p]
            n += 1
    ET.indent(tree, "\t")
    tree.write(gl_path, encoding="utf-8", xml_declaration=True)
    return n


# ---------------------------------------------------------------- main


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ssh", metavar="HOST", help="use ssh/scp (e.g. root@knulli.local) instead of adb")
    ap.add_argument("--systems", help="comma-separated system folders (default: all supported)")
    ap.add_argument("--art", default="boxart,snap,title",
                    help="kinds of picture to try, in order (default: boxart,snap,title)")
    ap.add_argument("--no-fuzzy", action="store_true", help="skip near-identical-spelling matches")
    ap.add_argument("--max-size", type=int, default=480, help="longest image side in pixels (default 480)")
    ap.add_argument("--jobs", type=int, default=16, help="parallel downloads (default 16)")
    ap.add_argument("--cache", type=Path, default=Path.home() / ".cache/knulli-images")
    ap.add_argument("--dry-run", action="store_true", help="show matches, change nothing on the device")
    args = ap.parse_args()

    kinds = [KINDS[k.strip()] for k in args.art.split(",")]
    only = set(args.systems.split(",")) if args.systems else None
    dev = Device(args.ssh)
    args.cache.mkdir(parents=True, exist_ok=True)
    work = args.cache / "work"

    print("==> Reading gamelists from the device")
    files = dev.snapshot(work)
    systems = sorted(p.parent.name for p in work.glob("*/gamelist.xml"))
    if only:
        systems = [s for s in systems if s in only]

    arcade = {}
    if any(s in ARCADE for s in systems):
        dev.pull(ARCADE_NAMES, work / "arcaderoms.xml")
        for r in ET.parse(work / "arcaderoms.xml").getroot().iter("rom"):
            if r.get("name"):
                arcade[r.get("id")] = r.get("name")

    stage = work / "stage"
    log = open(work / "matches.log", "w")
    index_cache = {}
    jobs, plan = [], {}  # plan: system -> {gamelist path: image path}
    total = found = 0
    for system in systems:
        todo = missing_images(work / system / "gamelist.xml", system, files)
        if not todo:
            continue
        if system == "pico8":
            repos = []
        elif system not in SYSTEMS:
            print(f"   {system}: {len(todo)} without image, no image source for this system, skipped")
            continue
        else:
            repos = SYSTEMS[system]
        indexes = [index_cache.get(r) or index_cache.setdefault(r, Index(r, args.cache)) for r in repos]
        hits = 0
        for path, name in todo:
            stem = strip_ext(os.path.basename(path))
            names = [name, stem] if name else [stem]
            if system in ARCADE:
                names = [n for n in (name, arcade.get(stem), stem) if n]
            elif re.fullmatch(r"[a-z0-9_]{2,12}", stem) and name:  # e.g. 'data.zip' -> use title
                names = [name]
            dest = stage / system / "images" / f"{stem}-image"
            match = None
            if system == "pico8":
                match = ("pico8", path)
            else:
                for kind in kinds:
                    for idx in indexes:
                        m = idx.find(kind, names, not args.no_fuzzy)
                        if m:
                            match = (idx, m[0])
                            log.write(f"{system}\t{m[1]}\t{path}\t{idx.repo}/{m[0]}\n")
                            break
                    if match:
                        break
            total += 1
            if match:
                hits += 1
                jobs.append((system, path, dest, match))
            else:
                log.write(f"{system}\tNONE\t{path}\t{name}\n")
        found += hits
        print(f"   {system}: {hits} of {len(todo)} matched")
    log.close()
    print(f"==> {found} of {total} games without an image have a match (details: {work / 'matches.log'})")
    if args.dry_run or not jobs:
        return

    print(f"==> Downloading and resizing {len(jobs)} images")
    if stage.exists():
        shutil.rmtree(stage)

    def work_one(job):
        system, path, dest, (src, ref) = job
        try:
            if src == "pico8":
                data = dev.read(f"{ROMS}/pico8/{ref[2:] if ref.startswith('./') else ref}")
                if data.startswith(b"\x89PNG"):  # a .p8.png cart: the file is its own picture
                    img = open_image(data).convert("RGB")
                    img = img.resize((img.width * 2, img.height * 2), Image.NEAREST)
                else:
                    img = pico8_label(data.decode(errors="replace").replace("\r", ""))
            else:
                local = download(src.repo, src.branch, ref, args.cache)
                img = open_image(local.read_bytes()) if local else None
            if img is None:
                return None
            dest.parent.mkdir(parents=True, exist_ok=True)
            out = save(fit(img, args.max_size), dest)
            return system, path, f"./images/{out.name}"
        except Exception as e:
            print(f"   ! {system}/{path}: {e}")
            return None

    done = 0
    with cf.ThreadPoolExecutor(args.jobs) as pool:
        for i, r in enumerate(pool.map(work_one, jobs), 1):
            if r:
                plan.setdefault(r[0], {})[r[1]] = r[2]
                done += 1
            if i % 250 == 0:
                print(f"   {i}/{len(jobs)}")
    print(f"   {done} images ready")
    if not done:
        return

    print("==> Stopping EmulationStation (it rewrites gamelists when it exits)")
    dev.sh(f"{ES_INIT} stop", check=False)
    time.sleep(3)
    try:
        files = dev.snapshot(work / "fresh")  # re-read: ES may have just saved play counts
        stamp = time.strftime("%Y%m%d-%H%M%S")
        bundle = work / "bundle.tar"
        changed = 0
        with tarfile.open(bundle, "w") as t:
            for system, images in plan.items():
                gl = work / "fresh" / system / "gamelist.xml"
                changed += add_images(gl, images)
                t.add(gl, f"{system}/gamelist.xml")
                for img in (stage / system / "images").iterdir():
                    t.add(img, f"{system}/images/{img.name}")
        backups = " ".join(f"cp -n {s}/gamelist.xml {s}/gamelist.xml.before-images-{stamp};" for s in plan)
        print(f"==> Copying {done} images to the device")
        dev.push(bundle, "/userdata/fi-bundle.tar")
        dev.sh(f"cd {ROMS} && {backups} tar xf /userdata/fi-bundle.tar && rm /userdata/fi-bundle.tar && sync")
        print(f"   {changed} gamelist entries updated; backups: gamelist.xml.before-images-{stamp}")
    finally:
        print("==> Starting EmulationStation")
        if not dev.start_es():
            print(f"   ! EmulationStation did not start; on the device run: {ES_INIT} start")
    print("==> Done")


if __name__ == "__main__":
    main()
