"""R279: the Assimilation faculty is not a synthesis input.

The Assimilation corpus (177k document records) is not a capability endpoint:
pairing it with the one proven base target (`lexicon`) only trickled a useless
`synthesis` capability every cycle. `SYNTHESIS_EXCLUDED_FACULTIES` covers both
synthesized compounds (FabricaUltima, R278) and Assimilation; the synthesizer
refuses them and Strategy 3 drops the faculty before building windows.
"""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Core import autonomous_integration as ai
from Core.events import Capability
from Core.mathematics.deep_cross_transfer import SYNTHESIS_EXCLUDED_FACULTIES
from Core.mathematics.transfer_learning import CapabilityMorphism, TransferDirection


def _assim():
    return Capability(name="assimilated.doc.probe", faculty="Assimilation",
                      description="assimilation record", input_contract="core.input",
                      output_contract="core.output", requires=(), provides=(),
                      version="1.0")


class AssimilationExcludedFromSynthesis(unittest.TestCase):
    def _engine_with_proven_parent(self):
        engine = ai.AutonomousReconciliationEngine(estate_roots=[str(ROOT / "Core")])
        engine.run_autonomous(max_cycles=1)  # accepts the convention transfer -> lexicon proven inbound
        return engine

    def test_excluded_faculties_cover_compounds_and_corpus(self):
        self.assertIn("FabricaUltima", SYNTHESIS_EXCLUDED_FACULTIES)
        self.assertIn("Assimilation", SYNTHESIS_EXCLUDED_FACULTIES)

    def test_synthesizer_refuses_assimilation_input(self):
        engine = self._engine_with_proven_parent()
        assim = _assim()
        engine.transfer_engine.register_capability(assim)
        result = engine._synthesizer.synthesize_cross_faculty_capability(
            ["lexicon", assim.name])
        self.assertIsNone(result)

    def test_cycle_window_skips_the_assimilation_faculty(self):
        engine = self._engine_with_proven_parent()
        assim = _assim()
        engine.transfer_engine.register_capability(assim)
        # Make the assimilation cap a proven target: if the faculty still
        # entered the window it would be picked as a synthesis parent.
        src = engine.transfer_engine.capability_index["lexicon"]
        engine.transfer_engine.register_morphism(CapabilityMorphism(
            source_capability=src, target_capability=assim,
            direction=TransferDirection.FORWARD,
            transfer_function=lambda value: str(value).upper(),
            fidelity=1.0, metadata={"proven": True}))
        engine._consolidation_active = True
        engine.run_autonomous(max_cycles=1)
        named = [n for n in engine.transfer_engine.capability_index
                 if "_synthesis" in n and assim.name in n]
        self.assertEqual(named, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
