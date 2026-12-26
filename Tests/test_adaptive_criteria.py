"""Adaptive criteria: register / evaluate / retire without editing godmode.py."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Core.recomposition import adaptive  # noqa: E402


class AdaptiveCriteriaTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.path = Path(self.td.name) / "criteria_adaptive.jsonl"
        self.store = adaptive.Store(self.path)

    def tearDown(self):
        self.td.cleanup()

    def test_01_register_valid_criterion_is_active_and_verifies(self):
        adaptive.define(self.store, "demo_criterion", "Is the demo probe satisfied?",
                        "witness_chain", basis="test")
        v = adaptive.verify(adaptive.Store(self.path, create=False))
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["ids"], ["demo_criterion"])
        self.assertEqual(v["rows"], 1)

    def test_02_define_enforces_question_id_and_known_probe(self):
        with self.assertRaises(adaptive.AdaptiveError) as a:
            adaptive.define(self.store, "no_q", "not a question", "witness_chain")
        self.assertIn("QUESTION_MUST_BE_A_QUESTION", str(a.exception))
        with self.assertRaises(adaptive.AdaptiveError) as b:
            adaptive.define(self.store, "BAD ID", "Is it?", "witness_chain")
        self.assertIn("ID_INVALID", str(b.exception))
        with self.assertRaises(adaptive.AdaptiveError) as c:
            adaptive.define(self.store, "unknown_probe", "Is it?", "eval_something")
        self.assertIn("PROBE_UNKNOWN", str(c.exception))
        self.assertEqual(adaptive.verify(self.store)["rows"], 0)

    def test_03_probes_are_a_closed_registry_of_callables(self):
        self.assertGreaterEqual(len(adaptive.PROBES), 4)
        for name, fn in adaptive.PROBES.items():
            self.assertTrue(callable(fn), name)

    def test_04_retire_removes_from_active_but_keeps_history(self):
        adaptive.define(self.store, "demo_criterion", "Is the demo probe satisfied?",
                        "witness_chain")
        adaptive.retire(self.store, "demo_criterion", basis="test retire")
        s2 = adaptive.Store(self.path, create=False)
        self.assertEqual(s2.active(), [])
        v = adaptive.verify(s2)
        self.assertTrue(v["ok"], v)
        self.assertEqual(v["rows"], 2)
        self.assertEqual(v["active"], 0)

    def test_05_tampered_row_breaks_verification(self):
        adaptive.define(self.store, "demo_criterion", "Is the demo probe satisfied?",
                        "witness_chain")
        raw = self.path.read_text(encoding="utf-8")
        self.path.write_text(raw.replace("Is the demo probe satisfied?", "Is the demo probe satisfied!!"),
                             encoding="utf-8")
        v = adaptive.verify(adaptive.Store(self.path, create=False))
        self.assertFalse(v["ok"])
        self.assertTrue(v["tampered"])

    def test_06_evaluation_of_unknown_probe_is_never_a_pass(self):
        res = adaptive.evaluate_one(ROOT, {"id": "x_demo", "question": "Is it?", "probe": "nope"})
        self.assertEqual(res["status"], "UNKNOWN")

    def test_07_redistribution_of_an_id_keeps_a_revision_history(self):
        adaptive.define(self.store, "demo_criterion", "Is the demo probe satisfied?",
                        "witness_chain")
        adaptive.define(self.store, "demo_criterion", "Is the demo probe still satisfied?",
                        "lexicon_ok")
        s2 = adaptive.Store(self.path, create=False)
        self.assertEqual(len(s2.rows), 2)
        self.assertEqual(s2.active()[0]["rev"], 2)
        self.assertEqual(s2.active()[0]["probe"], "lexicon_ok")


if __name__ == "__main__":
    unittest.main()
