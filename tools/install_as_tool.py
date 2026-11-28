#!/usr/bin/env python3
"""Put a pygame app in Knulli's Tools menu. Runs on the handheld (stdlib only).

    python3 install_as_tool.py NAME ENTRY [--roms /userdata/roms]

NAME is the app's folder in /userdata/roms/tools, which holds NAME.pygame.
ENTRY is its <game> element for tools/gamelist.xml, with <path>./NAME.sh</path>.

1. Writes the launcher tools/NAME.sh. The Tools system lists .sh scripts and
   runs them with bash; the app's folder next to it holds no .sh, so it stays
   out of the menu.
2. Moves the app's entry from pygame/gamelist.xml to tools/gamelist.xml (from
   older installs, when the app was a Pygame "game"), keeping its play count,
   play time and favourite flag. Adds ENTRY when there is nothing to move. Each
   gamelist is backed up before it changes.
3. Takes the old copy in pygame/NAME away, or EmulationStation would still list
   it under Pygame. When every file in it is also in the new folder, unchanged
   (cover.png and __pycache__ aside), it is deleted. Otherwise (Pocket Coder may
   have changed it, or the new copy is simply newer) it is moved to
   /userdata/system/backups/pygame-NAME-<time>, and the files that differ are
   named.

Doesn't reload EmulationStation; the deploy script does that afterwards.
"""
import os
import re
import shutil
import sys
import time
import xml.etree.ElementTree as ET

EMPTY_GAMELIST = '<?xml version="1.0"?>\n<gameList>\n</gameList>\n'
# Fields EmulationStation records while you play; carried over from the old entry.
KEPT_FIELDS = ("playcount", "lastplayed", "gametime", "favorite", "rating")
SKIPPED = ("cover.png", "__pycache__")


def launcher(name):
    return ("#!/bin/bash\n"
            f"# Starts {name}/{name}.pygame. Written by install_as_tool.py on every deploy.\n"
            f'cd "$(dirname "$0")/{name}" && exec pygame {name}.pygame\n')


def game_block(text, rel_path):
    """The <game>...</game> element whose <path> is rel_path, as a match, or None."""
    pattern = (r"[ \t]*<game\b[^>]*>(?:(?!</game>).)*?<path>" + re.escape(rel_path)
               + r"</path>(?:(?!</game>).)*</game>[ \t]*\n?")
    return re.search(pattern, text, re.S)


def merge_entry(entry, old_block):
    """ENTRY with the play statistics of the old entry added (ENTRY's own fields win)."""
    if not old_block:
        return entry
    try:
        old = ET.fromstring(old_block.strip())
        ET.fromstring(entry)
    except ET.ParseError:
        return entry
    extra = ""
    for field in KEPT_FIELDS:
        el = old.find(field)
        if el is not None and el.text and f"<{field}>" not in entry:
            extra += f"  <{field}>{escape(el.text)}</{field}>\n"
    if not extra:
        return entry
    i = entry.rfind("</game>")
    return entry[:i].rstrip("\n") + "\n" + extra + entry[i:]


def escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def read_gamelist(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return EMPTY_GAMELIST


def write_with_backup(path, text, backup):
    if os.path.exists(path):
        shutil.copy2(path, backup)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def same_file(a, b):
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            return fa.read() == fb.read()
    except OSError:
        return False


def old_copy_differences(old, new):
    """Files in old that are missing from new or differ from it."""
    diffs = []
    for root, dirs, files in os.walk(old):
        dirs[:] = [d for d in dirs if d not in SKIPPED]
        for f in files:
            if f in SKIPPED and root == old:
                continue
            path = os.path.join(root, f)
            rel = os.path.relpath(path, old)
            if not same_file(path, os.path.join(new, rel)):
                diffs.append(rel)
    return sorted(diffs)


def install(name, entry, roms="/userdata/roms", log=print,
            backups="/userdata/system/backups"):
    tools = os.path.join(roms, "tools")
    pygame_sys = os.path.join(roms, "pygame")
    new_dir = os.path.join(tools, name)
    if not os.path.isfile(os.path.join(new_dir, f"{name}.pygame")):
        raise SystemExit(f"{new_dir}/{name}.pygame is missing: copy the app first")

    script = os.path.join(tools, f"{name}.sh")
    with open(script, "w") as f:
        f.write(launcher(name))
    os.chmod(script, 0o755)

    # Take the old menu entry out of the Pygame list.
    old_block = None
    pygame_gl = os.path.join(pygame_sys, "gamelist.xml")
    if os.path.exists(pygame_gl):
        text = read_gamelist(pygame_gl)
        m = game_block(text, f"./{name}/{name}.pygame")
        if m:
            old_block = m.group(0)
            write_with_backup(pygame_gl, text[:m.start()] + text[m.end():],
                              f"{pygame_gl}.before-{name}-move")
            log(f"   removed the Pygame menu entry (backup: gamelist.xml.before-{name}-move)")

    # Add it to the Tools list.
    tools_gl = os.path.join(tools, "gamelist.xml")
    text = read_gamelist(tools_gl)
    if not game_block(text, f"./{name}.sh"):
        i = text.rfind("</gameList>")
        if i < 0:
            raise SystemExit(f"{tools_gl} has no </gameList>")
        merged = merge_entry(entry.strip("\n"), old_block)
        write_with_backup(tools_gl, text[:i] + merged + "\n" + text[i:],
                          f"{tools_gl}.before-{name}")
        log("   added the Tools menu entry")

    # Take the old copy away: delete it if nothing in it would be lost.
    old_dir = os.path.join(pygame_sys, name)
    if os.path.isdir(old_dir):
        diffs = old_copy_differences(old_dir, new_dir)
        if diffs:
            os.makedirs(backups, exist_ok=True)
            backup = os.path.join(backups, f"pygame-{name}-{time.strftime('%Y%m%d-%H%M%S')}")
            shutil.move(old_dir, backup)
            log(f"   moved the old copy to {backup}; these files differ from the new "
                f"copy or aren't in it: {', '.join(diffs)}")
        else:
            shutil.rmtree(old_dir)
            log(f"   deleted the old copy in {old_dir}")


def main(argv):
    args = list(argv)
    roms = "/userdata/roms"
    if "--roms" in args:
        i = args.index("--roms")
        roms = args[i + 1]
        del args[i:i + 2]
    if len(args) != 2:
        raise SystemExit(__doc__)
    install(args[0], args[1], roms)


if __name__ == "__main__":
    main(sys.argv[1:])
