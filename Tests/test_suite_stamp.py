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
        with patch("Core.recomposition.suite._invoke_pytest",
                   return_value=(0, "1111 passed, 7 warnings, 41 subtests passed\n")) as run_proc:
            result = suite.run(self.t)
        command = run_proc.call_args.args[0]
        self.assertEqual(command[2:4], ["-m", "pytest"])
        self.assertIn("Tests", command)
        self.assertTrue(result["ok"])
        self.assertEqual(result["tests"], 1111)

    def test_stalled_runner_is_recorded_as_a_failed_run_not_hidden(self):
        from unittest.mock import patch
        with patch("Core.recomposition.suite._invoke_pytest",
                   return_value=(-9999, "....\n[suite] stalled: no pytest output for 5s; runner killed\n")):
            result = suite.run(self.t)
        self.assertFalse(result["ok"])
        self.assertEqual(result["returncode"], -9999)
        self.assertIn("stalled", result["tail"])

    def test_absent_stamp_is_unknown(self):
        st = suite.status(self.t)
        self.assertFalse(st["present"])
        self.assertEqual(st["status"], "UNKNOWN")

    def test_busy_suite_lock_skips_without_running_pytest(self):
        from unittest.mock import patch
        (self.t / "engine_state" / "suite_run.lock").write_text(str(os.getpid()), encoding="utf-8")
        try:
            with patch("Core.recomposition.suite._invoke_pytest",
                       side_effect=AssertionError("pytest ran")):
                out = suite.run(self.t)
            self.assertTrue(out.get("skipped"))
            self.assertEqual(out.get("stage"), "lock_busy")
            self.assertEqual(suite.running(self.t), os.getpid())
        finally:
            (self.t / "engine_state" / "suite_run.lock").unlink(missing_ok=True)

    def test_lock_of_a_dead_pid_is_cleared(self):
        lp = self.t / "engine_state" / "suite_run.lock"
        lp.write_text("999999", encoding="utf-8")
        self.assertIsNone(suite.running(self.t))
        self.assertFalse(lp.exists())

    def test_run_releases_its_lock(self):
        from unittest.mock import patch
        with patch("Core.recomposition.suite._invoke_pytest", return_value=(0, "3 passed\n")):
            suite.run(self.t)
        self.assertIsNone(suite.running(self.t))
        self.assertFalse((self.t / "engine_state" / "suite_run.lock").exists())

    def test_steward_probe_does_not_need_suite_while_it_runs(self):
        from Core.recomposition import steward
        (self.t / "engine_state" / "suite_run.lock").write_text(str(os.getpid()), encoding="utf-8")
        try:
            need, ev = steward._probe("suite", self.t)
        finally:
            (self.t / "engine_state" / "suite_run.lock").unlink(missing_ok=True)
        self.assertFalse(need)
        self.assertEqual(ev.get("suite"), "running")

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

    def test_cli_suite_run_tolerates_a_busy_lock_skip(self):
        import contextlib
        import io
        from unittest.mock import patch
        from Core.recomposition import cli
        skipped = {"kind": "test_run", "skipped": True, "stage": "lock_busy", "ok": True,
                   "tests": 7, "ts": "2026-01-01T00:00:00Z"}
        buf = io.StringIO()
        with patch("Core.recomposition.suite.run", return_value=skipped):
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["suite", "--action", "run"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertTrue(out.get("skipped"))
        self.assertEqual(out.get("stage"), "lock_busy")
        self.assertEqual(out.get("tests"), 7)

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
