#!/usr/bin/env python3
"""
fresh_start_device.py - make a Knulli handheld feel new, for example before you
give it away. Runs ON the device (tools/fresh_start.sh copies it there and runs
it); it only lists what would change unless you pass --apply.

What goes:
  * play history in the menus: play counts, last played, play time and
    favorites in every /userdata/roms/*/gamelist.xml (and the
    gamelist.xml.before-romshelf-* backups, which hold the old history)
  * game progress: everything in /userdata/saves (save files, save states)
  * screenshots, recordings, logs, /userdata/system/backups and
    /userdata/system/headless, shell histories
  * RetroArch's history and favorites playlists
  * high scores and settings of the apps in /userdata/roms/pygame (save.json,
    hiscore.txt, record and the like), Pocket Tracker's downloads and settings
  * half-removed apps: a folder in /userdata/roms/pygame or /userdata/roms/tools
    with no app file in it (.pygame, .py, .sh), and the menu entries of apps
    whose file is gone (with the images only they used)
  * ROM Shelf's last source and search text and its log
  * Pocket Coder's chats, backups, log and learned words; its settings.json
    (the API keys) only with --forget-api-key (its fallback/ copy stays)

What stays: the games and apps themselves, their art, the menus, custom
collections, the system settings, Wi-Fi and accounts (those are only
reported, so you can decide).

Options:
  --apply             really change things (default: only list them)
  --list-file FILE    write the paths that would change, one per line, to FILE
                      (for a backup with tar -T); settings.json with API keys
                      is never listed
  --keep-saves        keep /userdata/saves
  --keep-favorites    keep the favorites in the menus
  --keep-chats        keep Pocket Coder's chats (chat.json and chats/)
  --forget-api-key    also delete Pocket Coder's settings.json (API keys)
  --root DIR          treat DIR as /userdata (for testing)
  -h, --help          show this text
"""
import argparse
import glob
import os
import re
import shutil
import sys

HISTORY_TAGS = ("playcount", "lastplayed", "gametime")
# Files in a pygame app's folder that hold scores or the player's settings.
APP_STATE = re.compile(
    r"^(save|saves|savegame|progress|settings|scores?|highscores?|hiscores?|high_scores?"
    r"|records?|best)(\.(json|txt|dat|sav))?$|^hi-?score.*|^high-?score.*", re.I)
# Folders of the app systems that hold no app: half-removed apps.
APP_SYSTEMS = ("pygame", "tools")
APP_FILES = (".pygame", ".py", ".sh", ".love")
SHARED_DIRS = ("images", "manuals", "videos", "media", "downloaded_images", "downloaded_videos")
MEDIA_TAGS = ("image", "thumbnail", "marquee", "video", "manual", "fanart", "titleshot", "boxart")
APP_STATE_DIRS = ("downloads",)                  # Pocket Tracker's downloaded songs
HISTORY_FILES = (".bash_history", ".ash_history", ".sh_history", ".python_history",
                 ".lesshst", ".viminfo", ".wget-hsts")


class Plan:
    def __init__(self, root):
        self.root = root
        self.delete = []        # paths (files or folders) to remove
        self.edits = []         # (path, new_text, description)
        self.notes = []         # things only reported

    def p(self, *parts):
        return os.path.join(self.root, *parts)

    def rm(self, path):
        if os.path.lexists(path):
            self.delete.append(path)

    def rm_children(self, folder, keep_dirs=False):
        """Everything inside folder (the folder itself stays)."""
        if not os.path.isdir(folder):
            return
        if keep_dirs:
            for dirpath, dirnames, filenames in os.walk(folder):
                for f in sorted(filenames):
                    self.delete.append(os.path.join(dirpath, f))
        else:
            for name in sorted(os.listdir(folder)):
                self.delete.append(os.path.join(folder, name))


def strip_gamelist(text, tags):
    pattern = re.compile(r"[ \t]*<(%s)>[^<]*</\1>[ \t]*\r?\n?|<(%s)\s*/>" % (
        "|".join(tags), "|".join(tags)))
    return pattern.subn("", text)


GAME = re.compile(r"[ \t]*<game\b[^>]*>(?:(?!</game>).)*</game>[ \t]*\r?\n?", re.S)


def tag(entry, name):
    m = re.search(r"<%s>([^<]*)</%s>" % (name, name), entry)
    return m.group(1).strip() if m else None


def drop_missing_apps(text, folder):
    """Remove the <game> entries whose app file is gone. Returns (text, names, media):
    media are the files those entries alone used, inside folder."""
    gone, kept_media, media = [], set(), set()

    def keep(m):
        entry = m.group(0)
        rel = tag(entry, "path")
        refs = {os.path.normpath(os.path.join(folder, t)) for t in
                (tag(entry, n) for n in MEDIA_TAGS) if t and t.startswith("./")}
        if rel and rel.startswith("./") and not os.path.exists(os.path.join(folder, rel)):
            gone.append(tag(entry, "name") or rel)
            media.update(refs)
            return ""
        kept_media.update(refs)
        return entry

    new = GAME.sub(keep, text)
    media = {f for f in media - kept_media if os.path.isfile(f)}
    return new, gone, media


def plan_half_removed(plan):
    """App folders without an app in them (the app file was deleted)."""
    for system in APP_SYSTEMS:
        base = plan.p("roms", system)
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            folder = os.path.join(base, name)
            if not os.path.isdir(folder) or name.startswith(".") or name in SHARED_DIRS:
                continue
            if not any(f.endswith(APP_FILES) for f in os.listdir(folder)):
                plan.rm(folder)


