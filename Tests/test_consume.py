"""Tests for Core/recomposition/consume.py — deterministic self-consumption."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Core.recomposition import consume


class ConsumptionTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.repo = Path(self.td.name)
        (self.repo / "Core").mkdir()
        (self.repo / "Faculties").mkdir()
        self.store_path = self.repo / "engine_state" / "consumption.jsonl"
        self.store = consume.Store(self.store_path, create=True)

    def tearDown(self):
        self.td.cleanup()

    def _w(self, rel, text):
        p = self.repo / rel
        p.write_text(text, encoding="utf-8")
        return rel

    def _run(self, mods, tests, terms=("TRUTH", "INTEGRITY")):
        with mock.patch.object(consume, "live_modules", return_value=sorted(mods)):
            out = []
            for _ in range(50):
                rec = consume.step(self.repo, self.store, list(terms), tests)
                if rec is None:
                    break
                out.append(rec)
        return out

    def test_dispositions_follow_the_rules(self):
        m1 = self._w("Core/a.py", "# describes TRUTH plainly\n")
        m2 = self._w("Core/b.py", "def helper():\n    return 1\n")
        m3 = self._w("Core/c.py", "def lonely():\n    return 2\n")
        m4 = self._w("Core/d.py", "# INTEGRITY check\ndef f():\n    pass\n")
        got = {r["path"]: r["disposition"] for r in self._run([m1, m2, m3, m4], ["from Core import a, b\n"])}
        self.assertEqual(got[m1], "cross_transferred_verified")
        self.assertEqual(got[m2], "retain_active")
        self.assertEqual(got[m3], "orphan_candidate")
        self.assertEqual(got[m4], "cross_transferred")

    def test_whole_word_terms_only(self):
        m = self._w("Core/a.py", "# truthful but not the term; integrityless too\n")
        (rec,) = self._run([m], [])
        self.assertEqual(rec["terms"], [])

    def test_one_piece_per_step_in_path_order_and_idempotent(self):
        mods = [self._w("Core/z.py", "x=1\n"), self._w("Faculties/a.py", "x=2\n")]
        with mock.patch.object(consume, "live_modules", return_value=sorted(mods)):
            first = consume.step(self.repo, self.store, ["TRUTH"], [])
            self.assertEqual(first["path"], "Core/z.py")
            second = consume.step(self.repo, self.store, ["TRUTH"], [])
            self.assertEqual(second["path"], "Faculties/a.py")
            self.assertIsNone(consume.step(self.repo, self.store, ["TRUTH"], []))
            self.assertEqual(len(self.store.rows), 2)

    def test_changed_module_appends_superseding_record(self):
        m = self._w("Core/a.py", "x=1\n")
        (first,) = self._run([m], [])
        self._w("Core/a.py", "x=2\n")
        (second,) = self._run([m], [])
        self.assertEqual(len(self.store.rows), 2)
        self.assertNotEqual(second["sha256"], first["sha256"])
        self.assertIn("supersedes sha256:" + first["sha256"], second["basis"])
        self.assertEqual(self.store.latest[m]["sha256"], second["sha256"])

    def test_history_is_preserved_and_nothing_is_deleted(self):
        m = self._w("Core/a.py", "x=1\n")
        self._run([m], [])
        self._w("Core/a.py", "x=2\n")
        self._run([m], [])
        lines = self.store_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertNotEqual(self.store.rows[0]["sha256"], self.store.rows[1]["sha256"])

    def test_parse_error_is_recorded_not_hidden(self):
        m = self._w("Core/broken.py", "def oops(:\n")
        (rec,) = self._run([m], [])
        self.assertTrue(rec["parse_error"])

    def test_status_reports_pending_and_term_coverage(self):
        m1 = self._w("Core/a.py", "# TRUTH\n")
        m2 = self._w("Core/b.py", "y=0\n")
        self._run([m1, m2], [])
        with mock.patch.object(consume, "live_modules", return_value=sorted([m1, m2])), \
             mock.patch.object(consume, "_terms", return_value=["TRUTH", "INTEGRITY"]):
            st = consume.status(self.repo, self.store)
        self.assertEqual(st["consumed"], 2)
        self.assertEqual(st["pending"], 0)
        self.assertEqual(st["terms_with_capability"], 1)
        self.assertEqual(st["terms_without_capability"], ["INTEGRITY"])


if __name__ == "__main__":
    unittest.main()
