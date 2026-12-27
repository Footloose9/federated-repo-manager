"""Continuation-note tests: regeneration derives state from disk and preserves
the owner-directed active increment verbatim."""
import json
import tempfile
import unittest
from pathlib import Path

import _test_state  # noqa: F401  (isolates engine state base)

from Core import continuation


class TestContinuation(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="cont_test_")
        self.repo = Path(self._td.name)
        (self.repo / "Knowledge").mkdir()
        (self.repo / "engine_state").mkdir()

    def tearDown(self):
        self._td.cleanup()

    def test_verified_state_comes_from_disk(self):
        (self.repo / "engine_state" / "cycle_count.json").write_text(
            json.dumps({"cycle_count": 42}), encoding="utf-8")
        (self.repo / "Knowledge" / "R900_EXAMPLE_20261231.md").write_text(
            "# R900 — Example report\n\nbody\n", encoding="utf-8")
        state = continuation.observe_state(self.repo)
        self.assertEqual(state["cycle_count"], 42)
        self.assertEqual(state["latest_reports"][0]["file"],
                         "Knowledge/R900_EXAMPLE_20261231.md")
        self.assertIn("R900 — Example report", state["latest_reports"][0]["title"])
        self.assertIsNone(state["ledger"])

    def test_active_block_is_preserved_across_regeneration(self):
        now = self.repo / "Knowledge" / "NOW.md"
        first = continuation.write_now(now, self.repo, active="Do the increment X.")
        self.assertTrue(now.is_file())
        self.assertEqual(first["state"]["cycle_count"], None)
        # second pass with no active arg must carry the block forward verbatim
        second = continuation.write_now(now, self.repo)
        self.assertTrue(second["active_preserved"])
        self.assertEqual(continuation.read_active_block(now), "Do the increment X.")
        # changing an observed fact changes the verified block, not the active one
        (self.repo / "engine_state" / "cycle_count.json").write_text(
            json.dumps({"cycle_count": 7}), encoding="utf-8")
        third = continuation.write_now(now, self.repo)
        text = now.read_text(encoding="utf-8")
        self.assertIn("Runtime cycle: 7", text)
        self.assertIn("Do the increment X.", text)
        self.assertEqual(third["active_preserved"], True)

    def test_restoration_contract_pointer_never_names_an_absent_file(self):
        state = continuation.observe_state(self.repo)
        text = continuation.render(state, "x")
        self.assertNotIn("`docs/RESTORATION_CONTRACT.md`", text)
        self.assertIn("Core/archaeology/planner.py", text)
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "RESTORATION_CONTRACT.md").write_text("# contract\n", encoding="utf-8")
        text2 = continuation.render(continuation.observe_state(self.repo), "x")
        self.assertIn("- Contract for any restoration/historical work: `docs/RESTORATION_CONTRACT.md`", text2)

    def test_missing_active_block_falls_back_to_placeholder(self):
        now = self.repo / "Knowledge" / "NOW.md"
        now.write_text("# stale\n", encoding="utf-8")
        continuation.write_now(now, self.repo)
        block = continuation.read_active_block(now)
        self.assertIn("No active increment is recorded", block)


if __name__ == "__main__":
    unittest.main()
