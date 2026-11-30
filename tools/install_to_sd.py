#!/usr/bin/env python3
"""Install every game and tool in this repo onto a Knulli SD card mounted on this computer.

    .venv/bin/python tools/install_to_sd.py                  # card at /Volumes/SHARE
    .venv/bin/python tools/install_to_sd.py /Volumes/SHARE --install-key
    .venv/bin/python tools/install_to_sd.py --only neonbricks,amber

For when the handheld isn't on Wi-Fi or USB: take the SD card out and put it in
the computer. Knulli's data partition shows up as SHARE (exFAT); it holds what
the device sees as /userdata, so roms/ here is /userdata/roms there.

For each app it does what the app's deploy.sh does over SSH:
  - copies the app's files (no __pycache__) to roms/pygame/<name> or, for ROM
    Shelf and Pocket Coder, roms/tools/<name>;
  - renders cover.png with this computer's pygame (run it with .venv's Python;
    the fonts differ a little from the device's);
  - adds the menu entry to the system's gamelist.xml (backed up first), for the
    tools with the launcher script, through install_as_tool.py.

A file on the card that differs from the repo copy (Pocket Coder may have
changed it on the device) is moved to system/backups/sd-install-<time>/ before
it's replaced, and the script names it. Copy such changes back into the repo
first (see AGENTS.md). Retrotrivia ships with Knulli, so it's only copied when
the card doesn't have it.

--install-key writes $ANTHROPIC_API_KEY to system/.pocketcoder/api_key for
Pocket Coder. Without it Pocket Coder asks for a key on its setup screen.

macOS writes "._name" metadata files next to copies on exFAT, and
EmulationStation would list "._game.pygame" as a game, so the script deletes
those in the folders it wrote. Eject the card before taking it out.
"""
import filecmp
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import install_as_tool  # noqa: E402

AMBER_ENTRY = """<game>
  <path>./amber/amber.pygame</path>
  <name>Amber's Quest</name>
  <desc>A platform game made on the handheld with Pocket Coder. Amber runs and jumps through eight worlds, finds colored keys for the doors of the same color, collects coins (100 = extra life) and shoots magic sparks at slimes, bats and spiky hedgehogs. Slimes and bats can be stomped; hedgehogs can't. D-pad runs, A or B jumps (hold for higher), Y, X or R1 shoots, Start pauses, Select+Start quits.</desc>
  <developer>Claude &amp; you</developer>
  <genre>Platform</genre>
  <players>1</players>
  <image>./amber/cover.png</image>
</game>"""


def deploy_entry(script):
    """The <game> element a deploy.sh adds to the menu (its ENTRY='...')."""
    with open(os.path.join(REPO, script), encoding="utf-8") as f:
        m = re.search(r"ENTRY='(<game>.*?</game>)'", f.read(), re.S)
    if not m:
        raise SystemExit(f"no ENTRY='<game>...' in {script}")
    return m.group(1)


# name: system, files/folders to copy, cover commands (tried in turn, run in the
# app's folder on the card unless cover_in_repo; {tmp} is a scratch folder and
# {cover} the cover.png on the card), menu entry
APPS = {
    "neonbricks": dict(
        system="pygame", files=["neonbricks.pygame", "midnight_drive.ogg"],
        cover=[["neonbricks.pygame", "--screenshot", "cover.png"]],
        entry=lambda: deploy_entry("deploy.sh")),
    "pockettracker": dict(
        system="pygame", files=["pockettracker.pygame", "samples"],
        # run from the repo, where it finds the libxmp that setup_venv.sh built
        cover_in_repo=True,
        cover=[["pockettracker.pygame", "--screenshot", "{cover}", "--play",
                "samples/pocket_overture.mod", "--at", "41.5", "--data", "{tmp}"]],
        entry=lambda: deploy_entry("pockettracker/deploy.sh")),
    "amber": dict(
        system="pygame", files=["amber.pygame"],
        cover=[["amber.pygame", "--screenshot", "cover.png", "--title"]],
        entry=lambda: AMBER_ENTRY),
    "retrotrivia": dict(
        system="pygame", only_if_missing=True,
        files=["retrotrivia.pygame", "questions.py", "gamelists.py", "videoplayer.py",
               "README.md", "assets"],
        extra={"media/retrotrivia.png": "../images/retrotrivia.png",
               "media/retrotrivia-manual.pdf": "../manuals/retrotrivia-manual.pdf"},
        cover=[], entry=None),   # the card's stock gamelist already lists it
    "romshelf": dict(
        system="tools", files=["romshelf.pygame"],
        # real box art when this computer is online, else the offline demo
        cover=[["romshelf.pygame", "--screenshot", "cover.png", "--demo", "--screen",
                "results", "--wait", "6", "--roms", "{tmp}"],
               ["romshelf.pygame", "--screenshot", "cover.png", "--demo", "--screen",
                "results", "--offline", "--roms", "{tmp}"]],
        entry=lambda: deploy_entry("romshelf/deploy.sh")),
    "pocketcoder": dict(
        system="tools", files=["pocketcoder.pygame", "headless.py", "words.txt"],
        cover=[["pocketcoder.pygame", "--screenshot", "cover.png", "--demo", "--screen",
                "chat", "--config", "{tmp}"]],
        entry=lambda: deploy_entry("pocketcoder/deploy.sh")),
}


def find_roms(card):
    for name in ("roms", "ROMS"):
        path = os.path.join(card, name)
        if os.path.isdir(os.path.join(path, "pygame")):
            return path
    raise SystemExit(f"{card} doesn't look like a Knulli card: no roms/pygame folder")


