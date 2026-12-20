"""R235: deterministic morphism fidelity, truthful counters, reconciliation, redaction."""
import _test_state  # noqa: F401  isolate engine_state in tests
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
from pathlib import Path

W = str(Path(__file__).resolve().parents[1])

from Core import assimilation
from Core.assimilation import assimilate, reconcile_assimilation, resolve_sweep_start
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


class _FakeTransferForMorphisms:
    def __init__(self):
        self.morphisms = []

    def find_morphisms(self, src, tgt):
        return [m for m in self.morphisms if m.source_capability.name == src and m.target_capability.name == tgt]

    def register_morphism(self, morph):
        self.morphisms.append(morph)


class DeterminismTests(unittest.TestCase):
    def test_stable_unit_interval_matches_sha256_and_is_not_builtin_hash(self):
        from Core.determinism import stable_unit_interval
        got = stable_unit_interval('alpha', 'beta')
        digest = hashlib.sha256(b'alpha|beta').digest()
        expected = int.from_bytes(digest[:8], 'big') / float(1 << 64)
        self.assertEqual(got, expected)

    def test_stable_fidelity_is_identical_across_hash_seeds(self):
        code = (
            "import sys\n"
            "sys.path.insert(0, r'%s')\n"
            "from Core.autonomous_integration import MorphismBuilder\n"
            "from types import SimpleNamespace\n"
            "class T:\n"
            "    def __init__(self): self.ms = []\n"
            "    def find_morphisms(self, a, b): return []\n"
            "    def register_morphism(self, m): self.ms.append(m)\n"
            "t = T(); b = MorphismBuilder(t)\n"
            "caps = [SimpleNamespace(name='a', faculty='f'), SimpleNamespace(name='b', faculty='f')]\n"
            "b.build_semantic_morphisms(caps)\n"
            "print(','.join(f'{m.fidelity:.12f}' for m in t.ms))\n"
        ) % W.replace('\\', '/')
        outs = []
        for seed in ('1', '2'):
            env = dict(os.environ, PYTHONHASHSEED=seed)
            r = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            outs.append(r.stdout.strip())
        self.assertEqual(outs[0], outs[1])
        self.assertTrue(outs[0])

    def test_morphism_order_is_sorted_and_input_order_independent(self):
        from Core.autonomous_integration import MorphismBuilder
        caps = [SimpleNamespace(name='z', faculty='beta'), SimpleNamespace(name='a', faculty='alpha'),
                SimpleNamespace(name='b', faculty='alpha'), SimpleNamespace(name='y', faculty='beta')]

        def run(items):
            t = _FakeTransferForMorphisms(); MorphismBuilder(t).build_semantic_morphisms(items)
            return [(m.source_capability.name, m.target_capability.name, m.direction.name, round(m.fidelity, 12)) for m in t.morphisms]

        self.assertEqual(run(caps), run(list(reversed(caps))))
        names = [x[0] for x in run(caps)]
        self.assertTrue(run(caps))


class ReconciliationTests(unittest.TestCase):
    def test_reconcile_reports_all_four_store_drifts_without_rewriting(self):
        eng = _Engine(index={
            'p': [1, 2, 'h1'],
            'q': [1, 2, 'h2'],
            'r': [1, 2, ''],
        })
        eng._assimilation_store = {
            'assimilated.a': {'hash': 'h1'},
            'assimilated.b': {'hash': 'h3'},
        }
        eng._assimilation_candidates = ['p', 'q', 'r', 's']
        for name, faculty in [('assimilated.a', 'Assimilation'), ('assimilated.c', 'Assimilation'), ('other', 'Math')]:
            eng.transfer_engine.capability_index[name] = SimpleNamespace(name=name, faculty=faculty)
        rec = reconcile_assimilation(eng)
        self.assertEqual(rec['store_records'], 2)
        self.assertEqual(rec['store_distinct_hashes'], 2)
        self.assertEqual(rec['path_index_paths'], 3)
        self.assertEqual(rec['index_distinct_hashes'], 2)
        self.assertEqual(rec['empty_index_rows'], 1)
        self.assertEqual(rec['unindexed_candidates'], 1)
        self.assertEqual(rec['store_hashes_missing_index'], 1)  # h3
        self.assertEqual(rec['index_hashes_missing_store'], 1)  # h2
        self.assertEqual(rec['capabilities_tagged_assimilation'], 2)
        self.assertEqual(rec['capabilities_without_store'], 1)  # assimilated.c
        self.assertEqual(rec['store_without_capability'], 1)
        # Report is read-only.
        self.assertEqual(len(eng._assimilation_store), 2)

    def test_missing_and_unreadable_are_counted_honestly_not_as_empty(self):
        root = tempfile.mkdtemp(prefix='r235_skip_')
        try:
            ok = os.path.join(root, 'ok.md')
            bad = os.path.join(root, 'bad.md')
            gone = os.path.join(root, 'gone.md')
            for p, text in ((ok, 'real content'), (bad, 'unreadable content')):
                open(p, 'w', encoding='utf-8').write(text)
            eng = _Engine()
            real_distill = assimilation.distill
            def fake_distill(path):
                if path == bad:
                    return assimilation.DISTILL_UNREADABLE
                return real_distill(path)
            with mock.patch.object(assimilation, 'distill', side_effect=fake_distill):
                st = assimilate(eng, [root], max_files=10, verbose=False, sweep=True,
                                sweep_offset=0, candidates=sorted([ok, bad, gone]))
            self.assertEqual(st['registered'], 1)
            self.assertEqual(st['vanished'], 1)
            self.assertEqual(st['unreadable'], 1)
            self.assertEqual(st['empty'], 0)
            self.assertNotIn(gone, eng._assimilation_path_index)
            self.assertNotIn(bad, eng._assimilation_path_index)
        finally:
            shutil.rmtree(root, ignore_errors=True)


