"""Tests for the read-only estate coverage census."""
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import estate_census


class EstateCensusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.parent = self.root / "drive"
        self.parent.mkdir()
        for name in ("Alpha", "Beta", "Caches", "LocalModels",
                     "Laptop-Recovery-Keys", "AppData"):
            (self.parent / name).mkdir()
        (self.parent / "Alpha" / "a.md").write_text("alpha-one", encoding="utf-8")
        (self.parent / "Alpha" / "b.txt").write_text("alpha-two", encoding="utf-8")
        (self.parent / "Beta" / "c.py").write_text("beta-one", encoding="utf-8")
        (self.parent / "Beta" / "d.md").write_text("beta-two", encoding="utf-8")
        (self.parent / "Beta" / "e.txt").write_text("beta-three", encoding="utf-8")
        (self.parent / "Beta" / "secret_notes.txt").write_text("beta-four", encoding="utf-8")
        self.store = self.root / "store.json"
        self.store.write_text(json.dumps({
            "r1": {"source_path": str(self.parent / "Alpha" / "a.md")},
            "r2": {"source_path": str(self.parent / "Alpha" / "b.txt")},
        }), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _scan(self, **kw):
        kw.setdefault("parents", [str(self.parent)])
        kw.setdefault("expand", [])
        kw.setdefault("store_path", self.store)
        kw.setdefault("out_path", self.root / "out.json")
        kw.setdefault("md_path", None)
        kw.setdefault("total_budget", 30.0)
        kw.setdefault("per_dir_budget", 5.0)
        return estate_census.scan(**kw)

    def test_scan_joins_store_and_classifies(self):
        rep = self._scan()
        items = {i["name"]: i for i in rep["items"]}
        self.assertEqual(items["Alpha"]["disposition"], "covered")
        self.assertEqual(items["Alpha"]["assimilated_records"], 2)
        self.assertEqual(items["Alpha"]["gap_files"], 0)
        self.assertEqual(items["Beta"]["disposition"], "candidate")
        self.assertEqual(items["Beta"]["assimilated_records"], 0)
        self.assertEqual(items["Beta"]["gap_files"], 4)
        self.assertEqual(items["Beta"]["sensitive_files"], 1)
        self.assertEqual(items["Caches"]["disposition"], "cache")
        self.assertEqual(items["LocalModels"]["disposition"], "models")
        self.assertEqual(items["Laptop-Recovery-Keys"]["disposition"], "custody")
        self.assertNotIn("AppData", items)
        self.assertTrue(any(s["reason"] == "skip_dir" for s in rep["skipped"]))
        self.assertEqual(rep["store"]["records"], 2)
        self.assertTrue((self.root / "out.json").is_file())

    def test_expand_lists_children_instead_of_the_parent(self):
        expanded = self.parent / "Expanded"
        (expanded / "One").mkdir(parents=True)
        (expanded / "One" / "x.md").write_text("x", encoding="utf-8")
        (expanded / "Two").mkdir()
        (expanded / "Two" / "y.md").write_text("y", encoding="utf-8")
        rep = self._scan(expand=[str(expanded)])
        names = {i["name"] for i in rep["items"]}
        self.assertIn("One", names)
        self.assertIn("Two", names)
        self.assertNotIn("Expanded", names)

    def test_markdown_summary_is_written(self):
        md = self.root / "census.md"
        self._scan(md_path=md)
        text = md.read_text(encoding="utf-8")
        self.assertIn("Estate coverage census", text)
        self.assertIn("Alpha", text)

    def test_status_reports_missing_then_present(self):
        self.assertFalse(estate_census.status(self.root)["present"])
        (self.root / "engine_state").mkdir()
        self._scan(out_path=self.root / "engine_state" / "estate_census.json")
        st = estate_census.status(self.root)
        self.assertTrue(st["present"])
        self.assertEqual(st["totals"]["items"], 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
