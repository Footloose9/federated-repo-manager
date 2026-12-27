"""Tests for the mandatory Core protected-effect witness guard."""
import importlib
import sys
import unittest
from unittest import mock

from Core import effect_guard


class TestEffectGuard(unittest.TestCase):
    def test_unknown_effect_is_denied(self):
        with self.assertRaises(effect_guard.ProtectedEffectDenied) as ctx:
            effect_guard.require_witness("not.a.protected.effect", "subject")
        self.assertEqual(ctx.exception.reason, "unknown_protected_effect")

    def test_engine_denial_fails_closed(self):
        fake = mock.Mock()
        fake.decide.return_value = (False, "protected_fail_closed_no_approval", {})
        with mock.patch.dict(sys.modules, {"engine_state": mock.Mock(protected_effect_engine=fake)}):
            with self.assertRaises(effect_guard.ProtectedEffectDenied) as ctx:
                effect_guard.require_witness("delete.any", "plan:abc", params_digest="d")
        self.assertEqual(ctx.exception.reason, "protected_fail_closed_no_approval")
        fake.decide.assert_called_once_with("delete.any", "plan:abc", params_digest="d")

    def test_engine_approval_returns_facets(self):
        fake = mock.Mock()
        fake.is_protected.return_value = True
        fake.decide.return_value = (True, "quorum_attestation_verified",
                                    {"IDENTITY": "witness", "round_digest": "r"})
        with mock.patch.dict(sys.modules, {"engine_state": mock.Mock(protected_effect_engine=fake)}):
            facets = effect_guard.require_witness("delete.any", "plan:abc", params_digest="d")
        self.assertEqual(facets["IDENTITY"], "witness")

    def test_engine_owned_action_is_in_the_canonical_universe(self):
        fake = mock.Mock()
        fake.is_protected.return_value = True
        fake.decide.return_value = (True, "quorum_attestation_verified",
                                    {"IDENTITY": "witness", "round_digest": "r"})
        with mock.patch.dict(sys.modules, {"engine_state": mock.Mock(protected_effect_engine=fake)}):
            effect_guard.require_witness("scm_sync_automations", "scripts/scm-sync.py", params_digest="d")
        fake.decide.assert_called_once_with("scm_sync_automations", "scripts/scm-sync.py", params_digest="d")

    def test_engine_policy_rejection_is_unknown_protected_effect(self):
        fake = mock.Mock()
        fake.is_protected.return_value = False
        with mock.patch.dict(sys.modules, {"engine_state": mock.Mock(protected_effect_engine=fake)}):
            with self.assertRaises(effect_guard.ProtectedEffectDenied) as ctx:
                effect_guard.require_witness("not.a.protected.effect", "subject")
        self.assertEqual(ctx.exception.reason, "unknown_protected_effect")
        fake.decide.assert_not_called()

    def test_real_engine_and_guard_share_the_protected_action_universe(self):
        root = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        from engine_state import protected_effect_engine as engine
        universe = engine.protected_action_universe()
        self.assertIn("delete.any", universe)
        self.assertIn("scm_sync_automations", universe)
        self.assertIn("reintegrate_pinned_brain_code_routes", universe)
        self.assertTrue(engine.is_protected("scm_sync_automations"))
        self.assertTrue(engine.is_protected("reintegrate_pinned_brain_code_routes"))

    def test_missing_engine_fails_closed(self):
        with mock.patch.dict(sys.modules, {"engine_state": None}):
            with self.assertRaises(effect_guard.ProtectedEffectDenied) as ctx:
                effect_guard.require_witness("delete.any", "plan:abc")
        self.assertTrue(ctx.exception.reason.startswith("enforcement_unavailable"))

    def test_scm_sync_blocks_before_any_git_side_effect(self):
        import importlib.util
        import os
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, "scripts", "scm-sync.py")
        spec = importlib.util.spec_from_file_location("scm_sync_script_under_test", path)
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        denied = effect_guard.ProtectedEffectDenied(
            "scm_sync_automations", "scripts/scm-sync.py", "protected_fail_closed_no_approval")
        with mock.patch.object(script, "check_human_gate", return_value=True), \
             mock.patch.object(script, "load_mirrors", return_value={}), \
             mock.patch.object(script, "load_inventory", return_value=[]), \
             mock.patch.object(script, "load_wire_map", return_value={}), \
             mock.patch.object(script, "sync_public_repos") as pub, \
             mock.patch.object(script, "sync_private_repos") as priv, \
             mock.patch("Core.effect_guard.require_witness", side_effect=denied) as guard:
            with self.assertRaises(SystemExit) as exited:
                script.main()
        self.assertEqual(exited.exception.code, 2)
        guard.assert_called_once()
        self.assertEqual(guard.call_args.args[0], "scm_sync_automations")
        pub.assert_not_called()
        priv.assert_not_called()


if __name__ == "__main__":
    unittest.main()
