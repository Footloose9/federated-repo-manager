"""Tests for the vault-only refresh of the librarian and RAG indexes.

The librarian index and the lexical RAG index are fingerprinted over estate+vault. These tests
pin that ``sync_vault`` rebuilds ONLY the vault rows/chunks (estate rows stay byte-identical),
only writes when the vault side changed, and is deterministic across repeated runs.
"""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from Core.knowledge_layer_sync import sync_vault


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _estate_row():
    return {"path": r"C:\fake\estate\Core\x.py", "rel": "Core/x.py", "kind": "estate",
            "role": "code", "size": 10, "mtime": "2026-01-01T00:00:00+00:00", "sha256": "A" * 64}


def _estate_chunk():
    return {"path": r"C:\fake\estate\Core\x.py", "idx": 0, "text": "estate " * 60}


class KnowledgeLayerSyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.engine = root / "engine"
        self.vault = root / "vault"
        self.engine.mkdir()
        self.vault.mkdir()
        (self.vault / "note_a.md").write_text("alpha " * 80, encoding="utf-8")
        (self.vault / "note_b.md").write_text("bravo " * 80, encoding="utf-8")
        (self.vault / "sub").mkdir()
        (self.vault / "sub" / "note_c.md").write_text("charlie " * 80, encoding="utf-8")
        (self.vault / "image.bin").write_bytes(b"\x00\x01\x02")
        self.lib = self.engine / "estate_librarian.jsonl"
        self.lib.write_text(
            json.dumps(_estate_row()) + "\n" +
            json.dumps({"path": str(self.vault / "note_a.md"), "rel": "note_a.md", "kind": "vault",
                        "role": "doc", "size": 1, "mtime": "", "sha256": "stale"}) + "\n",
            encoding="utf-8")
        (self.engine / "estate_librarian_summary.json").write_text(
            json.dumps({"estate": r"C:\fake\estate", "vault": str(self.vault), "file_count": 2}),
            encoding="utf-8")
        self.rag = self.engine / "estate_rag.jsonl"
        self.rag.write_text(
            json.dumps({"path": str(self.vault / "note_a.md"), "idx": 0, "text": "stale " * 60}) + "\n" +
            json.dumps(_estate_chunk()) + "\n",
            encoding="utf-8")
        (self.engine / "estate_rag.jsonl.meta.json").write_text(json.dumps({"N": 2}), encoding="utf-8")
        self.now = "2026-01-02T03:04:05+00:00"

    def tearDown(self):
        self.tmp.cleanup()

    def _sync(self, now=None):
        return sync_vault(engine_dir=str(self.engine), vault_dir=str(self.vault), now=now or self.now)

    def test_missing_vault_rows_are_added_estate_rows_untouched(self):
        rep = self._sync()
        self.assertTrue(rep["ok"])
        self.assertTrue(rep["changed"])
        rows = [json.loads(x) for x in self.lib.read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertEqual(rows[0], _estate_row())
        vault_rows = [r for r in rows if r["kind"] == "vault"]
        self.assertEqual([r["rel"] for r in vault_rows],
                         ["image.bin", "note_a.md", "note_b.md", os.path.join("sub", "note_c.md")])
        self.assertEqual(len(rows), 5)
        summary = json.loads((self.engine / "estate_librarian_summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["file_count"], 5)
        self.assertEqual(summary["by_kind"], {"estate": 1, "vault": 4})
        self.assertEqual(summary["by_role"]["code"], 1)
        self.assertEqual(summary["generated"], self.now)
        self.assertEqual(rep["librarian"]["vault_markdown"], 3)

    def test_vault_rows_include_non_markdown_files_and_hashes(self):
        self._sync()
        rows = [json.loads(x) for x in self.lib.read_text(encoding="utf-8").splitlines() if x.strip()]
        vault_rows = [r for r in rows if r["kind"] == "vault"]
        self.assertEqual(len(vault_rows), 4)
        self.assertTrue(all(len(r["sha256"]) == 64 for r in vault_rows))

    def test_rag_rebuilds_vault_chunks_and_preserves_estate_chunks(self):
        rep = self._sync()
        self.assertTrue(rep["rag"]["changed"])
        chunks = [json.loads(x) for x in self.rag.read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertEqual(chunks[-1], _estate_chunk())
        vchunks = chunks[:-1]
        self.assertEqual({Path(c["path"]).name for c in vchunks}, {"note_a.md", "note_b.md", "note_c.md"})
        meta = json.loads((self.engine / "estate_rag.jsonl.meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["N"], len(chunks))
        self.assertEqual(meta["mode"], "lexical")
        self.assertEqual(meta["scope"], "estate+vault")
        self.assertTrue(meta["noise_excluded"])
        self.assertEqual(meta["files"], 4)

    def test_second_run_is_a_noop_that_writes_nothing(self):
        self._sync()
        lib_hash, rag_hash = _sha(self.lib), _sha(self.rag)
        meta_hash = _sha(self.engine / "estate_rag.jsonl.meta.json")
        rep = self._sync(now="2026-06-06T06:06:06+00:00")
        self.assertFalse(rep["changed"])
        self.assertFalse(rep["librarian"]["changed"])
        self.assertFalse(rep["rag"]["changed"])
        self.assertEqual(_sha(self.lib), lib_hash)
        self.assertEqual(_sha(self.rag), rag_hash)
        self.assertEqual(_sha(self.engine / "estate_rag.jsonl.meta.json"), meta_hash)
        summary = json.loads((self.engine / "estate_librarian_summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["generated"], self.now)

    def test_edited_note_changes_only_its_row_and_is_then_stable(self):
        self._sync()
        lib_before = self.lib.read_text(encoding="utf-8").splitlines()
        (self.vault / "note_b.md").write_text("bravo updated " * 80, encoding="utf-8")
        rep = self._sync(now="2026-02-02T00:00:00+00:00")
        self.assertTrue(rep["changed"])
        lib_after = self.lib.read_text(encoding="utf-8").splitlines()
        changed = [a for a, b in zip(lib_after, lib_before) if a != b]
        self.assertEqual(len(changed), 1)
        self.assertIn("note_b.md", changed[0])
        self.assertFalse(self._sync(now="2027-01-01T00:00:00+00:00")["changed"])

    def test_missing_vault_root_fails_without_touching_indexes(self):
        lib_hash = _sha(self.lib)
        rep = sync_vault(engine_dir=str(self.engine), vault_dir=str(self.vault / "nope"))
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["stage"], "vault")
        self.assertEqual(_sha(self.lib), lib_hash)

    def test_cycle_hook_reports_status_and_tracks_last_cycle(self):
        from Core.autonomous_integration import AutonomousReconciliationEngine
        fake = SimpleNamespace(_knowledge_sync_enabled=True, _knowledge_sync_every=1,
                               _knowledge_sync_last_cycle=None, _knowledge_sync_last_status=None)
        result = SimpleNamespace(cycle=7)
        with mock.patch("Core.knowledge_layer_sync.sync_vault",
                        return_value={"ok": True, "changed": False,
                                      "librarian": {"vault_rows": 46}, "rag": {"vault_chunks": 200}}):
            AutonomousReconciliationEngine._sync_knowledge_after_cycle(fake, result)
        self.assertEqual(fake._knowledge_sync_last_cycle, 7)
        self.assertEqual(fake._knowledge_sync_last_status["librarian"], 46)
        self.assertTrue(fake._knowledge_sync_last_status["ok"])

    def test_cycle_hook_is_off_until_enabled(self):
        from Core.autonomous_integration import AutonomousReconciliationEngine
        fake = SimpleNamespace()
        with mock.patch("Core.knowledge_layer_sync.sync_vault") as m:
            AutonomousReconciliationEngine._sync_knowledge_after_cycle(fake, SimpleNamespace(cycle=1))
        m.assert_not_called()


if __name__ == "__main__":
    unittest.main()