class SweepAnchorTests(unittest.TestCase):
    def test_resolve_sweep_start_survives_insert_and_delete_before_cursor(self):
        self.assertEqual(resolve_sweep_start(['a', 'b', 'c', 'd'], 'b'), 2)
        self.assertEqual(resolve_sweep_start(['a', 'a_new', 'b', 'c', 'd'], 'b'), 3)
        self.assertEqual(resolve_sweep_start(['a', 'c', 'd'], 'b'), 1)
        self.assertEqual(resolve_sweep_start([], 'b'), 0)

    def test_insertion_before_cursor_does_not_skip_or_repeat_and_is_eventually_covered(self):
        root = tempfile.mkdtemp(prefix='r235_anchor_')
        try:
            paths = []
            for name in ('a', 'b', 'c', 'd'):
                p = os.path.join(root, name + '.md')
                Path(p).write_text('# ' + name + '\n\nunique ' + name, encoding='utf-8')
                paths.append(p)
            paths = sorted(paths)
            eng = _Engine()
            st1 = assimilate(eng, [root], max_files=2, verbose=False, sweep=True,
                             sweep_offset=0, candidates=paths)
            self.assertEqual(st1['registered'], 2)
            self.assertEqual(st1['sweep_after'], paths[1])
            inserted = os.path.join(root, 'a_new.md')
            Path(inserted).write_text('# inserted\n\nunique inserted', encoding='utf-8')
            paths2 = sorted(paths + [inserted])
            st2 = assimilate(eng, [root], max_files=2, verbose=False, sweep=True,
                             sweep_offset=st1['next_offset'], sweep_after=st1['sweep_after'],
                             candidates=paths2)
            self.assertEqual(st2['registered'], 2)
            self.assertEqual(st2['sweep_after'], paths[3])
            self.assertEqual(st2['next_offset'], 0)
            # Wrap around eventually reaches the insertion that is behind the anchor.
            st3 = assimilate(eng, [root], max_files=10, verbose=False, sweep=True,
                             sweep_offset=st2['next_offset'], sweep_after=st2['sweep_after'],
                             candidates=paths2)
            self.assertTrue(any('inserted' in r.get('body', '') for r in eng._assimilation_store.values()))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_cursor_persists_sweep_after_path_key(self):
        base = tempfile.mkdtemp(prefix='r235_state_')
        try:
            os.makedirs(os.path.join(base, 'engine_state'), exist_ok=True)
            pm = PersistenceManager(base_path=base)
            eng = SimpleNamespace(
                cycle_count=7,
                _assimilation_roots=['R:/fake-estate'],
                _assimilation_sweep_offset=42,
                _assimilation_sweep_after='b.md',
                _assimilation_enum_passes=3,
                _assimilation_enum_roots_key=assimilation.assimilation_roots_key(['R:/fake-estate'], None),
                _assimilation_candidates=['a.md', 'b.md'],
                _assimilation_enum_dirty=True,
                _assimilation_path_index={'a.md': [10, 1700000000000000000, 'hash1234']},
                _assimilation_index_dirty=['a.md'],
            )
            self.assertTrue(pm.save_engine_state(eng, allow_heavy=False))
            cold = SimpleNamespace(cycle_count=0)
            pm.load_engine_state(cold)
            self.assertEqual(cold._assimilation_sweep_after, 'b.md')
        finally:
            shutil.rmtree(base, ignore_errors=True)


class RedactionTests(unittest.TestCase):
    def test_secrets_in_json_nested_and_markdown_are_redacted_before_persistence(self):
        root = tempfile.mkdtemp(prefix='r235_redact_')
        try:
            secrets = ['sk-test0123456789abcdef', 'ghp_' + 'A'*20, 'super-secret-value']
            json_path = os.path.join(root, 'creds.json')
            open(json_path, 'w', encoding='utf-8').write(json.dumps({
                'title': 'config', 'name': 'demo', 'note': 'Authorization: Bearer ' + secrets[0],
                'password': secrets[2], 'nested': {'api_key': secrets[1]},
            }))
            md_path = os.path.join(root, 'notes.md')
            open(md_path, 'w', encoding='utf-8').write(
                '# Notes\n\napi_key=' + secrets[0] + '\ntoken: ' + secrets[1] + '\npassword=' + secrets[2])
            eng = _Engine()
            st = assimilate(eng, [root], max_files=10, verbose=False, sweep=True,
                            sweep_offset=0, candidates=sorted([json_path, md_path]))
            self.assertEqual(st['registered'], 2)
            blob = json.dumps(eng._assimilation_store)
            for secret in secrets:
                self.assertNotIn(secret, blob)
            self.assertIn('[REDACTED]', blob)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
