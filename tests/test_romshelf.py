"""Tests for ROM Shelf. Run: python3 -m unittest discover -s tests -v

The app is a .pygame file, so it is loaded by path instead of imported."""
import contextlib
import importlib.util
import io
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

PLANETEMU_LIST_HTML = """
<ul class="screenshots">
 <li class="" data-name="super mario world (usa)">
  <a href="/en/rom/nintendo-super-nintendo-entertainment-system/super-mario-world-usa">
   <span class="screenshots__name">Super Mario World (USA)</span>
   <img src="/screenshots/Nintendo%20-%20Super%20Nintendo%20Entertainment%20System/Super%20Mario%20World%20%28USA%29.avif"
        alt="Screenshot of Super Mario World (USA)" loading="lazy" width="299" height="224">
  </a>
 </li>
 <li class="" data-name="chrono trigger (usa)">
  <a href="/en/rom/nintendo-super-nintendo-entertainment-system/chrono-trigger-usa">
   <span class="screenshots__name">Chrono Trigger (USA)</span>
   <img src="/screenshots/Nintendo%20-%20Super%20Nintendo%20Entertainment%20System/Chrono%20Trigger%20%28USA%29.avif"
        alt="Screenshot of Chrono Trigger (USA)">
  </a>
 </li>
</ul>
<nav>
 <a href="/en/roms/nintendo-super-nintendo-entertainment-system?page=0">0-9</a>
 <a href="/en/roms/nintendo-super-nintendo-entertainment-system?page=A">A</a>
 <a href="/en/roms/nintendo-super-nintendo-entertainment-system?page=B">B</a>
</nav>
"""

PLANETEMU_SEARCH_HTML = """
<ul class="search-group__items">
 <li class="search-result search-result--overview">
  <span class="search-result__main">
   <a class="search-result__title" href="/en/rom/nintendo-super-nintendo-entertainment-system/super-mario-world-usa">Super Mario World (USA)</a>
   <span class="search-result__hint">Super NES &middot; Nintendo - Super Nintendo Entertainment System</span>
  </span>
  <span class="search-result__size">338 KB</span>
 </li>
 <li class="search-result search-result--overview">
  <span class="search-result__main">
   <a class="search-result__title" href="/en/utilitaires/super-nes">AddmusicK v1.0.11</a>
   <span class="search-result__hint">Super NES &middot; Tools</span>
  </span>
  <span class="search-result__size">1 MB</span>
 </li>
</ul>
"""

PLANETEMU_GAME_HTML = """
<article class="rom-detail">
 <section class="rom-detail__card rom-detail__main">
  <h1>Super Mario World (USA)</h1>
  <div class="rom-detail__card-body">
   <dl class="rom-detail__info">
    <dt>Archive</dt><dd>Super Mario World (USA).zip</dd>
    <dt>Size</dt><dd>338 KB</dd>
   </dl>
  </div>
  <img class="rom-detail__screenshot-img"
       src="/screenshots/Nintendo%20-%20Super%20Nintendo%20Entertainment%20System/Super%20Mario%20World%20%28USA%29.avif"
       alt="Screenshot of Super Mario World (USA)" width="299" height="224">
 </section>
</article>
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


ROMSPEDIA_CARDS_HTML = """
<div class="col">
 <div class="single-rom">
  <div class="roms-img">
   <!--<picture><img src="https://static.romspedia.com/webp/roms/legacy-comment.webp"></picture>-->
   <picture class="mx-auto d-block text-center">
    <source media="(min-width: 1200px)" srcset="https://static.romspedia.com/webp/roms/super-mario-world-thumb-340x483.webp">
    <img class="img-fluid" width="500" height="710"
         src="https://static.romspedia.com/webp/roms/super-mario-world-thumb.webp"
         alt="Super Mario World ROM">
   </picture>
   <a href="/roms/super-nintendo/super-mario-world-usa" title="Super Mario World ROM">
  </div>
  <div class="roms-ftr">
   <a href="/roms/super-nintendo/super-mario-world-usa" title="Super Mario World ROM">
    <h2 class="roms-title">Super Mario World</h2></a>
  </div>
 </div>
</div>
<a href="/roms/playstation-portable/spider-man-3" title="Spider-Man 3 ROM">
 <div class="single-rom">
  <div class="roms-img">
   <picture class="mx-auto d-block text-center">
    <img class="img-fluid lazy" src="data:image/gif;base64,R0lGOD"
         data-src="https://static.romspedia.com		/webp/roms/spider-man-3-psp-cover.webp"
         alt="Spider-Man 3 ROM">
   </picture>
   <div class="appearOnHover">
    <a href="/roms/playstation-portable/spider-man-3" title="Spider-Man 3 ROM">View</a>
   </div>
  </div>
  <div class="roms-ftr"><h2 class="roms-title">Spider-Man 3</h2></div>
 </div>
</a>
"""

ROMSPEDIA_GAME_HTML = """
<section class="detailPage" id="ROM">
 <h1 class="main-title" title="Super Mario World">Super Mario World</h1>
 <a href="/roms/super-nintendo" class="btn btn-info" role="button">SNES</a>
 <img itemprop="image" class="img-fluid" width="340" height="483"
      src="https://static.romspedia.com/webp/roms/super-mario-world-thumb.webp"
      alt="Super Mario World ROM download">
 <div class="my-rating" id="my-rating" data-id="132" data-rating="3.6"></div>
 <meta itemprop="ratingValue" content="3.6">
 <meta itemprop="reviewCount" content="250">
 <div class="view-emulator-detail">
  <div class="view-emulator-detail-name">File Name:</div>
  <div class="view-emulator-detail-value">Super Mario World (USA).zip</div>
 </div>
 <div class="view-emulator-detail">
  <div class="view-emulator-detail-name">Size:</div>
  <div class="view-emulator-detail-value">337.59KB</div>
 </div>
 <div class="view-emulator-detail">
  <div class="view-emulator-detail-name">Region:</div>
  <div class="view-emulator-detail-value">Japanese</div>
 </div>
 <article itemprop="description"><h2>About</h2><p>Mario &amp; Yoshi.</p></article>
</section>
"""


ROMSPEDIA_SEARCH_HTML = """
<a href="/roms/super-nintendo/super-mario-world-usa" title="Super Mario World ROM">
 <div class="single-rom">
  <h2 class="roms-title">Super Mario World</h2>
 </div>
</a>
<a href="/roms/nintendo/super-mario-world-nes" title="Super Mario World ROM">
 <div class="single-rom">
  <h2 class="roms-title">Super Mario World</h2>
 </div>
</a>
"""


EMULAND_LETTER_HTML = """
<div class="fcontainer" id="alone-in-the-dark">
 <h4 class="rheader"><a href="/en/consoles/3do/games/alone-in-the-dark">Alone in the Dark</a></h4>
 <div class="description">
  <div class="picture" style="width: 320px; height: 288px;">
   <img class="pixelated game-screens" src="//ss.emu-land.net/3do_pict/Alone in the Dark.png"
        alt="Alone in the Dark">
  </div>
  <div class="ftext" id="text_1"><p>The ancestor of the Survival Horror genre.</p></div>
 </div>
</div>
<div class="fcontainer" id="slayer">
 <h4 class="rheader"><a href="/en/consoles/3do/games/slayer">Slayer</a></h4>
 <div class="description">
  <div class="picture resize" style="width: 320px; height: 288px;">
   <img class="pixelated game-screens" src="//ss.emu-land.net/3do_pict/Slayer (1994).png"
        alt="Slayer">
  </div>
 </div>
</div>
"""

EMULAND_SEARCH_HTML = """
<div class="fcontainer">
 <div class="fheader"><a href="/en/consoles">Consoles</a> &gt;
  <a href="/en/consoles/dendy">NES / Famicom</a> &gt;
  <a href="/en/consoles/dendy/roms">ROMs / Games</a></div>
 <div class="fllinks">
  <p>
   <a href="/en/consoles/dendy/roms/dr-mario">Dr. Mario</a>
   <img class="preview pixelated" src="//ss.emu-land.net/nes_pict/Dr. Mario_01.png"
        alt="Dr. Mario" loading="lazy">
   <small class="muted-text">| puzzle </small>
  </p>
  <p>
   <a href="/en/consoles/dendy/roms/super-mario-bros">Super Mario Bros.</a>
   <img class="preview pixelated" src="//ss.emu-land.net/nes_pict/Super Mario Bros.png"
        alt="Super Mario Bros." loading="lazy">
  </p>
 </div>
</div>
"""

EMULAND_GAME_HTML = """
<h1>Alone in the Dark</h1>
<div class="atitles">
 <div> <img class="pixelated" src="/skin/static/css/img/flags/jp.png" height="12"> Alone in the Dark - Japan</div>
</div>
<div class="description">
 <div class="picture resize" style="width: 320px; height: 288px;">
  <img class="pixelated" src="//ss.emu-land.net/3do_pict/Alone in the Dark.png"
       alt="Alone in the Dark: In Game">
 </div>
 <ul class="finfo">
  <li>&bull; Genre: action, adventure, horror</li>
  <li>&bull; Players: 1 </li>
  <li>&bull; Developer: Krisalis Software</li>
  <li>&bull; Year of release: <span>  1994</span> &bull; Released</li>
 </ul>
 <div class="ftext" id="text_1"><p>The ancestor of the Survival Horror genre. Alt: Alone in the Dark (Japan).</p></div>
</div>
"""

EMULAND_SECTION_HTML = """
<div class="pagination">
 <a href="/en/consoles/3do/games/a">A</a>
 <a href="/en/consoles/3do/games/b">B</a>
 <a href="/en/consoles/3do/games/top">Top</a>
 <a href="/en/consoles/3do/games/alone-in-the-dark">Alone in the Dark</a>
