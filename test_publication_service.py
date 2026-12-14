"""Tests of the publication service without display: references, NFO, scene proposal, retry, failure messages."""
import subprocess, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HERE)]
import vercinggtorix_core as core
core.__path__.append(str(HERE / "stub" / "vercinggtorix_core"))
from vercinggtorix_core import publication_service as ps  # noqa: E402
from vercinggtorix_core import publication as pub  # noqa: E402

class ServiceTest(unittest.TestCase):
    def test_find_nfo_ignores_links_and_files(self):
        d = Path(tempfile.mkdtemp()); (d / "x").mkdir(); (d / "x" / "a.NFO").write_text("n")
        (d / "lien.nfo").symlink_to(d / "x" / "a.NFO")
        self.assertEqual(ps.find_nfo(str(d)).name, "a.NFO")
        self.assertIsNone(ps.find_nfo(str(d / "x" / "a.NFO")))
        self.assertIsNone(ps.find_nfo(""))

    def test_build_references_no_duplicate(self):
        refs, cats = ps.build_references({"imdb": "tt1", "tmdb": ""}, 2000, None, "", "")
        self.assertTrue(set(cats) <= set(refs))
        self.assertIn("imdb:tt1", refs); self.assertFalse(any(r.startswith("tmdb:") for r in refs))

    def test_keywords_unique(self):
        kw = ps.build_keywords("a, b", {"language": "", "year": ""}, ["tcat:x,y"])
        self.assertIn("x", kw)
        self.assertEqual(len(kw), len(set(kw)))

    def test_failure_message(self):
        self.assertIn("délai dépassé", ps.failure_message(subprocess.TimeoutExpired("x", 1)))
        self.assertIn("(code 3)", ps.failure_message(subprocess.CalledProcessError(3, "x")))
        self.assertEqual(ps.failure_message(KeyError("k")), "Signature/publication : KeyError")

    def test_retry_refuses_sanctioned(self):
        orig = ps.sanction_reason; ps.sanction_reason = lambda e: "Retiré par la modération"
        try:
            seen = []; st = ps.RetryState({"id": "a"}, ("", ""), ["r"], [], ["r"])
            msg = ps.retry_unconfirmed(st, seen.append)
        finally: ps.sanction_reason = orig
        self.assertEqual(st.pending, []); self.assertIn("aucun renvoi", msg); self.assertIn("Non renvoyé", seen[0])

    def test_retry_accepts_and_keeps_failures(self):
        calls = []
        o = (ps.sanction_reason, ps.relay_accepts, ps.remember_upload, ps.save_pending_publication)
        ps.sanction_reason = lambda e: ""
        ps.relay_accepts = lambda e, r: r == "ok"
        ps.remember_upload = lambda *a: calls.append("u"); ps.save_pending_publication = lambda *a: calls.append("s")
        try:
            seen = []; st = ps.RetryState({"id": "a"}, ("p", "q"), ["ok", "ko"], [], ["ok", "ko"])
            msg = ps.retry_unconfirmed(st, seen.append)
        finally: (ps.sanction_reason, ps.relay_accepts, ps.remember_upload, ps.save_pending_publication) = o
        self.assertEqual(st.pending, ["ko"]); self.assertEqual(st.accepted, ["ok"]); self.assertEqual(calls, ["u", "s"])
        self.assertIn("1 relais restent", msg); self.assertEqual(seen, ["ok : accepté", "ko : non confirmé"])

if __name__ == "__main__": unittest.main()
