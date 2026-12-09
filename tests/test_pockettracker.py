"""Tests for Pocket Tracker. Run: python3 -m unittest discover -s tests -v

The app is a .pygame file, so it is loaded by path instead of imported. Tests
that play music need libxmp (Knulli has it; on a Mac: brew install libxmp) and
are skipped without it."""
import contextlib
import filecmp
import importlib.util
import io
import os
import struct
import sys
import tempfile
import time
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "pockettracker" / "pockettracker.pygame")
LOADER = SourceFileLoader("pockettracker", APP)
SPEC = importlib.util.spec_from_loader("pockettracker", LOADER)
pt = importlib.util.module_from_spec(SPEC)
sys.modules["pockettracker"] = pt
LOADER.exec_module(pt)

sys.path.insert(0, str(ROOT / "tools"))
import make_sample_mods as gen  # noqa: E402

LIB = pt.find_libxmp()
needs_libxmp = unittest.skipUnless(LIB, "libxmp not installed")
SAMPLES = ROOT / "pockettracker" / "samples"


def make_app(tmp, **kw):
    pygame.font.init()
    return pt.App(pygame.Surface((pt.W, pt.H)), headless=True, data_dir=tmp,
                  offline=True, music_dir=None, **kw)


def press(app, *buttons):
    app.input.pressed = set(buttons)
    app.handle_input()
    app.input.pressed = set()
    app.draw()


def type_keys(app, text="", backspace=False):
    """Feed real keyboard input (typed text / backspace) into the app."""
    app.input.typed = text
    app.input.backspace = backspace
    app.handle_input()
    app.input.typed = ""
    app.input.backspace = False
    app.draw()


# ------------------------------------------------------------- generator ----
class GeneratorTest(unittest.TestCase):
    def test_committed_samples_match_the_generator(self):
        with tempfile.TemporaryDirectory() as tmp:
            gen.main(["x", tmp])
            for name, _, _ in gen.SONGS:
                self.assertTrue(filecmp.cmp(os.path.join(tmp, name), SAMPLES / name,
                                            shallow=False),
                                f"{name} is stale: run tools/make_sample_mods.py")

    def test_mod_layout(self):
        data = (SAMPLES / "pocket_overture.mod").read_bytes()
        self.assertEqual(data[1080:1084], b"M.K.")
        self.assertEqual(data[:15], b"Pocket Overture")
        length = data[950]
        orders = list(data[952:952 + length])
        npat = max(data[952:952 + 128]) + 1
        sample_bytes = sum(struct.unpack(">H", data[20 + 30 * i + 22:20 + 30 * i + 24])[0] * 2
                           for i in range(31))
        self.assertEqual(len(data), 1084 + npat * 1024 + sample_bytes)
        self.assertEqual(orders, [0, 1, 2, 3, 4, 1, 2, 5])
        periods = set(gen.PT_PERIODS)
        for i in range(npat * 64 * 4):
            cell = data[1084 + 4 * i:1088 + 4 * i]
            period = ((cell[0] & 0x0F) << 8) | cell[1]
            self.assertTrue(period == 0 or period in periods, period)

    def test_mod_sets_its_tempo_on_the_first_row(self):
        data = (SAMPLES / "cartridge_funk.mod").read_bytes()
        first = data[1084:1084 + 16]
        effects = [(c[2] & 0x0F, c[3]) for c in (first[i:i + 4] for i in range(0, 16, 4))]
        self.assertIn((0x0F, 118), effects)

    def test_s3m_layout(self):
        data = (SAMPLES / "stardust_drift.s3m").read_bytes()
        self.assertEqual(data[0x2C:0x30], b"SCRM")
        ordnum, insnum, patnum = struct.unpack("<HHH", data[0x20:0x26])
        self.assertEqual((insnum, data[0x31], data[0x32]), (7, 6, 96))
        p = 0x60 + ordnum
        ins = struct.unpack(f"<{insnum}H", data[p:p + 2 * insnum])
        pats = struct.unpack(f"<{patnum}H", data[p + 2 * insnum:p + 2 * insnum + 2 * patnum])
        for para in ins:
            self.assertEqual(data[para * 16 + 0x4C:para * 16 + 0x50], b"SCRS")
        for para in pats:                               # every pattern unpacks to 64 rows
            o = para * 16
            length = struct.unpack("<H", data[o:o + 2])[0]
            body, i, rows = data[o + 2:o + length], 0, 0
            while i < len(body):
                what = body[i]
                i += 1
                if what == 0:
                    rows += 1
                    continue
                i += (2 if what & 0x20 else 0) + (1 if what & 0x40 else 0) + (2 if what & 0x80 else 0)
            self.assertEqual(rows, 64)

    def test_midi_names(self):
        self.assertEqual(gen.midi("C4"), 60)
        self.assertEqual(gen.midi("A4"), 69)
        self.assertEqual(gen.midi("C#5"), 73)
        self.assertEqual(gen.midi("Bb3"), 58)


