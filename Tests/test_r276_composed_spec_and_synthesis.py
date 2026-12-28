"""R276: composed transfer specs, and synthesis finally seeing proven parents.

Two gaps closed:
  * A composed morphism had no declarative spec even when both parents had
    one, so a proven composite was demoted on rehydration. `chain_specs()`
    builds the ordered chain spec that `compile_spec()` can rebuild.
  * The exercise step replaced morphism objects in place without dropping the
    reverse target index, so `find_morphisms_to(..., proven_only=True)` saw
    the old unproven objects and synthesis (which needs a proven inbound
    parent) could never fire. Invalidate the index after exercise.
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
from Core.mathematics.transfer_spec import (
    MAX_CHAIN_STEPS, chain_specs, compile_spec, op_bundle, template_bundle,
)
from Core.mathematics.transfer_learning import (
    CapabilityMorphism, TransferDirection,
)


def _cap(name):
    return Capability(name=name, faculty="test", description=name,
                      input_contract="core.input", output_contract="core.output",
                      requires=(), provides=(), version="1.0")


class ChainSpecRoundTrip(unittest.TestCase):
    def test_chain_spec_compiles_to_composed_function(self):
        a_fn, a_spec = op_bundle("term")
        b_fn, b_spec = template_bundle("wrap(", ")")
        chain = chain_specs(a_spec, b_spec)
        self.assertIsNotNone(chain)
        compiled = compile_spec(json.loads(json.dumps(chain)))
        self.assertIsNotNone(compiled)
        for probe in ("Additive R027 successor", " mixed_case-term ", "...", ""):
            self.assertEqual(compiled(probe), b_fn(a_fn(probe)))

    def test_chain_spec_needs_both_sides_valid(self):
        upper = op_bundle("upper")[1]
        self.assertIsNone(chain_specs(None, upper))
        self.assertIsNone(chain_specs(upper, None))
        self.assertIsNone(chain_specs(upper, {"scheme": "nope"}))
        self.assertIsNone(chain_specs(upper, {"scheme": "fu-transfer-spec-v1", "kind": "eval"}))

    def test_chain_steps_are_flattened_and_bounded(self):
        upper = op_bundle("upper")[1]
        two = chain_specs(upper, upper)
        three = chain_specs(two, upper)
        self.assertEqual(three["kind"], "chain")
        self.assertEqual(len(three["steps"]), 3)
        # 16 leaves fit; a 17th is refused rather than silently truncated.
        chain = upper
        for _ in range(MAX_CHAIN_STEPS - 1):
            chain = chain_specs(chain, upper)
        self.assertEqual(len(chain["steps"]), MAX_CHAIN_STEPS)
        self.assertIsNone(chain_specs(chain, upper))

    def test_compile_rejects_malformed_chain(self):
        for bad in (
            {"scheme": "fu-transfer-spec-v1", "kind": "chain"},
            {"scheme": "fu-transfer-spec-v1", "kind": "chain", "steps": []},
            {"scheme": "fu-transfer-spec-v1", "kind": "chain", "steps": "x"},
            {"scheme": "fu-transfer-spec-v1", "kind": "chain",
             "steps": [{"scheme": "fu-transfer-spec-v1", "kind": "eval"}]},
            {"scheme": "fu-transfer-spec-v1", "kind": "chain",
             "steps": [{"scheme": "fu-transfer-spec-v1", "kind": "op", "op": "upper"}] * (MAX_CHAIN_STEPS + 1)},
        ):
            self.assertIsNone(compile_spec(bad), bad)


class ComposeDerivesChainSpec(unittest.TestCase):
    def test_compose_chains_specs_of_both_parents(self):
        a, b, c = _cap("A"), _cap("B"), _cap("C")
        fn1, spec1 = op_bundle("term")
        fn2, spec2 = op_bundle("upper")
        m1 = CapabilityMorphism(source_capability=a, target_capability=b,
                                direction=TransferDirection.FORWARD,
                                transfer_function=fn1, fidelity=1.0,
                                metadata={"proven": True, "transfer_spec": spec1})
        m2 = CapabilityMorphism(source_capability=b, target_capability=c,
                                direction=TransferDirection.FORWARD,
                                transfer_function=fn2, fidelity=0.9,
                                metadata={"proven": True, "transfer_spec": spec2})
        composed = m1.compose(m2)
        compiled = compile_spec(composed.metadata.get("transfer_spec"))
        self.assertIsNotNone(compiled)
        for probe in ("Additive R027", "mixed_case-term", ""):
            self.assertEqual(compiled(probe), composed.transfer_function(probe))

    def test_compose_with_unspecd_parent_has_no_spec(self):
        a, b, c = _cap("A"), _cap("B"), _cap("C")
        fn, spec = op_bundle("term")
        specd = CapabilityMorphism(source_capability=a, target_capability=b,
                                   direction=TransferDirection.FORWARD,
                                   transfer_function=fn, fidelity=1.0,
                                   metadata={"proven": True, "transfer_spec": spec})
        bare = CapabilityMorphism(source_capability=b, target_capability=c,
                                  direction=TransferDirection.FORWARD,
                                  transfer_function=lambda value: value, fidelity=0.5)
        composed = specd.compose(bare)
        self.assertNotIn("transfer_spec", composed.metadata)
        self.assertFalse(composed.proven)


class ChainSpecRehydration(unittest.TestCase):
    def test_chain_spec_rehydrates_to_the_same_function(self):
        from Core.persistence_manager import _rehydrate_morphism
        fn, spec = op_bundle("term")
        _, tpl = template_bundle("wrap(", ")")
        chain = chain_specs(spec, tpl)
        md = {"transfer_spec": chain, "acceptance_state": "accepted", "proven": True}
        m = _rehydrate_morphism(CapabilityMorphism, TransferDirection,
                                _cap("A"), _cap("C"), "forward", 1.0, md,
                                lambda value: value)
        self.assertEqual(m.metadata.get("rehydration_status"), "rehydrated")
        self.assertEqual(m.transfer_function("Additive R027"),
                         "wrap(" + fn("Additive R027") + ")")


class ExerciseRefreshesReverseIndex(unittest.TestCase):
    def test_accepted_morphisms_are_visible_to_proven_inbound_lookup(self):
        engine = ai.AutonomousReconciliationEngine(estate_roots=[str(ROOT / "Core")])
        engine.run_autonomous(max_cycles=1)
        self.assertGreaterEqual(
            len(engine.transfer_engine.find_morphisms_to("lexicon", proven_only=True)), 1)

    def test_synthesis_uses_the_proven_inbound_parent(self):
        engine = ai.AutonomousReconciliationEngine(estate_roots=[str(ROOT / "Core")])
        engine.run_autonomous(max_cycles=1)
        synthesized = engine._synthesizer.synthesize_cross_faculty_capability(
            ["lexicon", "adaptive"], suffix="_probe")
        self.assertIsNotNone(synthesized)
        morphs = engine.transfer_engine.find_morphisms("lexicon", synthesized.name)
        self.assertEqual(len(morphs), 1)
        spec = morphs[0].metadata.get("transfer_spec")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.get("kind"), "chain")
        compiled = compile_spec(spec)
        self.assertIsNotNone(compiled)
        for probe in ("Additive R027", "mixed_case-term"):
            self.assertEqual(compiled(probe), morphs[0].transfer_function(probe))


if __name__ == "__main__":
    unittest.main(verbosity=2)
