"""Vault knowledge continuity and meaning-ranked retrieval (standing test).

Assimilated notes must survive full engine cycles and process restarts, and a
caller must be able to find them by asking about their content rather than by
guessing their filename.  Fixtures stay inside the repository tree because the
estate scanner ignores paths containing Temp/Cache/AppData.
"""
import _test_state  # noqa: F401  isolate engine_state in tests
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import Core.autonomous_integration as ai
from Core.persistence_manager import PersistenceManager

REPO_ROOT = Path(__file__).resolve().parents[1]

_QUERY = ("anti-patterns and failure modes across many cycles, plus success "
          "patterns that prevented losing state between conversations")


class VaultAssimilationContinuityTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix=".rvault_fixture_", dir=str(REPO_ROOT)))
        self.vault = self.root / "vault"
        (self.vault / "META_LEARNING").mkdir(parents=True)
        (self.vault / "EXCELSIOR").mkdir()
        (self.vault / ".obsidian").mkdir()
        self.target = self.vault / "META_LEARNING" / "PROGRESS_REVIEW.md"
        self.target.write_text(
            "# Delivery Retrospective\n\n"
            "Repeated failure modes across many cycles and the anti-patterns "
            "that were avoided. Success patterns kept working state alive "
            "between conversations instead of losing it when a session ended.\n",
            encoding="utf-8")
        (self.vault / "EXCELSIOR" / "PROGRESS_TRACKER.md").write_text(
            "# Progress Tracker\n\nCycle count: 9\nFidelity: 0.0\n", encoding="utf-8")
        (self.vault / ".obsidian" / "plugin-internals.md").write_text(
            "# Plugin internals\n\nZZZ_OBSIDIAN_CONFIG_ONLY_UNIQUE\n", encoding="utf-8")
        self.estate = self.root / "estate"
        self.estate.mkdir()
        for name, body in {
            "alpha.py": "def alpha(x):\n    return x\n\nclass Alpha:\n    def run(self):\n        return alpha(1)\n",
            "beta.py": "def beta(x):\n    return x * 2\n\nclass Beta:\n    def run(self):\n        return beta(2)\n",
        }.items():
            (self.estate / name).write_text(body, encoding="utf-8")
        self.state_base = self.root / "state"
        self.state_base.mkdir()
        self.ledger = self.root / "cycle_ledger.jsonl"

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _persistence_factory(self, *args, **kwargs):
        return PersistenceManager(str(self.state_base))

    def _engine(self):
        engine = ai.AutonomousReconciliationEngine(
            estate_roots=[str(self.estate)],
            source_roots=[str(self.estate)],
            ledger_path=str(self.ledger),
        )
        engine.configure_assimilation([str(self.vault)])
        return engine

    def _vault_records(self, store):
        return {
            name: rec for name, rec in store.items()
            if str(rec.get("source_path", "")).lower().find(
                os.path.normcase(str(self.vault)).lower()) >= 0
        }

    def test_vault_notes_survive_restart_and_remain_retrievable_by_meaning(self):
        with mock.patch.object(ai, "PersistenceManager", self._persistence_factory):
            engine = self._engine()
            engine.run_cycle()
            first_records = self._vault_records(engine._assimilation_store)
            self.assertEqual(len(first_records), 2,
                             "the two vault notes should be assimilated")
            self.assertFalse(any(
                ".obsidian" in str(r.get("source_path", "")).lower()
                for r in engine._assimilation_store.values()),
                ".obsidian internals must never enter the store")
            engine._persistence.save_engine_state(engine, force=True)

            # A fresh process-like engine loads the persisted store and must
            # answer a conceptual question from content, not from a path.
            restarted = self._engine()
            hits = restarted.retrieve_knowledge(_QUERY, limit=5)
            self.assertTrue(hits, "vault knowledge must be retrievable after restart")
            self.assertEqual(os.path.normcase(hits[0]["source_path"]),
                             os.path.normcase(str(self.target)),
                             f"expected target note, got {hits[:3]}")

            before = {
                name: (rec.get("hash"), rec.get("content_sha256"), rec.get("body"))
                for name, rec in self._vault_records(restarted._assimilation_store).items()
            }
            restarted.run_cycle()
            after = {
                name: (rec.get("hash"), rec.get("content_sha256"), rec.get("body"))
                for name, rec in self._vault_records(restarted._assimilation_store).items()
            }
            self.assertEqual(before, after,
                             "a second full cycle must not lose or alter vault notes")
            restarted._persistence.save_engine_state(restarted, force=True)

            reloaded = self._engine()
            final = self._vault_records(reloaded._assimilation_store)
            self.assertEqual(set(final), set(before))
            self.assertEqual(set(before), set(self._vault_records(reloaded._assimilation_store)))
            hits = reloaded.retrieve_knowledge(_QUERY, limit=5)
            self.assertEqual(os.path.normcase(hits[0]["source_path"]),
                             os.path.normcase(str(self.target)))
        print("ALL VAULT CONTINUITY TESTS PASSED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
