"""R230: cursor-aware assimilation cache.

Covers the recurring-assimilation contract steps from the integration skill:
first pass, unchanged replay (no re-read), one controlled source change, and
cold resume (persistence round-trip). All fixtures live under temp dirs; the
live engine_state is never touched.
"""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import json
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from Core import assimilation
from Core.assimilation import assimilate, assimilation_roots_key
from Core.persistence_manager import PersistenceManager


class _Transfer:
    def __init__(self):
        self.capability_index = {}

    def register_capability(self, cap):
        self.capability_index[cap.name] = cap


class _Engine:
    def __init__(self, index=None):
        self.transfer_engine = _Transfer()
        self._assimilation_store = {}
        self._assimilation_path_index = {} if index is None else index
        self._assimilation_index_dirty = []


class AssimilationPathIndexTests(unittest.TestCase):
    def _make_fixture(self):
        root = tempfile.mkdtemp(prefix='r230_estate_')
        paths = []
        for i in range(5):
            p = os.path.join(root, f'note_{i}.md')
            with open(p, 'w', encoding='utf-8') as f:
                f.write(f'# Note {i}\n\nUnique body content number {i}.\n')
            paths.append(p)
        return root, sorted(paths)

    def test_first_pass_then_unchanged_replay_skips_reads(self):
        root, paths = self._make_fixture()
        try:
            engine = _Engine()
            st1 = assimilate(engine, [root], max_files=5, verbose=False,
                             sweep=True, sweep_offset=0, candidates=paths)
            self.assertEqual(st1['registered'], 5)
            self.assertEqual(st1['unchanged'], 0)
            self.assertEqual(len(engine._assimilation_path_index), 5)
            self.assertEqual(len(engine._assimilation_index_dirty), 5)

            # Replay the same window with distill poisoned: every file must be
            # skipped from the persisted (size, mtime_ns, hash) index.
            with mock.patch.object(assimilation, 'distill',
                                   side_effect=AssertionError('re-read unchanged file')):
                st2 = assimilate(engine, [root], max_files=5, verbose=False,
                                 sweep=True, sweep_offset=0, candidates=paths)
            self.assertEqual(st2['registered'], 0)
            self.assertEqual(st2['dup_hash'], 5)
            self.assertEqual(st2['unchanged'], 5)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_one_controlled_source_change_reads_only_changed_file(self):
        root, paths = self._make_fixture()
        try:
            engine = _Engine()
            assimilate(engine, [root], max_files=5, verbose=False,
                       sweep=True, sweep_offset=0, candidates=paths)
            changed = paths[0]
            with open(changed, 'a', encoding='utf-8') as f:
                f.write('\nControlled change for R230.\n')
            st_old = os.stat(changed)
            # Deterministically bump mtime_ns even on coarse filesystems.
            os.utime(changed, ns=(st_old.st_atime_ns, st_old.st_mtime_ns + 1_000_000_000))
            with mock.patch.object(assimilation, 'distill',
                                   wraps=assimilation.distill) as spy:
                st = assimilate(engine, [root], max_files=5, verbose=False,
                                sweep=True, sweep_offset=0, candidates=paths)
            self.assertEqual(spy.call_count, 1)
            self.assertEqual(spy.call_args[0][0], changed)
            self.assertEqual(st['unchanged'], 4)
            self.assertEqual(st['registered'], 1)
            self.assertEqual(len(engine._assimilation_store), 6)
            self.assertIn(changed, engine._assimilation_index_dirty[5:])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_index_entry_never_substitutes_for_missing_store_evidence(self):
        root, paths = self._make_fixture()
        try:
            engine = _Engine()
            assimilate(engine, [root], max_files=5, verbose=False,
                       sweep=True, sweep_offset=0, candidates=paths)
            # Simulate a cold engine whose path index survived but whose
            # hash-addressed store did not: every file must be re-registered.
            cold = _Engine(index=dict(engine._assimilation_path_index))
            st = assimilate(cold, [root], max_files=5, verbose=False,
                            sweep=True, sweep_offset=0, candidates=paths)
            self.assertEqual(st['registered'], 5)
            self.assertEqual(st['unchanged'], 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)


    def test_budget_skips_cached_paths_and_reaches_unseen_candidates(self):
        root = tempfile.mkdtemp(prefix='r230_budget_')
        try:
            paths = []
            for i in range(8):
                p = os.path.join(root, f'budget_{i}.md')
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(f'# Budget {i}\n\nUnique budget body {i}.\n')
                paths.append(p)
            paths.sort()
            engine = _Engine()
            st1 = assimilate(engine, [root], max_files=3, verbose=False,
                             sweep=True, sweep_offset=0, candidates=paths)
            self.assertEqual(st1['registered'], 3)
            self.assertEqual(st1['next_offset'], 3)
            with mock.patch.object(assimilation, 'distill',
                                   wraps=assimilation.distill) as spy:
                st2 = assimilate(engine, [root], max_files=3, verbose=False,
                                 sweep=True, sweep_offset=0, candidates=paths)
            self.assertEqual([c[0][0] for c in spy.call_args_list], paths[3:6])
            self.assertEqual(st2['unchanged'], 3)
            self.assertEqual(st2['registered'], 3)
            self.assertEqual(st2['next_offset'], 6)
            self.assertEqual(len(engine._assimilation_store), 6)
        finally:
            shutil.rmtree(root, ignore_errors=True)


class AssimilationCachePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix='r230_state_')
        os.makedirs(os.path.join(self.base, 'engine_state'), exist_ok=True)
        self.pm = PersistenceManager(base_path=self.base)

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def _engine(self):
        return SimpleNamespace(
            cycle_count=7,
            _assimilation_roots=['R:/fake-estate'],
            _assimilation_sweep_offset=42,
            _assimilation_enum_passes=3,
            _assimilation_enum_roots_key=assimilation_roots_key(['R:/fake-estate'], None),
            _assimilation_candidates=['a.md', 'b.md'],
            _assimilation_enum_dirty=True,
            _assimilation_path_index={'a.md': [10, 1700000000000000000, 'hash1234']},
            _assimilation_index_dirty=['a.md'],
        )

    def test_candidates_cursor_and_path_index_round_trip(self):
        eng = self._engine()
        self.assertTrue(self.pm.save_engine_state(eng, allow_heavy=False))
        self.assertFalse(eng._assimilation_enum_dirty)
        self.assertEqual(eng._assimilation_index_dirty, [])
        with open(self.pm.assimilation_cursor_path, encoding='utf-8') as f:
            cur = json.load(f)
        self.assertEqual(cur['sweep_offset'], 42)
        self.assertEqual(cur['enum_passes'], 3)
        self.assertEqual(cur['enum_roots_key'], eng._assimilation_enum_roots_key)

        cold = SimpleNamespace(cycle_count=0)
        self.pm.load_engine_state(cold)
        self.assertEqual(cold._assimilation_sweep_offset, 42)
        self.assertEqual(cold._assimilation_enum_passes, 3)
        self.assertEqual(cold._assimilation_enum_roots_key, eng._assimilation_enum_roots_key)
        self.assertEqual(cold._assimilation_candidates, ['a.md', 'b.md'])
        self.assertEqual(cold._assimilation_path_index['a.md'],
                         [10, 1700000000000000000, 'hash1234'])
        self.assertEqual(cold._assimilation_index_dirty, [])
        self.assertFalse(cold._assimilation_enum_dirty)

    def test_enum_file_is_only_rewritten_when_dirty(self):
        eng = self._engine()
        self.pm.save_engine_state(eng, allow_heavy=False)
        with open(self.pm.assimilation_enum_path, encoding='utf-8') as f:
            self.assertEqual(json.load(f)['candidates'], ['a.md', 'b.md'])

        eng._assimilation_candidates = ['c.md']
        self.pm.save_engine_state(eng, allow_heavy=False)  # dirty=False: no rewrite
        with open(self.pm.assimilation_enum_path, encoding='utf-8') as f:
            self.assertEqual(json.load(f)['candidates'], ['a.md', 'b.md'])

        eng._assimilation_enum_dirty = True
        self.pm.save_engine_state(eng, allow_heavy=False)
        with open(self.pm.assimilation_enum_path, encoding='utf-8') as f:
            self.assertEqual(json.load(f)['candidates'], ['c.md'])
        self.assertFalse(eng._assimilation_enum_dirty)

    def test_path_index_persists_as_append_only_jsonl(self):
        eng = self._engine()
        self.pm.save_engine_state(eng, allow_heavy=False)
        eng._assimilation_path_index['b.md'] = [20, 1700000000000000001, 'hash5678']
        eng._assimilation_index_dirty = ['b.md']
        self.pm.save_engine_state(eng, allow_heavy=False)
        with open(self.pm.assimilation_index_path, encoding='utf-8') as f:
            rows = [json.loads(line) for line in f if line.strip()]
        self.assertEqual([r['path'] for r in rows], ['a.md', 'b.md'])

        cold = SimpleNamespace(cycle_count=0)
        self.pm.load_engine_state(cold)
        self.assertEqual(cold._assimilation_path_index['b.md'],
                         [20, 1700000000000000001, 'hash5678'])

    def test_root_change_invalidates_cached_candidates(self):
        from Core.autonomous_integration import AutonomousReconciliationEngine
        eng = SimpleNamespace(
            _assimilation_enum_roots_key=assimilation_roots_key(['R:/a'], None),
            _assimilation_candidates=['x.md'],
            _assimilation_enum_passes=4,
            _assimilation_enum_dirty=False,
        )
        AutonomousReconciliationEngine.configure_assimilation(eng, ['R:/a'])
        self.assertEqual(eng._assimilation_candidates, ['x.md'])
        self.assertEqual(eng._assimilation_enum_passes, 4)
        self.assertFalse(eng._assimilation_enum_dirty)

        AutonomousReconciliationEngine.configure_assimilation(eng, ['R:/b'])
        self.assertIsNone(eng._assimilation_candidates)
        self.assertEqual(eng._assimilation_enum_passes, 0)
        self.assertTrue(eng._assimilation_enum_dirty)


    def test_empty_document_is_indexed_and_not_reread(self):
        root = tempfile.mkdtemp(prefix='r232_empty_')
        try:
            blank = os.path.join(root, 'empty.md')
            note = os.path.join(root, 'note.md')
            with open(blank, 'w', encoding='utf-8') as f:
                f.write('')
            with open(note, 'w', encoding='utf-8') as f:
                f.write('# Note\n\nReal content.\n')
            paths = sorted([blank, note])

            engine = _Engine()
            st1 = assimilate(engine, [root], max_files=2, verbose=False,
                             sweep=True, sweep_offset=0, candidates=paths)
            self.assertEqual(st1['empty'], 1)
            self.assertEqual(st1['registered'], 1)
            self.assertIn(blank, engine._assimilation_path_index)

            # Replay: neither the real note nor the blank document may be re-read.
            with mock.patch.object(assimilation, 'distill',
                                   side_effect=AssertionError('re-read unchanged file')):
                st2 = assimilate(engine, [root], max_files=2, verbose=False,
                                 sweep=True, sweep_offset=0, candidates=paths)
            self.assertEqual(st2['unchanged'], 2)
            self.assertEqual(st2['empty'], 1)
            self.assertEqual(st2['registered'], 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)


    def test_scan_budget_bounds_cached_replay_and_advances_cursor(self):
        root = tempfile.mkdtemp(prefix='r233_scan_')
        try:
            paths = []
            for i in range(8):
                q = os.path.join(root, f'scan_{i}.md')
                with open(q, 'w', encoding='utf-8') as f:
                    f.write(f'# Scan {i}\n\nUnique scan body {i}.\n')
                paths.append(q)
            paths.sort()
            engine = _Engine()
            st_all = assimilate(engine, [root], max_files=8, verbose=False,
                                sweep=True, sweep_offset=0, candidates=paths)
            self.assertEqual(st_all['registered'], 8)

            # A bounded stat-walk over cached paths must advance the cursor:
            # cached skips do not consume the distillation budget, but max_scan
            # bounds total candidates examined so one pass cannot sweep the ring.
            with mock.patch.object(assimilation, 'distill',
                                   side_effect=AssertionError('re-read unchanged file')):
                st1 = assimilate(engine, [root], max_files=8, max_scan=3,
                                 verbose=False, sweep=True, sweep_offset=0,
                                 candidates=paths)
                st2 = assimilate(engine, [root], max_files=8, max_scan=3,
                                 verbose=False, sweep=True, sweep_offset=3,
                                 candidates=paths)
            self.assertEqual(st1['unchanged'], 3)
            self.assertEqual(st1['next_offset'], 3)
            self.assertEqual(st2['unchanged'], 3)
            self.assertEqual(st2['next_offset'], 6)
            self.assertEqual(st1['registered'] + st2['registered'], 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_newly_discovered_paths_returns_only_unseen_in_order(self):
        from Core.assimilation import newly_discovered_paths
        self.assertEqual(newly_discovered_paths(None, ['a', 'b']), [])
        self.assertEqual(newly_discovered_paths(['a', 'b'], ['a', 'b']), [])
        self.assertEqual(newly_discovered_paths(['a', 'b'], ['a', 'c', 'b']), ['c'])
        self.assertEqual(newly_discovered_paths(['a'], ['z', 'a', 'c']), ['z', 'c'])


    def test_directory_cache_reuses_unchanged_dirs_without_rescanning(self):
        from Core.assimilation import enumerate_candidates_with_cache
        root = tempfile.mkdtemp(prefix='r234_dirs_')
        try:
            sub = os.path.join(root, 'sub')
            os.makedirs(sub)
            for path, body in ((os.path.join(root, 'a.md'), '# A'),
                               (os.path.join(sub, 'b.md'), '# B'),
                               (os.path.join(root, 'skip.log'), 'x = 1')):
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(body)
            first, cache = enumerate_candidates_with_cache([root], None, None)
            self.assertEqual([os.path.normcase(x) for x in first],
                             sorted(os.path.normcase(os.path.join(root, n))
                                    for n in ('a.md', os.path.join('sub', 'b.md'))))
            self.assertGreaterEqual(len(cache), 2)

            def poisoned(path):
                raise AssertionError('rescanned unchanged directory: ' + str(path))

            with mock.patch.object(assimilation.os, 'scandir', side_effect=poisoned):
                second, cache2 = enumerate_candidates_with_cache([root], None, cache)
            self.assertEqual(second, first)
            self.assertEqual(set(cache2), set(cache))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_directory_cache_rescans_only_changed_directory(self):
        from Core.assimilation import enumerate_candidates_with_cache
        root = tempfile.mkdtemp(prefix='r234_changed_')
        try:
            sub = os.path.join(root, 'sub')
            os.makedirs(sub)
            for path, body in ((os.path.join(root, 'a.md'), '# A'),
                               (os.path.join(sub, 'b.md'), '# B')):
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(body)
            _, cache = enumerate_candidates_with_cache([root], None, None)
            cpath = os.path.join(sub, 'c.md')
            with open(cpath, 'w', encoding='utf-8') as f:
                f.write('# C')
            st = os.stat(sub)
            os.utime(sub, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
            real_scandir = os.scandir
            calls = []

            def recording(path):
                calls.append(os.path.normcase(os.path.abspath(path)))
                return real_scandir(path)

            with mock.patch.object(assimilation.os, 'scandir', side_effect=recording):
                second, _ = enumerate_candidates_with_cache([root], None, cache)
            self.assertIn(os.path.normcase(cpath), [os.path.normcase(x) for x in second])
            self.assertEqual(calls, [os.path.normcase(os.path.abspath(sub))])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_dir_cache_round_trips_with_candidates(self):
        cache = {'R:\\fake': {'mtime_ns': 123, 'files': ['a.md'], 'subdirs': []}}
        eng = self._engine()
        eng._assimilation_dir_cache = cache
        self.pm.save_engine_state(eng, allow_heavy=False)
        with open(self.pm.assimilation_enum_path, encoding='utf-8') as f:
            data = json.load(f)
        self.assertEqual(data.get('dir_cache'), cache)
        cold = SimpleNamespace(cycle_count=0)
        self.pm.load_engine_state(cold)
        self.assertEqual(cold._assimilation_dir_cache, cache)
        self.assertEqual(cold._assimilation_candidates, ['a.md', 'b.md'])


if __name__ == '__main__':
    unittest.main()
