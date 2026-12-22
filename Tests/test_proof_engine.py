"""Tests for the Spartan 300 proof engine over the core lexicon (read-only)."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import lexicon, proof

ANCH = str(proof.REPO / "Core" / "recomposition" / "anchors.py")
ANCH_SHA = hashlib.sha256(open(ANCH, "rb").read()).hexdigest()


class TestProofEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        (self.t / "engine_state").mkdir()
        self.src = self.t / "src.txt"
        self.src.write_text("owner statement", encoding="utf-8")
        st = lexicon.Store(self.t / "engine_state" / "lexicon.jsonl")
        lexicon.define(st, "TRUTH", "only one unknowable truth", sources=[lexicon.pin_content(str(self.src), "owner statement")],
                       core={"file": ANCH, "rule": "anchors", "sha256": ANCH_SHA})
        lexicon.define(st, "TRUTHS_EMANATE", "lies are emanations", sources=[lexicon.pin_content(str(self.src), "owner statement")],
                       core={"file": ANCH, "rule": "anchors", "sha256": ANCH_SHA})
        st2 = lexicon.Store(self.t / "engine_state" / "lexicon.jsonl")
        lexicon.link(st2, "TRUTHS_EMANATE", "IS_A", "TRUTH", basis="test")

    def tearDown(self):
        self.tmp.cleanup()

    def test_absent_is_not_present(self):
        self.assertFalse(proof.status(self.t)["present"])

    def test_clean_lexicon_is_core_attested(self):
        s = proof.run(self.t)
        self.assertEqual(s["definitions"], 2)
        self.assertEqual(s["edges"], 1)
        self.assertEqual(s["counts"].get("CORE_ATTESTED"), 2)
        st = proof.status(self.t)
        self.assertTrue(st["present"] and st["fresh"])

    def test_mutated_source_is_invalidated(self):
        proof.run(self.t)
        self.src.write_text("tampered", encoding="utf-8")
        s = proof.run(self.t)
        self.assertEqual(s["counts"].get("INVALIDATED"), 2)

    def test_stale_after_lexicon_change(self):
        proof.run(self.t)
        with open(self.t / "engine_state" / "lexicon.jsonl", "a", encoding="utf-8") as fh:
            fh.write("")
        st = lexicon.Store(self.t / "engine_state" / "lexicon.jsonl")
        lexicon.define(st, "EXTRA", "another term", sources=[lexicon.pin_content(str(self.src), "owner statement")],
                       core={"file": ANCH, "rule": "anchors", "sha256": ANCH_SHA})
        self.assertFalse(proof.status(self.t)["fresh"])


if __name__ == "__main__":
    unittest.main()
