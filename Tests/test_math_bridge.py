"""Tests for the lexicon category bridge into Core/mathematics."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import lexicon, math_bridge, proof

ANCH = str(proof.REPO / "Core" / "recomposition" / "anchors.py")
ANCH_SHA = hashlib.sha256(open(ANCH, "rb").read()).hexdigest()


class TestMathBridge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        (self.t / "engine_state").mkdir()
        self.src = self.t / "src.txt"
        self.src.write_text("anchor text", encoding="utf-8")
        st = lexicon.Store(self.t / "engine_state" / "lexicon.jsonl")
        for term in ("ALPHA", "BETA", "GAMMA"):
            lexicon.define(st, term, f"definition of {term}",
                           sources=[lexicon.pin_content(str(self.src), "anchor text")],
                           core={"file": ANCH, "rule": "anchors", "sha256": ANCH_SHA})
        st2 = lexicon.Store(self.t / "engine_state" / "lexicon.jsonl")
        lexicon.link(st2, "ALPHA", "IS_A", "BETA", basis="test")
        lexicon.link(st2, "BETA", "DEPENDS_ON", "GAMMA", basis="test")

    def tearDown(self):
        self.tmp.cleanup()

    def test_absent(self):
        self.assertFalse(math_bridge.status(self.t)["present"])

    def test_category_valid_and_composite(self):
        s = math_bridge.run(self.t)
        self.assertTrue(s["valid"])
        self.assertEqual(s["objects"], 3)
        self.assertEqual(s["morphisms"], 2)
        self.assertTrue(s["identity_laws"] and s["associativity"])
        self.assertGreater(s["triples_checked"], 0)
        self.assertIn(["ALPHA", "BETA", "GAMMA"], s["composites"])

    def test_fresh_then_stale(self):
        math_bridge.run(self.t)
        self.assertTrue(math_bridge.status(self.t)["fresh"])
        st = lexicon.Store(self.t / "engine_state" / "lexicon.jsonl")
        lexicon.define(st, "DELTA", "fourth", sources=[lexicon.pin_content(str(self.src), "anchor text")],
                       core={"file": ANCH, "rule": "anchors", "sha256": ANCH_SHA})
        self.assertFalse(math_bridge.status(self.t)["fresh"])


if __name__ == "__main__":
    unittest.main()
