"""Native-path composition: bounded rotating sweep + indexed inbound lookup.

Covers the G6.3 core fixes:
- _compose_native_paths walks the pair space from a persisted cursor with a
  fixed pair budget (no full-space explosion per cycle),
- repeated bounded sweeps cover the space and stop re-registering duplicates,
- TransferEngine.find_morphisms_to uses the reverse index and stays honest
  after in-place proven flips and direct morphisms mutations,
- the composition cursor round-trips through PersistenceManager.
"""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import json
import os
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Core.autonomous_integration import AutonomousReconciliationEngine
from Core.mathematics.transfer_learning import (
    Capability, CapabilityMorphism, TransferDirection, TransferEngine)


def cap(name):
    return Capability(name=name, faculty="test", description=name,
                      input_contract="in", output_contract="out",
                      requires=(), provides=(), version="1.0")


def morph(source, target, fidelity=0.9):
    return CapabilityMorphism(source_capability=source, target_capability=target,
                              direction=TransferDirection.FORWARD,
                              transfer_function=lambda value: value,
                              fidelity=fidelity)


def chain_engine(n_nodes=20, budget=None):
    """bare engine with an n-node chain: n-1 morphisms, n-2 composable pairs."""
    engine = object.__new__(AutonomousReconciliationEngine)
    engine.transfer_engine = TransferEngine()
    caps = [cap(f"N{i}") for i in range(n_nodes)]
    for source, target in zip(caps, caps[1:]):
        engine.transfer_engine.register_morphism(morph(source, target))
    if budget is not None:
        engine.NATIVE_PATH_PAIR_BUDGET = budget
    return engine


class NativePathSweep(unittest.TestCase):
    def test_budget_bounds_considered_and_cursor_advances(self):
        engine = chain_engine(20, budget=4)
        report = engine._compose_native_paths()
        self.assertEqual(report["considered"], 4)
        self.assertEqual(engine._composition_sweep_offset, 4)

    def test_revisited_pairs_do_not_reregister_duplicates(self):
        # Island A->B->C: exactly one composable pair, no derived pairs beyond it.
        engine = object.__new__(AutonomousReconciliationEngine)
        engine.transfer_engine = TransferEngine()
        a, b, c = cap("A"), cap("B"), cap("C")
        engine.transfer_engine.register_morphism(morph(a, b, 0.9))
        engine.transfer_engine.register_morphism(morph(b, c, 0.9))
        first = engine._compose_native_paths()
        self.assertEqual(first["registered"], 1)
        second = engine._compose_native_paths()
        self.assertEqual(second["considered"], 1)
        self.assertEqual(second["registered"], 0)   # identical composite not re-registered
        self.assertEqual(second["skipped"], 1)

    def test_bounded_sweeps_converge_to_transitive_closure(self):
        engine = chain_engine(5, budget=2)
        for _ in range(60):
            engine._compose_native_paths()
        # reachability across the whole chain was rediscovered under the budget
        for src, tgt in (("N0", "N2"), ("N0", "N3"), ("N0", "N4"), ("N1", "N4")):
            self.assertIsNotNone(engine.transfer_engine.find_best_morphism(src, tgt))
        # closure reached: a further bounded sweep registers nothing new
        report = engine._compose_native_paths()
        self.assertEqual(report["registered"], 0)


class ReverseIndex(unittest.TestCase):
    def test_find_morphisms_to_returns_inbound(self):
        a, b, c = cap("A"), cap("B"), cap("C")
        te = TransferEngine()
        m1 = morph(a, b, 0.8)
        m2 = morph(c, b, 0.6)
        m3 = morph(b, c, 0.7)
        for m in (m1, m2, m3):
            te.register_morphism(m)
        self.assertEqual({m.source_capability.name for m in te.find_morphisms_to("B")}, {"A", "C"})
        self.assertEqual([m.source_capability.name for m in te.find_morphisms_to("C")], ["B"])
        self.assertEqual(te.find_morphisms_to("NOPE"), [])
        self.assertEqual(te.find_morphisms_to("B", proven_only=True), [])

    def test_proven_flip_after_index_build_is_seen(self):
        a, b = cap("A"), cap("B")
        te = TransferEngine()
        m = morph(a, b, 0.5)
        te.register_morphism(m)
        self.assertEqual(te.find_morphisms_to("B", proven_only=True), [])  # index built here
        m.metadata["proven"] = True  # in-place, like the exercise step
        self.assertEqual(len(te.find_morphisms_to("B", proven_only=True)), 1)

    def test_invalidate_after_direct_mutation(self):
        a, b, c = cap("A"), cap("B"), cap("C")
        te = TransferEngine()
        te.register_morphism(morph(a, b))
        self.assertEqual(te.find_morphisms_to("C"), [])
        te.morphisms = {"B": [morph(b, c)]}  # direct replacement
        te.invalidate_target_index()
        self.assertEqual(len(te.find_morphisms_to("C")), 1)
        self.assertEqual(te.find_morphisms_to("B"), [])


class CompositionCursorPersistence(unittest.TestCase):
    class _StubEngine:
        def __init__(self):
            self.cycle_count = 9
            self._assimilation_roots = []
            self._assimilation_sweep_offset = 0
            self._composition_sweep_offset = 42
            self._god_mode = None
            self.transfer_engine = object()

    def test_composition_cursor_roundtrip(self):
        from Core.persistence_manager import PersistenceManager
        with tempfile.TemporaryDirectory() as tmp:
            pm = PersistenceManager(base_path=tmp)
            pm.save_engine_state(self._StubEngine(), allow_heavy=False)
            cp = os.path.join(tmp, "engine_state", "composition_cursor.json")
            self.assertTrue(os.path.exists(cp))
            self.assertEqual(json.load(open(cp))["sweep_offset"], 42)
            fresh = self._StubEngine()
            fresh._composition_sweep_offset = 0
            PersistenceManager(base_path=tmp).load_engine_state(fresh)
            self.assertEqual(fresh._composition_sweep_offset, 42)


if __name__ == "__main__":
    unittest.main(verbosity=2)
