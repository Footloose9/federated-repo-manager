"""Native capability distillation contract tests."""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
from pathlib import Path
import tempfile
import unittest

from Core.content_store import ContentKey
from Core.events import EventKind
from system import create_system


class TestCapabilityDistillation(unittest.TestCase):
    def setUp(self):
        scratch = Path.home() / 'AppData/Local/hermes/cache/scratch'
        self.tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / 'sources'
        self.root.mkdir()
        self.store = base / 'store'
        self.native = create_system(str(self.store))
        self.source = b'raise RuntimeError("must not execute")\ndef reusable(): return 1\n'
        for name in ('a.py', 'b.py'):
            (self.root / name).write_bytes(self.source)

    def run_cohort(self, **kwargs):
        return self.native.distill_capability_cohort(
            ['b.py', 'a.py'], source_root=self.root, **kwargs)

    def test_exact_custody_learning_and_cold_replay(self):
        result = self.run_cohort(goals=['Reuse existing code'],
                                 questions=['Where is it already used?'])
        material = result['observation'].material
        groups = material['distillation']['groups']
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]['origins'], ['a.py', 'b.py'])
        self.assertEqual(groups[0]['definitions'], [{'kind': 'FunctionDef', 'name': 'reusable'}])
        ref = groups[0]['content_ref']
        blob = self.native.content_store.verify(ContentKey(ref['sha256'], ref['bytes']))
        self.assertEqual(blob.read_bytes(), self.source)
        self.assertEqual([item['kind'] for item in material['frontier']],
                         ['goal', 'question', 'reuse_review'])
        treasury = material['treasury']
        self.assertEqual({r['kind'] for r in treasury['attainments']},
                         {'observed_capability_distillation', 'observed_exact_source_consolidation'})
        self.assertEqual(treasury['new_glory_points_from_projection'], 0)
        self.assertEqual(material['authority_effect'], 'NONE')
        self.native = create_system(str(self.store), resume_from=result['checkpoint'])
        self.assertTrue(self.native.resume_result['success'])
        before = len(self.native.bus.history())
        replay = self.native.distill_capability_cohort(
            ['a.py', 'b.py'], source_root=self.root, goals=['Reuse existing code'],
            questions=['Where is it already used?'])
        self.assertTrue(replay['reused'])
        self.assertEqual(replay['content'], result['content'])
        self.assertEqual(len(self.native.bus.history()), before)
        revised = self.run_cohort(questions=['Are the consumers compatible?'])
        self.assertFalse(revised['reused'])
        self.assertEqual(revised['observation'].material['treasury'], treasury)

        (self.root / 'a.py').write_bytes(b'def changed(): pass\n')
        before_lookup = len(self.native.bus.history())
        lookup = self.native.librarian.capability_candidates
        self.assertEqual(lookup('reusable', cohort_key=result['content']), groups)
        self.assertEqual(lookup('reuse', cohort_key=result['content']), [])
        self.assertEqual(len(self.native.bus.history()), before_lookup)
        blob.unlink()
        with self.assertRaises(ValueError):
            lookup('reusable', cohort_key=result['content'])

    def test_changed_source_and_blocked_parse_are_distinct_from_attainment(self):
        first = self.run_cohort()
        (self.root / 'b.py').write_bytes(b'def invalid(')
        second = self.run_cohort()
        material = second['observation'].material
        self.assertNotEqual(first['content'], second['content'])
        self.assertEqual(material['distillation']['source_gaps'][0]['origins'], ['b.py'])
        self.assertEqual([r['kind'] for r in material['treasury']['attainments']],
                         ['observed_capability_distillation'])
        self.assertEqual([r['kind'] for r in material['frontier']], ['source_gap'])

    def test_expands_static_imports_only_inside_candidate_set(self):
        (self.root / 'a.py').write_text('import c\nfrom e import ignored\nfrom . import f\n' +
                                        'raise RuntimeError("must not execute")\n', encoding='utf-8')
        (self.root / 'c.py').write_text('from d import reusable\nimport a\n', encoding='utf-8')
        (self.root / 'd.py').write_bytes(self.source)
        for name in ('e.py', 'f.py', 'unused.py'):
            (self.root / name).write_bytes(b'def invalid(')
        kwargs = dict(source_root=self.root, goals=['Reuse existing software'])
        first = self.native.distill_capability_cohort(
            ['a.py'], expansion_candidates=['unused.py', 'd.py', 'c.py', 'f.py'], **kwargs)
        material = first['observation'].material
        self.assertEqual(sorted(name for g in material['distillation']['groups']
                                for name in g['origins']), ['a.py', 'c.py', 'd.py'])
        self.assertFalse(material['distillation']['source_gaps'])
        rows = [r for r in material['frontier'] if r['kind'] == 'dependency_review']
        self.assertEqual([(r['importer'], r['candidate']) for r in rows],
                         [('a.py', 'c.py'), ('c.py', 'd.py')])
        self.assertEqual(material['treasury']['new_glory_points_from_projection'], 0)
        again = self.native.distill_capability_cohort(
            ['a.py'], expansion_candidates=['d.py', 'f.py', 'c.py', 'unused.py'], **kwargs)
        self.assertTrue(again['reused'])
        self.assertEqual(again['content'], first['content'])

    def test_rejects_non_cohort_paths_before_retention(self):
        (self.root.parent / 'outside.py').write_bytes(self.source)
        for bad in ['../outside.py', 'C:outside.py', 'a.py:stream', 'a.py/../b.py']:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.native.distill_capability_cohort(['a.py', bad], source_root=self.root)
        self.assertFalse(self.native.bus.history(kind=EventKind.RETAINED,
                                                 subject='capability_distillation'))
