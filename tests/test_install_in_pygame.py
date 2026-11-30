"""Tests for tools/install_in_pygame.py, which adds an app to the Pygame menu and
moves it back from Tools when an older install put it there."""
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import install_in_pygame  # noqa: E402

ENTRY = """<game>
  <path>./demo/demo.pygame</path>
  <name>Demo</name>
  <image>./demo/cover.png</image>
</game>"""

PYGAME_GAMELIST = """<?xml version="1.0"?>
<gameList>
\t<game>
\t\t<path>./other/other.pygame</path>
\t\t<name>Other</name>
\t</game>
</gameList>
"""

TOOLS_GAMELIST = """<?xml version="1.0"?>
<gameList>
\t<game>
\t\t<path>./knulli.sh</path>
\t\t<name>Knulli tool</name>
\t</game>
\t<game>
\t\t<path>./demo.sh</path>
\t\t<name>Demo (old)</name>
\t\t<playcount>7</playcount>
\t\t<gametime>1234</gametime>
\t\t<hidden>true</hidden>
\t</game>
\t<game>
\t\t<path>./last.sh</path>
\t\t<name>Last</name>
\t</game>
</gameList>
"""


class InstallInPygameTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name)
        self.new = self.roms / "pygame" / "demo"
        self.new.mkdir(parents=True)
        (self.new / "demo.pygame").write_text("print('v2')\n")
        (self.roms / "pygame" / "gamelist.xml").write_text(PYGAME_GAMELIST)
        (self.roms / "tools").mkdir()
        self.log = []

    def tearDown(self):
        self.tmp.cleanup()

    def install(self):
        install_in_pygame.install("demo", ENTRY, str(self.roms), log=self.log.append,
                                  backups=str(self.roms / "backups"))

    def tools_install(self, code="print('v2')\n", launcher=None):
        old = self.roms / "tools" / "demo"
        (old / "__pycache__").mkdir(parents=True)
        (old / "__pycache__" / "x.pyc").write_bytes(b"\0")
        (old / "demo.pygame").write_text(code)
        (old / "cover.png").write_bytes(b"png")
        (self.roms / "tools" / "demo.sh").write_text(
            launcher or install_in_pygame.tools_launcher("demo"))
        (self.roms / "tools" / "gamelist.xml").write_text(TOOLS_GAMELIST)
        return old

    def pygame_games(self):
        root = ET.parse(self.roms / "pygame" / "gamelist.xml").getroot()
        return root.findall("game")

    def test_fresh_install_adds_entry(self):
        self.install()
        games = self.pygame_games()
        self.assertEqual([g.findtext("path") for g in games],
                         ["./other/other.pygame", "./demo/demo.pygame"])
        self.assertTrue((self.roms / "pygame" / "gamelist.xml.before-demo").exists())
        self.assertFalse((self.roms / "tools" / "gamelist.xml").exists())

    def test_creates_missing_gamelist(self):
        (self.roms / "pygame" / "gamelist.xml").unlink()
        self.install()
        self.assertEqual([g.findtext("path") for g in self.pygame_games()],
                         ["./demo/demo.pygame"])

    def test_moves_back_from_tools_with_play_stats(self):
        old = self.tools_install()
        self.install()
        tools_gl = (self.roms / "tools" / "gamelist.xml").read_text()
        self.assertNotIn("demo.sh", tools_gl)
        self.assertIn("./knulli.sh", tools_gl)
        self.assertIn("./last.sh", tools_gl)
        ET.fromstring(tools_gl.split("?>", 1)[1])            # still well formed
        self.assertTrue((self.roms / "tools" / "gamelist.xml.before-demo-move").exists())
        game = self.pygame_games()[-1]
        self.assertEqual(game.findtext("name"), "Demo")      # the new entry wins
        self.assertEqual(game.findtext("playcount"), "7")
        self.assertEqual(game.findtext("gametime"), "1234")
        self.assertIsNone(game.find("hidden"))
        self.assertFalse(old.exists())
        self.assertFalse((self.roms / "tools" / "demo.sh").exists())
        self.assertFalse((self.roms / "backups").exists())

    def test_old_copy_that_differs_goes_to_backups(self):
        old = self.tools_install(code="print('edited on the device')\n",
                                 launcher="#!/bin/bash\necho changed\n")
        self.install()
        self.assertFalse(old.exists())
        self.assertFalse((self.roms / "tools" / "demo.sh").exists())
        backups = sorted(p.name for p in (self.roms / "backups").iterdir())
        self.assertEqual(len(backups), 2)
        folder, script = (self.roms / "backups" / b for b in backups)
        self.assertTrue(folder.name.startswith("tools-demo-"))
        self.assertEqual((folder / "demo.pygame").read_text(), "print('edited on the device')\n")
        self.assertEqual(script.read_text(), "#!/bin/bash\necho changed\n")
        self.assertTrue(any("demo.pygame" in line for line in self.log))

    def test_launcher_without_comment_is_deleted(self):
        self.tools_install(launcher='#!/bin/bash\ncd "$(dirname "$0")/demo" && exec pygame demo.pygame\n')
        self.install()
        self.assertFalse((self.roms / "tools" / "demo.sh").exists())
        self.assertFalse((self.roms / "backups").exists())

    def test_existing_entry_without_image_gets_one(self):
        gl = self.roms / "pygame" / "gamelist.xml"
        gl.write_text(PYGAME_GAMELIST.replace(
            "</gameList>", "\t<game>\n\t\t<path>./demo/demo.pygame</path>\n"
            "\t\t<name>Demo</name>\n\t\t<playcount>3</playcount>\n\t</game>\n</gameList>"))
        self.install()
        games = self.pygame_games()
        self.assertEqual(len(games), 2)
        self.assertEqual(games[1].findtext("image"), "./demo/cover.png")
        self.assertEqual(games[1].findtext("playcount"), "3")
        self.assertIn("\t\t<path>./demo/demo.pygame</path>\n\t\t<image>", gl.read_text())
        self.assertTrue((self.roms / "pygame" / "gamelist.xml.before-demo").exists())
        before = gl.read_text()
        self.install()                                       # only once
        self.assertEqual(gl.read_text(), before)

    def test_second_run_changes_nothing(self):
        self.tools_install()
        self.install()
        before = (self.roms / "pygame" / "gamelist.xml").read_text()
        self.install()
        self.assertEqual((self.roms / "pygame" / "gamelist.xml").read_text(), before)
        self.assertEqual(len(self.pygame_games()), 2)

    def test_refuses_without_the_app(self):
        (self.new / "demo.pygame").unlink()
        with self.assertRaises(SystemExit):
            self.install()


if __name__ == "__main__":
    unittest.main()
