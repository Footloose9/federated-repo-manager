"""Archaeology walk tests: bounded resumable occurrence sweep over a root."""
import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

import _test_state  # noqa: F401  (isolates engine state base)

from Core.archaeology import cli
from Core.archaeology.ledger import Ledger
from Core.archaeology.walk import WALKER, coverage, walk


class _Tmp(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="arch_walk_")
        self.dir = Path(self._td.name)
        self.root = self.dir / "root"
        self.root.mkdir()
        (self.root / "a.txt").write_bytes(b"alpha")
        (self.root / "b.txt").write_bytes(b"beta")
        (self.root / "sub").mkdir()
        (self.root / "sub" / "c.txt").write_bytes(b"gamma")
        self.ledger = Ledger(self.dir / "ledger.db")

    def tearDown(self):
        self.ledger.close()
        self._td.cleanup()


class TestWalk(_Tmp):
    def test_complete_walk_hashes_every_file_once(self):
        res = walk(self.ledger, [str(self.root)], ts=100.0)
        self.assertEqual(res["walker"], WALKER)
        self.assertEqual(res["totals"]["roots"], 1)
        self.assertTrue(res["totals"]["all_complete"])
        r = res["roots"][0]
        self.assertEqual((r["enumerated_seen"], r["hashed"], r["new"]), (3, 3, 3))
        self.assertEqual((r["modified"], r["duplicate"]), (0, 0))
        self.assertTrue(r["complete"])
        self.assertIsNone(r["next_offset"])
        self.assertEqual(self.ledger.counts()["occurrences"], 3)
        ev = self.ledger.events(subject=r["root"], kind="walk.complete")
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["detail"]["receipt_digest"], r["receipt_digest"])

    def test_receipt_digest_is_recomputable_from_detail(self):
        import hashlib
        r = walk(self.ledger, [str(self.root)], ts=100.0)["roots"][0]
        detail = dict(r)
        digest = detail.pop("receipt_digest")
        canonical = json.dumps(detail, sort_keys=True, separators=(",", ":"))
        self.assertEqual(hashlib.sha256(canonical.encode("utf-8")).hexdigest(), digest)

    def test_resumable_slices_cover_the_root_without_duplicates(self):
        seen = []
        offset = 0
        for i in range(5):
            res = walk(self.ledger, [str(self.root)], offset=offset, max_files=1, ts=100.0 + i)
            r = res["roots"][0]
            seen.append((r["hashed"], r["new"], r["complete"], r["next_offset"]))
            if r["next_offset"] is None:
                break
            offset = r["next_offset"]
        self.assertEqual(seen, [(1, 1, False, 1), (1, 1, False, 2), (1, 1, True, None)])
        self.assertEqual(self.ledger.counts()["occurrences"], 3)
        cov = coverage(self.ledger, str(self.root))
        self.assertEqual((cov["slice_receipts"], cov["complete_receipts"]), (2, 1))
        self.assertTrue(cov["ever_complete"])
        self.assertEqual(cov["latest_kind"], "walk.complete")
        self.assertIsNone(cov["latest_next_offset"])

    def test_rewalk_is_idempotent(self):
        walk(self.ledger, [str(self.root)], ts=100.0)
        res = walk(self.ledger, [str(self.root)], ts=200.0)
        r = res["roots"][0]
        self.assertEqual((r["new"], r["duplicate"], r["modified"]), (0, 3, 0))
        self.assertEqual(self.ledger.counts()["occurrences"], 3)
        self.assertEqual(len(self.ledger.events(kind="occurrence.new")), 3)

    def test_modified_file_keeps_lineage(self):
        walk(self.ledger, [str(self.root)], ts=100.0)
        (self.root / "a.txt").write_bytes(b"alpha-2")
        res = walk(self.ledger, [str(self.root)], ts=200.0)
        r = res["roots"][0]
        self.assertEqual((r["modified"], r["new"], r["duplicate"]), (1, 1, 2))
        self.assertEqual(self.ledger.counts()["occurrences"], 4)

    def test_oversize_file_is_skipped_not_hash_failed(self):
        (self.root / "big.bin").write_bytes(b"x" * 2048)
        res = walk(self.ledger, [str(self.root)], max_file_bytes=1024, ts=100.0)
        r = res["roots"][0]
        self.assertEqual((r["skipped_big"], r["hashed"], r["complete"]), (1, 3, True))
        self.assertEqual(self.ledger.counts()["occurrences"], 3)

    def test_deadline_cut_reports_slice_not_coverage(self):
        import unittest.mock as mock
        base = time.monotonic()
        calls = {"n": 0}

        def clock():
            calls["n"] += 1
            return base if calls["n"] <= 4 else base + 10.0

        with mock.patch("time.monotonic", side_effect=clock):
            res = walk(self.ledger, [str(self.root)], budget_seconds=0.5, ts=100.0)
        r = res["roots"][0]
        self.assertFalse(r["complete"])
        self.assertTrue(r["truncated_by_deadline"])
        self.assertEqual((r["hashed"], r["enumerated_seen"], r["next_offset"]), (2, 2, 2))
        self.assertFalse(res["totals"]["all_complete"])
        self.assertEqual(len(self.ledger.events(subject=r["root"], kind="walk.slice")), 1)
        # resume from next_offset with no deadline finishes the remaining file
        res2 = walk(self.ledger, [str(self.root)], offset=r["next_offset"], ts=101.0)
        self.assertTrue(res2["roots"][0]["complete"])
        self.assertEqual(res2["roots"][0]["hashed"], 1)
        self.assertEqual(coverage(self.ledger, str(self.root))["complete_receipts"], 1)

    def test_deadline_during_offset_skip_reports_no_progress(self):
        import unittest.mock as mock
        base = time.monotonic()
        calls = {"n": 0}

        def clock():
            calls["n"] += 1
            return base if calls["n"] <= 3 else base + 10.0

        with mock.patch("time.monotonic", side_effect=clock):
            res = walk(self.ledger, [str(self.root)], offset=2, budget_seconds=0.5, ts=100.0)
        r = res["roots"][0]
        self.assertTrue(r["truncated_by_deadline"])
        self.assertFalse(r["complete"])
        self.assertEqual((r["skipped_entries"], r["enumerated_seen"], r["hashed"]), (2, 0, 0))
        self.assertEqual(r["next_offset"], 2)
        # the same offset with real time finishes the remaining files
        res2 = walk(self.ledger, [str(self.root)], offset=2, ts=101.0)
        r2 = res2["roots"][0]
        self.assertTrue(r2["complete"])
        self.assertEqual((r2["skipped_entries"], r2["hashed"]), (2, 1))

    def test_parallel_workers_match_sequential_result(self):
        res1 = walk(self.ledger, [str(self.root)], workers=1, ts=100.0)
        led2 = Ledger(self.dir / "ledger2.db")
        try:
            res2 = walk(led2, [str(self.root)], workers=4, ts=100.0)
            r1, r2 = res1["roots"][0], res2["roots"][0]
            self.assertEqual(r2["workers"], 4)
            for k in ("hashed", "new", "modified", "duplicate", "enumerated_seen",
                      "complete", "next_offset", "skipped_big", "skipped_unreadable"):
                self.assertEqual(r1[k], r2[k], k)
            self.assertEqual(self.ledger.counts()["occurrences"],
                             led2.counts()["occurrences"])
        finally:
            led2.close()

    def test_missing_root_is_reported_not_claimed(self):
        missing = str(self.dir / "nope")
        res = walk(self.ledger, [missing], ts=100.0)
        r = res["roots"][0]
        self.assertFalse(r["exists"])
        self.assertFalse(r["complete"])
        self.assertIsNone(r["next_offset"])
        self.assertEqual(len(self.ledger.events(subject=r["root"], kind="walk.missing")), 1)
        cov = coverage(self.ledger, missing)
        self.assertFalse(cov["ever_complete"])
        self.assertEqual(cov["missing_receipts"], 1)

    def test_overlapping_roots_are_refused(self):
        with self.assertRaises(ValueError):
            walk(self.ledger, [str(self.root), str(self.root / "sub")])
        with self.assertRaises(ValueError):
            walk(self.ledger, [str(self.root), str(self.root).upper()])

    def test_events_can_be_suppressed(self):
        before = self.ledger.counts()["events"]
        walk(self.ledger, [str(self.root)], emit_events=False, ts=100.0)
        walk_events = (self.ledger.events(subject=str(self.root).replace("\\", "/").rstrip("/"),
                                          kind="walk.complete", limit=100000))
        self.assertEqual(len(walk_events), 0)
        # occurrence events are still recorded; only walk receipt events were suppressed
        self.assertEqual(self.ledger.counts()["events"] - before, 3)

    def test_depth_bound_is_respected(self):
        res = walk(self.ledger, [str(self.root)], max_depth=0, ts=100.0)
        r = res["roots"][0]
        self.assertEqual((r["hashed"], r["complete"]), (2, True))
        self.assertEqual(self.ledger.counts()["occurrences"], 2)

    def test_negative_bounds_are_refused(self):
        for kw in ({"offset": -1}, {"max_files": -1}, {"budget_seconds": -0.5}):
            with self.assertRaises(ValueError):
                walk(self.ledger, [str(self.root)], **kw)


