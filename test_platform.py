"""Tests of the platform layer: clipboard, notice instead of browser, path validation, no Textual import."""
import base64, os, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HERE / "stub"), str(HERE)]
from vercinggtorix_platform import TerminalPlatform, CopyResult  # noqa: E402

GOOD = "magnet:?xt=urn:btih:" + "a" * 40 + "&dn=Titre"

class PlatformTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()); self.tty = self.dir / "tty"; self.tty.write_bytes(b"")
        self.seen = []
        self.p = TerminalPlatform(lambda m, s: self.seen.append((m, s)), tty=str(self.tty))

    def test_copy_writes_osc52(self):
        r = self.p.copy("bonjour")
        self.assertEqual(r, CopyResult(True))
        self.assertEqual(self.tty.read_bytes(), b"\x1b]52;c;" + base64.b64encode(b"bonjour") + b"\x07")

    def test_bad_magnet_writes_nothing(self):
        r = self.p.copy("magnet:?xt=urn:btih:zz&tr=javascript:alert(1)")
        self.assertFalse(r.ok); self.assertIn("non conforme", r.error); self.assertEqual(self.tty.read_bytes(), b"")

    def test_unwritable_tty(self):
        r = TerminalPlatform(tty=str(self.dir / "absent" / "tty")).copy("x")
        self.assertFalse(r.ok); self.assertTrue(r.error.startswith("Copie impossible"))

    def test_open_external_only_notifies(self):
        self.p.open_external("https://exemple.test/auth")
        self.assertEqual(len(self.seen), 1); self.assertIn("https://exemple.test/auth", self.seen[0][0])
        self.assertIn("ouvrir manuellement", self.seen[0][0])

    def test_pick_file(self):
        f = self.dir / "a.torrent"; f.write_bytes(b"d")
        self.assertEqual(self.p.pick_file(f), f.resolve())
        self.assertIsNone(self.p.pick_file(f, directory=True))
        self.assertEqual(self.p.pick_file(self.dir, directory=True), self.dir.resolve())
        link = self.dir / "lien"; os.symlink(f, link)
        self.assertIsNone(self.p.pick_file(link))
        self.assertIsNone(self.p.pick_file(self.dir / "absent"))

    def test_no_display_imports(self):
        for name in ("textual", "rich"):
            self.assertNotIn(name, sys.modules)

if __name__ == "__main__":
    unittest.main()
