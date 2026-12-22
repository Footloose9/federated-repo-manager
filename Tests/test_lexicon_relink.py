"""Tests for lexicon edge re-pinning after a definition revision."""
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import lexicon


class TestLexiconRelink(unittest.TestCase):
    def test_revision_then_relink_restores_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            import hashlib
            src = Path(tmp) / "src.md"; src.write_text("v1", encoding="utf-8")
            stable = Path(tmp) / "stable.md"; stable.write_text("anchor", encoding="utf-8")
            anchor = {"file": str(stable), "rule": "test", "sha256": hashlib.sha256(b"anchor").hexdigest()}
            lp = Path(tmp) / "lexicon.jsonl"
            st = lexicon.Store(lp)
            a = lexicon.define(st, "ALPHA", "first term", sources=[lexicon._pin_file(str(src))], core=anchor)
            b = lexicon.define(st, "BETA", "second term", refs=["ALPHA"], sources=[lexicon._pin_file(str(stable))], core=anchor)
            lexicon.link(st, "BETA", "DEPENDS_ON", "ALPHA", basis="beta rests on alpha")
            self.assertTrue(lexicon.verify(st)["ok"])
            src.write_text("v2", encoding="utf-8")
            st = lexicon.Store(lp)
            lexicon.propagate(st)
            st = lexicon.Store(lp)
            inv = [r for r in st.rows if r.get("state") == "UNRESOLVED"]
            self.assertEqual(len(inv), 1)
            self.assertTrue(lexicon.verify(st)["stale_edges"])
            st = lexicon.Store(lp)
            lexicon.revise(st, "ALPHA", sources=[lexicon._pin_file(str(src))])
            st = lexicon.Store(lp)
            self.assertFalse(lexicon.verify(st)["ok"])
            lexicon.relink(st, "BETA", "DEPENDS_ON", "ALPHA", basis="re-pinned after revision")
            st = lexicon.Store(lp)
            v = lexicon.verify(st)
            self.assertTrue(v["ok"], v)
            self.assertEqual(len(st.edges), 1)


if __name__ == "__main__":
    unittest.main()