</div>
"""


class RomspediaTests(unittest.TestCase):
    def test_cards_from_console_and_search_markup(self):
        cards = rs.parse_romspedia_cards(ROMSPEDIA_CARDS_HTML)
        self.assertEqual([c["name"] for c in cards], ["Super Mario World", "Spider-Man 3"])
        self.assertEqual(cards[0]["url"], "/roms/super-nintendo/super-mario-world-usa")
        self.assertEqual(cards[0]["system"], "snes")
        self.assertEqual(cards[0]["console"], "SNES")
        self.assertEqual(cards[0]["image"],
                         "https://static.romspedia.com/webp/roms/super-mario-world-thumb.webp")
        self.assertEqual(cards[1]["system"], "psp")
        self.assertEqual(cards[1]["image"],
                         "https://static.romspedia.com/webp/roms/spider-man-3-psp-cover.webp")

    def test_search_card_links_are_not_offset(self):
        cards = rs.parse_romspedia_cards(ROMSPEDIA_SEARCH_HTML)
        self.assertEqual([c["url"] for c in cards],
                         ["/roms/super-nintendo/super-mario-world-usa",
                          "/roms/nintendo/super-mario-world-nes"])
        self.assertEqual([c["system"] for c in cards], ["snes", "nes"])

    def test_game_page(self):
        info = rs.parse_romspedia_game_page(
            ROMSPEDIA_GAME_HTML, {"url": "/roms/super-nintendo/super-mario-world-usa"})
        self.assertEqual(info["name"], "Super Mario World")
        self.assertEqual(info["system"], "snes")
        self.assertEqual(info["console"], "SNES")
        self.assertEqual(info["size"], "337.59KB")
        self.assertEqual(info["filename"], "Super Mario World (USA).zip")
        self.assertEqual(info["region"], "Japanese")
        self.assertEqual(info["rating"], 3.6)
        self.assertEqual(info["votes"], 250)
        self.assertIn("Mario & Yoshi", info["desc"])
        self.assertEqual(info["image"],
                         "https://static.romspedia.com/webp/roms/super-mario-world-thumb.webp")

    def test_max_page(self):
        page = "<a class='page-link' href='/roms/super-nintendo/page/3'>3</a>" \
               "<a class='page-link' href='/roms/super-nintendo/page/29'>&gt;&gt;</a>"
        self.assertEqual(rs.parse_romspedia_max_page(page), 29)
        self.assertEqual(rs.parse_romspedia_max_page("<html></html>"), 1)

    def test_url_to_system(self):
        self.assertEqual(rs.romspedia_system_for_url(
            "/roms/super-nintendo/super-mario-world-usa"), "snes")
        self.assertEqual(rs.romspedia_system_for_url(
            "https://www.romspedia.com/roms/new-geo/metal-slug-x"), "neogeo")
        self.assertEqual(rs.romspedia_system_for_url(
            "/roms/playstation-portable/god-of-war"), "psp")
        self.assertIsNone(rs.romspedia_system_for_url("/roms/unknown-console/game"))


class EmuLandTests(unittest.TestCase):
    def test_letter_cards(self):
        cards = rs.parse_emuland_cards(EMULAND_LETTER_HTML, rs.EMULAND_SLUGS["3do"])
        self.assertEqual([c["name"] for c in cards], ["Alone in the Dark", "Slayer"])
        self.assertEqual(cards[0]["url"], "/en/consoles/3do/games/alone-in-the-dark")
        self.assertEqual(cards[0]["system"], "3do")
        self.assertEqual(cards[0]["console"], "3DO")
        self.assertEqual(cards[0]["image"],
                         "https://ss.emu-land.net/3do_pict/Alone%20in%20the%20Dark.png")
        self.assertEqual(cards[1]["image"],
                         "https://ss.emu-land.net/3do_pict/Slayer%20%281994%29.png")
        self.assertIn("Survival Horror", cards[0]["desc"])

    def test_search_cards(self):
        cards = rs.parse_emuland_search(EMULAND_SEARCH_HTML)
        self.assertEqual([c["name"] for c in cards], ["Dr. Mario", "Super Mario Bros."])
        self.assertEqual(cards[0]["url"], "/en/consoles/dendy/roms/dr-mario")
        self.assertEqual(cards[0]["system"], "nes")
        self.assertEqual(cards[0]["image"],
                         "https://ss.emu-land.net/nes_pict/Dr.%20Mario_01.png")

    def test_game_page(self):
        info = rs.parse_emuland_game_page(EMULAND_GAME_HTML, {
            "url": "/en/consoles/3do/games/alone-in-the-dark",
            "system": "3do", "console": "3DO"})
        self.assertEqual(info["name"], "Alone in the Dark")
        self.assertEqual(info["genre"], "action, adventure, horror")
        self.assertEqual(info["players"], "1")
        self.assertEqual(info["developer"], "Krisalis Software")
        self.assertEqual(info["year"], "1994")
        self.assertIn("Survival Horror", info["desc"])
        self.assertEqual(info["image"],
                         "https://ss.emu-land.net/3do_pict/Alone%20in%20the%20Dark.png")
        self.assertIsNone(info["rating"])
        self.assertIn("Alone in the Dark - Japan", info["alts"])
        self.assertIn("Alone in the Dark (Japan)", info["alts"])

    def test_letters(self):
        self.assertEqual(rs.emuland_letters(EMULAND_SECTION_HTML, "consoles", "3do"),
                         ["a", "b", "top"])

    def test_slug_mapping(self):
        self.assertEqual(rs.EMULAND_SLUGS["dendy"][1], "nes")
        self.assertEqual(rs.EMULAND_SLUGS["2600"][1], "atari2600")
        self.assertEqual(rs.EMULAND_SLUGS["gb"][1], "gb")
        self.assertEqual(rs.EMULAND_SLUGS["x86"][1], "dos")
        self.assertEqual(rs.EMULAND_SLUGS["cps"][1], "fbneo")
        self.assertEqual(rs.EMULAND_SLUGS["ps2"][1], "ps2")

    def test_image_is_percent_encoded(self):
        self.assertEqual(rs._emuland_image("//ss.emu-land.net/a b(c).png"),
                         "https://ss.emu-land.net/a%20b%28c%29.png")
        self.assertEqual(rs._emuland_image("/img/relative.png"), "")


class SystemFilterTests(unittest.TestCase):
    def test_device_es_systems_drives_the_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "es_systems.cfg")
            with open(cfg, "w", encoding="utf-8") as f:
                f.write("<systemList>"
                        "<system><fullname>Super Nintendo</fullname><name>snes</name></system>"
                        "<system><fullname>PlayStation 2</fullname><name>ps2</name></system>"
                        "<system><fullname>Nintendo DS</fullname><name>nds</name></system>"
                        "</systemList>")
            self.assertEqual(rs.supported_systems(cfg), {"snes", "nds"})

    def test_fallback_hides_systems_the_h700_cannot_run(self):
        systems = rs.supported_systems("/nonexistent/es_systems.cfg")
        for system in ("snes", "nes", "psp", "nds", "psx", "saturn", "3do",
                       "atari2600", "dos", "c64", "fbneo"):
            self.assertIn(system, systems)
        for system in ("ps2", "ps3", "gamecube", "wii", "xbox", "3ds", "switch"):
            self.assertNotIn(system, systems)

    def test_app_only_offers_supported_consoles(self):
        pygame.font.init()
        original = rs.supported_systems
        rs.supported_systems = lambda: {"snes", "nes"}
        try:
            with tempfile.TemporaryDirectory() as tmp:
                app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True,
                             roms=tmp, offline=True)
                self.assertEqual({c[2] for c in app.consoles}, {"snes", "nes"})
                self.assertEqual(app.catalog.key, "romspedia")
                app.step_source(1)
                self.assertEqual(app.catalog.key, "emuland")
                self.assertEqual({c[2] for c in app.consoles}, {"snes", "nes"})
                app.step_source(1)
                self.assertEqual(app.catalog.key, "romsgames")
                self.assertEqual({c[2] for c in app.consoles}, {"snes", "nes"})
                app.step_source(1)
                self.assertEqual(app.catalog.key, "planetemu")
                self.assertEqual({c[2] for c in app.consoles}, {"snes", "nes"})
        finally:
            rs.supported_systems = original


class SettingsTests(unittest.TestCase):
    """The source and the search text survive a restart."""

    def setUp(self):
        pygame.font.init()
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def app(self, **kw):
        return rs.App(pygame.Surface((rs.W, rs.H)), headless=True, roms=self.tmp.name,
                      offline=True, **kw)

    def test_source_and_query_are_kept(self):
        app = self.app()
        self.assertEqual(app.catalogue, rs.DEFAULT_CATALOGUE)
        self.assertEqual(app.query, "")
        app.set_catalogue("archive", announce=False)
        app.type_text("zelda")
        app.run(frames=1)
        again = self.app()
        self.assertEqual(again.catalogue, "archive")
        self.assertEqual(again.query, "zelda")
        self.assertEqual({c[2] for c in again.consoles},
                         {c[2] for c in again.available_consoles()})

    def test_command_line_source_wins(self):
        app = self.app()
        app.set_catalogue("archive", announce=False)
        app.save_settings()
        self.assertEqual(self.app(catalogue="emuland").catalogue, "emuland")

    def test_broken_or_unknown_settings_fall_back(self):
        os.makedirs(os.path.join(self.tmp.name, rs.APP_DIR), exist_ok=True)
        path = os.path.join(self.tmp.name, rs.APP_DIR, "settings.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(self.app().catalogue, rs.DEFAULT_CATALOGUE)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"source": "gone-site", "query": "x" * 500}, f)
        app = self.app()
        self.assertEqual(app.catalogue, rs.DEFAULT_CATALOGUE)
        self.assertEqual(len(app.query), rs.MAX_QUERY)

    def test_demo_runs_leave_settings_alone(self):
        app = self.app(remember=False)
        app.set_catalogue("archive", announce=False)
        app.save_settings()
        self.assertFalse(os.path.exists(app.settings_path))


class NavigationTests(unittest.TestCase):
    def setUp(self):
        pygame.font.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True,
                          roms=self.tmp.name, offline=True)
        self.app.results = [{"name": "Super Mario World", "system": "snes"}]
        self.app.results_source = ("search", "mario")
        self.app.results_loading = False

    def tearDown(self):
        self.tmp.cleanup()

    def press(self, *names):
        self.app.input.pressed = set(names)
        self.app.handle_input()
        self.app.input.pressed = set()

    def test_search_results_go_back_home(self):
        self.app.state = "home"
        self.app.open_keyboard("")
        self.app.state = "results"
        self.press("b")
        self.assertEqual(self.app.state, "home")

    def test_search_results_go_back_to_consoles_when_started_there(self):
        self.app.state = "consoles"
        self.app.open_keyboard("")
        self.app.state = "results"
        self.press("select")
        self.assertEqual(self.app.state, "consoles")

    def test_refining_the_query_still_returns_to_results(self):
        self.app.state = "home"
        self.app.open_keyboard("")
        self.app.state = "results"
        self.press("start")                  # edit the query
        self.assertEqual(self.app.state, "keyboard")
        self.press("select")                 # closing the keyboard goes back
        self.assertEqual(self.app.state, "results")
        self.press("b")                      # then back to the start screen
        self.assertEqual(self.app.state, "home")

    def test_console_grid_moves_by_column_and_row(self):
        self.app.consoles = [(f"c{n}", f"Console {n}", "snes", "C") for n in range(5)]
        self.app.state = "consoles"
        self.app.console_sel = 0
        self.press("right")
        self.assertEqual(self.app.console_sel, 1)
        self.press("right")                  # already in the last column
        self.assertEqual(self.app.console_sel, 1)
        self.press("down")
        self.assertEqual(self.app.console_sel, 1 + rs.CONSOLE_COLS)
        self.press("down")                   # the last row has one tile: land on it
        self.assertEqual(self.app.console_sel, 4)
        self.press("up")
        self.assertEqual(self.app.console_sel, 4 - rs.CONSOLE_COLS)
        self.press("left")                   # already in the first column
        self.assertEqual(self.app.console_sel, 4 - rs.CONSOLE_COLS)
        self.press("right")
        self.press("left")
        self.assertEqual(self.app.console_sel, 4 - rs.CONSOLE_COLS)

    def test_console_grid_scrolls_to_the_selection(self):
        n = (rs.CONSOLE_ROWS + 3) * rs.CONSOLE_COLS
        self.app.consoles = [(f"c{i}", f"Console {i}", "snes", "C") for i in range(n)]
        self.app.state = "consoles"
        self.app.console_sel = 0
        for _ in range(rs.CONSOLE_ROWS + 3):
            self.press("down")
        row = self.app.console_sel // rs.CONSOLE_COLS
        self.assertTrue(self.app.console_top <= row < self.app.console_top + rs.CONSOLE_ROWS)
        self.app.draw()

    def test_held_direction_repeats(self):
        i = rs.Input()
        i._set("down", True)
        self.assertIn("down", i.pressed)
        i.pressed.clear()
        i._repeat()                          # not yet: still within the delay
        self.assertNotIn("down", i.pressed)
        i.repeat_at["down"] = time.time() - 0.01
        i._repeat()
        self.assertIn("down", i.pressed)
        i._set("down", False)
        i.pressed.clear()
        i._repeat()
        self.assertNotIn("down", i.pressed)

    def test_console_browsing_still_goes_back_to_consoles(self):
        self.app.state = "results"
        self.app.results_source = ("console", "super-nintendo")
        self.press("b")
        self.assertEqual(self.app.state, "consoles")


    def test_consoles_screen_draws_for_every_catalogue(self):
        pygame.font.init()
        with tempfile.TemporaryDirectory() as tmp:
            app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True,
                         roms=tmp, offline=True)
            for key in rs.CATALOGUES:
                app.set_catalogue(key, announce=False)
                self.assertTrue(app.consoles)
                app.state = "consoles"
                app.draw()                       # must not raise
                app.console_sel = len(app.consoles) - 1
                app.draw()


class KeyboardTests(unittest.TestCase):
    """The search keyboard is QWERTY, in Knulli's on-screen keyboard order."""

    def setUp(self):
        pygame.font.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True,
                          roms=self.tmp.name, offline=True)

    def tearDown(self):
        self.tmp.cleanup()

    def press(self, *names):
        self.app.input.pressed = set(names)
        self.app.handle_input()
        self.app.input.pressed = set()

    def key(self):
        return self.app.kb_keys()[self.app.kb_index]

    def test_layout_is_qwerty_with_the_number_row_on_top(self):
        rows = [list(row) for row in rs.App.KEYBOARD_LAYOUT]
        self.assertEqual("".join(rows[0]), "1234567890")
        self.assertEqual("".join(rows[1]), "QWERTYUIOP")
        self.assertEqual("".join(rows[2][:9]), "ASDFGHJKL")
        self.assertEqual("".join(rows[3][:7]), "ZXCVBNM")

    def test_every_key_is_there_once_in_equal_rows(self):
        self.assertTrue(all(len(row) == rs.App.KB_COLS
                            for row in rs.App.KEYBOARD_LAYOUT))
        keys = self.app.kb_keys()
        for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-":
            self.assertEqual(keys.count(ch), 1, ch)
        # A wide key fills neighbouring cells of one row, and only that row.
        for key in ("SPACE", "DEL", "CLEAR", "SEARCH"):
            rows = [n for n, row in enumerate(rs.App.KEYBOARD_LAYOUT) if key in row]
            self.assertEqual(len(rows), 1, key)
            row = rs.App.KEYBOARD_LAYOUT[rows[0]]
            first = row.index(key)
            self.assertEqual(row[first:first + row.count(key)], [key] * row.count(key))

    def test_left_and_right_step_over_wide_keys(self):
        self.app.open_keyboard("")
        self.app.kb_index = self.app.kb_keys().index("M")
        self.press("right")
        self.assertEqual(self.key(), "DEL")
        self.press("right")                 # past the rest of DEL, onto the next row
        self.assertEqual(self.key(), "CLEAR")
        self.press("right")
        self.assertEqual(self.key(), "SPACE")
        self.press("right")
        self.assertEqual(self.key(), "SEARCH")
        self.press("right")                 # the last key
        self.assertEqual(self.key(), "SEARCH")
        self.press("left")
        self.assertEqual(self.key(), "SPACE")
        self.press("up")                    # straight up from where SPACE was entered
        self.assertEqual(self.key(), "M")

    def test_search_key_runs_the_search(self):
        self.app.open_keyboard("")
        self.app.kb_index = self.app.kb_keys().index("SEARCH")
        self.press("a")                     # nothing typed yet
        self.assertEqual(self.app.state, "keyboard")
        self.app.query = "mario"
        self.press("a")
        self.assertEqual(self.app.state, "results")
        self.assertEqual(self.app.results_source, ("search", "mario"))

    def test_the_last_search_is_kept(self):
        self.app.state = "home"
        self.app.open_keyboard("")
        self.app.query = "zelda"
        self.press("start")
        self.assertEqual(self.app.state, "results")
        self.press("b")                     # back home, switch source, search again
        self.assertEqual(self.app.state, "home")
        self.press("r1")
        self.press("start")
        self.assertEqual(self.app.state, "keyboard")
        self.assertEqual(self.app.query, "zelda")
        self.app.home_sel = 0
        self.press("select")
        self.press("a")                     # the SEARCH tile shows it too
        self.assertEqual(self.app.query, "zelda")

    def test_opening_the_keyboard_starts_on_q(self):
        self.app.open_keyboard("")
        self.assertEqual(self.app.state, "keyboard")
        self.assertEqual(self.key(), "Q")

    def test_dpad_moves_one_key_and_one_row(self):
        self.app.open_keyboard("")
        self.app.kb_index = self.app.kb_keys().index("J")
        self.press("right")
        self.assertEqual(self.key(), "K")
        self.press("left")
        self.assertEqual(self.key(), "J")
        self.press("down")
        self.assertEqual(self.key(), "M")
        self.press("up")
        self.assertEqual(self.key(), "J")
        self.press("up")
        self.assertEqual(self.key(), "U")
        self.press("up")                    # the number row is above the letters
        self.assertEqual(self.key(), "7")
        self.press("up")                    # already on the top row
        self.assertEqual(self.key(), "7")

    def test_dpad_stops_at_the_edges(self):
        self.app.open_keyboard("")
        self.app.kb_index = 0
        self.press("left", "up")
        self.assertEqual(self.app.kb_index, 0)
        self.app.kb_index = len(self.app.kb_keys()) - 1
        self.press("right", "down")
        self.assertEqual(self.app.kb_index, len(self.app.kb_keys()) - 1)

    def test_a_types_the_highlighted_key(self):
        self.app.open_keyboard("")
        self.app.kb_index = self.app.kb_keys().index("M")
        self.press("a")
        self.assertEqual(self.app.query, "M")
        self.app.kb_index = self.app.kb_keys().index("SPACE")
        self.press("a")
        self.assertEqual(self.app.query, "M ")

    def test_del_and_clear_keys(self):
        self.app.open_keyboard("mario")
        self.app.kb_index = self.app.kb_keys().index("DEL")
        self.press("a")
        self.assertEqual(self.app.query, "mari")
        self.app.kb_index = self.app.kb_keys().index("CLEAR")
        self.press("a")
        self.assertEqual(self.app.query, "")

    def test_desktop_typing_goes_into_the_query(self):
        self.app.open_keyboard("")
        self.app.input.typed = "metroid"
        self.app.handle_input()
        self.app.input.typed = ""
        self.assertEqual(self.app.query, "metroid")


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

    def test_libretro_boxart_urls(self):
        base = ("https://raw.githubusercontent.com/libretro-thumbnails/"
                "Nintendo_-_Super_Nintendo_Entertainment_System/master/Named_Boxarts/")
        self.assertEqual(rs.libretro_boxart_urls("snes", "Super Mario Kart (USA).zip"),
                         [base + "Super%20Mario%20Kart%20%28USA%29.png"])
        self.assertEqual(rs.libretro_boxart_urls("snes", "Tom & Jerry (USA).zip"),
                         [base + "Tom%20_%20Jerry%20%28USA%29.png"])
        psx = rs.libretro_boxart_urls("psx", "Final Fantasy VII (USA) (Disc 1).chd")
        self.assertEqual(len(psx), 2)
        self.assertTrue(psx[0].endswith("/Final%20Fantasy%20VII%20%28USA%29%20%28Disc%201%29.png"))
        self.assertTrue(psx[1].endswith("/Final%20Fantasy%20VII%20%28USA%29.png"))
        self.assertEqual(rs.libretro_boxart_urls("gbc", "Tetris DX (World).zip")[1].split("/")[4],
                         "Nintendo_-_Game_Boy")       # second choice repo
        self.assertEqual(rs.libretro_boxart_urls("mame", "005.zip"), [])
        self.assertEqual(rs.libretro_boxart_urls("snes", ""), [])

    def test_libretro_link(self):
        url = ("https://raw.githubusercontent.com/libretro-thumbnails/Sony_-_PlayStation/"
               "master/Named_Boxarts/A%20Sangre%20Fria%20%28Europe%29.png")
        self.assertEqual(rs.libretro_link(url, b"A Sangre Fria (Spain) (Disc 1).png"),
                         "https://raw.githubusercontent.com/libretro-thumbnails/"
                         "Sony_-_PlayStation/master/Named_Boxarts/"
                         "A%20Sangre%20Fria%20%28Spain%29%20%28Disc%201%29.png")
        self.assertIsNone(rs.libretro_link(url, b"\x89PNG\r\n\x1a\n" + b"x" * 40))
        self.assertIsNone(rs.libretro_link(url, b"404: Not Found"))
        self.assertIsNone(rs.libretro_link(url, b""))

    def test_libretro_repos_match_fetch_images(self):
        """Same repositories as tools/fetch_images.py, minus the arcade sets."""
        import ast
        tree = ast.parse((Path(__file__).parent.parent / "tools" / "fetch_images.py").read_text())
        found = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in (
                    "SYSTEMS", "ARCADE"):
                found[node.targets[0].id] = ast.literal_eval(node.value)
        tool = {k: v for k, v in found["SYSTEMS"].items()
                if k not in found["ARCADE"] and k not in ("cavestory", "quake", "tic80",
                                                          "xrick", "gameandwatch")}
        self.assertEqual(rs.LIBRETRO_REPOS, tool)

    def test_image_ext(self):
        self.assertEqual(rs.image_ext(b"\xff\xd8\xff\xe0rest"), ".jpg")
        self.assertEqual(rs.image_ext(b"\x89PNG\r\n"), ".png")
        self.assertEqual(rs.image_ext(b"RIFF\x00\x00\x00\x00WEBPrest"), ".webp")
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

    def test_redump_alternate_titles_and_store_disc_labels(self):
        names = ["Ryuuko no Ken 2 ~ Art of Fighting 2 (World) (En,Ja,Es).chd",
                 "Ryuuko no Ken ~ Art of Fighting (World) (En,Ja,Es).chd",
                 "Resident Evil 2 (USA) (Disc 1).chd", "Resident Evil 2 (USA) (Disc 2).chd"]
        self.assertEqual(rs.match_rom("Art of Fighting 2", names),
                         "Ryuuko no Ken 2 ~ Art of Fighting 2 (World) (En,Ja,Es).chd")
        self.assertEqual(rs.match_rom("Ryuuko no Ken", names),
                         "Ryuuko no Ken ~ Art of Fighting (World) (En,Ja,Es).chd")
        for label in ("Resident Evil 2 - Disc #1", "Resident Evil 2 Disc 2 of 2"):
            self.assertIn("Resident Evil 2 (USA) (Disc", rs.match_rom(label, names))
        self.assertIsNone(rs.match_rom("Resident Evil 3", names))

    def test_brand_prefixes_are_ignored(self):
        names = ["Disney-Pixar Toy Story 3 (USA) (En,Fr,Es).zip",
                 "Disney-Pixar Cars (Europe).zip", "Disney-Pixar Cars 2 (USA).zip",
                 "Lara Croft Tomb Raider - Anniversary (USA) (En,Fr,De,Es,It).zip",
                 "Spider-Man 3 (USA).zip"]
        self.assertEqual(rs.match_rom("Toy Story 3", names),
                         "Disney-Pixar Toy Story 3 (USA) (En,Fr,Es).zip")
        self.assertEqual(rs.match_rom("Cars (v1.02)", names), "Disney-Pixar Cars (Europe).zip")
        self.assertEqual(rs.match_rom("Tomb Raider - Anniversary", names),
                         "Lara Croft Tomb Raider - Anniversary (USA) (En,Fr,De,Es,It).zip")
        # the other way round: the store has the brand, the set does not
        self.assertEqual(rs.match_rom("Marvel Spider-Man 3", names), "Spider-Man 3 (USA).zip")
        # a brand never turns a game into its sequel
        self.assertNotEqual(rs.match_rom("Cars 3", names), "Disney-Pixar Cars 2 (USA).zip")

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

    def test_renamed_titles_match(self):
        # emu-land lists this as "Adventures of Captain Comic, The"; the NES
        # no-intro set files it as "Captain Comic - The Adventure".
        names = ["Captain Comic - The Adventure (USA, Brazil) (En) (Unl).zip",
                 "Metroid (USA).zip"]
        self.assertEqual(rs.match_rom("Adventures of Captain Comic, The", names),
                         "Captain Comic - The Adventure (USA, Brazil) (En) (Unl).zip")
        # an exact name still wins over the reordered one
        self.assertEqual(
            rs.match_rom("Adventures of Captain Comic, The",
                         names + ["Adventures of Captain Comic, The (Europe).zip"]),
            "Adventures of Captain Comic, The (Europe).zip")
        self.assertEqual(rs.word_key("Adventures of Captain Comic, The"),
                         rs.word_key("Captain Comic - The Adventure"))

    def test_word_order_rule_does_not_overmatch(self):
        self.assertIsNone(rs.match_rom("Super Mario Bros.", ["Mario Bros. (USA).zip"]))
        self.assertIsNone(rs.match_rom("Tetris 2", ["Tetris (USA).zip"]))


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

    def test_not_enough_space_to_unpack(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = self._zip(os.path.join(tmp, "a.zip"), [("Game (USA).iso", b"\0" * 4096)])
            original = rs.shutil.disk_usage
            rs.shutil.disk_usage = lambda path: original(tmp)._replace(free=1024)
            try:
                with self.assertRaises(rs.InstallError) as ctx:
                    rs.extract_archive(archive, os.path.join(tmp, "out"))
                self.assertIn("Not enough space", str(ctx.exception))
            finally:
                rs.shutil.disk_usage = original
            self.assertFalse(os.path.exists(os.path.join(tmp, "out", "Game (USA).iso")))

    def test_unpack_progress_reaches_the_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = self._zip(os.path.join(tmp, "a.zip"),
                                [("Game (USA).iso", os.urandom(3 << 20))])
            seen = []
            out = rs.extract_archive(archive, os.path.join(tmp, "out"), seen.append)
            self.assertEqual(seen[-1], 1.0)
            self.assertEqual(os.path.getsize(out[0]), 3 << 20)
            self.assertEqual([os.path.basename(p) for p in rs.pick_rom_files(out, "psp")],
                             ["Game (USA).iso"])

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

    def test_install_virtual_boy_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            archive = os.path.join(tmp, "Virtual Boy Wario Land (Japan, USA).zip")
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("Virtual Boy Wario Land (Japan, USA).vb", b"\x00" * 8192)
            summary = rs.install_game(
                roms, "virtualboy", archive, "Virtual Boy Wario Land (Japan, USA).zip",
                "Virtual Boy Wario Land", None, "", None,
                os.path.join(tmp, "cache"), None, lambda m: None)
            self.assertEqual(summary["relpath"],
                             "Virtual Boy Wario Land (Japan, USA).vb")
            self.assertTrue(os.path.exists(os.path.join(
                roms, "virtualboy", summary["relpath"])))


class SourceCoverageTests(unittest.TestCase):
    def test_redump_disc_systems_have_sources(self):
        for system in ("psx", "saturn", "segacd", "dreamcast", "3do", "pcenginecd",
                       "neogeocd", "cdi"):
            self.assertTrue(rs.SOURCES.get(system), system)
            self.assertIn(".chd" if system != "psx" else ".cue", rs.SYSTEM_EXTS[system])
            self.assertNotIn(system, rs.SEVEN_Z_SYSTEMS)

    def test_psp_installs_from_the_redump_set(self):
        self.assertEqual(rs.SOURCES["psp"], ["ef_sony_psp_part_1of3", "ef_sony_psp_part_2of3",
                                             "ef_sony_psp_part_3of3"])
        self.assertNotIn("psp", rs.SEVEN_Z_SYSTEMS)       # zips: nothing extra needed
    def test_every_source_has_extensions(self):
        for system in rs.SOURCES:
            self.assertTrue(rs.SYSTEM_EXTS.get(system), system)

    def test_new_systems_are_installable(self):
        for system in ("segacd", "sega32x", "atari5200", "atari7800", "lynx",
                       "jaguar", "atarist", "c64", "msx1", "msx2", "pcengine",
                       "virtualboy", "wswan", "wswanc", "colecovision",
                       "intellivision"):
            self.assertIn(system, rs.SOURCES)
            self.assertTrue(rs.SYSTEM_EXTS.get(system), system)

    def test_seven_z_systems_have_sources_and_extensions(self):
        for system in rs.SEVEN_Z_SYSTEMS:
            self.assertIn(system, rs.SOURCES)
            self.assertTrue(rs.SYSTEM_EXTS.get(system), system)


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


class DownloadTests(unittest.TestCase):
    """Big files: a dropped connection resumes instead of starting over."""

    def setUp(self):
        import http.server
        import threading
        self.data = os.urandom(300_000)
        self.requests = []
        test = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                rng = self.headers.get("Range")
                test.requests.append(rng)
                start = int(rng.split("=")[1].split("-")[0]) if rng else 0
                body = test.data[start:]
                self.send_response(206 if rng else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if len(test.requests) == 1:      # first try: drop the line halfway
                    self.wfile.write(body[:len(body) // 2])
                    self.wfile.flush()
                    self.connection.shutdown(2)
                    return
                self.wfile.write(body)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/game.zip"
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def test_resumes_after_a_dropped_connection(self):
        dest = os.path.join(self.tmp.name, "game.zip")
        done, total = rs.Http().download(self.url, dest)
        self.assertEqual((done, total), (len(self.data), len(self.data)))
        with open(dest, "rb") as f:
            self.assertEqual(f.read(), self.data)
        self.assertIsNone(self.requests[0])
        self.assertEqual(self.requests[1], f"bytes={len(self.data) // 2}-")
        self.assertFalse(os.path.exists(dest + ".part"))

    def test_cancel_removes_the_partial_file(self):
        import threading
        cancel = threading.Event()
        cancel.set()
        dest = os.path.join(self.tmp.name, "game.zip")
        with self.assertRaises(rs.HttpError):
            rs.Http().download(self.url, dest, cancel=cancel)
        self.assertFalse(os.path.exists(dest + ".part"))
        self.assertFalse(os.path.exists(dest))


class ParallelDownloadTests(unittest.TestCase):
    """Big files come in over several connections, in pieces, written in order."""

    def setUp(self):
        import http.server
        import threading
        self.saved = (rs.PIECE, rs.PARALLEL_MIN)
        rs.PIECE = 64 * 1024
        rs.PARALLEL_MIN = 1
        self.data = os.urandom(1_000_003)               # 16 pieces, the last one short
        self.ranges = True
        self.drop_once = set()                          # piece starts to cut off once
        self.missing = False
        self.on_request = None                          # called with the request count
        self.requests = []
        self.connections = set()
        self.lock = threading.Lock()
        test = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"               # keep-alive, like archive.org

            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/redirect":
                    self.send_response(302)
                    self.send_header("Location", "/file.zip")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                rng = self.headers.get("Range")
                with test.lock:
                    test.requests.append((self.path, rng))
                    test.connections.add(self.client_address)
                    if test.on_request:
                        test.on_request(len(test.requests))
                if test.missing:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                size = len(test.data)
                if rng and test.ranges:
                    a, _, b = rng.split("=")[1].partition("-")
                    a, b = int(a), int(b) if b else size - 1
                    body = test.data[a:b + 1]
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
                else:
                    a, body = 0, test.data
                    self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                with test.lock:
                    drop = a in test.drop_once
                    test.drop_once.discard(a)
                if drop:                                # cut the line halfway
                    self.wfile.write(body[:len(body) // 2])
                    self.wfile.flush()
                    self.close_connection = True
                    self.connection.shutdown(2)
                    return
                self.wfile.write(body)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *args: None   # clients that hang up on cancel
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = os.path.join(self.tmp.name, "game.zip")

    def tearDown(self):
        rs.PIECE, rs.PARALLEL_MIN = self.saved
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def saved_data(self):
        with open(self.dest, "rb") as f:
            return f.read()

    def test_pieces_over_four_connections(self):
        seen = []
        done, total = rs.Http().download(self.base + "/file.zip", self.dest,
                                         lambda d, t: seen.append((d, t)), size=len(self.data))
        self.assertEqual((done, total), (len(self.data), len(self.data)))
        self.assertEqual(self.saved_data(), self.data)
        self.assertEqual(self.requests[0], ("/file.zip", "bytes=0-0"))    # the probe
        pieces = sorted(r for _p, r in self.requests[1:])
        self.assertEqual(len(pieces), 16)
        self.assertIn("bytes=983040-1000002", pieces)                     # the short last piece
        self.assertLessEqual(len(self.connections), 1 + rs.PARALLEL_STREAMS)
        self.assertGreater(len(self.connections), 2)                      # really in parallel
        self.assertEqual(seen[-1], (len(self.data), len(self.data)))
        self.assertEqual([d for d, _t in seen], sorted(d for d, _t in seen))
        self.assertFalse(os.path.exists(self.dest + ".part"))

    def test_a_dropped_piece_resumes_inside_the_piece(self):
        self.drop_once = {65536 * 3}
        rs.Http().download(self.base + "/file.zip", self.dest, size=len(self.data))
        self.assertEqual(self.saved_data(), self.data)
        retry = 65536 * 3 + 65536 // 2
        self.assertIn(f"bytes={retry}-{65536 * 4 - 1}", [r for _p, r in self.requests])

    def test_pieces_go_to_the_redirected_url(self):
        rs.Http().download(self.base + "/redirect", self.dest, size=len(self.data))
        self.assertEqual(self.saved_data(), self.data)
        self.assertEqual({p for p, _r in self.requests}, {"/file.zip"})

    def test_no_ranges_means_one_stream(self):
        self.ranges = False
        done, _total = rs.Http().download(self.base + "/file.zip", self.dest,
                                          size=len(self.data))
        self.assertEqual(done, len(self.data))
        self.assertEqual(self.saved_data(), self.data)
        self.assertEqual([r for _p, r in self.requests], ["bytes=0-0", None])

    def test_small_files_skip_the_probe(self):
        rs.PARALLEL_MIN = 8 << 20
        rs.Http().download(self.base + "/file.zip", self.dest, size=len(self.data))
        self.assertEqual(self.saved_data(), self.data)
        self.assertEqual([r for _p, r in self.requests], [None])

    def test_a_missing_file_fails_at_once(self):
        self.missing = True
        with self.assertRaises(rs.HttpError) as caught:
            rs.Http().download(self.base + "/file.zip", self.dest, size=len(self.data))
        self.assertIn("404", str(caught.exception))
        self.assertEqual(len(self.requests), 1)
        self.assertFalse(os.path.exists(self.dest + ".part"))

    def test_cancel_stops_every_stream(self):
        import threading
        cancel = threading.Event()
        self.on_request = lambda n: n == 5 and cancel.set()
        with self.assertRaises(rs.Cancelled):
            rs.Http().download(self.base + "/file.zip", self.dest, cancel=cancel,
                               size=len(self.data))
        self.assertLess(len(self.requests), 17)         # it did not fetch everything
        self.assertFalse(os.path.exists(self.dest + ".part"))
        self.assertFalse(os.path.exists(self.dest))


class DiscInstallTests(unittest.TestCase):
    """CHD files install as they are; multi-disc games get an .m3u."""

    def chd(self, path, body=b"disc"):
        with open(path, "wb") as f:
            f.write(b"MComprHD" + body * 200)
        return path

    def test_chd_installs_without_unpacking(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            path = self.chd(os.path.join(tmp, "a1b2c3.chd"))
            self.assertEqual(rs.archive_kind(path), "chd")
            summary = rs.install_game(roms, "dreamcast", path, "Crazy Taxi (USA).chd",
                                      "Crazy Taxi", None, "", None, tmp)
            self.assertEqual(summary["relpath"], "Crazy Taxi (USA).chd")
            with open(os.path.join(roms, "dreamcast", "Crazy Taxi (USA).chd"), "rb") as f:
                self.assertTrue(f.read().startswith(b"MComprHD"))
            self.assertIn("./Crazy Taxi (USA).chd",
                          open(os.path.join(roms, "dreamcast", "gamelist.xml")).read())

    def test_multi_disc_chd_game_gets_a_playlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            archives = [(self.chd(os.path.join(tmp, f"{n}.chd"), str(n).encode()),
                         f"Panzer Dragoon Saga (USA) (Disc {n}).chd") for n in (1, 2, 3, 4)]
            summary = rs.install_discs(roms, "saturn", archives, "Panzer Dragoon Saga",
                                       None, "", None, tmp)
            folder = os.path.join(roms, "saturn")
            self.assertEqual(summary["relpath"], "Panzer Dragoon Saga (USA).m3u")
            self.assertEqual(summary["discs"], 4)
            with open(os.path.join(folder, "Panzer Dragoon Saga (USA).m3u")) as f:
                self.assertEqual(f.read().splitlines(),
                                 [f"Panzer Dragoon Saga (USA) (Disc {n}).chd" for n in (1, 2, 3, 4)])
            gamelist = open(os.path.join(folder, "gamelist.xml")).read()
            self.assertIn("./Panzer Dragoon Saga (USA).m3u", gamelist)
            self.assertNotIn("(Disc 1).chd</path>", gamelist)      # one entry, not four
            self.assertEqual(rs.find_existing_rom(roms, "saturn",
                                                  "Panzer Dragoon Saga (USA) (Disc 2).chd"),
                             os.path.join(folder, "Panzer Dragoon Saga (USA).m3u"))

    def test_multi_disc_cue_bin_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            archives = []
            for n in (1, 2):
                base = f"Metal Gear Solid (USA) (Disc {n})"
                path = os.path.join(tmp, f"{n}.zip")
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr(base + ".cue", f'FILE "{base}.bin" BINARY')
                    z.writestr(base + ".bin", b"x" * 2048)
                archives.append((path, base + ".zip"))
            rs.install_discs(roms, "psx", archives, "Metal Gear Solid", None, "", None, tmp)
            folder = os.path.join(roms, "psx")
            with open(os.path.join(folder, "Metal Gear Solid (USA).m3u")) as f:
                self.assertEqual(f.read().splitlines(),
                                 ["Metal Gear Solid (USA) (Disc 1).cue",
                                  "Metal Gear Solid (USA) (Disc 2).cue"])
            self.assertTrue(os.path.exists(os.path.join(folder,
                                                        "Metal Gear Solid (USA) (Disc 2).bin")))

    def test_no_playlist_means_one_entry_per_disc(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            archives = [(self.chd(os.path.join(tmp, f"{n}.chd")), f"BrainDead 13 (USA) (Disc {n}).chd")
                        for n in (1, 2)]
            summary = rs.install_discs(roms, "3do", archives, "BrainDead 13", None, "", None,
                                       tmp, playlist=False)
            folder = os.path.join(roms, "3do")
            self.assertFalse(os.path.exists(os.path.join(folder, "BrainDead 13 (USA).m3u")))
            gamelist = open(os.path.join(folder, "gamelist.xml")).read()
            for n in (1, 2):
                self.assertIn(f"./BrainDead 13 (USA) (Disc {n}).chd", gamelist)
                self.assertIn(f"<name>BrainDead 13 (Disc {n})</name>", gamelist)
            self.assertEqual(summary["discs"], 2)

    def test_playlist_systems_come_from_es_systems(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "es_systems.cfg")
            with open(cfg, "w") as f:
                f.write("<systemList><system><name>psx</name><extension>.cue .m3u .chd"
                        "</extension></system><system><name>3do</name><extension>.iso .chd"
                        "</extension></system></systemList>")
            self.assertEqual(rs.playlist_systems(cfg), {"psx"})
            self.assertIn("psx", rs.playlist_systems(os.path.join(tmp, "missing.cfg")))

    def test_a_failed_disc_leaves_nothing_behind(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            good = self.chd(os.path.join(tmp, "1.chd"))
            bad = os.path.join(tmp, "2.chd")
            with open(bad, "wb") as f:
                f.write(b"not an image")
            with self.assertRaises(rs.InstallError):
                rs.install_discs(roms, "saturn", [(good, "Game (USA) (Disc 1).chd"),
                                                  (bad, "Game (USA) (Disc 2).chd")],
                                 "Game", None, "", None, tmp)
            self.assertEqual([n for n in os.listdir(os.path.join(roms, "saturn"))
                              if n.endswith((".chd", ".m3u"))], [])

    def test_bios_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            os.makedirs(os.path.join(tmp, "bios", "neocd"))
            self.assertEqual(rs.missing_bios(roms, "pcenginecd"), "syscard3.pce")
            self.assertIsNone(rs.missing_bios(roms, "psx"))         # built-in BIOS is enough
            open(os.path.join(tmp, "bios", "syscard3.pce"), "wb").close()
            self.assertIsNone(rs.missing_bios(roms, "pcenginecd"))
            self.assertEqual(rs.missing_bios(roms, "neogeocd"), "neocd/front-sp1.bin")
            open(os.path.join(tmp, "bios", "neocd", "top-sp1.bin"), "wb").close()
            self.assertIsNone(rs.missing_bios(roms, "neogeocd"))

    def test_sega_cd_bios_follows_the_disc_region(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            os.makedirs(os.path.join(tmp, "bios"))
            self.assertEqual(rs.missing_bios(roms, "segacd", "Dune (Europe) (En,Fr,De,Es,It)"),
                             "bios_CD_E.bin")
            self.assertEqual(rs.missing_bios(roms, "segacd", "Dune (USA)"), "bios_CD_U.bin")
            self.assertEqual(rs.missing_bios(roms, "segacd", "Japan"), "bios_CD_J.bin")
            self.assertEqual(rs.game_region("Duke Nukem (USA)"), "usa")      # not "uk"
            self.assertEqual(rs.game_region("Sonic CD (E)"), "europe")
            open(os.path.join(tmp, "bios", "bios_CD_E.bin"), "wb").close()
            self.assertIsNone(rs.missing_bios(roms, "segacd", "Dune (Europe)"))
            self.assertEqual(rs.missing_bios(roms, "segacd", "Dune (USA)"), "bios_CD_U.bin")

    def test_every_listed_bios_file_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            os.makedirs(os.path.join(tmp, "bios"))
            self.assertEqual(rs.missing_bios(roms, "intellivision"), "exec.bin and grom.bin")
            open(os.path.join(tmp, "bios", "exec.bin"), "wb").close()
            self.assertEqual(rs.missing_bios(roms, "intellivision"), "grom.bin")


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
            self.assertEqual(src.items("dos"), [])
            with self.assertRaises(rs.SourceError):
                src.find("dos", "Commander Keen")

    def test_discs_of_a_multi_disc_game(self):
        files = {"files": [{"name": n, "size": 100} for n in (
            "Final Fantasy VII (USA) (Disc 2).zip", "Final Fantasy VII (USA) (Disc 1).zip",
            "Final Fantasy VII (USA) (Disc 3).zip", "Final Fantasy VII (Europe) (Disc 1).zip",
            "Crash Bandicoot (USA).zip")]}
        with tempfile.TemporaryDirectory() as tmp:
            src = rs.ArchiveSource(tmp, FakeHttp(files), lambda m: None)
            src.sources["psx"] = ["set"]
            match = src.find("psx", "Final Fantasy VII")
            self.assertIn("(USA) (Disc", match["name"])
            self.assertEqual([d["name"] for d in src.discs("psx", match)],
                             [f"Final Fantasy VII (USA) (Disc {n}).zip" for n in (1, 2, 3)])
            crash = src.find("psx", "Crash Bandicoot")
            self.assertEqual(src.discs("psx", crash), [crash])

    def test_chd_files_are_matched(self):
        names = ["Crazy Taxi (USA).chd", "Crazy Taxi 2 (USA).chd", "readme.txt"]
        self.assertEqual(rs.match_rom("Crazy Taxi", names), "Crazy Taxi (USA).chd")

    def test_sources_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "sources.json"), "w", encoding="utf-8") as f:
                json.dump({"psx": ["my-psx-set"], "snes": "one-item",
                           "atari2600": ["a", "b"]}, f)
            src = rs.ArchiveSource(tmp, FakeHttp({"files": []}), lambda m: None)
            self.assertEqual(src.items("psx"), ["my-psx-set"])
            self.assertEqual(src.items("snes"), ["one-item"])
            self.assertEqual(src.items("atari2600"), ["a", "b"])

    def test_find_uses_alternate_titles(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = {"files": [{"name": "Puzzle Boy II (Japan).zip", "size": "1024"}]}
            src = rs.ArchiveSource(tmp, FakeHttp(meta), lambda m: None)
            self.assertIsNone(src.find("gb", "A-mazing Tater"))
            found = src.find("gb", "A-mazing Tater", alternates=["Puzzle Boy II"])
            self.assertEqual(found["name"], "Puzzle Boy II (Japan).zip")


# archive.org's listing of a zip's contents, as served (trimmed).
ZIP_LISTING_HTML = """
<table class="archext">
<caption>listing of set.zip</caption>
<tr><th>file<th>as jpg<th>timestamp<th>size</tr>
<tr><td>sv/<td><td>2026-04-24 14:52<td id="size"></tr>
<tr><td><a href="//archive.org/download/set/set.zip/sv%2FAlien%20%28USA%2C%20Europe%29.zip">sv/Alien (USA, Europe).zip</a><td><td>2022-12-15 03:19<td id="size">17057</tr>
<tr><td><a href="//archive.org/download/set/set.zip/sv%2FTom%20%26%20Jerry.zip">sv/Tom &amp; Jerry.zip</a><td><td>2022-12-15 03:19<td id="size">2048</tr>
<tr><td><a href="//archive.org/download/set/set.zip/sv%2Fimages%2FAlien.png">sv/images/Alien.png</a><td><a href="x">jpg</a><td>2022-12-15 03:19<td id="size">9000</tr>
<tr><td><a href="//archive.org/download/set/set.zip/__MACOSX%2Fsv%2F._Alien.zip">__MACOSX/sv/._Alien.zip</a><td><td>2022-12-15 03:19<td id="size">120</tr>
<tr><td><a href="//archive.org/download/set/set.zip/other%2FBoot.zip">other/Boot.zip</a><td><td>2022-12-15 03:19<td id="size">10</tr>
</table>
"""


class ListingHttp:
    """Http stand-in for archive.org: item metadata, or a zip's listing."""

    def __init__(self, meta=None, listing=""):
        self.meta, self.listing, self.urls = meta or {"files": []}, listing, []

    def get_json(self, url, timeout=None):
        self.urls.append(url)
        return self.meta

    def get_text(self, url, timeout=None):
        self.urls.append(url)
        return self.listing


class InnerZipSourceTests(unittest.TestCase):
    """Sets that are one big zip: the games are read from inside it."""

    def test_split_source(self):
        self.assertEqual(rs.split_source("No-Intro_NES"), ("No-Intro_NES", "", ""))
        self.assertEqual(rs.split_source("set/Games/"), ("set", "", "Games/"))
        self.assertEqual(rs.split_source("set/all.zip"), ("set", "all.zip", ""))
        self.assertEqual(rs.split_source("set/A b,c.zip/x y/"), ("set", "A b,c.zip", "x y/"))

    def test_zip_listing(self):
        self.assertEqual(rs.zip_listing(ZIP_LISTING_HTML), [
            ("sv/Alien (USA, Europe).zip", 17057), ("sv/Tom & Jerry.zip", 2048),
            ("sv/images/Alien.png", 9000), ("other/Boot.zip", 10)])

    def test_find_inside_a_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            http = ListingHttp(listing=ZIP_LISTING_HTML)
            src = rs.ArchiveSource(tmp, http, lambda m: None)
            src.sources["supervision"] = ["set/set.zip/sv/"]
            self.assertFalse(src.has_list("supervision"))
            names = [f[0] for f in src.files("supervision")]
            self.assertEqual(names, ["set.zip/sv/Alien (USA, Europe).zip",
                                     "set.zip/sv/Tom & Jerry.zip", "set.zip/sv/images/Alien.png"])
            self.assertEqual(http.urls, ["https://archive.org/download/set/set.zip/"])
            self.assertTrue(src.has_list("supervision"))
            found = src.find("supervision", "Alien")
            self.assertEqual(found["item"], "set")
            self.assertEqual(found["size"], 17057)
            self.assertEqual(found["url"], "https://archive.org/download/set/set.zip/sv/"
                                           "Alien%20%28USA%2C%20Europe%29.zip")
            src.files("supervision")
            self.assertEqual(len(http.urls), 1)           # the list is cached

    def test_bare_rom_files_are_matched(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = {"files": [{"name": "cpc/Gryzor (Europe).dsk", "size": "190000"},
                              {"name": "cpc/images/Gryzor (Europe).png", "size": "9000"}]}
            src = rs.ArchiveSource(tmp, ListingHttp(meta), lambda m: None)
            src.sources["amstradcpc"] = ["set"]
            self.assertEqual(src.find("amstradcpc", "Gryzor")["name"], "cpc/Gryzor (Europe).dsk")

    def test_install_a_bare_rom(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms = os.path.join(tmp, "roms")
            download = os.path.join(tmp, "x.dsk")
            with open(download, "wb") as f:
                f.write(b"MV - CPCEMU Disk-File\r\n" + b"\0" * 4096)
            summary = rs.install_game(roms, "amstradcpc", download, "cpc/Gryzor (Europe).dsk",
                                      "Gryzor", None, "", None, os.path.join(tmp, "cache"),
                                      None, lambda m: None)
            self.assertEqual(summary["relpath"], "Gryzor (Europe).dsk")
            self.assertTrue(os.path.exists(os.path.join(roms, "amstradcpc", "Gryzor (Europe).dsk")))

    def test_every_set_is_a_console_of_the_archive_source(self):
        self.assertEqual({c[2] for c in rs.ARCHIVE_CONSOLES}, set(rs.SOURCES))
        for system in rs.SOURCES:
            self.assertTrue(rs.system_label(system), system)
            self.assertTrue(rs.system_short(system), system)

    def test_search_reads_only_lists_already_here(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = {"files": [{"name": "Super Mario World (USA).zip", "size": "1"}]}
            http = ListingHttp(meta)
            catalog = rs.ArchiveCatalogue(http)
            catalog.source = rs.ArchiveSource(tmp, http, lambda m: None)
            self.assertEqual(catalog.search("mario"), [])
            self.assertEqual(http.urls, [])                 # nothing fetched for a search
            catalog.console("snes")
            self.assertEqual([c["name"] for c in catalog.search("mario")],
                             ["Super Mario World (USA)"])

    def test_background_loader_makes_search_cover_every_console(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = {"files": [{"name": "Xenon (USA).zip", "size": "1"}]}
            http = ListingHttp(meta)
            catalog = rs.ArchiveCatalogue(http)
            catalog.source = rs.ArchiveSource(tmp, http, lambda m: None)
            catalog.search("xenon")
            self.assertEqual(catalog.searched, (0, len(catalog.slugs)))
            catalog.prefetch(["snes", "nes", "atarist", "not-a-set"])
            catalog._thread.join(10)
            self.assertEqual(catalog.loaded(), (3, 3))
            hits = catalog.search("xenon")
            self.assertEqual(sorted(c["system"] for c in hits), ["atarist", "nes", "snes"])
            self.assertEqual(catalog.searched, (3, 3))

    def test_loader_skips_a_failing_set_and_can_pause(self):
        class Failing(ListingHttp):
            def get_json(self, url, timeout=None):
                raise rs.HttpError("offline")
        with tempfile.TemporaryDirectory() as tmp:
            http = Failing()
            catalog = rs.ArchiveCatalogue(http)
            catalog.source = rs.ArchiveSource(tmp, http, lambda m: None)
            catalog.prefetch(["snes", "nes"])
            catalog._thread.join(10)
            self.assertFalse(catalog._thread.is_alive())
            self.assertEqual(catalog.failed, {"snes", "nes"})
            self.assertEqual(catalog.loaded(), (0, 2))
            catalog.pause()
            self.assertFalse(catalog.active)

    def test_app_loads_lists_only_for_the_active_archive_source(self):
        pygame.font.init()
        with tempfile.TemporaryDirectory() as tmp:
            app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True, roms=tmp,
                         offline=True, catalogue="archive", remember=False)
            self.assertIsNone(app.catalog._thread)        # offline: nothing to load
            app.http.offline = False
            calls = []
            app.catalog.prefetch = lambda systems: calls.append(systems)
            app.set_catalogue("archive", announce=False)
            self.assertEqual(calls, [[c[0] for c in app.consoles]])
            app.set_catalogue("romspedia", announce=False)
            self.assertFalse(app.catalogues["archive"].active)

    def test_partial_search_says_so(self):
        pygame.font.init()
        with tempfile.TemporaryDirectory() as tmp:
            app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True, roms=tmp,
                         offline=True, catalogue="archive", remember=False)
            app.http.online = lambda timeout=3: True       # a slow source, not a dead network
            app.query = "xenon"
            app.start_search()
            deadline = time.time() + 5
            while app.results_loading and time.time() < deadline:
                app.drain_events()
                time.sleep(0.01)
            self.assertTrue(app.results_note.startswith("searched 0 of "))
            self.assertFalse(app.results_offline)
            app.draw()                                     # the hint must fit and not raise

    def test_empty_search_without_network_says_offline(self):
        pygame.font.init()
        with tempfile.TemporaryDirectory() as tmp:
            app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True, roms=tmp,
                         offline=True, catalogue="archive", remember=False)
            app.query = "xenon"
            app.start_search()
            deadline = time.time() + 5
            while app.results_loading and time.time() < deadline:
                app.drain_events()
                time.sleep(0.01)
            self.assertTrue(app.results_offline)
            app.draw()                                     # the offline screen must not raise


class PlanetEmuTests(unittest.TestCase):
    """planetemu.net parsing: the set slug is the console, names are No-Intro."""

    def test_system_from_url(self):
        self.assertEqual(rs.planetemu_system(
            "/en/rom/nintendo-super-nintendo-entertainment-system/super-mario-world-usa"),
            "snes")
        self.assertEqual(rs.planetemu_system("/en/rom/sega-mega-drive/sonic-the-hedgehog"),
                         "megadrive")
        self.assertIsNone(rs.planetemu_system("/en/rom/some-other-set/game"))
        self.assertIsNone(rs.planetemu_system("/en/utilitaires/super-nes"))

    def test_letters(self):
        self.assertEqual(rs.planetemu_letters(PLANETEMU_LIST_HTML), ["0", "A", "B"])
        self.assertEqual(rs.planetemu_letters("<html></html>"), [])

    def test_parse_cards(self):
        entry = rs.PLANETEMU_SLUGS["nintendo-super-nintendo-entertainment-system"]
        cards = rs.parse_planetemu_cards(PLANETEMU_LIST_HTML, entry)
        self.assertEqual([c["name"] for c in cards],
                         ["Super Mario World (USA)", "Chrono Trigger (USA)"])
        self.assertEqual(cards[0]["system"], "snes")
        self.assertEqual(cards[0]["console"], "SNES")
        self.assertEqual(cards[0]["url"], "/en/rom/"
                         "nintendo-super-nintendo-entertainment-system/super-mario-world-usa")
        self.assertTrue(cards[0]["image"].startswith(
            "https://www.planetemu.net/screenshots/"))
        self.assertTrue(cards[0]["image"].endswith(".avif"))

    def test_parse_search_skips_non_rom_pages(self):
        hits = rs.parse_planetemu_search(PLANETEMU_SEARCH_HTML)
        self.assertEqual([h["name"] for h in hits], ["Super Mario World (USA)"])
        self.assertEqual(hits[0]["system"], "snes")
        self.assertEqual(hits[0]["console"], "SNES")

    def test_parse_game_page(self):
        info = rs.parse_planetemu_game_page(PLANETEMU_GAME_HTML, {
            "url": "/en/rom/nintendo-super-nintendo-entertainment-system/super-mario-world-usa"})
        self.assertEqual(info["name"], "Super Mario World (USA)")
        self.assertEqual(info["system"], "snes")
        self.assertEqual(info["console"], "SNES")
        self.assertEqual(info["filename"], "Super Mario World (USA).zip")
        self.assertEqual(info["size"], "338 KB")
        self.assertEqual(info["region"], "USA")
        self.assertTrue(info["image"].startswith("https://www.planetemu.net/screenshots/"))

    def test_every_console_maps_to_its_set(self):
        for slug, _label, system, _short in rs.PLANETEMU_CONSOLES:
            self.assertEqual(rs.PLANETEMU_SLUGS[slug][1], system, slug)
            self.assertEqual(rs.planetemu_system(f"/en/rom/{slug}/a-game"), system)


class SourcePickerTests(unittest.TestCase):
    """The source (catalogue) picker: a tile, a screen, and L1/R1 to switch."""

    def setUp(self):
        pygame.font.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True,
                          roms=self.tmp.name, offline=True)

    def tearDown(self):
        self.tmp.cleanup()

    def press(self, *names):
        self.app.input.pressed = set(names)
        self.app.handle_input()
        self.app.input.pressed = set()

    def test_x_on_home_opens_the_picker(self):
        self.app.state = "home"
        self.press("x")
        self.assertEqual(self.app.state, "sources")
        self.assertEqual(self.app.source_from, "home")
        self.assertEqual(self.app.source_sel,
                         self.app.catalogue_keys().index("romspedia"))

    def test_picking_a_source_applies_it_and_returns(self):
        self.app.state = "home"
        self.press("x")
        self.app.source_sel = self.app.catalogue_keys().index("planetemu")
        self.press("a")
        self.assertEqual(self.app.catalogue, "planetemu")
        self.assertEqual(self.app.catalog.key, "planetemu")
        self.assertEqual(self.app.state, "home")

    def test_back_leaves_the_source_alone(self):
        self.app.state = "home"
        self.press("x")
        self.app.source_sel = self.app.catalogue_keys().index("planetemu")
        self.press("b")
        self.assertEqual(self.app.catalogue, "romspedia")
        self.assertEqual(self.app.state, "home")

    def test_picker_returns_to_the_consoles_screen(self):
        self.app.open_consoles()
        self.press("x")
        self.assertEqual(self.app.source_from, "consoles")
        self.press("b")
        self.assertEqual(self.app.state, "consoles")

    def test_l1_r1_switch_without_leaving_the_list(self):
        self.app.state = "home"
        self.press("r1")
        self.assertEqual(self.app.catalogue, "emuland")
        self.assertEqual(self.app.state, "home")
        self.press("l1")
        self.assertEqual(self.app.catalogue, "romspedia")

    def test_switch_wraps_around(self):
        self.app.step_source(-1)
        self.assertEqual(self.app.catalogue, self.app.catalogue_keys()[-1])
        self.app.step_source(1)
        self.assertEqual(self.app.catalogue, "romspedia")

    def test_set_catalogue_keeps_consoles_in_step(self):
        self.app.set_catalogue("planetemu")
        self.assertEqual({c[2] for c in self.app.consoles},
                         {c[2] for c in self.app.available_consoles()})
        self.assertTrue(self.app.consoles)

    def test_picker_draws_for_every_source(self):
        self.app.state = "sources"
        for n, key in enumerate(self.app.catalogue_keys()):
            self.app.source_sel = n
            self.app.set_catalogue(key, announce=False)
            self.app.draw()                      # must not raise
        self.app.source_sel = len(self.app.catalogue_keys()) - 1
        self.app.draw()

    def test_home_draws_for_every_source(self):
        self.app.state = "home"
        for key in self.app.catalogue_keys():
            self.app.set_catalogue(key, announce=False)
            self.app.draw()

    def test_home_directions_move_between_every_tile(self):
        self.app.state = "home"
        self.app.home_sel = 0
        for _ in range(len(rs.HOME_TILES)):
            self.press("right")              # must not raise on any tile
        self.assertEqual(self.app.home_sel, len(rs.HOME_TILES) - 1)
        for _ in range(len(rs.HOME_TILES)):
            self.press("down")
        self.assertEqual(self.app.home_sel, len(rs.HOME_TILES) - 1)
        for _ in range(len(rs.HOME_TILES)):
            self.press("left")
        self.assertEqual(self.app.home_sel, 0)
        self.press("up")
        self.assertEqual(self.app.home_sel, 0)
        self.app.draw()

    def test_every_button_on_every_screen(self):
        """A stale attribute must surface as a failing test, not a toast."""
        original = rs.schedule_menu_reload
        rs.schedule_menu_reload = lambda log: True       # no real reload watcher
        try:
            for state in ("home", "consoles", "sources", "results", "detail",
                          "keyboard", "library", "games", "remove"):
                for button in ("a", "b", "x", "y", "start", "select", "l1", "r1",
                               "up", "down", "left", "right"):
                    self.app.state = state
                    self.app.home_sel = 0
                    self.app.source_sel = 0
                    self.app.console_sel = 0
                    self.app.input.pressed = {button}
                    self.app.handle_input()      # must not raise
                    self.app.input.pressed = set()
                    self.app.draw()              # must not raise
        finally:
            rs.schedule_menu_reload = original


class FakeSource:
    """An archive.org source with one SNES game in it."""

    def __init__(self, name="Super Mario World (USA).zip"):
        self.match = {"name": name, "size": 8192, "item": "set", "url": "http://x/" + name}

    def items(self, system):
        return ["set"] if system == "snes" else []

    def find(self, system, name, refresh=False, alternates=None):
        return self.match

    def discs(self, system, match):
        return [match]


class FakeDownloads:
    """Http stand-in: downloads write a small zip, everything else fails."""

    def __init__(self, fail=None):
        self.fail = fail

    def download(self, url, dest, progress=None, cancel=None, size=0):
        if self.fail:
            raise self.fail
        with zipfile.ZipFile(dest, "w") as z:
            z.writestr("Super Mario World (USA).sfc", b"\x00" * 8192)
        if progress:
            progress(8192, 8192)
        return 8192, 8192

    def get_bytes(self, url, timeout=None):
        raise rs.HttpError("no network in tests")


def png_bytes(w, h):
    import io
    buf = io.BytesIO()
    pygame.image.save(pygame.Surface((w, h)), buf, "x.png")
    return buf.getvalue()


class ReshapeCoverTests(unittest.TestCase):
    def size(self, data):
        import io
        return pygame.image.load(io.BytesIO(data)).get_size()

    def test_stretched_covers_get_the_box_shape(self):
        stretched = png_bytes(500, 710)
        self.assertEqual(self.size(rs.reshape_cover(stretched, "snes")), (512, 358))
        self.assertEqual(self.size(rs.reshape_cover(stretched, "psx")), (512, 512))
        self.assertEqual(self.size(rs.reshape_cover(stretched, "psp")), (297, 512))

    def test_other_covers_are_left_alone(self):
        wide = png_bytes(256, 187)
        self.assertIs(rs.reshape_cover(wide, "snes"), wide)          # not stretched
        stretched = png_bytes(500, 710)
        self.assertIs(rs.reshape_cover(stretched, "megadrive"), stretched)  # portrait box
        self.assertEqual(rs.reshape_cover(b"\xff\xd8\xff broken", "snes"),
                         b"\xff\xd8\xff broken")
        self.assertEqual(rs.reshape_cover(b"", "snes"), b"")


class InstallWorkerTests(unittest.TestCase):
    """The whole install, as the install screen runs it (in its thread)."""

    def setUp(self):
        pygame.font.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True,
                          roms=self.tmp.name, offline=True)
        self.app.source = FakeSource()
        self.app.schedule_reload = lambda: None          # no real reload watcher
        self.app.detail = {"name": "Super Mario World", "system": "snes",
                           "console": "SNES", "image": "http://x/cover.jpg"}

    def tearDown(self):
        self.tmp.cleanup()

    def run_install(self):
        self.app.start_install()
        deadline = time.time() + 10
        while self.app.job["state"] == "running" and time.time() < deadline:
            self.app.drain_events()
            self.app.draw()                          # every stage must draw
            time.sleep(0.01)
        return self.app.job

    def test_install_through_the_worker(self):
        self.app.http = FakeDownloads()
        job = self.run_install()
        self.assertEqual(job["state"], "done", job.get("error"))
        self.assertEqual(job["result"]["relpath"], "Super Mario World (USA).sfc")
        self.assertTrue(os.path.exists(
            os.path.join(self.tmp.name, "snes", "Super Mario World (USA).sfc")))
        tmp = os.path.join(self.tmp.name, rs.APP_DIR, "tmp")
        self.assertEqual([n for n in os.listdir(tmp) if os.path.isfile(os.path.join(tmp, n))],
                         [])                        # the download is cleaned up
        self.app.draw()
        again = self.run_install()                  # second time: already on disk
        self.assertEqual(again["state"], "done")
        self.assertTrue(again["result"]["already"])

    def test_cancelled_download(self):
        self.app.http = FakeDownloads(fail=rs.Cancelled("cancelled"))
        job = self.run_install()
        self.assertEqual(job["state"], "error")
        self.assertEqual(job["error"], "Cancelled")

    def test_game_not_in_the_set(self):
        self.app.source.find = lambda *a, **k: None
        job = self.run_install()
        self.assertEqual(job["state"], "error")
        self.assertIn("not in the SNES set", job["error"])

    def test_libretro_box_art_beats_the_store_cover(self):
        class Covers(FakeDownloads):
            def __init__(self):
                super().__init__()
                self.asked = []

            def get_bytes(self, url, timeout=None):
                self.asked.append(url)
                if "libretro-thumbnails" in url:
                    return b"\x89PNG libretro"
                return b"\xff\xd8\xff store"

        self.app.http = Covers()
        job = self.run_install()
        self.assertEqual(job["state"], "done", job.get("error"))
        self.assertEqual(job["result"]["image"], "images/Super Mario World (USA)-image.png")
        with open(os.path.join(self.tmp.name, "snes", job["result"]["image"]), "rb") as f:
            self.assertEqual(f.read(), b"\x89PNG libretro")
        self.assertEqual(len(self.app.http.asked), 1)      # the store was not needed

    def test_symlinked_libretro_box_art_is_followed(self):
        class Covers(FakeDownloads):
            def get_bytes(self, url, timeout=None):
                if url.endswith("/Super%20Mario%20World%20%28USA%29.png"):
                    return b"Super Mario World (Europe).png"     # a git symlink
                if url.endswith("/Super%20Mario%20World%20%28Europe%29.png"):
                    return b"\x89PNG europe"
                return b"\xff\xd8\xff store"

        self.app.http = Covers()
        job = self.run_install()
        self.assertEqual(job["state"], "done", job.get("error"))
        with open(os.path.join(self.tmp.name, "snes", job["result"]["image"]), "rb") as f:
            self.assertEqual(f.read(), b"\x89PNG europe")

    def test_stretched_store_cover_is_put_back_in_shape(self):
        class Covers(FakeDownloads):
            def get_bytes(self, url, timeout=None):
                if "libretro-thumbnails" in url:
                    raise rs.HttpError("HTTP 404 from raw.githubusercontent.com")
                return png_bytes(500, 710)

        self.app.http = Covers()
        job = self.run_install()
        self.assertEqual(job["state"], "done", job.get("error"))
        path = os.path.join(self.tmp.name, "snes", job["result"]["image"])
        self.assertEqual(pygame.image.load(path).get_size(), (512, 358))

    def test_store_cover_when_libretro_has_none(self):
        class Covers(FakeDownloads):
            def get_bytes(self, url, timeout=None):
                if "libretro-thumbnails" in url:
                    raise rs.HttpError("HTTP 404 from raw.githubusercontent.com")
                return b"\xff\xd8\xff store"

        self.app.http = Covers()
        job = self.run_install()
        self.assertEqual(job["state"], "done", job.get("error"))
        self.assertEqual(job["result"]["image"], "images/Super Mario World (USA)-image.jpg")

    def test_every_install_has_its_own_cancel_flag(self):
        self.app.http = FakeDownloads()
        self.run_install()
        first = self.app.cancel
        first.set()
        self.run_install()
        self.assertIsNot(self.app.cancel, first)
        self.assertFalse(self.app.cancel.is_set())


class DetailTests(unittest.TestCase):
    def test_source_label_survives_loading_the_game_page(self):
        pygame.font.init()
        with tempfile.TemporaryDirectory() as tmp:
            app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True, roms=tmp, offline=True)

            class FakeCatalogue:
                label = "example.org"

                def details(self, card):
                    return dict(card, desc="Loaded")

            app.catalogues[app.catalogue] = FakeCatalogue()
            app.open_detail({"name": "Game", "system": "snes", "url": "/game"})
            deadline = time.time() + 5
            while app.detail_loading and time.time() < deadline:
                app.drain_events()
                time.sleep(0.01)
            self.assertEqual(app.detail["desc"], "Loaded")
            self.assertEqual(app.detail["catalogue"], "example.org")


class TextLayoutTests(unittest.TestCase):
    def setUp(self):
        pygame.font.init()
        self.font = pygame.font.Font(None, 20)

    def test_cut_text_ends_in_an_ellipsis(self):
        text = " ".join(["word"] * 200)
        lines = rs.wrap(self.font, text, 200, 3)
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[-1].endswith("..."))
        self.assertLessEqual(self.font.size(lines[-1])[0], 200)

    def test_text_that_fits_is_left_alone(self):
        self.assertEqual(rs.wrap(self.font, "two words", 200, 3), ["two words"])
        self.assertEqual(rs.wrap(self.font, "one two", 200, 1), ["one two"])
        self.assertEqual(rs.ellipsize(self.font, "short", 200), "short")

    def test_no_dot_before_the_ellipsis(self):
        lines = rs.wrap(self.font, "First sentence. " * 50, 200, 2)
        self.assertFalse(lines[-1].endswith("...."))

    def test_a_word_wider_than_the_line_is_split(self):
        lines = rs.wrap(self.font, "x" * 300, 100)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(self.font.size(line)[0] <= 100 for line in lines))


def write(path, data=b"x" * 2048):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w") as f:
        f.write(data)


class MyGamesTests(unittest.TestCase):
    """Browsing the console folders and removing a game with everything it has."""

    EXTS = {"snes": [".sfc", ".smc"], "psx": [".cue", ".bin", ".chd", ".m3u"],
            "pygame": [".pygame"], "gba": [".gba"]}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.userdata = os.path.join(self.tmp.name, "userdata")
        self.roms = os.path.join(self.userdata, "roms")
        snes = os.path.join(self.roms, "snes")
        self.smw = os.path.join(snes, "Super Mario World (USA).sfc")
        self.smw2 = os.path.join(snes, "Super Mario World 2 (USA).sfc")
        write(self.smw)
        write(self.smw2)
        write(os.path.join(snes, "_info.txt"), "about this system")
        for name in ("Super Mario World (USA)-image.png", "Super Mario World (USA)-thumb.png",
                     "Super Mario World 2 (USA)-image.png", "Star Fox (USA)-image.png"):
            write(os.path.join(snes, "images", name))
        write(os.path.join(snes, "videos", "Super Mario World (USA)-video.mp4"))
        write(os.path.join(snes, "gamelist.xml"), """<?xml version="1.0"?>
<gameList>
\t<game>
\t\t<path>./Super Mario World (USA).sfc</path>
\t\t<name>Super Mario World</name>
\t\t<image>./images/Super Mario World (USA)-image.png</image>
\t\t<video>./videos/Super Mario World (USA)-video.mp4</video>
\t\t<playcount>3</playcount>
\t</game>
\t<game>
\t\t<path>./Super Mario World 2 (USA).sfc</path>
\t\t<name>Yoshi's Island</name>
\t\t<image>./images/Super Mario World 2 (USA)-image.png</image>
\t</game>
\t<game>
\t\t<path>./Star Fox (USA).sfc</path>
\t\t<name>Star Fox</name>
\t\t<image>./images/Star Fox (USA)-image.png</image>
\t</game>
</gameList>
""")
        saves = os.path.join(self.userdata, "saves", "snes")
        for name in ("Super Mario World (USA).srm", "Super Mario World (USA).state1",
                     "Super Mario World (USA).state1.png", "Super Mario World 2 (USA).srm",
                     "Star Fox (USA).srm"):
            write(os.path.join(saves, name))
        self.conf = os.path.join(self.userdata, "system", "knulli.conf")
        write(self.conf, 'global.ratio=auto\nsnes["Super Mario World (USA).sfc"].core=snes9x\n'
                         'snes["Super Mario World 2 (USA).sfc"].core=bsnes\n')
        self.coll = os.path.join(self.userdata, rs.COLLECTIONS_DIR, "custom-best.cfg")
        write(self.coll, "/userdata/roms/snes/Super Mario World (USA).sfc\n"
                         "/userdata/roms/snes/Super Mario World 2 (USA).sfc\n")
        psx = os.path.join(self.roms, "psx")
        write(os.path.join(psx, "FF7 (USA).m3u"), "FF7 (USA) (Disc 1).cue\nFF7 (USA) (Disc 2).cue\n")
        for n in (1, 2):
            write(os.path.join(psx, f"FF7 (USA) (Disc {n}).cue"),
                  f'FILE "FF7 (USA) (Disc {n}).bin" BINARY\n  TRACK 01 MODE2/2352\n')
            write(os.path.join(psx, f"FF7 (USA) (Disc {n}).bin"))
        write(os.path.join(psx, "Crash", "Crash.cue"),
              'FILE "Crash (Track 1).bin" BINARY\nFILE "Crash (Track 2).bin" BINARY\n')
        write(os.path.join(psx, "Crash", "Crash (Track 1).bin"))
        write(os.path.join(psx, "Crash", "Crash (Track 2).bin"))
        write(os.path.join(self.roms, "pygame", "romshelf", "romshelf.pygame"))
        os.makedirs(os.path.join(self.roms, "gba"))              # empty: not listed

    def tearDown(self):
        self.tmp.cleanup()

    def games(self, system):
        return rs.scan_games(self.roms, system, self.EXTS[system])

    def game(self, system, name):
        games = self.games(system)
        return next(g for g in games if g["name"] == name), games

    def remove(self, system, name, keep_saves=False):
        game, games = self.game(system, name)
        plan = rs.removal_plan(self.roms, system, game, games)
        return plan, rs.remove_game(plan, keep_saves, stamp="test")

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def test_library_lists_consoles_with_games_but_not_apps(self):
        library = dict(rs.scan_library(self.roms, self.EXTS))
        self.assertEqual(sorted(library), ["psx", "snes"])
        snes = {g["name"]: g for g in library["snes"]}
        self.assertEqual(sorted(snes), ["Star Fox", "Super Mario World", "Yoshi's Island"])
        self.assertIsNone(snes["Star Fox"]["path"])               # the ROM is gone
        self.assertTrue(snes["Star Fox"]["image"].endswith("Star Fox (USA)-image.png"))
        self.assertTrue(snes["Super Mario World"]["image"].endswith("(USA)-image.png"))

    def test_playlist_and_cue_files_belong_to_their_game(self):
        psx = {g["name"]: g for g in self.games("psx")}
        self.assertEqual(sorted(psx), ["Crash", "FF7 (USA)"])     # no discs or tracks
        self.assertEqual(len(psx["FF7 (USA)"]["files"]), 5)       # m3u, 2 cues, 2 bins
        self.assertEqual(psx["Crash"]["rel"], "Crash/Crash.cue")
        self.assertEqual(psx["Crash"]["size"], 3 * 2048 - 2048 + len(
            self.read(os.path.join(self.roms, "psx", "Crash", "Crash.cue"))))

    def test_remove_takes_everything_of_one_game_only(self):
        plan, summary = self.remove("snes", "Super Mario World")
        snes = os.path.join(self.roms, "snes")
        gone = [self.smw, os.path.join(snes, "images", "Super Mario World (USA)-image.png"),
                os.path.join(snes, "images", "Super Mario World (USA)-thumb.png"),
                os.path.join(snes, "videos", "Super Mario World (USA)-video.mp4")]
        gone += [os.path.join(self.userdata, "saves", "snes", n) for n in (
            "Super Mario World (USA).srm", "Super Mario World (USA).state1",
            "Super Mario World (USA).state1.png")]
        for path in gone:
            self.assertFalse(os.path.exists(path), path)
        self.assertEqual(summary["files"], len(gone))
        self.assertEqual(summary["failed"], [])
        # Super Mario World 2 starts with the same name and keeps all of its own
        self.assertTrue(os.path.exists(self.smw2))
        self.assertTrue(os.path.exists(os.path.join(snes, "images",
                                                    "Super Mario World 2 (USA)-image.png")))
        self.assertTrue(os.path.exists(os.path.join(self.userdata, "saves", "snes",
                                                    "Super Mario World 2 (USA).srm")))
        gamelist = self.read(os.path.join(snes, "gamelist.xml"))
        self.assertNotIn("<path>./Super Mario World (USA).sfc</path>", gamelist)
        self.assertIn("<path>./Super Mario World 2 (USA).sfc</path>", gamelist)
        self.assertIn("<path>./Star Fox (USA).sfc</path>", gamelist)
        self.assertNotIn("\n\n", gamelist)                     # no blank line left behind
        self.assertTrue(os.path.exists(os.path.join(snes, "gamelist.xml.before-romshelf-test")))
        self.assertEqual(self.read(self.conf),
                         'global.ratio=auto\nsnes["Super Mario World 2 (USA).sfc"].core=bsnes\n')
        self.assertEqual(self.read(self.coll),
                         "/userdata/roms/snes/Super Mario World 2 (USA).sfc\n")
        self.assertEqual((summary["menu"], summary["settings"], summary["collections"]),
                         (1, 1, 1))
        self.assertEqual([g["name"] for g in self.games("snes")], ["Star Fox", "Yoshi's Island"])

    def test_plan_lists_what_will_go_without_touching_anything(self):
        game, games = self.game("snes", "Super Mario World")
        plan = rs.removal_plan(self.roms, "snes", game, games)
        self.assertEqual(plan["roms"], [self.smw])
        self.assertEqual(len(plan["media"]), 3)
        self.assertEqual(len(plan["saves"]), 3)
        self.assertEqual(plan["menu"], 1)
        self.assertEqual([n for _p, n in plan["settings"]], [1])
        self.assertEqual([n for _p, n in plan["collections"]], [1])
        self.assertTrue(os.path.exists(self.smw))
        self.assertIn("Super Mario World (USA).sfc", self.read(self.conf))

    def test_keep_saves(self):
        _plan, summary = self.remove("snes", "Super Mario World", keep_saves=True)
        self.assertFalse(os.path.exists(self.smw))
        self.assertTrue(os.path.exists(os.path.join(self.userdata, "saves", "snes",
                                                    "Super Mario World (USA).srm")))
        self.assertEqual(summary["files"], 4)

    def test_leftovers_of_a_game_whose_rom_is_gone(self):
        plan, _summary = self.remove("snes", "Star Fox")
        self.assertTrue(plan["missing"])
        self.assertEqual(plan["roms"], [])
        snes = os.path.join(self.roms, "snes")
        self.assertFalse(os.path.exists(os.path.join(snes, "images", "Star Fox (USA)-image.png")))
        self.assertFalse(os.path.exists(os.path.join(self.userdata, "saves", "snes",
                                                     "Star Fox (USA).srm")))
        self.assertNotIn("Star Fox", self.read(os.path.join(snes, "gamelist.xml")))

    def test_multi_disc_game_goes_with_all_its_discs(self):
        self.remove("psx", "FF7 (USA)")
        left = sorted(os.listdir(os.path.join(self.roms, "psx")))
        self.assertEqual(left, ["Crash"])

    def test_a_game_in_its_own_folder_takes_the_folder(self):
        self.remove("psx", "Crash")
        self.assertFalse(os.path.exists(os.path.join(self.roms, "psx", "Crash")))
        self.assertTrue(os.path.exists(os.path.join(self.roms, "psx", "FF7 (USA).m3u")))

    def test_same_name_other_extension_keeps_the_shared_art_and_saves(self):
        snes = os.path.join(self.roms, "snes")
        write(os.path.join(snes, "Super Mario World (USA).smc"))
        plan, _summary = self.remove("snes", "Super Mario World")
        self.assertEqual(plan["media"], [])        # named after both games: stays
        self.assertEqual(plan["saves"], [])
        self.assertTrue(os.path.exists(os.path.join(snes, "Super Mario World (USA).smc")))

    def test_a_playlist_never_reaches_outside_its_console(self):
        write(os.path.join(self.roms, "psx", "Evil.m3u"), "../snes/Super Mario World (USA).sfc\n")
        self.remove("psx", "Evil")
        self.assertTrue(os.path.exists(self.smw))

    def wait(self, app, done):
        deadline = time.time() + 5
        while not done() and time.time() < deadline:
            app.drain_events()
            time.sleep(0.01)
        self.assertTrue(done())

    def press(self, app, *names, held=()):
        app.input.pressed = set(names)
        app.input.held = set(held) | set(names)
        app.handle_input()
        app.input.pressed = set()
        app.draw()

    def test_remove_from_the_screens(self):
        pygame.font.init()
        calls = []
        original = rs.schedule_menu_reload
        rs.schedule_menu_reload = lambda log: calls.append(1) or True
        try:
            app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True, roms=self.roms,
                         offline=True)
            app.system_exts = self.EXTS
            app.home_sel = [t[0] for t in rs.HOME_TILES].index("MY GAMES")
            self.press(app, "a")
            self.assertEqual(app.state, "library")
            self.wait(app, lambda: not app.library_loading)
            self.assertEqual([s for s, _g in app.library], ["psx", "snes"])
            app.lib_sel = 1
            self.press(app, "a")
            self.assertEqual((app.state, app.lib_system), ("games", "snes"))
            self.press(app, "down")
            self.assertEqual(app.games[app.game_sel]["name"], "Super Mario World")
            self.press(app, "a")
            self.assertEqual(app.state, "remove")
            self.wait(app, lambda: app.plan is not None)
            # the A that opened the screen is still down: that must not remove anything
            for _ in range(3):
                self.press(app, held={"a"})
            app.hold_since = 0
            self.press(app, held={"a"})
            self.assertFalse(app.removing)
            self.press(app, "x")                       # keep the saves after all
            self.assertTrue(app.keep_saves)
            self.press(app, "a")                       # a fresh press, then hold it
            self.assertFalse(app.removing)
            app.hold_since -= rs.HOLD_TO_REMOVE
            self.press(app, held={"a"})
            self.assertTrue(app.removing)
            self.wait(app, lambda: not app.removing)
            self.assertEqual(app.state, "games")
            self.assertFalse(os.path.exists(self.smw))
            self.assertTrue(os.path.exists(os.path.join(self.userdata, "saves", "snes",
                                                        "Super Mario World (USA).srm")))
            self.assertEqual([g["name"] for g in app.games], ["Star Fox", "Yoshi's Island"])
            self.assertEqual(calls, [1])               # the menu reloads on exit
            self.assertIn("Removed Super Mario World", app.toast[0])
            self.press(app, "b")
            self.assertEqual(app.state, "library")
            self.press(app, "b")
            self.assertEqual(app.state, "home")
        finally:
            rs.schedule_menu_reload = original

    def test_letting_go_of_a_before_the_end_cancels(self):
        pygame.font.init()
        app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True, roms=self.roms, offline=True)
        game, games = self.game("snes", "Super Mario World")
        app.games, app.lib_system, app.state = games, "snes", "remove"
        app.plan = rs.removal_plan(self.roms, "snes", game, games)
        self.press(app, "a")
        self.press(app)                                # released
        self.assertEqual(app.hold_since, 0)
        self.assertFalse(app.removing)
        self.press(app, "b")
        self.assertEqual(app.state, "games")
        self.assertTrue(os.path.exists(self.smw))

    def test_demo_screens_draw(self):
        pygame.font.init()
        app = rs.App(pygame.Surface((rs.W, rs.H)), headless=True, roms=self.roms,
                     offline=True, remember=False)
        for screen in ("library", "games", "remove"):
            app.setup_demo(screen)
            self.assertEqual(app.state, screen)
            app.draw()
            app.keep_saves = True
            app.draw()

    def test_local_cover_is_read_from_disk_not_cached(self):
        pygame.font.init()
        path = os.path.join(self.tmp.name, "cover.png")
        surf = pygame.Surface((20, 30))
        pygame.image.save(surf, path)
        images = rs.Images(rs.Http(offline=True), os.path.join(self.tmp.name, "cache"),
                           lambda m: None)
        deadline = time.time() + 5
        while images.get(path, (10, 15)) is None and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(images.get(path, (10, 15)).get_size(), (10, 15))
        self.assertEqual(os.listdir(images.dir), [])


class CommandLineTests(unittest.TestCase):
    def test_options(self):
        args = rs.parse_args(["--screenshot", "a.png", "--screen", "done", "--demo",
                              "--wait", "2", "--source", "planetemu"])
        self.assertEqual((args.screenshot, args.screen, args.demo, args.wait, args.source),
                         ("a.png", "done", True, 2.0, "planetemu"))

    def test_defaults_and_unknown_arguments(self):
        args = rs.parse_args(["--from-the-launcher"])
        self.assertIsNone(args.source)                 # the one used last time
        self.assertEqual(args.roms, rs.DEFAULT_ROMS)
        self.assertFalse(args.headless)


class HelpTest(unittest.TestCase):
    def test_help_prints_usage_and_exits(self):
        buf = io.StringIO()
        with self.assertRaises(SystemExit):  # argparse exits after --help
            with contextlib.redirect_stdout(buf):
                rs.parse_args(["--help"])
        out = buf.getvalue()
        self.assertIn("--windowed", out)
        self.assertIn("--screenshot", out)
        self.assertIn("--offline", out)


if __name__ == "__main__":
    unittest.main()