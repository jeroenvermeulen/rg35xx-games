"""Tests for Neon Bricks. Run: python3 -m unittest discover -s tests -v

The app is a .pygame file, so it is loaded by path instead of imported.
All tests run headless (off-screen surface, sound off) and point the game's
save file at a temp directory so the repo's save.json is never touched."""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "neonbricks" / "neonbricks.pygame")
LOADER = SourceFileLoader("neonbricks", APP)
SPEC = importlib.util.spec_from_loader("neonbricks", LOADER)
nb = importlib.util.module_from_spec(SPEC)
sys.modules["neonbricks"] = nb
LOADER.exec_module(nb)

DT = 1 / nb.FPS


class NeonBricksTestCase(unittest.TestCase):
    def setUp(self):
        pygame.font.init()
        self._tmp = tempfile.TemporaryDirectory()
        self.save_path = os.path.join(self._tmp.name, "save.json")
        self._orig_save = nb.SAVE_PATH
        nb.SAVE_PATH = self.save_path
        self.screen = pygame.Surface((nb.W, nb.H))

    def tearDown(self):
        nb.SAVE_PATH = self._orig_save
        self._tmp.cleanup()

    def make_game(self, **kw):
        kw.setdefault("sound", False)
        return nb.Game(self.screen, **kw)

    def save_data(self):
        with open(self.save_path) as f:
            return json.load(f)

    def press(self, game, *names):
        """Queue button presses for the next update, then update once."""
        game.input.pressed.update(names)
        game.update(DT)
        game.input.pressed.clear()

    def start_playing(self):
        game = self.make_game()
        game.set_state("play")
        return game


# ------------------------------------------------------------- title menu ---
class TestTitleMenu(NeonBricksTestCase):
    """The title menu is START / MUSIC: ON|OFF / EXIT."""

    def test_start_item_begins_a_new_game(self):
        game = self.make_game()
        self.assertEqual(game.state, "title")
        self.press(game, "a")  # START is the first item
        self.assertEqual(game.state, "play")
        self.assertEqual(game.level, 1)
        self.assertEqual(game.score, 0)

    def test_start_key_begins_a_new_game(self):
        game = self.make_game()
        for _ in range(15):  # the start key only counts after state_t > 0.2
            game.update(DT)
        self.press(game, "start")
        self.assertEqual(game.state, "play")

    def test_music_item_toggles_music_and_saves_it(self):
        game = self.make_game()
        self.assertTrue(game.save["music"])
        self.press(game, "down")  # move to the MUSIC item
        self.assertEqual(game.menu_idx, 1)
        self.press(game, "a")
        self.assertEqual(game.state, "title")  # still on the title screen
        self.assertFalse(game.save["music"])
        self.assertEqual(game.music_label(), "MUSIC: OFF")
        self.assertFalse(self.save_data()["music"])
        self.press(game, "a")  # toggle back
        self.assertTrue(game.save["music"])
        self.assertTrue(self.save_data()["music"])

    def test_exit_item_stops_the_game(self):
        game = self.make_game()
        self.press(game, "down")
        self.press(game, "down")  # EXIT
        self.assertEqual(game.menu_idx, 2)
        self.press(game, "a")
        self.assertFalse(game.running)

    def test_menu_wraps_around(self):
        game = self.make_game()
        self.press(game, "up")  # wraps from START up to EXIT
        self.assertEqual(game.menu_idx, 2)
        self.press(game, "down")  # wraps from EXIT down to START
        self.assertEqual(game.menu_idx, 0)


# ------------------------------------------------------------- pause menu ---
class TestPauseMenu(NeonBricksTestCase):
    """The pause menu is RESUME / MUSIC / QUIT TO TITLE / EXIT GAME."""

    def pause(self):
        game = self.start_playing()
        self.press(game, "start")
        self.assertEqual(game.state, "pause")
        return game

    def test_resume_item(self):
        game = self.pause()
        self.press(game, "a")
        self.assertEqual(game.state, "play")

    def test_start_or_b_resumes(self):
        game = self.pause()
        self.press(game, "start")
        self.assertEqual(game.state, "play")
        self.press(game, "start")
        self.press(game, "b")
        self.assertEqual(game.state, "play")

    def test_music_item(self):
        game = self.pause()
        self.press(game, "down")
        self.press(game, "a")
        self.assertEqual(game.state, "pause")
        self.assertFalse(game.save["music"])
        self.assertFalse(self.save_data()["music"])

    def test_quit_to_title_saves_the_hiscore(self):
        game = self.pause()
        game.score = 4321
        self.press(game, "down")
        self.press(game, "down")
        self.press(game, "a")  # QUIT TO TITLE
        self.assertEqual(game.state, "title")
        self.assertTrue(game.running)
        self.assertEqual(self.save_data()["hiscore"], 4321)

    def test_exit_game_item(self):
        game = self.pause()
        game.score = 777
        for _ in range(3):
            self.press(game, "down")
        self.press(game, "a")  # EXIT GAME
        self.assertFalse(game.running)
        self.assertEqual(self.save_data()["hiscore"], 777)


# --------------------------------------------------------------- gameplay ---
class TestGameplay(NeonBricksTestCase):
    def test_autoplay_clears_levels_1_and_2(self):
        """The autoplay AI plays real levels: it must clear level 1 and
        level 2 (reaching level 3) within a bounded number of frames."""
        game = self.make_game(autoplay=True, speed=10)
        frames = 0
        while frames < 12000 and game.level < 3:
            game.run(1000)  # run() applies the speed sub-steps
            frames += 1000
        self.assertGreaterEqual(game.level, 3,
                                f"autoplay stuck on level {game.level} "
                                f"after {frames} frames")
        self.assertGreater(game.score, 0)

    def test_speed_runs_sub_steps_per_frame(self):
        game = self.make_game(speed=10)
        game.set_state("play")
        game.run(1)  # one rendered frame ...
        self.assertAlmostEqual(game.t, 10 * DT, places=6)  # ... ten updates

    def test_speed_never_below_one(self):
        game = self.make_game(speed=0)
        self.assertEqual(game.speed, 1)


class TestHelp(NeonBricksTestCase):
    def test_help_prints_usage_and_exits(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            nb.main(["--help"])
        out = buf.getvalue()
        self.assertIn("--windowed", out)
        self.assertIn("--autoplay", out)
        self.assertIn("--speed", out)


if __name__ == "__main__":
    unittest.main()