# ------------------------------------------------------------- formatting ---
class FormatTest(unittest.TestCase):
    def test_notes_use_fasttracker_octaves(self):
        self.assertEqual(pt.note_text(49), "C-3")     # ProTracker C-1 (period 856)
        self.assertEqual(pt.note_text(61), "C-4")
        self.assertEqual(pt.note_text(62), "C#4")
        self.assertEqual(pt.note_text(0), pt.DOTS3)
        self.assertEqual(pt.note_text(pt.XMP_KEY_OFF), "===")
        self.assertEqual(pt.note_text(pt.XMP_KEY_CUT), "^^^")

    def test_effects(self):
        self.assertEqual(pt.fx_text(0, 0), pt.DOTS3)
        self.assertEqual(pt.fx_text(0x0, 0x37), "037")
        self.assertEqual(pt.fx_text(0x0F, 0x06), "F06")
        self.assertEqual(pt.fx_text(0x10, 0x40), "G40")  # XM global volume
        self.assertEqual(pt.fx_text(0x1B, 0x03), "R03")  # multi retrig
        self.assertEqual(pt.fx_text(0xA3, 0x05), "F05")  # S3M Axx speed
        self.assertEqual(pt.fx_text(0xAB, 0x96), "F96")  # S3M Txx tempo
        self.assertEqual(pt.fx_text(0xEE, 0x01), "?01")

    def test_cell_fields(self):
        ev = bytes([61, 3, 0x41, 0x0C, 0x20, 0, 0])
        self.assertEqual(pt.cell_fields(ev, "nivf"),
                         [("C-4", "n"), ("03", "i"), ("40", "v"), ("C20", "f")])
        self.assertEqual(pt.cell_fields(None, "ni"), [(pt.DOTS3, "."), (pt.DOTS2, ".")])
        # an empty main effect shows the second one (XM/IT volume column effects)
        ev = bytes([0, 0, 0, 0, 0, 0x0A, 0x02])
        self.assertEqual(pt.cell_fields(ev, "f"), [("A02", "f")])

    def test_layout_picks_the_richest_cells_that_fit(self):
        self.assertEqual(pt.choose_layout(4, 87)[0][0], "full")
        self.assertEqual(pt.choose_layout(8, 90)[0][0], "compact")
        self.assertEqual(pt.choose_layout(12, 87)[0][0], "short")
        self.assertEqual(pt.choose_layout(16, 87)[0][0], "note")
        (name, _, _), shown = pt.choose_layout(32, 87)
        self.assertEqual((name, shown), ("short", 12))

    def test_time_and_size(self):
        self.assertEqual(pt.fmt_time(65_400), "1:05")
        self.assertEqual(pt.fmt_size(2048), "2 KB")
        self.assertEqual(pt.fmt_size(3 * 1048576), "3.0 MB")


