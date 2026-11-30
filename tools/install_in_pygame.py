#!/usr/bin/env python3
"""Put a pygame app in Knulli's Pygame menu. Runs on the handheld (stdlib only).

    python3 install_in_pygame.py NAME ENTRY [--roms /userdata/roms]

NAME is the app's folder in /userdata/roms/pygame, which holds NAME.pygame.
ENTRY is its <game> element for pygame/gamelist.xml, with
<path>./NAME/NAME.pygame</path>.

1. Adds ENTRY to pygame/gamelist.xml, unless the app is in it already. The
   gamelist is backed up first, as gamelist.xml.before-NAME. An entry that is
   there already only gets ENTRY's <image> when it has none (Teletekst was
   first installed without a cover).
2. For a while ROM Shelf and Pocket Coder were installed under Tools, as the
   folder tools/NAME started by the launcher tools/NAME.sh, and Pocket Coder
   made Teletekst there the same way. When that install is still there, it is
   taken away, or EmulationStation would list the app twice:
   - its Tools menu entry goes (backup: tools/gamelist.xml.before-NAME-move),
     and its play count, play time and favourite flag come along to the
     Pygame entry;
   - the launcher goes (one that does more than start the app is kept with
     the backups);
   - the old folder is deleted when every file in it is also in the new one,
     unchanged (cover.png and __pycache__ aside). Otherwise (Pocket Coder may
     have changed it, or the new copy is simply newer) it is moved to
     /userdata/system/backups/tools-NAME-<time>, and the files that differ
     are named.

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


def tools_launcher(name):
    """The launcher the Tools installs wrote, word for word."""
    return ("#!/bin/bash\n"
            f"# Starts {name}/{name}.pygame. Written by install_as_tool.py on every deploy.\n"
            f'cd "$(dirname "$0")/{name}" && exec pygame {name}.pygame\n')


def is_plain_launcher(text, name):
    """True if text only starts the app: tools_launcher(name), comments aside.
    (Pocket Coder wrote Teletekst's launcher without the comment.)"""
    def code(s):
        return [ln.strip() for ln in s.splitlines()
                if ln.strip() and not ln.lstrip().startswith("#")]
    return code(text) == code(tools_launcher(name))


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


def add_image(text, block, entry):
    """text with entry's <image> added to block, if block has none; else None."""
    image = re.search(r"<image>.*?</image>", entry)
    if not image or re.search(r"<image\b", block.group(0)):
        return None
    game = block.group(0)
    path = re.search(r"([ \t]*)<path>.*?</path>[ \t]*\n", game)
    if path:            # on its own line after <path>, indented the same way
        game = game[:path.end()] + path.group(1) + image.group(0) + "\n" + game[path.end():]
    else:
        i = game.rfind("</game>")
        game = game[:i] + image.group(0) + game[i:]
    return text[:block.start()] + game + text[block.end():]


def add_entry(gamelist, entry, backup, old_block=None, log=print):
    """Add entry (with old_block's play stats) unless its <path> is listed. True if added."""
    text = read_gamelist(gamelist)
    rel = re.search(r"<path>(.*?)</path>", entry).group(1)
    block = game_block(text, rel)
    if block:
        with_image = add_image(text, block, entry)
        if with_image:
            write_with_backup(gamelist, with_image, backup)
            log("   added the menu image to the Pygame menu entry")
        return False
    i = text.rfind("</gameList>")
    if i < 0:
        raise SystemExit(f"{gamelist} has no </gameList>")
    merged = merge_entry(entry.strip("\n"), old_block)
    write_with_backup(gamelist, text[:i] + merged + "\n" + text[i:], backup)
    return True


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
    pygame_sys = os.path.join(roms, "pygame")
    tools = os.path.join(roms, "tools")
    new_dir = os.path.join(pygame_sys, name)
    if not os.path.isfile(os.path.join(new_dir, f"{name}.pygame")):
        raise SystemExit(f"{new_dir}/{name}.pygame is missing: copy the app first")
    backup_base = os.path.join(backups, f"tools-{name}-{time.strftime('%Y%m%d-%H%M%S')}")

    # Take the Tools menu entry out, keeping it for its play stats.
    old_block = None
    tools_gl = os.path.join(tools, "gamelist.xml")
    if os.path.exists(tools_gl):
        text = read_gamelist(tools_gl)
        m = game_block(text, f"./{name}.sh")
        if m:
            old_block = m.group(0)
            write_with_backup(tools_gl, text[:m.start()] + text[m.end():],
                              f"{tools_gl}.before-{name}-move")
            log(f"   removed the Tools menu entry (backup: gamelist.xml.before-{name}-move)")

    if add_entry(os.path.join(pygame_sys, "gamelist.xml"), entry,
                 os.path.join(pygame_sys, f"gamelist.xml.before-{name}"), old_block, log):
        log("   added the Pygame menu entry")

    # The launcher: delete it if it's ours, else keep it with the backups.
    script = os.path.join(tools, f"{name}.sh")
    if os.path.isfile(script):
        with open(script, encoding="utf-8", errors="replace") as f:
            ours = is_plain_launcher(f.read(), name)
        if ours:
            os.remove(script)
            log(f"   deleted the launcher {script}")
        else:
            os.makedirs(backups, exist_ok=True)
            shutil.move(script, backup_base + ".sh")
            log(f"   moved the changed launcher {script} to {backup_base}.sh")

    # The old copy: delete it if nothing in it would be lost.
    old_dir = os.path.join(tools, name)
    if os.path.isdir(old_dir):
        diffs = old_copy_differences(old_dir, new_dir)
        if diffs:
            os.makedirs(backups, exist_ok=True)
            shutil.move(old_dir, backup_base)
            log(f"   moved the old copy to {backup_base}; these files differ from the new "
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
