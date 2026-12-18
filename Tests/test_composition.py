import unittest
from Core.autonomous_integration import AutonomousReconciliationEngine
from Core.mathematics.transfer_learning import Capability, CapabilityMorphism, TransferDirection, TransferEngine

def cap(name):
    return Capability(name=name, faculty="test", description=name,
                      input_contract="in", output_contract="out",
                      requires=(), provides=(), version="1.0")

def morph(source, target, fidelity=0.9, fn=None):
    return CapabilityMorphism(source_capability=source, target_capability=target,
                              direction=TransferDirection.FORWARD,
                              transfer_function=fn or (lambda value: value),
                              fidelity=fidelity)

def bare_engine():
    engine = object.__new__(AutonomousReconciliationEngine)
    engine.transfer_engine = TransferEngine()
    return engine

class CompositionQualification(unittest.TestCase):
    def test_directional_composition_and_fidelity(self):
        a, b, c = map(cap, ("A", "B", "C"))
        engine = bare_engine()
        engine.transfer_engine.register_morphism(morph(a, b, 0.8, lambda value: value + "B"))
        engine.transfer_engine.register_morphism(morph(b, c, 0.75, lambda value: value + "C"))
        report = engine._compose_native_paths()
        composed = engine.transfer_engine.find_best_morphism("A", "C")
        self.assertEqual(report["failures"], [])
        self.assertEqual(report["registered"], 1)
        self.assertIsNotNone(composed)
        self.assertAlmostEqual(composed.fidelity, 0.8 * 0.75)
        self.assertEqual(composed.transfer_function("A"), "ABC")

    def test_traverses_all_snapshot_edges_without_old_count_cap(self):
        capabilities = [cap(f"N{i}") for i in range(20)]
        engine = bare_engine()
        for source, target in zip(capabilities, capabilities[1:]):
            engine.transfer_engine.register_morphism(morph(source, target))
        report = engine._compose_native_paths()
        self.assertEqual(report["considered"], 18)
        self.assertEqual(report["registered"], 18)

    def test_new_edges_wait_for_next_activity_boundary(self):
        a, b, c, d = map(cap, ("A", "B", "C", "D"))
        engine = bare_engine()
        engine.transfer_engine.register_morphism(morph(a, b))
        engine.transfer_engine.register_morphism(morph(b, c))
        engine.transfer_engine.register_morphism(morph(c, d))
        first = engine._compose_native_paths()
        self.assertEqual(first["registered"], 2)
        self.assertIsNotNone(engine.transfer_engine.find_best_morphism("A", "C"))
        self.assertIsNone(engine.transfer_engine.find_best_morphism("A", "D"))
        engine._compose_native_paths()
        self.assertIsNotNone(engine.transfer_engine.find_best_morphism("A", "D"))

    def test_composition_failures_are_structured(self):
        a, b, c = map(cap, ("A", "B", "C"))
        class BrokenMorphism:
            fidelity = 0.5
            def __init__(self, source, target):
                self.source_capability = source
                self.target_capability = target
            def compose(self, other):
                raise RuntimeError("qualification failure")
        engine = bare_engine()
        engine.transfer_engine.morphisms = {
            "A": [BrokenMorphism(a, b)],
            "B": [BrokenMorphism(b, c)],
        }
        report = engine._compose_native_paths()
        self.assertEqual(report["registered"], 0)
        self.assertEqual(len(report["failures"]), 1)

if __name__ == "__main__":
    unittest.main(verbosity=2)