# ---------------------------------------------------------------- modland ---
INDEX = b"""1000\tProtracker/Captain/space_debris.mod
2000\tProtracker/Purple Motion/coop-Marvel/fortune's light.mod
3000\tScreamtracker 3/Purple Motion/second reality.s3m
4000\tAHX/Someone/tune.ahx
5000\tFasttracker 2/Lizardking/art of chrome.xm
6000\tImpulsetracker/Necros/dirty walk.it
7000\tProtracker/- unknown/caf\xc3\xa9.mod
"""


class ModlandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "idx.txt")
        with open(self.path, "wb") as f:
            f.write(b"\n".join(pt.filter_index(INDEX.splitlines(True))) + b"\n")
        self.idx = pt.ModlandIndex(self.path)
        self.idx.load()

    def tearDown(self):
        self.tmp.cleanup()

    def test_filter_keeps_tracker_formats(self):
        self.assertEqual(self.idx.count("Protracker"), 3)
        self.assertEqual(self.idx.count("Screamtracker 3"), 1)
        self.assertNotIn(b"AHX", Path(self.path).read_bytes())

    def test_search_matches_all_words_across_formats(self):
        got = [p for p, _ in self.idx.search("purple MOTION")]
        self.assertEqual(len(got), 2)
        self.assertEqual(self.idx.search("necros walk")[0], ("Impulsetracker/Necros/dirty walk.it", 6000))
        self.assertEqual(self.idx.search("   "), [])

    def test_artists(self):
        names = [a for a, _ in self.idx.artist_list("Protracker")]
        self.assertEqual(names, ["Captain", "Purple Motion", "- unknown"])  # by letters
        _, idx = self.idx.artist_list("Protracker")[1]
        self.assertEqual(self.idx.entries("Protracker", idx)[0][0],
                         "Protracker/Purple Motion/coop-Marvel/fortune's light.mod")

    def test_urls_and_paths(self):
        self.assertEqual(pt.module_url("Protracker/Purple Motion/coop-Marvel/fortune's light.mod"),
                         "https://ftp.modland.com/pub/modules/Protracker/Purple%20Motion/"
                         "coop-Marvel/fortune%27s%20light.mod")
        self.assertEqual(pt.split_modland("Protracker/A/b/c.mod"), ("Protracker", "A", "b/c.mod"))
        self.assertEqual(pt.format_tag("Screamtracker 3"), "S3M")

    def test_non_ascii_names_survive(self):
        path = [p for p, _ in self.idx.lists["Protracker"] if "unknown" in p][0]
        self.assertIn("caf%C3%A9.mod", pt.module_url(path))
        self.assertEqual(pt.display(path), "Protracker/- unknown/café.mod")

    def test_random(self):
        import random
        self.assertEqual(self.idx.random("Screamtracker 3", random.Random(1))[0],
                         "Screamtracker 3/Purple Motion/second reality.s3m")
        self.assertIsNone(self.idx.random("Nope"))


# ---------------------------------------------------------------- library ---
class LibraryTest(unittest.TestCase):
    def test_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "a").mkdir()
            (d / "a" / "song.mod").write_bytes(b"x")
            (d / "a" / "mod.amiga_style").write_bytes(b"x")
            (d / "a" / "notes.txt").write_bytes(b"x")
            (d / "dl" / "Protracker" / "Captain").mkdir(parents=True)
            (d / "dl" / "Protracker" / "Captain" / "debris.mod").write_bytes(b"x")
            got = pt.scan_library([(str(d / "a"), "music", False), (str(d / "dl"), "downloads", True)])
            names = sorted((e.name, e.group, e.downloaded) for e in got)
            self.assertEqual(names, [("debris.mod", "Captain", True),
                                     ("mod.amiga_style", "music", False),
                                     ("song.mod", "music", False)])

    def test_safe_names(self):
        self.assertEqual(pt.safe_name("a/b:c"), "a_b_c")
        self.assertEqual(pt.safe_name(".."), "_")
        self.assertEqual(pt.safe_name(" x. "), "x")

    def test_downloads_stay_inside_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp)
            p = app.local_path("Protracker/../../../etc/passwd")
            self.assertTrue(os.path.realpath(p).startswith(os.path.realpath(app.downloads)))


