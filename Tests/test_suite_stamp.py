"""Tests for the recorded test-run stamp (no suite is launched here)."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from Core.recomposition import suite


class TestSuiteStamp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        (self.t / "Tests").mkdir()
        (self.t / "Tests" / "test_x.py").write_text("x = 1\n", encoding="utf-8")
        (self.t / "engine_state").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def _stamp(self, epoch, ok=True, started=None):
        doc = {"kind": "test_run", "epoch": epoch, "ok": ok, "tests": 3,
               "returncode": 0 if ok else 1, "ts": "2026-01-01T00:00:00Z"}
        if started is not None:
            doc["started_epoch"] = started
        (self.t / "engine_state" / "test_run.json").write_text(json.dumps(doc), encoding="utf-8")

    def test_run_uses_pytest_for_the_full_tests_tree(self):
        from unittest.mock import patch
        proc = type("Completed", (), {
            "returncode": 0,
            "stdout": "1111 passed, 7 warnings, 41 subtests passed\n",
            "stderr": "",
        })()
        with patch("Core.recomposition.suite.subprocess.run", return_value=proc) as run_proc:
            result = suite.run(self.t)
        command = run_proc.call_args.args[0]
        self.assertEqual(command[2:4], ["-m", "pytest"])
        self.assertIn("Tests", command)
        self.assertTrue(result["ok"])
        self.assertEqual(result["tests"], 1111)

    def test_absent_stamp_is_unknown(self):
        st = suite.status(self.t)
        self.assertFalse(st["present"])
        self.assertEqual(st["status"], "UNKNOWN")

    def test_fresh_green_stamp_passes(self):
        self._stamp(time.time() + 1.0, ok=True)
        st = suite.status(self.t)
        self.assertEqual(st["status"], "PASS")
        self.assertTrue(st["fresh"])

    def test_stamp_older_than_source_is_stale(self):
        self._stamp(time.time() - 1000.0, ok=True)
        st = suite.status(self.t)
        self.assertFalse(st["fresh"])
        self.assertEqual(st["status"], "UNKNOWN")

    def test_fresh_red_stamp_fails(self):
        self._stamp(time.time() + 1.0, ok=False)
        self.assertEqual(suite.status(self.t)["status"], "FAIL")

    def test_source_touched_while_run_in_flight_is_stale(self):
        now = time.time()
        src = self.t / "Tests" / "test_x.py"
        os.utime(src, (now, now))
        # discovered before the edit (started), finished after it: never exercised
        self._stamp(now + 50.0, ok=True, started=now - 50.0)
        st = suite.status(self.t)
        self.assertFalse(st["fresh"])
        self.assertEqual(st["status"], "UNKNOWN")

    def test_stamp_started_after_source_is_fresh(self):
        now = time.time()
        src = self.t / "Tests" / "test_x.py"
        os.utime(src, (now - 100.0, now - 100.0))
        self._stamp(now + 10.0, ok=True, started=now)
        st = suite.status(self.t)
        self.assertTrue(st["fresh"])
        self.assertEqual(st["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
