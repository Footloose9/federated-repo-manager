"""Tests for Core/recomposition/godmode.py — the full-god-mode benchmark monitor."""
import os
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import godmode


class GodModeBenchmarkTests(unittest.TestCase):
    def test_every_criterion_is_answered_once_in_owner_order(self):
        rep = godmode.evaluate()
        ids = [c["id"] for c in rep["criteria"]]
        self.assertEqual(ids, [cid for cid, _ in godmode.CRITERIA])
        self.assertEqual(rep["criteria_total"], len(godmode.CRITERIA))
        self.assertEqual(sum(rep["tally"].values()), rep["criteria_total"])

    def test_statuses_are_from_the_closed_vocabulary(self):
        rep = godmode.evaluate()
        for c in rep["criteria"]:
            self.assertIn(c["status"], {"PASS", "PARTIAL", "FAIL", "UNKNOWN"})
            self.assertTrue(c["question"].endswith("?"))

    def test_achieved_only_when_every_criterion_passes(self):
        rep = godmode.evaluate()
        self.assertEqual(rep["achieved"], rep["tally"].get("PASS", 0) == rep["criteria_total"])
        # achieved is derived from the tally, never assumed: one non-PASS forces False.
        self.assertEqual(rep["achieved"], all(c["status"] == "PASS" for c in rep["criteria"]))

    def test_evaluate_is_read_only_on_the_ledger_and_lexicon(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "engine_state").mkdir()
            ledger = root / "engine_state" / "archaeology_ledger.db"
            import sqlite3
            conn = sqlite3.connect(ledger)
            try:
                conn.execute("CREATE TABLE occurrence(content_sha256 TEXT)")
                conn.execute("CREATE TABLE decision(subject TEXT, basis TEXT)")
            finally:
                conn.close()
            lexicon = root / "engine_state" / "lexicon.jsonl"
            lexicon.write_text("", encoding="utf-8")
            paths = [ledger, lexicon]
            before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in paths}
            from unittest.mock import patch
            with patch.object(godmode, "LEDGER", ledger), \
                    patch.object(godmode, "LEXICON", lexicon), \
                    patch.object(godmode, "NOW", root / "Knowledge" / "NOW.md"):
                godmode.evaluate(repo=root)
            after = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in paths}
            self.assertEqual(before, after)

    def test_missing_surfaces_fail_instead_of_passing(self):
        old = (godmode.LEDGER, godmode.LEXICON, godmode.NOW)
        try:
            with tempfile.TemporaryDirectory() as td:
                missing = Path(td) / "absent"
                godmode.LEDGER = godmode.LEXICON = godmode.NOW = missing
                rep = godmode.evaluate()
                by = {c["id"]: c for c in rep["criteria"]}
                self.assertEqual(by["permanent_memory_on_disk"]["status"], "FAIL")
                self.assertEqual(by["lexicon_definitions_verified"]["status"], "FAIL")
                self.assertEqual(by["back_propagation_fabric"]["status"], "FAIL")
        finally:
            godmode.LEDGER, godmode.LEXICON, godmode.NOW = old

    def test_render_names_the_tally_and_every_criterion(self):
        rep = godmode.evaluate()
        text = godmode.render(rep)
        self.assertIn("FULL_GOD_MODE", text)
        for cid, _ in godmode.CRITERIA:
            self.assertIn(cid, text)


if __name__ == "__main__":
    unittest.main()
