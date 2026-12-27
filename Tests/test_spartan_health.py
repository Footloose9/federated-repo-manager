"""Tests for the truthful Spartan health surface.

File presence used to make `spartan_adapter` green while the legacy launcher's target
was missing. These tests pin that the adapter key follows launcher resolvability, that
the clean CLI is reported from the recorded status probe, and that the HUD finding is
derived from the recorded post-fix probe.
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

_ENGINE = Path(__file__).resolve().parents[1] / "engine_state"
sys.path.insert(0, str(_ENGINE))

_spec = importlib.util.spec_from_file_location("spartan_health_under_test", _ENGINE / "spartan_health.py")
sh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sh)

_hud_spec = importlib.util.spec_from_file_location("estate_operating_hud_spartan_test", _ENGINE / "estate_operating_hud.py")
hud = importlib.util.module_from_spec(_hud_spec)
_hud_spec.loader.exec_module(hud)


class SpartanHealthSurfaces(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "spartan_full_adapter.py").write_text("# adapter\n", encoding="utf-8")
        self.launcher = self.root / "brain-code.cmd"
        self.target = self.root / "missing_target.py"   # deliberately not created

    def tearDown(self):
        self.tmp.cleanup()

    def _launcher(self, target: Path) -> None:
        self.launcher.write_text(f'@echo off\r\npython "{target}" %*\r\n', encoding="utf-8")

    def test_missing_launcher_target_is_not_green(self):
        self._launcher(self.target)
        h = sh.spartan_health(self.root, probe={"clean_cli_status_reprobe": {"ok": True}}, launcher=self.launcher)
        self.assertTrue(h["adapter_file_present"])
        self.assertIs(h["legacy_launcher_target_exists"], False)
        self.assertIs(h["adapter_launchable"], False)
        self.assertIs(h["clean_cli_status_ok"], True)
        self.assertEqual(h["working_entrypoint"], "clean_cli")

    def test_existing_launcher_target_is_green(self):
        self.target.write_text("print('ok')\n", encoding="utf-8")
        self._launcher(self.target)
        h = sh.spartan_health(self.root, probe={}, launcher=self.launcher)
        self.assertIs(h["adapter_launchable"], True)
        self.assertEqual(h["working_entrypoint"], "legacy_launcher")

    def test_absent_adapter_file_is_not_green_even_with_target(self):
        (self.root / "spartan_full_adapter.py").unlink()
        self.target.write_text("print('ok')\n", encoding="utf-8")
        self._launcher(self.target)
        h = sh.spartan_health(self.root, probe={}, launcher=self.launcher)
        self.assertIs(h["adapter_launchable"], False)
        self.assertIsNone(h["working_entrypoint"])

    def test_absent_launcher_reports_unknown_target(self):
        h = sh.spartan_health(self.root, probe={"clean_cli_status": {"ok": True}}, launcher=self.root / "nope.cmd")
        self.assertIs(h["legacy_launcher_present"], False)
        self.assertIsNone(h["legacy_launcher_target"])
        self.assertIsNone(h["legacy_launcher_target_exists"])
        self.assertIs(h["adapter_launchable"], False)
        self.assertEqual(h["working_entrypoint"], "clean_cli")

    def test_reprobe_supersedes_historical_clean_cli_status(self):
        p = {"clean_cli_status": {"ok": True}, "clean_cli_status_reprobe": {"ok": False}}
        self.assertIs(sh.clean_cli_status_ok(p), False)
        p = {"clean_cli_status": {"ok": False}, "clean_cli_status_reprobe": {"ok": True}}
        self.assertIs(sh.clean_cli_status_ok(p), True)

    def test_probe_defaults_to_the_estate_probe_file(self):
        probe = {"clean_cli_status_reprobe": {"ok": True}}
        (self.root / sh.PROBE_REL).parent.mkdir(parents=True, exist_ok=True)
        (self.root / sh.PROBE_REL).write_text(json.dumps(probe), encoding="utf-8")
        h = sh.spartan_health(self.root, launcher=self.launcher)
        self.assertIs(h["clean_cli_status_ok"], True)


class SpartanHealthSurfaceFinding(unittest.TestCase):
    def _sh(self, launchable=False, clean=True):
        return {"adapter_launchable": launchable, "clean_cli_status_ok": clean,
                "legacy_launcher_target_exists": False, "adapter_file_present": True}

    def test_unrecorded_surface_stays_open(self):
        f = hud.spartan_health_surface_finding({"clean_cli_status_reprobe": {"ok": True}}, self._sh())
        self.assertEqual(f["status"], "open")
        self.assertIn("clean CLI status is working", f["finding"])

    def test_recorded_truthful_surface_is_fixed(self):
        probe = {"health_surface_probe": {"ok": True, "recorded_at_utc": "2026-12-27T22:39:58Z"}}
        f = hud.spartan_health_surface_finding(probe, self._sh())
        self.assertEqual(f["status"], "fixed_and_verified")
        self.assertIn("legacy target exists=False", f["evidence"])
        self.assertIn("adapter file present=True", f["evidence"])

    def test_non_boolean_probe_ok_does_not_close_the_finding(self):
        probe = {"health_surface_probe": {"ok": "true"}}
        self.assertEqual(hud.spartan_health_surface_finding(probe, self._sh())["status"], "open")


class OrchestratorHealthWiring(unittest.TestCase):
    def test_core_health_carries_launchable_adapter_and_clean_cli_keys(self):
        import core_outward_orchestrator as orch
        original = orch._spartan_health
        orch._spartan_health = lambda estate: {
            "adapter_launchable": False, "clean_cli_status_ok": True,
            "legacy_launcher_target_exists": False, "adapter_file_present": True,
        }
        try:
            checks = orch.core_health()
        finally:
            orch._spartan_health = original
        self.assertIs(checks["spartan_adapter"], False)
        self.assertIs(checks["spartan_clean_cli"], True)
        self.assertIs(checks["spartan_legacy_launcher_target"], False)


if __name__ == "__main__":
    unittest.main()