class Installer:
    def __init__(self, card, log=print):
        self.card = card
        self.roms = find_roms(card)
        self.backups = os.path.join(card, "system", "backups")
        self.backup_dir = os.path.join(self.backups,
                                       "sd-install-" + time.strftime("%Y%m%d-%H%M%S"))
        self.log = log
        self.kept = []          # card files that differed and were backed up

    def copy_file(self, src, dst):
        if os.path.exists(dst):
            if filecmp.cmp(src, dst, shallow=False):
                return
            rel = os.path.relpath(dst, self.roms)
            backup = os.path.join(self.backup_dir, rel)
            os.makedirs(os.path.dirname(backup), exist_ok=True)
            shutil.move(dst, backup)
            self.kept.append(rel)
            self.log(f"   {rel} differed from the repo: old copy in "
                     f"{os.path.relpath(backup, self.card)}")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)       # data only: no macOS metadata on the card

    def copy_tree(self, src, dst):
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                if f.startswith(".") or f.endswith(".pyc"):
                    continue
                path = os.path.join(root, f)
                self.copy_file(path, os.path.join(dst, os.path.relpath(path, src)))

    def render_cover(self, dest, commands, cwd):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", SDL_AUDIODRIVER="dummy")
        for cmd in commands:
            with tempfile.TemporaryDirectory() as tmp:
                cover = os.path.join(dest, "cover.png")
                args = [sys.executable] + [a.replace("{tmp}", tmp).replace("{cover}", cover)
                                           for a in cmd]
                try:
                    r = subprocess.run(args, cwd=cwd, env=env, capture_output=True,
                                       timeout=120)
                except subprocess.TimeoutExpired:
                    continue
            if r.returncode == 0 and os.path.exists(os.path.join(dest, "cover.png")):
                return True
        self.log("   (cover image failed, continuing)")
        return False

    def add_pygame_entry(self, name, entry):
        gl = os.path.join(self.roms, "pygame", "gamelist.xml")
        text = install_as_tool.read_gamelist(gl)
        rel = re.search(r"<path>(.*?)</path>", entry).group(1)
        if install_as_tool.game_block(text, rel):
            return
        i = text.rfind("</gameList>")
        if i < 0:
            raise SystemExit(f"{gl} has no </gameList>")
        install_as_tool.write_with_backup(gl, text[:i] + entry + "\n" + text[i:],
                                          f"{gl}.before-{name}")
        self.log("   added the Pygame menu entry")

    def install(self, name):
        app = APPS[name]
        src = os.path.join(REPO, name)
        dest = os.path.join(self.roms, app["system"], name)
        if app.get("only_if_missing") and os.path.isdir(dest):
            self.log(f"==> {name}: already on the card (comes with Knulli), left alone")
            return
        self.log(f"==> {name} -> {os.path.relpath(dest, self.card)}")
        for f in app["files"]:
            path = os.path.join(src, f)
            if os.path.isdir(path):
                self.copy_tree(path, os.path.join(dest, f))
            elif os.path.exists(path):
                self.copy_file(path, os.path.join(dest, f))
        for f, target in app.get("extra", {}).items():
            self.copy_file(os.path.join(src, f), os.path.normpath(os.path.join(dest, target)))
        if app["cover"]:
            self.render_cover(dest, app["cover"], src if app.get("cover_in_repo") else dest)
        if app["entry"]:
            if app["system"] == "tools":
                install_as_tool.install(name, app["entry"](), self.roms, log=self.log,
                                        backups=self.backups)
            else:
                self.add_pygame_entry(name, app["entry"]())

    def install_key(self, key):
        conf = os.path.join(self.card, "system", ".pocketcoder")
        os.makedirs(conf, exist_ok=True)
        with open(os.path.join(conf, "api_key"), "w") as f:
            f.write(key.strip() + "\n")
        self.log("==> Pocket Coder API key written to system/.pocketcoder/api_key")

    def remove_apple_double(self):
        """Delete the ._name files macOS leaves on exFAT in the folders we wrote."""
        removed = 0
        for system in ("pygame", "tools"):
            for root, dirs, files in os.walk(os.path.join(self.roms, system)):
                for f in files:
                    if f.startswith("._"):
                        os.remove(os.path.join(root, f))
                        removed += 1
        if removed:
            self.log(f"   deleted {removed} macOS ._ files")


def main(argv):
    args = list(argv)
    key = "--install-key" in args
    if key:
        args.remove("--install-key")
    names = list(APPS)
    if "--only" in args:
        i = args.index("--only")
        names = args[i + 1].split(",")
        del args[i:i + 2]
        unknown = [n for n in names if n not in APPS]
        if unknown:
            raise SystemExit(f"unknown app(s): {', '.join(unknown)}; known: {', '.join(APPS)}")
    if any(a.startswith("-") for a in args) or len(args) > 1:
        raise SystemExit(__doc__)
    card = args[0] if args else "/Volumes/SHARE"
    if key and not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("--install-key needs ANTHROPIC_API_KEY set in this shell")

    inst = Installer(card)
    for name in names:
        inst.install(name)
    if key:
        inst.install_key(os.environ["ANTHROPIC_API_KEY"])
    inst.remove_apple_double()
    if inst.kept:
        print(f"==> {len(inst.kept)} file(s) on the card differed from the repo; the old "
              f"copies are in {os.path.relpath(inst.backup_dir, card)}")
    print("==> Done. Eject the card (diskutil eject) before taking it out.")


if __name__ == "__main__":
    main(sys.argv[1:])
