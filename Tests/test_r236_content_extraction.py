"""R236: real content extraction, full-file hashing, and structured records."""
import _test_state  # noqa: F401
import hashlib, json, os, shutil, sys, tempfile, unittest
from pathlib import Path

ROOT = str(Path(__file__).resolve().parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from Core import assimilation as A


class _Caps:
    def __init__(self): self.capability_index = {}


class _Transfer:
    def __init__(self):
        self.capability_index = _Caps().capability_index
    def register_capability(self, cap):
        self.capability_index[cap.name] = cap


class _Engine:
    def __init__(self):
        self.transfer_engine = _Transfer()
        self._assimilation_store = {}
        self._assimilation_path_index = {}
        self._assimilation_index_dirty = []
        self.find_morphisms = lambda *a, **k: []


class R236ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='r236spec_')

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _write(self, name, text):
        p = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        Path(p).write_bytes(text.encode('utf-8'))
        return p

    def test_python_extension_is_eligible(self):
        self.assertIn('.py', A.KNOWLEDGE_EXTS)

    def test_python_record_extracts_symbols_imports_tests_and_lines(self):
        src = ("\"\"\"Module summary.\"\"\"\n"
               "import os\nfrom pathlib import Path\n\n"
               "class Alpha:\n    \"\"\"Alpha doc.\"\"\"\n"
               "    def beta(self):\n        return 1\n\n"
               "def gamma(x):\n    \"\"\"Gamma doc.\"\"\"\n    return x + 1\n\n"
               "def test_gamma_works():\n    assert gamma(1) == 2\n")
        p = self._write('sample.py', src)
        rec = A.distill(p)
        self.assertEqual(rec['schema'], 'assimilation_record_v2')
        self.assertEqual(rec['doc_type'], 'python')
        self.assertEqual(rec['docstring'].strip(), 'Module summary.')
        self.assertEqual(rec['imports'], ['import os', 'from pathlib import Path'])
        names = {s['name']: s for s in rec['symbols']}
        self.assertEqual(names['Alpha']['kind'], 'class')
        self.assertEqual(names['Alpha']['doc'], 'Alpha doc.')
        self.assertIn('Alpha.beta', names)
        self.assertIn('gamma', names)
        self.assertEqual(names['gamma']['line'], 10)
        self.assertEqual(names['gamma']['end_line'], 12)
        self.assertEqual(rec['tests'], ['test_gamma_works'])
        self.assertIn('test_gamma_works', names)
        self.assertEqual(rec['content_sha256'], hashlib.sha256(src.encode('utf-8')).hexdigest())
        self.assertEqual(rec['hash'], rec['content_sha256'])

    def test_full_file_hash_sees_changes_beyond_prefix_window(self):
        prefix = '# Long\n\n' + ('filler line\n' * 2000)
        a = self._write('a.md', prefix + 'TAIL_ALPHA\n')
        b = self._write('b.md', prefix + 'TAIL_BETA\n')
        ra, rb = A.distill(a), A.distill(b)
        self.assertEqual(ra['content_sha256'], hashlib.sha256(Path(a).read_bytes()).hexdigest())
        self.assertEqual(rb['content_sha256'], hashlib.sha256(Path(b).read_bytes()).hexdigest())
        self.assertNotEqual(ra['hash'], rb['hash'])
        eng = _Engine()
        st = A.assimilate(eng, [self.root], max_files=10, verbose=False)
        self.assertEqual(st['registered'], 2)

    def test_chunks_have_char_and_line_offsets(self):
        lines = [f'line {i:05d} ' + ('z' * 40) for i in range(1, 251)]
        p = self._write('long.txt', '\n'.join(lines) + '\n')
        rec = A.distill(p)
        self.assertGreaterEqual(rec['chunk_count'], 3)
        self.assertFalse(rec['chunks_truncated'])
        self.assertEqual(rec['chunks'][0]['char_start'], 0)
        prev_end = 0
        prev_line_end = 0
        for ch in rec['chunks']:
            self.assertEqual(ch['char_start'], prev_end)
            self.assertGreater(ch['char_end'], ch['char_start'])
            self.assertGreaterEqual(ch['line_start'], prev_line_end if prev_line_end else 0)
            self.assertEqual(len(ch['text']), ch['char_end'] - ch['char_start'])
            prev_end = ch['char_end']
            prev_line_end = ch['line_end']
        self.assertEqual(prev_end, len(Path(p).read_text(encoding='utf-8')))

    def test_large_file_chunks_are_bounded_and_marked_truncated(self):
        p = self._write('huge.txt', ''.join(f'{i:06d} ' + ('q' * 60) + '\n' for i in range(1200)))
        rec = A.distill(p)
        self.assertEqual(len(rec['chunks']), A.MAX_STORED_CHUNKS)
        self.assertTrue(rec['chunks_truncated'])
        self.assertGreater(rec['chunk_count'], A.MAX_STORED_CHUNKS)
        self.assertTrue(all(len(c['text']) <= A.MAX_CHUNK_CHARS for c in rec['chunks']))

    def test_markdown_sections_and_citations(self):
        md = '# Top\nIntro line.\n\n## Details\nBody here.\n### Deep\nMore.\n'
        p = self._write('doc.md', md)
        rec = A.distill(p)
        self.assertEqual(rec['doc_type'], 'markdown')
        self.assertEqual([s['title'] for s in rec['sections']], ['Top', 'Details', 'Deep'])
        self.assertEqual([s['line'] for s in rec['sections']], [1, 4, 6])
        self.assertEqual(rec['sections'][0]['level'], 1)
        self.assertTrue(rec['claims'])
        self.assertTrue(all('doc.md#L' in c['citation'] for c in rec['claims']))

    def test_json_and_jsonl_are_fully_structurally_counted(self):
        p = self._write('cfg.json', json.dumps({'alpha': 1, 'nested': {'secret_token': 'abcdef123456'}, 'beta': 'two'}))
        rec = A.distill(p)
        self.assertEqual(rec['doc_type'], 'json')
        self.assertEqual(rec['json_keys'], ['alpha', 'beta', 'nested'])
        self.assertNotIn('abcdef123456', json.dumps(rec))
        q = self._write('rows.jsonl', '{"a": 1}\n{"a": 2}\n{"a": 3}\n')
        recq = A.distill(q)
        self.assertEqual(recq['jsonl_records'], 3)
        self.assertEqual(recq['doc_type'], 'jsonl')

    def test_redaction_before_persistence_in_symbols_claims_and_chunks(self):
        token = 'sk-' + 'A1b2C3d4E5f6G7h8I9j0'
        md = '# Note\napi_key: ' + token + '\npassword = hunter2222\n'
        p1 = self._write('secret.md', md)
        py = '"""Uses password = hunter2222."""\nAPI_KEY = "' + token + '"\n'
        p2 = self._write('secret.py', py)
        for p in (p1, p2):
            rec = A.distill(p)
            dumped = json.dumps(rec)
            self.assertNotIn(token, dumped)
            self.assertNotIn('hunter2222', dumped)
            self.assertIn('[REDACTED]', dumped)

    def test_default_roots_include_repo_source_directories(self):
        for name in ('Core', 'Scripts', 'Tests', 'Docs', 'Knowledge'):
            os.makedirs(os.path.join(self.root, name), exist_ok=True)
        roots = A.assimilation_roots_for_estate(self.root)
        self.assertEqual([os.path.basename(r) for r in roots], ['Core', 'Scripts', 'Tests', 'Docs', 'Knowledge'])


if __name__ == '__main__':
    unittest.main()