# -------------------------------------------------------------------- app ---
class FakeHttp:
    def __init__(self, body=b"", fail=None):
        self.body, self.fail, self.urls = body, fail, []

    def download(self, url, dest, progress=None, cancel=None):
        self.urls.append(url)
        if self.fail:
            raise pt.HttpError(self.fail)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(self.body)
        return dest


class AppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = make_app(self.tmp.name)

    def tearDown(self):
        self.app.player.close()
        self.tmp.cleanup()

    def wait_jobs(self):
        import threading
        import time
        for _ in range(200):
            self.app.drain_events()
            if not self.app.job and not self.app.index_busy and threading.active_count() == 1:
                return
            time.sleep(0.01)
        self.app.drain_events()

    def test_every_screen_draws(self):
        for state in ("home", "library", "need_index", "formats", "keyboard", "results",
                      "player"):
            self.app.state = state
            self.app.draw()
        self.app.help = True
        self.app.draw()

    def test_library_lists_the_sample_songs(self):
        names = [e.name for e in self.app.entries]
        for name, _, _ in gen.SONGS:
            self.assertIn(name, names)
        press(self.app, "down")                        # "My modules" is first without a song
        self.app.home.sel = 0
        press(self.app, "a")
        self.assertEqual(self.app.state, "library")

    def test_browse_without_an_index_offers_the_download(self):
        self.app.home.sel = [k for k, *_ in self.app.home_items()].index("browse")
        press(self.app, "a")
        self.assertEqual(self.app.state, "need_index")
        press(self.app, "b")
        self.assertEqual(self.app.state, "home")

    def test_failed_index_download_says_so(self):
        self.app.http = FakeHttp(fail="offline mode")
        self.app.state = "need_index"
        press(self.app, "a")
        self.wait_jobs()
        self.assertIn("failed", self.app.toast[0])
        self.assertEqual(self.app.state, "need_index")

    def test_search_browse_and_download(self):
        with open(self.app.index.path, "wb") as f:
            f.write(b"\n".join(pt.filter_index(INDEX.splitlines(True))) + b"\n")
        self.app.index.load()
        self.app.state = "keyboard"
        self.app.query = "debris"
        press(self.app, "start")
        self.wait_jobs()
        self.assertEqual(self.app.state, "results")
        self.assertEqual(self.app.results[0][0], "Protracker/Captain/space_debris.mod")
        body = (SAMPLES / "pocket_overture.mod").read_bytes()
        self.app.http = FakeHttp(body)
        press(self.app, "x")                           # download only
        self.wait_jobs()
        dest = self.app.local_path("Protracker/Captain/space_debris.mod")
        self.assertTrue(os.path.exists(dest) or not LIB)
        if LIB:
            self.assertIn(dest, [e.path for e in self.app.entries])
        # browse: formats -> artists -> files
        self.app.state = "formats"
        press(self.app, "a")
        self.assertEqual(self.app.state, "artists")
        press(self.app, "right")                       # next initial letter
        press(self.app, "a")
        self.assertEqual(self.app.state, "files")
        self.assertTrue(self.app.files)

    def test_mode_cycles_and_is_saved(self):
        press(self.app, "select")
        self.assertEqual(self.app.mode, "repeat song")
        app2 = make_app(self.tmp.name)
        self.assertEqual(app2.mode, "repeat song")
        app2.player.close()

    def test_keyboard_typing(self):
        self.app.state = "keyboard"
        self.app.kb = [1, 0]                           # Q
        press(self.app, "a")
        press(self.app, "x")
        self.assertEqual(self.app.query, "q ")
        press(self.app, "b")
        self.assertEqual(self.app.query, "q")
        press(self.app, "y")
        self.assertEqual(self.app.query, "")
        press(self.app, "b")
        self.assertEqual(self.app.state, "home")

    def test_home_list_navigation(self):
        n = len(self.app.home_items())
        self.app.home.sel = n // 2
        press(self.app, "up")                    # one item up
        self.assertEqual(self.app.home.sel, n // 2 - 1)
        press(self.app, "stick_down")            # the stick acts like the d-pad
        self.assertEqual(self.app.home.sel, n // 2)
        press(self.app, "l1")                    # page jump to the top
        self.assertEqual(self.app.home.sel, 0)
        press(self.app, "r1")                    # page jump to the bottom
        self.assertEqual(self.app.home.sel, n - 1)

    def test_keyboard_cursor_navigation(self):
        self.app.state = "keyboard"
        self.app.kb = [1, 2]                     # row 1, column 2
        press(self.app, "up")                    # row 0
        self.assertEqual(self.app.kb, [0, 2])
        press(self.app, "left")                  # column 1
        self.assertEqual(self.app.kb, [0, 1])
        press(self.app, "stick_right")           # column 2
        self.assertEqual(self.app.kb, [0, 2])
        press(self.app, "down")                  # back to row 1
        self.assertEqual(self.app.kb, [1, 2])

    def test_physical_typing_and_backspace(self):
        self.app.state = "keyboard"
        self.app.query = ""
        type_keys(self.app, "ab")                # a real keyboard types into the query
        self.assertEqual(self.app.query, "ab")
        type_keys(self.app, backspace=True)      # and backspace deletes
        self.assertEqual(self.app.query, "a")

    def test_quit_combo(self):
        inp = self.app.input
        inp.held, inp.pressed = {"select"}, {"start"}
        self.assertTrue(inp.quit_combo())
        inp.held, inp.pressed = {"start"}, {"menu"}
        self.assertTrue(inp.quit_combo())
        inp.held, inp.pressed = set(), {"start"}
        self.assertFalse(inp.quit_combo())
        inp.held, inp.pressed = {"select"}, set()
        self.assertFalse(inp.quit_combo())
        inp.held, inp.pressed = set(), set()

    @needs_libxmp
    def test_player_l1_r1_change_song(self):
        self.app.play_entry_list(self.app.entries, 0)
        self.assertEqual(self.app.state, "player")
        first = self.app.player.module.path
        press(self.app, "r1")                    # next song
        self.assertNotEqual(self.app.player.module.path, first)
        press(self.app, "l1")                    # previous song
        self.assertEqual(self.app.player.module.path, first)

    @needs_libxmp
    def test_player_channel_select_mute_solo(self):
        self.app.play_file(str(SAMPLES / "pocket_overture.mod"))
        chn = self.app.player.module.chn
        self.assertEqual(self.app.sel_ch, 0)
        press(self.app, "down")                  # next channel
        self.assertEqual(self.app.sel_ch, 1)
        press(self.app, "up")                    # back to channel 0
        self.assertEqual(self.app.sel_ch, 0)
        press(self.app, "x")                     # mute the selected channel
        self.assertEqual(self.app.player.muted, {0})
        press(self.app, "y")                     # solo it: everyone else is muted
        self.assertEqual(self.app.player.muted, {i for i in range(chn) if i != 0})

    @needs_libxmp
    def test_player_left_right_seek(self):
        self.app.play_file(str(SAMPLES / "pocket_overture.mod"))
        orders = len(self.app.player.module.orders)
        self.app.out.advance(self.app.player, 1.0)      # render a snapshot to seek from
        snap = self.app.player.current()
        self.assertIsNotNone(snap)
        press(self.app, "right")                   # one pattern forward
        self.app.out.advance(self.app.player, 0.5)
        self.assertEqual(self.app.player.current().pos, min(snap.pos + 1, orders - 1))

    def test_playing_without_libxmp_is_not_fatal(self):
        if LIB:
            self.skipTest("libxmp is installed")
        self.assertFalse(self.app.play_file(str(SAMPLES / "pocket_overture.mod")))
        self.assertIn("libxmp", self.app.toast[0])


@needs_libxmp
class PlayerTest(unittest.TestCase):
    def setUp(self):
        self.out = pt.NullOut(realtime=False)
        self.player = pt.Player(LIB, self.out)

    def tearDown(self):
        self.player.close()

    def test_module_data(self):
        m = self.player.load(str(SAMPLES / "pocket_overture.mod"))
        self.assertEqual((m.title, m.chn, m.orders), ("Pocket Overture", 4, [0, 1, 2, 3, 4, 1, 2, 5]))
        self.assertEqual(m.instruments[0], "lead (pulse 25%)")
        # pattern 1 starts with the lead's A-4 (A4 in MIDI terms is FT2 A-4)
        self.assertEqual(pt.note_text(m.event(1, 0, 0)[0]), "A-4")
        self.assertIsNone(m.event(99, 0, 0))
        s3m = self.player.load(str(SAMPLES / "stardust_drift.s3m"))
        self.assertEqual((s3m.chn, s3m.orders[-1]), (8, 5))    # end markers trimmed

    def test_timeline_follows_the_clock(self):
        self.player.load(str(SAMPLES / "pocket_overture.mod"))
        self.out.advance(self.player, 8.0)
        snap = self.player.current()
        self.assertAlmostEqual(snap.time / 1000, 8.0, delta=0.1)
        self.assertEqual(snap.pos, 1)                   # 7.68 s per pattern at speed 6 / 125
        self.assertEqual(len(snap.chans), 4)
        lead = snap.chans[0]
        self.assertGreater(lead[5], 0)                  # playback rate known for the scope

    def test_seek_mute_and_the_end(self):
        self.player.load(str(SAMPLES / "cartridge_funk.mod"))
        self.out.advance(self.player, 1.0)
        self.assertTrue(self.player.seek(3))
        self.out.advance(self.player, 0.5)
        self.assertEqual(self.player.current().pos, 3)
        self.assertFalse(self.player.seek(99))
        self.player.toggle_mute(1)
        self.assertEqual(self.player.muted, {1})
        self.player.solo(2)
        self.assertEqual(self.player.muted, {0, 1, 3})
        self.player.solo(2)
        self.assertEqual(self.player.muted, set())
        self.out.advance(self.player, 120)
        self.assertTrue(self.player.finished())

    def test_every_sample_song_plays_to_the_end(self):
        for name, _, _ in gen.SONGS:
            self.player.load(str(SAMPLES / name))
            total = self.player.current() if self.player.snaps else None
            self.out.advance(self.player, 200)
            self.assertTrue(self.player.finished(), name)
            last = self.player.snaps[-1]
            self.assertGreater(last.time, 45_000, name)
            self.assertLess(last.time, 90_000, name)
            del total

    def test_song_end_fetches_the_next_random_song_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp)
            with open(app.index.path, "wb") as f:
                f.write(b"\n".join(pt.filter_index(INDEX.splitlines(True))) + b"\n")
            app.index.load()
            app.http = FakeHttp(fail="offline mode")
            app.playlist = ("random", "Protracker")
            app.play_file(str(SAMPLES / "cartridge_funk.mod"))
            app.out.advance(app.player, 200)
            for _ in range(5):
                app.tick()
                time.sleep(0.02)
            app.drain_events()
            self.assertEqual(len(app.http.urls), 1)
            self.assertIn("failed", app.toast[0])
            app.player.close()

    def test_app_plays_the_next_song(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp)
            entries = app.entries
            app.play_entry_list(entries, 0)
            self.assertEqual(app.state, "player")
            first = app.player.module.path
            app.draw()
            app.out.advance(app.player, 200)
            app.tick()
            self.assertNotEqual(app.player.module.path, first)
            press(app, "r1")
            press(app, "a")
            self.assertTrue(app.player.paused)
            press(app, "b")
            self.assertNotEqual(app.state, "player")
            app.player.close()

    def test_a_pattern_rendered_in_pieces_matches_one_rendered_at_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp)
            app.play_file(str(SAMPLES / "stardust_drift.s3m"))
            mod = app.player.module
            geo = app.player_geometry(mod)
            pat = mod.orders[1]
            whole = pygame.image.tobytes(app.pattern_surface(mod, pat, geo), "RGB")
            app.pat_cache.clear()
            tries = 0
            while (surf := app.pattern_surface(mod, pat, geo, time.perf_counter())) is None:
                tries += 1                              # an expired deadline: one row a call
            self.assertEqual(tries, mod.rows(pat) - 1)
            self.assertEqual(pygame.image.tobytes(surf, "RGB"), whole)
            app.player.close()

    def test_the_next_pattern_is_ready_before_it_shows(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp)
            app.play_file(str(SAMPLES / "pocket_overture.mod"))
            mod = app.player.module
            for _ in range(120):                       # two seconds of frames into pattern 0
                app.out.advance(app.player, 1 / 60)
                app.draw()
            self.assertEqual(app.player.current().pos, 0)
            self.assertIn(mod.orders[1], {k[1] for k in app.pat_cache})
            app.player.close()


