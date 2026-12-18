from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from system import FabricaUltima


class ExcelsiorDistillationTest(unittest.TestCase):
    def test_recurring_cycle_distills_replays_and_observes_source_delta(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'donor.py'
            source.write_text('def useful(): return 1\n', encoding='utf-8')
            with patch('Core.autonomous_integration.AutonomousReconciliationEngine'), patch('system.create_god_mode'):
                native = FabricaUltima(str(root / 'store'))
            ticks = []

            def actualize():
                ticks.append(1)
                if len(ticks) == 2:
                    source.write_text('def useful(): return 2\n', encoding='utf-8')
                return SimpleNamespace(success=True, metadata={})

            native.spartan = None
            native.god_mode = SimpleNamespace(
                run_reconciliation_cycle=lambda: SimpleNamespace(metadata={'synthesis_count': 7}),
                achieve_self_actualization=actualize,
                get_estate_awareness=lambda: {},
            )
            native.launch_excelsior_cycle(iterations=3, interval=0, capability_cohort={
                'source_root': root, 'sources': ['donor.py'],
                'goals': ['Reuse useful software'], 'questions': ['What can be reused?'],
                'information': ['The module is local'],
            })
            native.excelsior_cycle.join(10)
            self.assertFalse(native.excelsior_cycle.is_alive())
            completed = native.bus.history(subject='excelsior_cycle_complete')
            self.assertEqual(len(completed), 3)
            results = [event.payload['capability_distillation'] for event in completed]
            self.assertEqual([result['reused'] for result in results], [False, True, False])
            self.assertEqual(results[0]['content'], results[1]['content'])
            self.assertNotEqual(results[1]['content'], results[2]['content'])
            self.assertIn('checkpoint', results[2])
            self.assertNotIn('checkpoint', results[1])
