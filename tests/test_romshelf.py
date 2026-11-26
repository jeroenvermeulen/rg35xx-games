"""Tests for ROM Shelf. Run: python3 -m unittest discover -s tests -v

The app is a .pygame file, so it is loaded by path instead of imported."""
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "romshelf" / "romshelf.pygame")
LOADER = SourceFileLoader("romshelf", APP)      # .pygame is not an import suffix
SPEC = importlib.util.spec_from_loader("romshelf", LOADER)
rs = importlib.util.module_from_spec(SPEC)
sys.modules["romshelf"] = rs
LOADER.exec_module(rs)

CARDS_HTML = """
<div class="grid">
 <a href="/super-nintendo-rom-super-mario-world/" class="card">
   <img src="//cache.downloadroms.io/static/ed62123ca636b0969a3c3351f78cb1abccc648a0/super-mario-world.jpg"
        class="mb-3" alt="Super Mario World">
   <div class="ml-2">Super Mario World</div>
 </a>
 <a href="/gameboy-advance-rom-metroid-fusion-1/" class="card">
   <img src="https://cache.downloadroms.io/static/8691fc127944a0b73e7bd34734385e68ce889b50/image.jpeg"
        alt="Metroid Fusion">
   <div class="ml-2">Metroid Fusion</div>
 </a>
 <a href="/roms/super-nintendo/" class="nav"><img src="/image/x.png" alt="Super Nintendo"></a>
</div>
"""

GAME_HTML = """
<html><head>
<script type="application/ld+json">
{
  "@context": "https://schema.org/",
  "@type": "VideoGame",
  "name": "Super Mario World",
  "gamePlatform": "Super Nintendo",
  "image": "//cache.downloadroms.io/static/ed62123ca636b0969a3c3351f78cb1abccc648a0/super-mario-world.jpg",
  "fileSize": "347 kB",
  "description": "Super Mario World ROM Download for Super Nintendo (SNES).",
  "aggregateRating": {"@type": "AggregateRating", "ratingValue": "3.77", "ratingCount": "6336"}
}
</script>
</head><body>
<button data-media-id="60107" type="submit">Save Game</button>
<img class="h-4 w-auto inline-block mr-2" src="/image/usa-flag.png" alt="US English">
</body></html>
"""


class UrlTests(unittest.TestCase):
    def test_system_for_url(self):
        self.assertEqual(rs.system_for_url("/super-nintendo-rom-super-mario-world/"), "snes")
        self.assertEqual(rs.system_for_url("/nintendo-rom-metroid/"), "nes")
        self.assertEqual(rs.system_for_url("/nintendo-64-rom-super-mario-64/"), "n64")
        self.assertEqual(rs.system_for_url("/gameboy-color-rom-tetris/"), "gbc")
        self.assertEqual(rs.system_for_url("/gameboy-advance-rom-metroid-fusion-1/"), "gba")
        self.assertEqual(rs.system_for_url("/sega-genesis-rom-sonic/"), "megadrive")
        self.assertIsNone(rs.system_for_url("/article/something/"))

    def test_parse_cards(self):
        cards = rs.parse_cards(CARDS_HTML)
        self.assertEqual([c["name"] for c in cards], ["Super Mario World", "Metroid Fusion"])
        self.assertEqual(cards[0]["system"], "snes")
        self.assertEqual(cards[0]["image"],
                         "https://cache.downloadroms.io/static/"
                         "ed62123ca636b0969a3c3351f78cb1abccc648a0/super-mario-world.jpg")
        self.assertEqual(cards[1]["image"], "https://cache.downloadroms.io/static/"
                                            "8691fc127944a0b73e7bd34734385e68ce889b50/image.jpeg")
        self.assertEqual(cards[0]["console"], "SNES")

    def test_parse_game_page(self):
        info = rs.parse_game_page(GAME_HTML, {"url": "/super-nintendo-rom-super-mario-world/"})
        self.assertEqual(info["name"], "Super Mario World")
        self.assertEqual(info["system"], "snes")
        self.assertEqual(info["size"], "347 kB")
        self.assertEqual(info["rating"], 3.77)
        self.assertEqual(info["votes"], 6336)
        self.assertEqual(info["region"], "USA")
        self.assertEqual(info["media_id"], "60107")
        self.assertIn("Super Nintendo", info["desc"])
        self.assertTrue(info["image"].startswith("https://"))

    def test_parse_max_page(self):
        page = '<a href="/roms/super-nintendo/?page=3&amp;sort=popularity">3</a>' \
               '<a href="/roms/super-nintendo/?page=45&amp;sort=popularity">45</a>'
        self.assertEqual(rs.parse_max_page(page), 45)
        self.assertEqual(rs.parse_max_page("<html></html>"), 1)