class FakeSource:
    """Stands in for Player: hands out silence and counts what was taken."""

    def __init__(self):
        import threading
        self.lock = threading.RLock()
        self.module, self.paused, self.done = object(), False, False
        self.frame = 0

    def take(self, frames):
        start, self.frame = self.frame, self.frame + frames
        return start, bytes(frames * 4), frames


class SdlOutTest(unittest.TestCase):
    """The audio path, on SDL's dummy driver (which plays in real time)."""

    def setUp(self):
        os.environ["SDL_AUDIODRIVER"] = "dummy"
        try:
            self.out = pt.SdlOut()
        except RuntimeError as e:
            self.skipTest(f"no SDL audio: {e}")

    def tearDown(self):
        self.out.close()

    def spin(self, secs):
        """A main loop stuck in Python, like a slow frame."""
        end = time.perf_counter() + secs
        while time.perf_counter() < end:
            sum(range(1000))

    def test_the_queue_stays_full_while_the_main_thread_is_busy(self):
        src = FakeSource()
        self.out.start(src)
        time.sleep(0.3)
        before = self.out.played_frame()
        self.spin(0.6)
        heard = self.out.played_frame() - before
        self.assertEqual(self.out.underruns, 0)
        self.assertAlmostEqual(heard / self.out.rate, 0.6, delta=0.1)
        self.assertGreater(src.frame - self.out.played_frame(), self.out.rate * 0.1)

    def test_pause_holds_the_clock(self):
        src = FakeSource()
        self.out.start(src)
        time.sleep(0.2)
        with src.lock:
            src.paused = True
            self.out.set_paused(True)
        held = self.out.played_frame()
        time.sleep(0.2)
        self.assertEqual(self.out.played_frame(), held)
        with src.lock:
            src.paused = False
            self.out.set_paused(False)
        self.assertAlmostEqual(self.out.played_frame(), held, delta=self.out.rate * 0.02)
        time.sleep(0.2)
        self.assertGreater(self.out.played_frame(), held + self.out.rate * 0.1)

    def test_close_stops_the_thread(self):
        self.out.start(FakeSource())
        self.out.close()
        self.assertIsNone(self.out.thread)
        self.out.close()                                # twice is fine

    @needs_libxmp
    def test_a_song_plays_in_real_time_while_the_main_loop_stalls(self):
        player = pt.Player(LIB, self.out)
        self.out.start(player)
        player.load(str(SAMPLES / "pocket_overture.mod"))
        time.sleep(0.3)
        before = player.current().time
        self.spin(0.6)
        after = player.current().time
        self.assertEqual(self.out.underruns, 0)
        self.assertAlmostEqual(after - before, 600, delta=60)      # ms of song heard
        self.assertTrue(player.seek(2))
        time.sleep(0.4)
        self.assertEqual(player.current().pos, 2)
        player.close()
        self.assertIsNone(self.out.thread)


class TestHelp(unittest.TestCase):
    def test_help_prints_usage_and_exits(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pt.main(["--help"])
        out = buf.getvalue()
        self.assertIn("--windowed", out)
        self.assertIn("--screenshot", out)
        self.assertIn("--offline", out)


if __name__ == "__main__":
    unittest.main()
