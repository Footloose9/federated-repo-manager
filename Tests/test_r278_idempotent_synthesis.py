"""R278: idempotent synthesis — one stable name per pair, no synthesis of synthesis.

Before this a per-cycle suffix (`_c{cycle}_{i}_{j}`) made the same pair mint a
new capability every cycle, and a synthesized capability (faculty
FabricaUltima) could be re-synthesised into `<...>_synthesis_synthesis` chains.
Together that grew the capability index 64 per cycle forever. A stable name
plus the FabricaUltima guard lets coverage converge to zero.
"""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Core import autonomous_integration as ai


class IdempotentSynthesis(unittest.TestCase):
    def _engine_with_proven_parent(self):
        engine = ai.AutonomousReconciliationEngine(estate_roots=[str(ROOT / "Core")])
        engine.run_autonomous(max_cycles=1)  # accepts the convention transfer -> lexicon proven inbound
        return engine

    def test_second_synthesis_of_the_same_pair_returns_none(self):
        engine = self._engine_with_proven_parent()
        synth = engine._synthesizer
        first = synth.synthesize_cross_faculty_capability(["lexicon", "adaptive"])
        self.assertIsNotNone(first)
        self.assertEqual(first.name, "lexicon_adaptive_synthesis")
        self.assertIsNone(synth.synthesize_cross_faculty_capability(["lexicon", "adaptive"]))

    def test_no_synthesis_of_a_synthesized_capability(self):
        engine = self._engine_with_proven_parent()
        synth = engine._synthesizer
        first = synth.synthesize_cross_faculty_capability(["lexicon", "adaptive"])
        self.assertIsNotNone(first)
        self.assertIsNone(synth.synthesize_cross_faculty_capability(["lexicon", first.name]))

    def test_synthesis_converges_to_zero_after_pairs_are_covered(self):
        engine = self._engine_with_proven_parent()
        engine._consolidation_active = True
        # Bounded convergence, not a fixed 12-cycle horizon: the estate root is the
        # live Core tree, and every newly added module adds a finite set of pairs
        # (one stable name each) that the engine covers at a few per cycle.  The
        # property under test is "reaches zero" + "no synthesis of synthesis", so
        # allow up to 200 cycles and stop at the first zero (measured: 51 cycles
        # with the Core tree of 2026-12-31, counts 17 -> 0, 80 stable names).
        counts = []
        limit = 200
        for _ in range(limit):
            count = engine.run_autonomous(max_cycles=1)[0].synthesis_count
            counts.append(count)
            if count == 0:
                break
        self.assertGreater(counts[0], 0)
        self.assertEqual(counts[-1], 0,
                         f"synthesis never converged within {limit} cycles: tail={counts[-12:]}")
        names = [n for n in engine.transfer_engine.capability_index if "_synthesis" in n]
        self.assertTrue(names)
        self.assertFalse(any("_synthesis_synthesis" in n for n in names), names[:5])


if __name__ == "__main__":
    unittest.main(verbosity=2)