class TitleTests(unittest.TestCase):
    def test_article_moves_to_front(self):
        self.assertEqual(rs.title("Legend of Zelda, The: A Link to the Past"),
                         "The Legend of Zelda: A Link to the Past")
        self.assertEqual(rs.norm("Legend of Zelda, The: A Link to the Past"),
                         rs.norm("Legend of Zelda, The - A Link to the Past (USA)"))

    def test_romans_and_punctuation(self):
        self.assertEqual(rs.norm("Ghouls 'n Ghosts II"), "ghouls n ghosts 2")
        self.assertEqual(rs.norm("Sonic & Knuckles"), "sonic knuckles")

    def test_accents_are_folded(self):
        self.assertEqual(rs.norm("Pokémon - Crystal Version"),
                         rs.norm("Pokemon - Crystal Version (USA, Europe)"))

    def test_human_size(self):
        self.assertEqual(rs.human_size(0), "?")
        self.assertEqual(rs.human_size(999), "999 B")
        self.assertEqual(rs.human_size(1500), "1.5 KB")
        self.assertEqual(rs.human_size(5 << 20), "5.0 MB")

    def test_safe_name(self):
        self.assertEqual(rs.safe_name('a/b\\c:d*e?f"g<h>i|j'), "a b c d e f g h i j")
        self.assertEqual(rs.safe_name("   "), "game")
        self.assertEqual(rs.safe_name("x" * 300), "x" * 120)

    def test_image_ext(self):
        self.assertEqual(rs.image_ext(b"\xff\xd8\xff\xe0rest"), ".jpg")
        self.assertEqual(rs.image_ext(b"\x89PNG\r\n"), ".png")
        self.assertIsNone(rs.image_ext(b"GIF89a"))


class MatchTests(unittest.TestCase):
    NAMES = [
        "Super Mario World (USA).zip",
        "Super Mario World (Europe).zip",
        "Super Mario World (Japan).zip",
        "Super Mario World 2 - Yoshi's Island (USA).zip",
        "Super Mario World - Super Mario Bros. 4 (Japan).zip",
        "Super Mario All-Stars (USA).zip",
        "Ristar (USA).zip",
        "Ristar - The Shooting Star (Europe).zip",
        "Legend of Zelda, The - A Link to the Past (USA).zip",
        "Madden NFL 95 (USA).zip",
        "Madden NFL 96 (USA).zip",
        "mnt/user/ROMS/Nintendo/N64/Super Mario 64 (USA).zip",
    ]

    def test_region_preferences(self):
        self.assertEqual(rs.match_rom("Super Mario World", self.NAMES),
                         "Super Mario World (USA).zip")
        self.assertEqual(rs.match_rom("Super Mario World (Europe)", self.NAMES),
                         "Super Mario World (Europe).zip")

    def test_sequels_do_not_match(self):
        self.assertEqual(rs.match_rom("Madden NFL 96", self.NAMES), "Madden NFL 96 (USA).zip")
        self.assertNotEqual(rs.match_rom("Madden NFL 97", self.NAMES), "Madden NFL 96 (USA).zip")

    def test_articles_and_subtitles(self):
        self.assertEqual(rs.match_rom("Legend of Zelda, The: A Link to the Past", self.NAMES),
                         "Legend of Zelda, The - A Link to the Past (USA).zip")
        # an exact subtitle match is better than a bare title
        self.assertEqual(rs.match_rom("Ristar - The Shooting Star", self.NAMES),
                         "Ristar - The Shooting Star (Europe).zip")
        # store subtitle, plain file
        self.assertEqual(rs.match_rom("Ristar - The Shooting Star",
                                      ["Ristar (USA).zip", "Ristar (Japan).zip"]),
                         "Ristar (USA).zip")
        # folder in the archive item
        self.assertEqual(rs.match_rom("Super Mario 64", self.NAMES),
                         "mnt/user/ROMS/Nintendo/N64/Super Mario 64 (USA).zip")

    def test_no_match(self):
        self.assertIsNone(rs.match_rom("Halo", self.NAMES))


