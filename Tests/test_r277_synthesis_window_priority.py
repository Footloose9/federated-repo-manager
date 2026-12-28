"""R277: synthesis window prioritises capabilities with a proven inbound parent.

Synthesis (R237 option 2) can only build from a capability that already has a
proven inbound morphism.  With a uniform rotation over a faculty list, the
live core faculty (654 capabilities) reached its one proven target only once
per ~650 cycles.  `synthesis_window` puts proven targets in the window every
cycle and still rotates within them; the uniform rotation is the fallback for
faculties with none.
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


def _caps(n):
    return [Capability(name=f"cap{i}", faculty="test", description=f"cap{i}",
                       input_contract="core.input", output_contract="core.output",
                       requires=(), provides=(), version="1.0") for i in range(n)]


class SynthesisWindowPriority(unittest.TestCase):
    def test_fallback_without_proven_targets_is_the_plain_rotation(self):
        caps = _caps(50)
        self.assertEqual([c.name for c in ai.synthesis_window(caps, 3, 7, set())],
                         ["cap7", "cap8", "cap9"])
        self.assertEqual([c.name for c in ai.synthesis_window(caps, 3, 49, set())],
                         ["cap49", "cap0", "cap1"])

    def test_proven_target_is_in_the_window_every_cycle(self):
        caps = _caps(50)
        for rot in range(50):
            names = [c.name for c in ai.synthesis_window(caps, 3, rot, {"cap40"})]
            self.assertEqual(names, ["cap40"])

    def test_many_proven_targets_rotate_within_the_width(self):
        caps = _caps(50)
        proven = {"cap40", "cap41", "cap42", "cap43"}
        windows = {tuple(c.name for c in ai.synthesis_window(caps, 3, rot, proven))
                   for rot in range(4)}
        self.assertEqual(len(windows), 4)
        for window in windows:
            self.assertEqual(len(window), 3)
            self.assertTrue(set(window) <= proven)

    def test_width_larger_than_proven_set_keeps_the_proven_only(self):
        caps = _caps(10)
        names = [c.name for c in ai.synthesis_window(caps, 3, 0, {"cap5"})]
        self.assertEqual(names, ["cap5"])


class LiveWidthSynthesisUsesTheProvenParent(unittest.TestCase):
    def test_with_consolidation_active_width_three_synthesis_fires(self):
        engine = ai.AutonomousReconciliationEngine(estate_roots=[str(ROOT / "Core")])
        engine.run_autonomous(max_cycles=1)  # accepts the convention transfer -> proven inbound lexicon
        # Live runs with consolidation_active -> pair_width 3; the uniform
        # rotation would not reach lexicon for hundreds of cycles.
        engine._consolidation_active = True
        result = engine.run_autonomous(max_cycles=1)[0]
        self.assertGreater(result.synthesis_count, 0)
        self.assertLessEqual(result.synthesis_count, engine.MAX_SYNTHESIS_PER_CYCLE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
