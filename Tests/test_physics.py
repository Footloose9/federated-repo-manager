"""Tests for the physics surface and its lexicon binding."""
import hashlib
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from Core.physics import dimensions as d
from Core.physics import laws
from Core.recomposition import lexicon, physics_bridge, proof

ANCH = str(proof.REPO / "Core" / "recomposition" / "anchors.py")
ANCH_SHA = hashlib.sha256(open(ANCH, "rb").read()).hexdigest()


class TestPhysicsSurface(unittest.TestCase):
    def test_all_laws_dimensionally_balance(self):
        vs = laws.check_all()
        self.assertTrue(vs)
        self.assertTrue(all(v["ok"] for v in vs))

    def test_dimension_arithmetic(self):
        self.assertEqual(d.kg(2) * d.m(3) / d.s(1) ** 2, d.N(6))
        self.assertEqual(d.J(1).dim / d.s(1).dim, d.W(1).dim)
        self.assertEqual(str(d.Dim.of(L=1, T=-2)), "L.T^-2")
        with self.assertRaises(d.DimensionError):
            _ = d.kg(1) + d.s(1)

    def test_exact_fractions(self):
        self.assertEqual(d.N(10) / (d.m(2) ** 2), d.Pa(Fraction(5, 2)))

    def test_bridge_absent_then_valid_and_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            self.assertFalse(physics_bridge.status(t)["present"])
            (t / "engine_state").mkdir()
            src = t / "anchor.txt"
            src.write_text("statement", encoding="utf-8")
            st = lexicon.Store(t / "engine_state" / "lexicon.jsonl")
            lexicon.define(st, "FORCE", "a push or pull", sources=[lexicon.pin_content(str(src), "statement")],
                           core={"file": ANCH, "rule": "anchors", "sha256": ANCH_SHA})
            s = physics_bridge.run(t)
            self.assertTrue(s["valid"])
            self.assertEqual(s["laws_passed"], s["laws_total"])
            self.assertEqual(list(s["concepts_bound"]), ["FORCE"])
            self.assertEqual(s["lexicon_sha"], hashlib.sha256((t / "engine_state" / "lexicon.jsonl").read_bytes()).hexdigest())
            self.assertTrue(physics_bridge.status(t)["fresh"])


if __name__ == "__main__":
    unittest.main()
