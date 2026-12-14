"""Tests for Teletekst. Run: python3 -m unittest discover -s tests -v

The app is a .pygame file, so it is loaded by path instead of imported."""
import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

import pygame

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "teletekst" / "teletekst.pygame")
LOADER = SourceFileLoader("teletekst", APP)      # .pygame is not an import suffix
SPEC = importlib.util.spec_from_loader("teletekst", LOADER)
tt = importlib.util.module_from_spec(SPEC)
sys.modules["teletekst"] = tt
LOADER.exec_module(tt)


class SamplePageTest(unittest.TestCase):
    def test_fits_the_screen(self):
        rows, links = tt.parse_page(tt.sample_page()["content"])
        self.assertEqual(len(rows), tt.ROWS)
        # parse_page cuts at 40 columns: nothing in the sample may need cutting
        raw = tt.PageParser()
        raw.feed(tt.sample_page()["content"])
        self.assertTrue(all(len(r) <= tt.COLS for r in raw.rows))
        self.assertIn("101", [ln["page"] for ln in links])

    def test_colour_keys_are_found(self):
        pygame.font.init()
        app = tt.App(pygame.Surface((tt.W, tt.H)), headless=True)
        app.apply("100", tt.sample_page(), push=False)
        self.assertEqual([f["page"] for f in app.fast], ["101", "601", "200", "702"])
        # the colour labels are not listed again as ordinary links
        fast_cells = {c for f in app.fast for c in f["cells"]}
        self.assertFalse(any(fast_cells & set(ln["cells"]) for ln in app.links))


class ScreenshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.png = str(Path(self.tmp.name) / "cover.png")

    def tearDown(self):
        self.tmp.cleanup()

    def test_offline_screenshot_without_a_display(self):
        pygame.display.quit()
        with mock.patch.object(tt, "fetch_now") as fetch_now:
            tt.main(["--screenshot", self.png, "--offline"])
        fetch_now.assert_not_called()
        self.assertFalse(pygame.display.get_init())   # Knulli has no headless driver
        self.assertEqual(pygame.image.load(self.png).get_size(), (tt.W, tt.H))

    def test_falls_back_to_the_sample_page(self):
        with mock.patch.object(tt, "fetch_now", return_value=(None, "No connection")), \
                mock.patch("sys.stderr"):
            tt.screenshot(self.png, "101")
        img = pygame.image.load(self.png)
        # the sample's blue title band (row 2) is there
        self.assertEqual(img.get_at((tt.W // 2, 2 * tt.CH + 1))[:3], tt.COLORS["blue"])

    def test_renders_the_fetched_page(self):
        data = {"content": " " * 21 + '<span class="red bg-red ">' + "x" * 19 + "</span>",
                "fastTextLinks": []}
        with mock.patch.object(tt, "fetch_now", return_value=(data, None)) as fetch_now:
            tt.screenshot(self.png, "123")
        fetch_now.assert_called_once_with("123")
        img = pygame.image.load(self.png)
        self.assertEqual(img.get_at((30 * tt.CW + 1, 1))[:3], tt.COLORS["red"])

    def test_rejects_a_bad_page_number(self):
        for page in ("99", "900", "abc"):
            with self.assertRaises(SystemExit):
                tt.main(["--screenshot", self.png, "--page", page])


class HelpTest(unittest.TestCase):
    def test_help_prints_usage_and_exits(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            tt.main(["--help"])
        out = buf.getvalue()
        self.assertIn("--windowed", out)
        self.assertIn("--screenshot", out)
        self.assertIn("--offline", out)


class QuitComboTest(unittest.TestCase):
    """Menu+Start (or Select+Start, in either order) force-quits the app."""

    def setUp(self):
        pygame.font.init()
        self.app = tt.App(pygame.Surface((tt.W, tt.H)), headless=True)

    def press(self, button):
        self.app.handle(pygame.event.Event(pygame.JOYBUTTONDOWN, button=button))

    def test_menu_then_start_quits(self):
        with mock.patch.object(tt, "fetch"):
            self.press(11)                    # MENU held
            self.press(10)                    # START
        self.assertFalse(self.app.running)

    def test_start_then_menu_quits(self):
        with mock.patch.object(tt, "fetch"):
            self.press(10)                    # START held
            self.press(11)                    # MENU
        self.assertFalse(self.app.running)

    def test_select_then_start_still_quits(self):
        with mock.patch.object(tt, "fetch"):
            self.press(9)                     # SELECT held
            self.press(10)                    # START
        self.assertFalse(self.app.running)

    def test_menu_alone_does_not_quit(self):
        self.press(11)
        self.assertTrue(self.app.running)
        self.assertTrue(self.app.help)        # it toggles the help, as before


if __name__ == "__main__":
    unittest.main()
