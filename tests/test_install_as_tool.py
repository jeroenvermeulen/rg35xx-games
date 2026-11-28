"""Tests for tools/install_as_tool.py, which moves an app from Pygame to Tools."""
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import install_as_tool  # noqa: E402

ENTRY = """<game>
  <path>./demo.sh</path>
  <name>Demo</name>
  <image>./demo/cover.png</image>
</game>"""

OLD_GAMELIST = """<?xml version="1.0"?>
<gameList>
\t<game>
\t\t<path>./other/other.pygame</path>
\t\t<name>Other</name>
\t</game>
\t<game>
\t\t<path>./demo/demo.pygame</path>
\t\t<name>Demo (old)</name>
\t\t<playcount>7</playcount>
\t\t<gametime>1234</gametime>
\t\t<hidden>true</hidden>
\t</game>
\t<game>
\t\t<path>./last/last.pygame</path>
\t\t<name>Last</name>
\t</game>
</gameList>
"""


class InstallAsToolTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name)
        self.new = self.roms / "tools" / "demo"
        self.new.mkdir(parents=True)
        (self.new / "demo.pygame").write_text("print('v2')\n")
        (self.roms / "pygame").mkdir()
        self.log = []

    def tearDown(self):
        self.tmp.cleanup()

    def install(self):
        install_as_tool.install("demo", ENTRY, str(self.roms), log=self.log.append,
                                backups=str(self.roms / "backups"))

    def old_install(self, code="print('v2')\n"):
        old = self.roms / "pygame" / "demo"
        (old / "__pycache__").mkdir(parents=True)
        (old / "__pycache__" / "x.pyc").write_bytes(b"\0")
        (old / "demo.pygame").write_text(code)
        (old / "cover.png").write_bytes(b"png")
        (self.roms / "pygame" / "gamelist.xml").write_text(OLD_GAMELIST)
        return old

    def tools_games(self):
        root = ET.parse(self.roms / "tools" / "gamelist.xml").getroot()
        return root.findall("game")

    def test_fresh_install_writes_launcher_and_entry(self):
        self.install()
        script = self.roms / "tools" / "demo.sh"
        self.assertIn('cd "$(dirname "$0")/demo" && exec pygame demo.pygame', script.read_text())
        self.assertTrue(os.access(script, os.X_OK))
        games = self.tools_games()
        self.assertEqual([g.findtext("path") for g in games], ["./demo.sh"])

    def test_moves_entry_with_play_stats(self):
        old = self.old_install()
        self.install()
        pygame_gl = (self.roms / "pygame" / "gamelist.xml").read_text()
        self.assertNotIn("demo.pygame", pygame_gl)
        self.assertIn("./other/other.pygame", pygame_gl)
        self.assertIn("./last/last.pygame", pygame_gl)
        ET.fromstring(pygame_gl.split("?>", 1)[1])          # still well formed
        self.assertTrue((self.roms / "pygame" / "gamelist.xml.before-demo-move").exists())
        (game,) = self.tools_games()
        self.assertEqual(game.findtext("name"), "Demo")      # the new entry wins
        self.assertEqual(game.findtext("playcount"), "7")
        self.assertEqual(game.findtext("gametime"), "1234")
        self.assertIsNone(game.find("hidden"))
        self.assertFalse(old.exists())

    def test_moves_old_copy_that_differs_to_backups(self):
        old = self.old_install(code="print('edited on the device')\n")
        self.install()
        self.assertFalse(old.exists())
        (backup,) = (self.roms / "backups").iterdir()
        self.assertTrue(backup.name.startswith("pygame-demo-"))
        self.assertEqual((backup / "demo.pygame").read_text(), "print('edited on the device')\n")
        self.assertTrue(any("demo.pygame" in line for line in self.log))

    def test_second_run_changes_nothing(self):
        self.old_install()
        self.install()
        before = (self.roms / "tools" / "gamelist.xml").read_text()
        self.install()
        self.assertEqual((self.roms / "tools" / "gamelist.xml").read_text(), before)
        self.assertEqual(len(self.tools_games()), 1)

    def test_refuses_without_the_app(self):
        (self.new / "demo.pygame").unlink()
        with self.assertRaises(SystemExit):
            self.install()


if __name__ == "__main__":
    unittest.main()
