import _test_state  # noqa: F401
import json
import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Core.autonomous_integration import AutonomousReconciliationEngine
from Core.mathematics.deep_cross_transfer import FabricaUltimaSynthesizer
from Core.mathematics.transfer_learning import (
    Capability, CapabilityMorphism, TransferDirection, TransferEngine, TransferRegistry)
from Core.persistence_manager import PersistenceManager


def cap(name):
    return Capability(name=name, faculty="test", description=name,
                      input_contract="in", output_contract="out",
                      requires=(), provides=(name,), version="1.0")


def morph(src, tgt, metadata=None, fidelity=0.8):
    return CapabilityMorphism(source_capability=src, target_capability=tgt,
                              direction=TransferDirection.FORWARD,
                              transfer_function=lambda x: x,
                              fidelity=fidelity, metadata=metadata or {})


def synthesizer(te):
    registry = TransferRegistry(te)
    meta = types.SimpleNamespace(transfer_engine=te)
    faculty = types.SimpleNamespace(capability=None, sub_faculties=[])
    return FabricaUltimaSynthesizer(faculty, registry, meta)


class BoundedHypothesisBirth(unittest.TestCase):
    def test_no_proven_parent_births_no_capability_or_morphism(self):
        te = TransferEngine()
        a, b = cap("A"), cap("B")
        te.register_capability(a); te.register_capability(b)
        s = synthesizer(te)
        self.assertIsNone(s.synthesize_cross_faculty_capability(["A", "B"], suffix="_c1"))
        self.assertEqual(sum(len(v) for v in te.morphisms.values()), 0)
        self.assertNotIn("A_B_synthesis_c1", te.capability_index)

    def test_proven_parent_births_one_morphism_and_is_idempotent(self):
        te = TransferEngine()
        p, a, b = cap("P"), cap("A"), cap("B")
        for c in (p, a, b): te.register_capability(c)
        te.register_morphism(morph(p, a, {"proven": True}, 0.8))
        s = synthesizer(te)
        made = s.synthesize_cross_faculty_capability(["A", "B"], suffix="_c1")
        self.assertIsNotNone(made)
        self.assertEqual(made.name, "A_B_synthesis_c1")
        self.assertEqual(sum(len(v) for v in te.morphisms.values()), 2)
        again = s.synthesize_cross_faculty_capability(["A", "B"], suffix="_c1")
        self.assertIsNone(again)
        self.assertEqual(sum(len(v) for v in te.morphisms.values()), 2)

    def test_cycle_cap_is_explicit(self):
        self.assertTrue(hasattr(AutonomousReconciliationEngine, "MAX_SYNTHESIS_PER_CYCLE"))
        self.assertGreater(AutonomousReconciliationEngine.MAX_SYNTHESIS_PER_CYCLE, 0)
        self.assertLessEqual(AutonomousReconciliationEngine.MAX_SYNTHESIS_PER_CYCLE, 100)


class RejectedHypothesisPruning(unittest.TestCase):
    def test_prune_rejected_over_cap_archives_and_keeps_accepted(self):
        base = tempfile.mkdtemp()
        pm = PersistenceManager(base)
        te = TransferEngine()
        a, b = cap("A"), cap("B")
        rej = lambda i: morph(a, b, {"acceptance_state": "rejected", "proven": False,
                                     "provenance": "synthetic-identity", "i": i})
        acc = morph(a, b, {"acceptance_state": "accepted", "proven": True,
                           "provenance": "independent-acceptance"})
        te.morphisms = {"A": [rej(1), acc, rej(2)]}
        engine = types.SimpleNamespace(transfer_engine=te, _meta_learner=None)
        removed, kept = pm._prune_rejected_hypotheses(engine, keep=1)
        self.assertEqual(removed, 1)
        self.assertEqual(kept, 1)
        left = te.morphisms.get("A", [])
        self.assertEqual(len(left), 2)
        self.assertTrue(any(m.proven for m in left))
        with open(pm.archive_path) as f:
            lines = [json.loads(line) for line in f if line.strip()]
        self.assertEqual(sum(1 for line in lines if "morphism" in line), 1)

    def test_prune_noop_under_cap(self):
        pm = PersistenceManager(tempfile.mkdtemp())
        te = TransferEngine()
        te.morphisms = {"A": [morph(cap("A"), cap("B"), {"acceptance_state": "rejected",
                                                          "proven": False})]}
        engine = types.SimpleNamespace(transfer_engine=te, _meta_learner=None)
        removed, kept = pm._prune_rejected_hypotheses(engine, keep=5)
        self.assertEqual((removed, kept), (0, 1))
        self.assertEqual(len(te.morphisms["A"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