class ExtractTests(unittest.TestCase):
    def _zip(self, path, entries):
        with zipfile.ZipFile(path, "w") as z:
            for name, data in entries:
                z.writestr(name, data)
        return path

    def test_extract_flattens_and_is_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = self._zip(os.path.join(tmp, "a.zip"), [
                ("folder/Super Mario World (USA).sfc", b"romdata"),
                ("../escape.sfc", b"nope"),
                ("readme.txt", b"hello"),
            ])
            out = rs.extract_archive(archive, os.path.join(tmp, "out"))
            names = sorted(os.path.basename(p) for p in out)
            self.assertEqual(names, ["Super Mario World (USA).sfc", "escape.sfc", "readme.txt"])
            self.assertFalse(os.path.exists(os.path.join(tmp, "escape.sfc")))
            with open(os.path.join(tmp, "out", "Super Mario World (USA).sfc"), "rb") as f:
                self.assertEqual(f.read(), b"romdata")
            keep = rs.pick_rom_files(out, "snes")
            self.assertEqual([os.path.basename(p) for p in keep],
                             ["Super Mario World (USA).sfc"])

    def test_bad_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "bad.zip")
            with open(p, "wb") as f:
                f.write(b"PK\x03\x04broken")
            with self.assertRaises(rs.InstallError):
                rs.extract_archive(p, os.path.join(tmp, "out"))


class GamelistTests(unittest.TestCase):
    def test_add_entry_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            gl = os.path.join(tmp, "gamelist.xml")
            with open(gl, "w", encoding="utf-8") as f:
                f.write('<?xml version="1.0"?>\n<gameList>\n  <game>\n'
                        '    <path>./Old Game.sfc</path>\n  </game>\n</gameList>\n')
            added = rs.gamelist_add(gl, "./Super Mario World (USA).sfc", {
                "name": "Super Mario World", "desc": "A & B <test>",
                "image": "./images/x-image.jpg", "rating": "0.75"}, stamp="test")
            self.assertTrue(added)
            with open(gl, encoding="utf-8") as f:
                text = f.read()
            self.assertIn("<path>./Super Mario World (USA).sfc</path>", text)
            self.assertIn("<name>Super Mario World</name>", text)
            self.assertIn("A &amp; B &lt;test&gt;", text)
            self.assertIn("<image>./images/x-image.jpg</image>", text)
            self.assertIn("<rating>0.75</rating>", text)
            self.assertTrue(os.path.exists(gl + ".before-romshelf-test"))
            self.assertFalse(rs.gamelist_add(gl, "./Super Mario World (USA).sfc", {}))

    def test_creates_missing_gamelist(self):
        with tempfile.TemporaryDirectory() as tmp:
            gl = os.path.join(tmp, "gamelist.xml")
            self.assertTrue(rs.gamelist_add(gl, "./a.sfc", {"name": "A"}))
            with open(gl, encoding="utf-8") as f:
                text = f.read()
            self.assertTrue(text.startswith('<?xml version="1.0" encoding="UTF-8"?>'))
            self.assertIn("<gameList>", text)
            self.assertIn("</gameList>", text)


