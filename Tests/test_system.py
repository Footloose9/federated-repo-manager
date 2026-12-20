"""Tests for Fabrica Ultima system facade."""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import unittest
from Core.events import EventKind
from Faculties import create_librarian, create_cyclops, create_gadfly
from system import FabricaUltima, create_system


class TestSystemFacade(unittest.TestCase):
    """System facade contract tests."""

    def test_create_system(self):
        system = create_system()
        self.assertIsInstance(system, FabricaUltima)
        self.assertIsNotNone(system.bus)
        self.assertIsNotNone(system.librarian)
        self.assertIsNotNone(system.cyclops)
        self.assertIsNotNone(system.gadfly)
        self.assertIsNotNone(system.ppd)
        self.assertIsNotNone(system.bestiary)
        self.assertIsNotNone(system.executor)
        self.assertIsNotNone(system.ariadne)
        self.assertIsNotNone(system.anima)
        self.assertIsNotNone(system.treasury)
        self.assertIsNotNone(system.governor)
        self.assertIsNotNone(system.scheduler)
        self.assertIsNotNone(system.mediator)
        self.assertIsNotNone(system.registry)

    def test_set_ground_truth_reader(self):
        system = create_system()
        system.set_ground_truth_reader(lambda s: {"claim": "test"})

    def test_set_executor_writer(self):
        system = create_system()
        system.set_executor_writer(lambda t: {"success": True})

    def test_bootstrap_adds_default_rules(self):
        system = create_system()
        # Should have default governance rules
        decision = system.governor.check("execute", {"verified": False, "qualified": True})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.rule_name, "require_verification")

        decision = system.governor.check("execute", {"verified": True, "qualified": False})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.rule_name, "require_qualification")

        decision = system.governor.check("execute", {"verified": True, "qualified": True})
        self.assertTrue(decision.allowed)

    def test_full_cycle_success(self):
        system = create_system()
        system.set_ground_truth_reader(lambda s: {"claim": "test_claim", "scope": {"domain": "test"}, "claim_subject": "test", "evidence_state": "support_only", "supporting": ["ref1"], "opposing": []})

        from Core.semantics import Observation
        obs = Observation(
            subject="test_subject",
            material={
                "claim": "test_claim",
                "scope": {"domain": "test"},
                "claim_subject": "test",
                "evidence_state": "support_only",
                "supporting": ["ref1"],
                "opposing": [],
            }
        )

        result = system.full_cycle(obs, {
            "claim": "test_claim",
            "scope": {"domain": "test"},
            "claim_subject": "test",
            "evidence_state": "support_only",
            "supporting": ["ref1"],
            "opposing": [],
        })
        self.assertTrue(result["success"])
        self.assertTrue(result["verification"])
        # QualificationResult enum values are lowercase
        self.assertIn(result["qualification"], ("pass", "conditional"))

    def test_full_cycle_blocked_by_policy(self):
        system = create_system()
        system.set_ground_truth_reader(lambda s: {"claim": "test"})

        from Core.semantics import Observation
        obs = Observation(
            subject="test_subject",
            material={"claim": "test", "scope": {}, "claim_subject": "test", "evidence_state": "support_only", "supporting": [], "opposing": []}
        )

        # No verification = blocked
        result = system.full_cycle(obs, {})
        self.assertFalse(result["success"])
        self.assertEqual(result["blocked_by"], "require_verification")

    def test_get_event_history(self):
        system = create_system()
        history = system.get_event_history()
        self.assertIsInstance(history, list)

        # Filter by kind
        indexed = system.get_event_history(kind=EventKind.INDEXED)
        self.assertIsInstance(indexed, list)


if __name__ == "__main__":
    unittest.main()
