"""Tests for the operating HUD's Spartan clean-CLI finding.

The HUD used to print a fixed "open" finding for SPARTAN-CLEAN-STATUS-FAILS after the
underlying AttributeError was fixed. These tests pin that the finding is derived from the
recorded probe (newest re-probe wins) so the reported status cannot outlive the evidence.
"""
import importlib.util
import unittest
from pathlib import Path

_HUD_PATH = Path(__file__).resolve().parents[1] / "engine_state" / "estate_operating_hud.py"
_spec = importlib.util.spec_from_file_location("estate_operating_hud_under_test", _HUD_PATH)
hud = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hud)


def _probe(status=None, reprobe=None):
    probe = {"clean_cli_status": status or {"ok": False, "error_class": "AttributeError",
                                            "error": "'AutonomousReconciliationEngine' object has no attribute 'meta_learner'"}}
    if reprobe is not None:
        probe["clean_cli_status_reprobe"] = reprobe
    return probe


class SpartanCleanStatusFinding(unittest.TestCase):
    def test_reprobe_supersedes_the_historical_failure(self):
        p = _probe(reprobe={"ok": True, "exit_code": 0, "seconds": 15.3})
        latest = hud.latest_spartan_status_probe(p)
        self.assertIs(latest.get("ok"), True)
        self.assertEqual(latest.get("exit_code"), 0)

    def test_historical_record_survives_without_a_reprobe(self):
        p = _probe()
        latest = hud.latest_spartan_status_probe(p)
        self.assertIs(latest.get("ok"), False)

    def test_ok_probe_marks_the_finding_fixed_and_verified(self):
        f = hud.spartan_clean_status_finding(_probe(reprobe={"ok": True, "exit_code": 0, "seconds": 15.3}))
        self.assertEqual(f["status"], "fixed_and_verified")
        self.assertIn("exits 0", f["finding"])
        self.assertNotIn("fails", f["finding"])

    def test_failed_probe_keeps_the_finding_open_with_the_error(self):
        f = hud.spartan_clean_status_finding(_probe())
        self.assertEqual(f["status"], "open")
        self.assertIn("meta_learner", f["finding"])

    def test_a_truthy_non_bool_ok_is_not_treated_as_success(self):
        f = hud.spartan_clean_status_finding(_probe(reprobe={"ok": "yes", "exit_code": 0}))
        self.assertEqual(f["status"], "open")


if __name__ == "__main__":
    unittest.main()
