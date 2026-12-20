"""R219 evidence-channel separation specifications.

A relaxation-derived fidelity is a hypothesis, never a measurement. Only a
proven (executed) morph may rank above a measured morph, earn treasure credit,
or supply the persisted Excelsior score.
"""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import unittest
from Core.autonomous_integration import AutonomousReconciliationEngine, ReconciliationResult
from Core.mathematics.transfer_learning import (
    Capability, CapabilityMorphism, TransferDirection, TransferEngine,
)


def cap(name):
    return Capability(name=name, faculty="test", description=name,
                      input_contract="in", output_contract="out",
                      requires=(), provides=(), version="1.0")


def morph(source, target, fidelity, metadata=None):
    return CapabilityMorphism(source_capability=source, target_capability=target,
                              direction=TransferDirection.FORWARD,
                              transfer_function=lambda value: value,
                              fidelity=fidelity, metadata=metadata or {})


class EvidenceChannelSpecs(unittest.TestCase):
    def test_find_best_prefers_measured_over_relaxed_hypothesis(self):
        a, b = cap("A"), cap("B")
        engine = TransferEngine()
        engine.register_morphism(morph(a, b, 0.95,
            {"proven": False, "provenance": "excelsior_relaxation"}))
        engine.register_morphism(morph(a, b, 0.60, {"proven": True}))
        best = engine.find_best_morphism("A", "B")
        self.assertIsNotNone(best)
        self.assertTrue(best.proven)
        self.assertAlmostEqual(best.fidelity, 0.60)

    def test_measured_fidelity_excludes_hypotheses(self):
        a, b = cap("A"), cap("B")
        engine = object.__new__(AutonomousReconciliationEngine)
        engine.transfer_engine = TransferEngine()
        engine.transfer_engine.register_morphism(morph(a, b, 0.90,
            {"proven": False, "provenance": "excelsior_relaxation"}))
        engine.transfer_engine.register_morphism(morph(a, b, 0.50, {"proven": True}))
        self.assertAlmostEqual(engine._measured_fidelity(), 0.50)

    def test_result_separates_hypothesis_from_evidence(self):
        r = ReconciliationResult(cycle=1)
        self.assertTrue(hasattr(r, "excelsior_hypothesis_fidelity"))
        self.assertIsNone(r.excelsior_hypothesis_fidelity)

    def test_composed_path_never_outranks_measured_morphism(self):
        a, b, c = cap("A"), cap("B"), cap("C")
        engine = object.__new__(AutonomousReconciliationEngine)
        engine.transfer_engine = TransferEngine()
        engine.transfer_engine.register_morphism(morph(a, b, 0.9))
        engine.transfer_engine.register_morphism(morph(b, c, 0.9))
        engine._compose_native_paths()
        composed = engine.transfer_engine.find_best_morphism("A", "C")
        self.assertIsNotNone(composed)
        self.assertFalse(composed.proven)
        measured = morph(a, c, 0.40, {"proven": True})
        engine.transfer_engine.register_morphism(measured)
        self.assertTrue(engine.transfer_engine.find_best_morphism("A", "C").proven)

    def test_real_cycle_persists_measured_evidence_not_relaxation(self):
        import tempfile, os
        from unittest import mock
        import Core.autonomous_integration as ai

        class IsolatedPersistence:
            consolidation_active = False
            def __init__(self):
                base = tempfile.mkdtemp()
                self.state_dir = base
                self.meta_learner_path = os.path.join(base, "meta.json")
            def load_engine_state(self, engine):
                return False
            def save_engine_state(self, engine):
                return True
            def save_cycle_checkpoint(self, *a, **k):
                return True

        with mock.patch.object(ai, "PersistenceManager", IsolatedPersistence):
            engine = AutonomousReconciliationEngine(
                estate_roots=[os.path.join(tempfile.mkdtemp(), "estate")])
            result = engine.run_cycle()
        if result.excelsior_hypothesis_fidelity is not None:
            self.assertAlmostEqual(result.excelsior_hypothesis_fidelity, 0.99)
        self.assertAlmostEqual(result.excelsior_fidelity, result.evidence["fidelity"])
        self.assertAlmostEqual(result.excelsior_fidelity, engine.excelsior_observed_fidelity)
        self.assertNotAlmostEqual(result.excelsior_fidelity, 0.99)
        for t in result.evidence.get("treasures", []):
            self.assertNotIn("excelsior", t.get("reason", ""))
        self.assertEqual(result.evidence.get("fidelity"), result.excelsior_fidelity)


if __name__ == "__main__":
    unittest.main(verbosity=2)
