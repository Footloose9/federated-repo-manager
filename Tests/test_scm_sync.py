import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Core.recomposition import lexicon, scm_sync

REPO = Path(__file__).resolve().parent.parent
LEX = REPO / "engine_state" / "lexicon.jsonl"


@unittest.skipUnless(LEX.is_file(), "no seeded lexicon.jsonl in repo")
class ScmSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fabricascm_"))
        (self.tmp / "engine_state").mkdir()
        shutil.copy2(LEX, self.tmp / "engine_state" / "lexicon.jsonl")
        self.store = lexicon.Store(self.tmp / "engine_state" / "lexicon.jsonl", create=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sync_projects_every_definition_and_edge(self):
        st = scm_sync.sync(self.tmp)
        self.assertTrue(st["ok"], st)
        self.assertEqual(st["definitions"], len(self.store.definitions))
        self.assertEqual(st["relations"], len(self.store.edges))
        doc = json.loads(scm_sync.out_path(self.tmp).read_text(encoding="utf-8"))
        ents = doc["dictionary"]["entries"]
        for term, row in self.store.definitions.items():
            e = ents[scm_sync.cm.normalize_term(term)]
            self.assertEqual(e["canonical"]["text"], row["statement"])
            self.assertIn(e["state"], scm_sync.STATES)

    def test_legacy_concept_store_is_not_required(self):
        # no concept_store.json in the temp repo; the layer must still build
        self.assertFalse((self.tmp / "engine_state" / "concept_store.json").exists())
        self.assertTrue(scm_sync.sync(self.tmp)["ok"])

    def test_projection_is_byte_deterministic(self):
        scm_sync.sync(self.tmp)
        p = scm_sync.out_path(self.tmp)
        a = hashlib.sha256(p.read_bytes()).hexdigest()
        scm_sync.sync(self.tmp)
        b = hashlib.sha256(p.read_bytes()).hexdigest()
        self.assertEqual(a, b)

    def test_tampered_layer_is_detected_not_rewritten_by_status(self):
        scm_sync.sync(self.tmp)
        p = scm_sync.out_path(self.tmp)
        doc = json.loads(p.read_text(encoding="utf-8"))
        first = sorted(doc["dictionary"]["entries"])[0]
        doc["dictionary"]["entries"][first]["canonical"]["text"] = "tampered"
        p.write_text(json.dumps(doc), encoding="utf-8")
        before = p.read_bytes()
        st = scm_sync.status(self.tmp)
        self.assertFalse(st["ok"])
        self.assertEqual(p.read_bytes(), before)  # status is read-only

    def test_status_is_read_only_when_file_missing(self):
        st = scm_sync.status(self.tmp)
        self.assertFalse(st["ok"])
        self.assertFalse(scm_sync.out_path(self.tmp).exists())

    def test_lexicon_is_untouched(self):
        before = hashlib.sha256((self.tmp / "engine_state" / "lexicon.jsonl").read_bytes()).hexdigest()
        scm_sync.sync(self.tmp)
        after = hashlib.sha256((self.tmp / "engine_state" / "lexicon.jsonl").read_bytes()).hexdigest()
        self.assertEqual(before, after)

    def test_unknown_state_is_not_promoted(self):
        self.assertEqual(scm_sync._state("SOURCE_ATTESTED"), "SOURCE_ASSERTED")
        self.assertEqual(scm_sync._state("weird"), "UNRESOLVED")


if __name__ == "__main__":
    unittest.main()
