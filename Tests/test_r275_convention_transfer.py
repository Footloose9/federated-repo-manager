"""R275: first task-grounded accepted transfer (declared `term` op).

The independent acceptance gate (R237/R239) rightly rejects template wrappers,
so the measured channel held zero proven morphisms. This adds one bounded
convention transfer — concept_model -> lexicon via the lexicon's own
canonical-term normalizer — plus the declarative `term` op that makes it
durable across restarts. The seed claims no fidelity: only the gate's
acceptance check on task evidence can mark it proven.
"""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Core import autonomous_integration as ai
from Core.events import Capability
from Core.mathematics.transfer_spec import VALID_OPS, compile_spec, op_bundle
from Core.mathematics.transfer_learning import (
    CapabilityMorphism, TransferDirection, TransferEngine,
)


def _cap(name):
    return Capability(name=name, faculty="test", description=name,
                      input_contract="core.input", output_contract="core.output",
                      requires=(), provides=(), version="1.0")


def _tasks():
    p = ROOT / "Core" / "events.py"
    out = []
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if 24 <= len(line) <= 120 and "token" not in line.lower():
            out.append({"task_id": f"repo:events:{len(out)}", "input": line[:120]})
        if len(out) >= 5:
            break
    return out


class TermOpSpecs(unittest.TestCase):
    def test_term_op_roundtrips_and_matches_lexicon_normalizer(self):
        from Core.recomposition.lexicon import normalize_term
        self.assertIn("term", VALID_OPS)
        fn, spec = op_bundle("term")
        restored = compile_spec(json.loads(json.dumps(spec)))
        self.assertIsNotNone(restored)
        for sample in ("Additive R027 successor", " mixed_case-term ", "UPPER_TERM"):
            self.assertEqual(fn(sample), normalize_term(sample))
            self.assertEqual(restored(sample), fn(sample))

    def test_term_op_is_a_real_transform_not_a_wrapper(self):
        fn, _ = op_bundle("term")
        self.assertNotEqual(fn("concept model term"), "concept model term")


class ConventionTransferGate(unittest.TestCase):
    def _seeded_engine(self):
        te = TransferEngine()
        for cap in (_cap("concept_model"), _cap("lexicon")):
            te.register_capability(cap)
        engine = object.__new__(ai.AutonomousReconciliationEngine)
        engine.transfer_engine = te
        return engine

    def test_seed_registers_one_unproven_morphism_and_never_duplicates(self):
        engine = self._seeded_engine()
        engine._ensure_convention_transfer()
        engine._ensure_convention_transfer()
        morphs = engine.transfer_engine.find_morphisms("concept_model", "lexicon")
        self.assertEqual(len(morphs), 1)
        m = morphs[0]
        self.assertFalse(m.proven)
        self.assertEqual(m.metadata.get("provenance"), "convention-transfer-seed")
        self.assertEqual(m.metadata.get("transfer_spec"),
                         {"scheme": "fu-transfer-spec-v1", "kind": "op", "op": "term"})

    def test_seed_needs_both_capabilities(self):
        te = TransferEngine()
        te.register_capability(_cap("concept_model"))
        engine = object.__new__(ai.AutonomousReconciliationEngine)
        engine.transfer_engine = te
        engine._ensure_convention_transfer()
        self.assertEqual(engine.transfer_engine.morphisms, {})

    def test_seed_does_not_override_a_decided_pair(self):
        engine = self._seeded_engine()
        engine._ensure_convention_transfer()
        first = engine.transfer_engine.find_morphisms("concept_model", "lexicon")[0]
        rejected = CapabilityMorphism(
            source_capability=first.source_capability,
            target_capability=first.target_capability,
            direction=TransferDirection.FORWARD,
            transfer_function=first.transfer_function,
            fidelity=first.fidelity,
            metadata={**first.metadata, "acceptance_state": "rejected"})
        te = TransferEngine()
        te.register_capability(rejected.source_capability)
        te.register_capability(rejected.target_capability)
        te.register_morphism(rejected)
        engine.transfer_engine = te
        engine._ensure_convention_transfer()
        self.assertEqual(len(te.find_morphisms("concept_model", "lexicon")), 1)

    def test_independent_gate_accepts_the_convention_transfer(self):
        engine = self._seeded_engine()
        engine._ensure_convention_transfer()
        m = engine.transfer_engine.find_morphisms("concept_model", "lexicon")[0]
        ok, fid, meta = ai.independent_acceptance_check(m, cycle=1,
                                                        task_evidence=_tasks())
        self.assertTrue(ok, meta)
        self.assertGreaterEqual(fid, 0.55)
        self.assertEqual(meta["acceptance_reason"], "accepted")


class CompositionDoesNotInheritAcceptance(unittest.TestCase):
    def test_composite_drops_parent_acceptance_metadata(self):
        a, b, c = _cap("A"), _cap("B"), _cap("C")
        fn, spec = op_bundle("term")
        accepted = CapabilityMorphism(
            source_capability=a, target_capability=b,
            direction=TransferDirection.FORWARD, transfer_function=fn,
            fidelity=1.0,
            metadata={"proven": True, "acceptance_state": "accepted",
                      "accepted": True, "acceptance_reason": "accepted",
                      "transfer_spec": spec,
                      "accepted_task_evidence": [{"task_id": "t", "input": "x"}],
                      "provenance": "independent-acceptance"})
        tail = CapabilityMorphism(
            source_capability=b, target_capability=c,
            direction=TransferDirection.FORWARD,
            transfer_function=lambda value: value, fidelity=0.5)
        composed = accepted.compose(tail)
        self.assertFalse(composed.proven)
        self.assertNotIn("acceptance_state", composed.metadata)
        self.assertNotIn("transfer_spec", composed.metadata)
        self.assertNotIn("accepted_task_evidence", composed.metadata)
        self.assertEqual(composed.metadata.get("composed_from"), ["A", "C"])


class ConventionTransferCycle(unittest.TestCase):
    def test_cycle_accepts_the_convention_transfer_and_measures_it(self):
        engine = ai.AutonomousReconciliationEngine(estate_roots=[str(ROOT / "Core")])
        result = engine.run_autonomous(max_cycles=1)[0]
        morphs = engine.transfer_engine.find_morphisms("concept_model", "lexicon")
        self.assertTrue(any(m.proven for m in morphs),
                        "convention transfer was not accepted by the cycle")
        self.assertGreater(result.excelsior_fidelity, 0.0)
        self.assertGreaterEqual(result.evidence.get("measured_morphisms", 0), 1)
        self.assertEqual(result.excelsior_fidelity,
                         round(engine._measured_fidelity(), 10))


if __name__ == "__main__":
    unittest.main(verbosity=2)