class TestWalkCli(_Tmp):
    def _run(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(argv)
        return rc, json.loads(buf.getvalue())

    def test_cli_walk_and_status_report_coverage(self):
        db = str(self.dir / "cli.db")
        rc, out = self._run(["--ledger", db, "walk", "--roots", str(self.root),
                             "--max-files", "2", "--budget-seconds", "30"])
        self.assertEqual(rc, 0)
        r = out["roots"][0]
        self.assertEqual((r["hashed"], r["complete"]), (2, False))
        self.assertEqual(r["next_offset"], 2)
        self.assertEqual(out["ledger"], db)
        rc, out2 = self._run(["--ledger", db, "walk", "--roots", str(self.root),
                              "--offset", str(r["next_offset"]), "--budget-seconds", "30"])
        self.assertEqual(rc, 0)
        self.assertTrue(out2["roots"][0]["complete"])
        rc, st = self._run(["--ledger", db, "status"])
        self.assertEqual(rc, 0)
        self.assertEqual(st["counts"]["occurrences"], 3)
        self.assertIsInstance(st["walk_coverage"], list)
        self.assertTrue(st["walk_coverage"])


if __name__ == "__main__":
    unittest.main()


from Core.archaeology.cohort import DEFAULT_EXCLUDES, iter_files


def _reference_iter_files(root, max_depth=None, excludes=DEFAULT_EXCLUDES):
    """Pre-optimisation traversal: os.walk + per-file stat; order is the contract."""
    ex = set(excludes)
    root_depth = root.rstrip("/\\").count(os.sep)
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        depth = dirpath.count(os.sep) - root_depth
        dirnames[:] = sorted(d for d in dirnames if d not in ex)
        if max_depth is not None and depth >= max_depth:
            dirnames[:] = []
        for name in sorted(filenames):
            q = os.path.join(dirpath, name)
            try:
                st = os.stat(q)
            except OSError:
                continue
            if not os.path.isfile(q):
                continue
            out.append((q, st.st_size, st.st_mtime_ns))
    return out


class TestIterFilesOrder(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="arch_iter_")
        self.dir = Path(self._td.name)
        for rel in ("z.txt", "a.txt", "b/d.txt", "b/a.txt", "b/c/e.txt",
                    "c/f.txt", "__pycache__/skip.txt", ".git/skip2.txt"):
            fp = self.dir / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_bytes(b"x" * (len(rel) + 1))

    def tearDown(self):
        self._td.cleanup()

    def test_order_and_metadata_match_reference(self):
        got = [(q, st.st_size, st.st_mtime_ns)
               for q, st in iter_files([str(self.dir)])]
        self.assertEqual(got, _reference_iter_files(str(self.dir)))
        self.assertEqual(len(got), 6)

    def test_depth_bound_matches_reference(self):
        got = [(q, st.st_size, st.st_mtime_ns)
               for q, st in iter_files([str(self.dir)], max_depth=1)]
        self.assertEqual(got, _reference_iter_files(str(self.dir), max_depth=1))

