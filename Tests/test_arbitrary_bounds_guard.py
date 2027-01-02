"""Standing detector for the arbitrary-bounds monster class (G6.5 doctrine, 2026-12-20).

See Core/arbitrary_bounds.py for the scanner (call_timeout | timeout_default |
timeout_constant) and ARBITRARY_BOUNDS_REGISTRY.json for the registered exceptions.
A new arbitrary bound (literal `timeout=` on any call, a *timeout*/*deadline* numeric
default, or a *TIMEOUT*/*DEADLINE* constant) fails this test, which fails the suite —
the closure gate steward/godmode read. The same scan backs the godmode adaptive
criterion `arbitrary_bounds_slain`.
"""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from Core import arbitrary_bounds as ab  # noqa: E402


class ArbitraryBoundsGuard(unittest.TestCase):
    def setUp(self):
        self.rep = ab.evaluate(REPO)

    def test_no_unregistered_literal_timeouts_defaults_or_constants(self):
        self.assertEqual(self.rep["unregistered"], [],
                         "unregistered arbitrary bound(s) — replace with Core.stream_run.run_stream("
                         "idle_timeout=...) / timeout=None, or register in "
                         "ARBITRARY_BOUNDS_REGISTRY.json with a class + reason:\n"
                         + "\n".join(self.rep["unregistered"]))

    def test_registry_has_no_stale_entries(self):
        self.assertEqual(self.rep["stale"], [],
                         f"registry entries no longer present in source: {self.rep['stale']}")

    def test_registry_entries_have_class_and_reason_and_no_open_debt(self):
        self.assertEqual(self.rep["bad_reason"], 0)
        self.assertEqual(self.rep["open_debt"], 0)
        self.assertTrue(self.rep["sites"] > 0)

    def test_evaluate_is_ok(self):
        self.assertTrue(self.rep["ok"], self.rep)

    def test_long_running_git_intake_and_suite_use_progress_not_wall_clock(self):
        intake = open(os.path.join(REPO, "Core", "recomposition", "github_intake.py"),
                      encoding="utf-8").read()
        self.assertIn("def _git_stream", intake)
        self.assertIn("idle_timeout", intake)
        self.assertNotIn('ls-tree", "-r", "-l", "--full-tree", "HEAD", timeout=', intake)
        self.assertNotIn("timeout=1800", intake)
        suite = open(os.path.join(REPO, "Core", "recomposition", "suite.py"),
                     encoding="utf-8").read()
        self.assertIn("def _invoke_pytest", suite)
        self.assertIn("idle_timeout", suite)
        self.assertNotIn('errors="replace", env=env, timeout=timeout,', suite)
        self.assertIn("def run_stream", open(os.path.join(REPO, "Core", "stream_run.py"),
                                             encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
