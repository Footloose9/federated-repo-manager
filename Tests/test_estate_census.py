"""Tests for the read-only estate coverage census."""
import json
import os
import tempfile
import unittest
from unittest import mock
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
        self.assertTrue(rep["complete"])
        self.assertEqual(rep["incomplete_reasons"], [])
        self.assertEqual(rep["totals"]["read_errors"], 0)
        self.assertTrue((self.root / "out.json").is_file())

    def test_count_dir_has_no_60000_file_cutoff(self):
        class Entry:
            def __init__(self, number):
                self.name = f"item-{number}.txt"
                self.path = self.name

            def is_junction(self):
                return False

            def is_symlink(self):
                return False

            def is_dir(self, follow_symlinks=False):
                return False

            def stat(self, follow_symlinks=False):
                return type("Stat", (), {"st_size": 1})()

        class Scan:
            def __enter__(self):
                return iter(Entry(i) for i in range(60001))

            def __exit__(self, *args):
                return False

        with mock.patch.object(estate_census.os, "scandir", return_value=Scan()):
            count = estate_census.count_dir(Path("virtual"))
        self.assertEqual(count["files"], 60001)
        self.assertFalse(count["truncated"])

    def test_count_dir_records_junction_without_following_or_statting_it(self):
        class Entry:
            name = "dangling-junction"
            path = "virtual/dangling-junction"

            def is_junction(self):
                return True

            def is_symlink(self):
                return False

            def is_dir(self, follow_symlinks=False):
                return False

            def stat(self, follow_symlinks=False):
                raise AssertionError("junction metadata must not be followed or statted")

        class Scan:
            def __enter__(self):
                return iter([Entry()])

            def __exit__(self, *args):
                return False

        with mock.patch.object(estate_census.os, "scandir", return_value=Scan()):
            count = estate_census.count_dir(Path("virtual"))

        self.assertEqual(count["reparse_points"], 1)
        self.assertEqual(count["reparse_point_details"], [
            {"path": "virtual/dangling-junction", "kind": "junction"}
        ])
        self.assertEqual(count["files"], 0)
        self.assertEqual(count["read_errors"], 0)

    def test_scan_holds_parent_junction_without_counting_it_as_read_error(self):
        class Entry:
            name = "locked-junction"

            def __init__(self, path):
                self.path = str(path)

            def is_junction(self):
                return True

            def is_symlink(self):
                return False

            def is_dir(self, follow_symlinks=False):
                return True

        class Scan:
            def __init__(self, entries):
                self.entries = entries

            def __iter__(self):
                return iter(self.entries)

            def __enter__(self):
                return iter(self.entries)

            def __exit__(self, *args):
                return False

        junction = Entry(self.parent / "locked-junction")
        original_scandir = estate_census.os.scandir

        def scandir(path):
            if estate_census._norm(path) == estate_census._norm(self.parent):
                return Scan([junction])
            if estate_census._norm(path) == estate_census._norm(junction.path):
                raise PermissionError("junction target must not be opened")
            return original_scandir(path)

        with mock.patch.object(estate_census.os, "scandir", side_effect=scandir):
            rep = self._scan()

        self.assertEqual(rep["totals"]["read_errors"], 0)
        self.assertEqual(rep["totals"]["reparse_points"], 1)
        self.assertFalse(rep["complete"])
        self.assertIn({"reason": "reparse_points", "count": 1}, rep["incomplete_reasons"])
        self.assertEqual(rep["reparse_point_details"], [
            {"path": junction.path, "kind": "junction"}
        ])

    def test_count_errors_make_the_scan_incomplete(self):
        failed_count = {"files": 0, "bytes": 0, "truncated": False,
                        "read_errors": 1, "read_error_details": [{"path": "bad", "error": "OSError",
                        "detail": "denied"}], "sensitive_files": 0, "ext_top": []}
        with mock.patch.object(estate_census, "count_dir", return_value=failed_count):
            rep = self._scan()
        self.assertFalse(rep["complete"])
        self.assertIn({"reason": "read_errors", "count": 5}, rep["incomplete_reasons"])

    def test_reparse_points_keep_the_scan_incomplete(self):
        held_count = {"files": 0, "bytes": 0, "truncated": False,
                      "read_errors": 0, "read_error_details": [],
                      "reparse_points": 1,
                      "reparse_point_details": [{"path": "held", "kind": "junction"}],
                      "sensitive_files": 0, "ext_top": []}
        with mock.patch.object(estate_census, "count_dir", return_value=held_count):
            rep = self._scan()
        self.assertFalse(rep["complete"])
        self.assertEqual(rep["totals"]["reparse_points"], 5)
        self.assertIn({"reason": "reparse_points", "count": 5}, rep["incomplete_reasons"])
        self.assertTrue(all(item["reparse_points"] == 1 for item in rep["items"]))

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

    def test_windows_io_paths_use_extended_prefix_and_display_cleanly(self):
        with mock.patch.object(estate_census.os, "name", "nt"):
            self.assertEqual(
                estate_census._io_path("C:\\Users\\iamhu\\EstateArchive"),
                "\\\\?\\C:\\Users\\iamhu\\EstateArchive",
            )
            self.assertEqual(
                estate_census._io_path("\\\\server\\share\\EstateArchive"),
                "\\\\?\\UNC\\server\\share\\EstateArchive",
            )
            self.assertEqual(
                estate_census._display_path("\\\\?\\UNC\\server\\share\\EstateArchive"),
                "\\\\server\\share\\EstateArchive",
            )
            self.assertEqual(
                estate_census._display_path("\\\\?\\C:\\Users\\iamhu\\EstateArchive"),
                "C:\\Users\\iamhu\\EstateArchive",
            )

    @unittest.skipUnless(os.name == "nt", "Windows extended paths are platform-specific")
    def test_count_dir_reads_files_beyond_legacy_path_limit(self):
        deep = self.root / "deep"
        created = [deep]
        os.mkdir(estate_census._io_path(deep))
        for index in range(14):
            deep = deep / (f"segment-{index:02d}-" + "x" * 16)
            os.mkdir(estate_census._io_path(deep))
            created.append(deep)
        proof = deep / "proof.txt"
        with open(estate_census._io_path(proof), "w", encoding="utf-8") as stream:
            stream.write("visible")
        try:
            self.assertGreater(len(str(proof)), 260)
            result = estate_census.count_dir(self.root / "deep")
            self.assertEqual(result["files"], 1)
            self.assertEqual(result["read_errors"], 0)
        finally:
            os.remove(estate_census._io_path(proof))
            for directory in reversed(created):
                os.rmdir(estate_census._io_path(directory))

    def test_status_reports_missing_then_present(self):
        self.assertFalse(estate_census.status(self.root)["present"])
        (self.root / "engine_state").mkdir()
        self._scan(out_path=self.root / "engine_state" / "estate_census.json")
        st = estate_census.status(self.root)
        self.assertTrue(st["present"])
        self.assertEqual(st["totals"]["items"], 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