class InstallTests(unittest.TestCase):
    def test_install_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            os.makedirs(os.path.join(roms, "snes"))
            archive = os.path.join(tmp, "Super Mario World (USA).zip")
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("Super Mario World (USA).sfc", b"\x00" * 8192)
            cover = b"\xff\xd8\xff\xe0" + b"fake-jpeg"
            steps = []
            summary = rs.install_game(
                roms, "snes", archive, "Super Mario World (USA).zip",
                "Super Mario World", cover, "A description", 3.8,
                os.path.join(tmp, "cache"), lambda *a: steps.append(a), lambda m: None)
            self.assertEqual(summary["relpath"], "Super Mario World (USA).sfc")
            self.assertTrue(os.path.exists(os.path.join(roms, "snes", summary["relpath"])))
            self.assertTrue(os.path.exists(os.path.join(
                roms, "snes", "images", "Super Mario World (USA)-image.jpg")))
            with open(os.path.join(roms, "snes", "gamelist.xml"), encoding="utf-8") as f:
                gl = f.read()
            self.assertIn("./Super Mario World (USA).sfc", gl)
            self.assertIn("./images/Super Mario World (USA)-image.jpg", gl)
            self.assertIn("<rating>0.76</rating>", gl)
            self.assertTrue(summary["gamelist"])
            self.assertTrue(steps)
            again = rs.install_game(roms, "snes", archive, "Super Mario World (USA).zip",
                                    "Super Mario World", b"", "", None,
                                    os.path.join(tmp, "cache"), None, lambda m: None)
            self.assertTrue(again["already"])
            self.assertFalse(again["gamelist"])
            self.assertEqual(again["relpath"], "Super Mario World (USA).sfc")
            self.assertEqual(again["size"], 8192)

    def test_find_existing_rom(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "nes"))
            path = os.path.join(tmp, "nes", "Super Mario Bros. 2 (USA).nes")
            with open(path, "wb") as f:
                f.write(b"\x00" * 8192)
            self.assertEqual(rs.find_existing_rom(tmp, "nes", "Super Mario Bros. 2 (USA).zip"),
                             path)
            self.assertIsNone(rs.find_existing_rom(tmp, "nes", "Other Game (USA).zip"))
            with open(path, "wb") as f:                 # an empty leftover is not "installed"
                f.write(b"x")
            self.assertIsNone(rs.find_existing_rom(tmp, "nes", "Super Mario Bros. 2 (USA).zip"))

    def test_archive_that_the_system_cannot_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = os.path.join(tmp, "Game.zip")
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("Game (Japan).fds", b"\x00" * 64)
            with self.assertRaises(rs.InstallError) as ctx:
                rs.install_game(tmp, "nes", archive, "Game.zip", "Game", None, "", None,
                                tmp, None, lambda m: None)
            self.assertIn(".fds", str(ctx.exception))

    def test_install_multifile(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            archive = os.path.join(tmp, "Crash Bandicoot (USA).zip")
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("Crash Bandicoot (USA).cue", b'FILE "track01.bin" BINARY')
                z.writestr("Crash Bandicoot (USA).bin", b"\x00" * 1024)
            summary = rs.install_game(roms, "psx", archive, "Crash Bandicoot (USA).zip",
                                      "Crash Bandicoot", None, "", None,
                                      os.path.join(tmp, "cache"), None, lambda m: None)
            self.assertEqual(summary["relpath"],
                             "Crash Bandicoot (USA)/Crash Bandicoot (USA).cue")
            self.assertTrue(os.path.exists(os.path.join(roms, "psx", summary["relpath"])))
            self.assertTrue(os.path.exists(os.path.join(
                roms, "psx", "Crash Bandicoot (USA)", "Crash Bandicoot (USA).bin")))


class EventTests(unittest.TestCase):
    """Regression tests for the queue payloads (the device found one the hard way)."""

    def setUp(self):
        pygame.font.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True,
                          roms=self.tmp.name, offline=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_page_event(self):
        cards = [{"name": "Super Mario World", "system": "snes"}]
        self.app.gen = 7
        self.app.events.put((7, "page", 2, 45, cards))
        self.app.drain_events()
        self.assertEqual(self.app.results, cards)
        self.assertEqual(self.app.results_page, 2)
        self.assertEqual(self.app.results_pages, 45)
        self.assertFalse(self.app.results_loading)

    def test_results_and_error_events(self):
        self.app.gen = 3
        self.app.events.put((3, "results", [{"name": "A"}]))
        self.app.events.put((3, "error", "Search failed"))
        self.app.drain_events()
        self.assertEqual(self.app.results, [{"name": "A"}])
        self.assertTrue(self.app.toast)

    def test_stale_generation_is_ignored(self):
        self.app.gen = 10
        self.app.events.put((9, "results", [{"name": "old"}]))
        self.app.drain_events()
        self.assertEqual(self.app.results, [])

    def test_refresh_and_exit_button(self):
        calls = []
        original = rs.schedule_menu_reload
        rs.schedule_menu_reload = lambda log: calls.append(1) or True
        try:
            self.app.input.pressed = {"y"}
            self.app.handle_input()                 # Y on the home screen
            self.app.input.pressed = set()          # a real frame clears it on poll
            self.assertTrue(self.app.reload_scheduled)
            self.assertGreater(self.app.exit_at, time.time())
            started = time.time()
            self.app.run(seconds=5)                 # must stop on its own
            self.assertLess(time.time() - started, 4)
        finally:
            rs.schedule_menu_reload = original
        self.assertEqual(calls, [1])


class FakeHttp:
    def __init__(self, payload):
        self.payload = payload

    def get_json(self, url, timeout=None):
        return self.payload


class SourceTests(unittest.TestCase):
    def test_files_and_find(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = {"files": [
                {"name": "Super Mario World (USA).zip", "size": "524288"},
                {"name": "Super Mario World (Japan).zip", "size": "524288"},
                {"name": "notes.txt", "size": "12"},
                {"name": "folder/", "size": "0"},
            ]}
            src = rs.ArchiveSource(tmp, FakeHttp(meta), lambda m: None)
            found = src.find("snes", "Super Mario World")
            self.assertEqual(found["name"], "Super Mario World (USA).zip")
            self.assertEqual(found["size"], 524288)
            self.assertEqual(found["item"], "No-Intro_Super_Nintendo_SNES")
            self.assertIn("archive.org/download/No-Intro_Super_Nintendo_SNES/", found["url"])
            self.assertTrue(found["url"].endswith("Super%20Mario%20World%20%28USA%29.zip"))
            self.assertTrue(os.path.exists(os.path.join(
                tmp, "meta", "No-Intro_Super_Nintendo_SNES.json")))

    def test_unknown_system(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = rs.ArchiveSource(tmp, FakeHttp({"files": []}), lambda m: None)
            self.assertEqual(src.items("psx"), [])
            with self.assertRaises(rs.SourceError):
                src.find("psx", "Crash Bandicoot")

    def test_sources_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "sources.json"), "w", encoding="utf-8") as f:
                json.dump({"psx": ["my-psx-set"], "snes": "one-item",
                           "atari2600": ["a", "b"]}, f)
            src = rs.ArchiveSource(tmp, FakeHttp({"files": []}), lambda m: None)
            self.assertEqual(src.items("psx"), ["my-psx-set"])
            self.assertEqual(src.items("snes"), ["one-item"])
            self.assertEqual(src.items("atari2600"), ["a", "b"])


if __name__ == "__main__":
    unittest.main()