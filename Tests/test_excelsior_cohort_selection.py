from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from system import FabricaUltima
from Core.content_store import ContentKey


class ExcelsiorCohortSelectionTest(unittest.TestCase):
    def test_recurring_cycle_selects_unprocessed_bounded_sources(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'a.py').write_text('def first(): return 1\n', encoding='utf-8')
            (root / 'b.py').write_text('def second(): return 2\n', encoding='utf-8')
            (root / 'notes.txt').write_text('not python\n', encoding='utf-8')
            with patch('Core.autonomous_integration.AutonomousReconciliationEngine'), patch('system.create_god_mode'):
                native = FabricaUltima(str(root / 'store'))
            ticks = []

            def actualize():
                ticks.append(1)
                if len(ticks) == 3:
                    (root / 'a.py').write_text('def first(): return 9\n', encoding='utf-8')
                return SimpleNamespace(success=True, metadata={})

            native.spartan = None
            native.god_mode = SimpleNamespace(
                run_reconciliation_cycle=lambda: SimpleNamespace(metadata={'synthesis_count': 1}),
                achieve_self_actualization=actualize,
                get_estate_awareness=lambda: {},
            )
            native.launch_excelsior_cycle(iterations=4, interval=0, capability_cohort={
                'source_root': root, 'source_limit': 1,
                'questions': ['Which local software remains unexamined?'],
            })
            native.excelsior_cycle.join(15)
            self.assertFalse(native.excelsior_cycle.is_alive())
            completed = native.bus.history(subject='excelsior_cycle_complete')
            self.assertEqual(len(completed), 4)
            results = [event.payload.get('capability_distillation') for event in completed]
            self.assertIn('content', results[0])
            self.assertIn('content', results[1])
            self.assertEqual(results[2], {'skipped': 'NO_UNPROCESSED_SOURCES'})
            self.assertIn('content', results[3])
            self.assertNotEqual(results[0]['content'], results[1]['content'])
            self.assertNotEqual(results[0]['content'], results[3]['content'])
            retained = native.bus.history(kind=None, subject='capability_distillation')
            origins = []
            for event in retained:
                ref = event.payload['content_ref']
                obs = native.librarian.restore_observation(ContentKey(ref['sha256'], ref['bytes']))
                origins.append(obs.material['distillation']['groups'][0]['origins'])
            self.assertEqual(origins, [['a.py'], ['b.py'], ['a.py']])

    def _native(self, root):
        with patch('Core.autonomous_integration.AutonomousReconciliationEngine'), patch('system.create_god_mode'):
            native = FabricaUltima(str(root / 'store'))
        native.spartan = None
        native.god_mode = SimpleNamespace(
            run_reconciliation_cycle=lambda: SimpleNamespace(metadata={'synthesis_count': 1}),
            achieve_self_actualization=lambda: SimpleNamespace(success=True, metadata={}),
            get_estate_awareness=lambda: {},
        )
        return native

    def _payloads(self, native, cohort, cycles):
        native.launch_excelsior_cycle(iterations=cycles, interval=0, capability_cohort=cohort)
        native.excelsior_cycle.join(15)
        self.assertFalse(native.excelsior_cycle.is_alive())
        completed = native.bus.history(subject='excelsior_cycle_complete')
        self.assertEqual(len(completed), cycles)
        return [event.payload.get('capability_distillation') for event in completed]

    def test_noncanonical_root_still_advances_through_cohort(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / 'src'
            src.mkdir()
            (src / 'a.py').write_text('def first(): return 1\n', encoding='utf-8')
            (src / 'b.py').write_text('def second(): return 2\n', encoding='utf-8')
            native = self._native(root)
            results = self._payloads(native, {
                'source_root': str(src / '..' / 'src'), 'source_limit': 1,
            }, 3)
            self.assertIn('content', results[0])
            self.assertIn('content', results[1])
            self.assertNotEqual(results[0]['content'], results[1]['content'])
            self.assertEqual(results[2], {'skipped': 'NO_UNPROCESSED_SOURCES'})

    def test_unparseable_source_is_not_reselected_forever(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / 'src'
            src.mkdir()
            (src / 'a.py').write_text('def broken(:\n', encoding='utf-8')
            (src / 'b.py').write_text('def second(): return 2\n', encoding='utf-8')
            native = self._native(root)
            results = self._payloads(native, {'source_root': str(src), 'source_limit': 1}, 3)
            self.assertIn('content', results[0])
            self.assertIn('content', results[1])
            self.assertNotEqual(results[0]['content'], results[1]['content'])
            self.assertEqual(results[2], {'skipped': 'NO_UNPROCESSED_SOURCES'})

    def test_cycle_follows_dependency_chain_one_per_cycle(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / 'src'
            src.mkdir()
            (src / '__init__.py').write_text('', encoding='utf-8')
            (src / 'a.py').write_text('import b\n', encoding='utf-8')
            (src / 'b.py').write_text('import c\n', encoding='utf-8')
            (src / 'c.py').write_text('def third(): return 3\n', encoding='utf-8')
            (src / 'z.py').write_text('def last(): return 9\n', encoding='utf-8')
            native = self._native(root)
            results = self._payloads(native, {
                'source_root': str(src), 'source_limit': 1,
            }, 6)
            self.assertEqual(results[5], {'skipped': 'NO_UNPROCESSED_SOURCES'})
            origins = []
            for event in native.bus.history(kind=None, subject='capability_distillation'):
                ref = event.payload['content_ref']
                obs = native.librarian.restore_observation(ContentKey(ref['sha256'], ref['bytes']))
                origins.append(obs.material['distillation']['groups'][0]['origins'])
            self.assertEqual(origins, [['__init__.py'], ['a.py'], ['b.py'], ['c.py'], ['z.py']])
            for event in native.bus.history(kind=None, subject='capability_distillation'):
                ref = event.payload['content_ref']
                obs = native.librarian.restore_observation(ContentKey(ref['sha256'], ref['bytes']))
                self.assertEqual(obs.material['authority_effect'], 'NONE')
