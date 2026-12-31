"""Tests for INCR-030 A3 — uninitialised coordination ledgers are not drift (G14/G15)."""
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import trace_gap


class FreshTreeTests(unittest.TestCase):
    def test_uninitialised_coordination_ledgers_produce_no_g14_g15_gap(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "engine_state").mkdir()
            gaps = trace_gap.detect(repo)
            ids = {g.get("id") for g in gaps}
            self.assertNotIn("G14", ids)
            self.assertNotIn("G15", ids)
            # the rule table itself still carries both rules
            rules = {r[0] for r in trace_gap.RULES}
            self.assertTrue({"G14", "G15"} <= rules)


if __name__ == "__main__":
    unittest.main()
