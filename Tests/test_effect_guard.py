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
        fake.decide.return_value = (True, "quorum_attestation_verified",
                                    {"IDENTITY": "witness", "round_digest": "r"})
        with mock.patch.dict(sys.modules, {"engine_state": mock.Mock(protected_effect_engine=fake)}):
            facets = effect_guard.require_witness("delete.any", "plan:abc", params_digest="d")
        self.assertEqual(facets["IDENTITY"], "witness")

    def test_missing_engine_fails_closed(self):
        with mock.patch.dict(sys.modules, {"engine_state": None}):
            with self.assertRaises(effect_guard.ProtectedEffectDenied) as ctx:
                effect_guard.require_witness("delete.any", "plan:abc")
        self.assertTrue(ctx.exception.reason.startswith("enforcement_unavailable"))


if __name__ == "__main__":
    unittest.main()