def plan_menus(plan, keep_favorites):
    tags = HISTORY_TAGS + (() if keep_favorites else ("favorite",))
    for path in sorted(glob.glob(plan.p("roms", "*", "gamelist.xml"))):
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError) as e:
            plan.notes.append(f"could not read {path}: {e}")
            continue
        new, n = strip_gamelist(text, tags)
        what = [f"{n} history/favorite tags"] if n else []
        folder = os.path.dirname(path)
        if os.path.basename(folder) in APP_SYSTEMS:
            new, gone, media = drop_missing_apps(new, folder)
            if gone:
                what.append("entries of removed apps: " + ", ".join(gone))
            for f in sorted(media):
                plan.rm(f)
        if what:
            plan.edits.append((path, new, "; ".join(what)))
    for path in sorted(glob.glob(plan.p("roms", "*", "gamelist.xml.*"))):
        plan.rm(path)


def plan_retroarch(plan):
    found = set()
    for base in (plan.p("system", "configs", "retroarch"), plan.p("system", ".config", "retroarch")):
        for dirpath, _dirs, files in os.walk(base):
            for f in files:
                if f.endswith(".lpl") and ("history" in f or "favorites" in f):
                    found.add(os.path.join(dirpath, f))
    for path in sorted(found):
        plan.rm(path)


def plan_pygame_apps(plan):
    apps = plan.p("roms", "pygame")
    if not os.path.isdir(apps):
        return
    for app in sorted(os.listdir(apps)):
        folder = os.path.join(apps, app)
        if not os.path.isdir(folder) or app.startswith(".") or folder in plan.delete:
            continue
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.isfile(path) and (APP_STATE.match(name) or name.endswith(".tmp")):
                plan.rm(path)
            elif os.path.isdir(path) and name in APP_STATE_DIRS:
                plan.rm(path)
    # ROM Shelf keeps its cache and settings in /userdata/roms/.romshelf
    shelf = plan.p("roms", ".romshelf")
    plan.rm(os.path.join(shelf, "settings.json"))
    for path in sorted(glob.glob(os.path.join(shelf, "romshelf.log*"))):
        plan.rm(path)


def plan_pocketcoder(plan, forget_api_key, keep_chats=False):
    conf = plan.p("system", ".pocketcoder")
    if not os.path.isdir(conf):
        return
    for name in sorted(os.listdir(conf)):
        if name == "fallback" or (name == "settings.json" and not forget_api_key) \
                or (keep_chats and name in ("chat.json", "chats")):
            continue                 # fallback/: its last good copy of itself
        plan.rm(os.path.join(conf, name))
    if not forget_api_key and os.path.exists(os.path.join(conf, "settings.json")):
        plan.notes.append("Pocket Coder's settings.json (API keys) stays: pass --forget-api-key to remove it")


def report_accounts(plan):
    """Say which personal settings are set, without printing their values."""
    keys = re.compile(r"^\s*(wifi\d*\.ssid|wifi\d*\.key|global\.retroachievements\.username|"
                      r"global\.netplay\.nickname|global\.retroachievements\.password|"
                      r"system\.hostname|scraper\.\w+\.(?:username|password|login))\s*=\s*(\S.*)?$")
    for conf in ("knulli.conf", "batocera.conf"):
        path = plan.p("system", conf)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    m = keys.match(line)
                    if m and m.group(2):
                        value = "(set)" if ("key" in m.group(1) or "password" in m.group(1)) \
                            else m.group(2).strip()
                        plan.notes.append(f"{conf}: {m.group(1)} = {value}")
        except OSError:
            pass


def make_plan(root, keep_saves=False, keep_favorites=False, forget_api_key=False,
              keep_chats=False):
    plan = Plan(root)
    plan_half_removed(plan)
    plan_menus(plan, keep_favorites)
    if not keep_saves:
        plan.rm_children(plan.p("saves"), keep_dirs=True)
    for folder in ("screenshots", "recordings"):
        plan.rm_children(plan.p(folder), keep_dirs=True)
    for folder in ("logs", "backups", "headless"):
        plan.rm_children(plan.p("system", folder))
    for name in HISTORY_FILES:
        plan.rm(plan.p("system", name))
    plan_retroarch(plan)
    plan_pygame_apps(plan)
    plan_pocketcoder(plan, forget_api_key, keep_chats)
    report_accounts(plan)
    return plan


def apply(plan):
    for path, text, _what in plan.edits:
        tmp = path + ".fresh-start.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    for path in plan.delete:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.lexists(path):
            os.remove(path)


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("-h", "--help", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--list-file")
    ap.add_argument("--keep-saves", action="store_true")
    ap.add_argument("--keep-favorites", action="store_true")
    ap.add_argument("--forget-api-key", action="store_true")
    ap.add_argument("--keep-chats", action="store_true")
    ap.add_argument("--root", default="/userdata")
    args = ap.parse_args(argv)
    if args.help:
        print(__doc__.strip())
        return 0
    plan = make_plan(args.root, args.keep_saves, args.keep_favorites, args.forget_api_key,
                     args.keep_chats)

    rel = lambda path: os.path.relpath(path, args.root)
    for path, _text, what in plan.edits:
        print(f"edit    {rel(path)}  ({what})")
    for path in plan.delete:
        print(f"delete  {rel(path)}{'/' if os.path.isdir(path) else ''}")
    for note in plan.notes:
        print(f"note    {note}")
    print(f"{len(plan.edits)} files to edit, {len(plan.delete)} to delete")

    if args.list_file:
        with open(args.list_file, "w", encoding="utf-8") as f:
            for path in [e[0] for e in plan.edits] + plan.delete:
                if not path.endswith(os.path.join(".pocketcoder", "settings.json")):
                    f.write(path + "\n")
    if args.apply:
        apply(plan)
        print("done")
    else:
        print("(nothing changed: pass --apply to do it)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
