"""Core -> vault post-cycle projection (standing contract test).

A completed cycle must refresh the three EXCELSIOR read-contract notes and the
bounded link block in INDEX.md from the live engine snapshot, and the hook must
remain idempotent and preserve unrelated vault content.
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
import Core.vault_projection as vp
from Core.persistence_manager import PersistenceManager

REPO_ROOT = Path(__file__).resolve().parents[1]
SENTINEL = "CANONICAL_HUD_SENTINEL_FOR_PROJECTION_TEST"


class VaultPostCycleProjectionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix=".rproj_fixture_", dir=str(REPO_ROOT)))
        self.vault = self.root / "vault"
        (self.vault / "EXCELSIOR").mkdir(parents=True)
        (self.vault / ".obsidian").mkdir()
        (self.vault / "META_LEARNING").mkdir()
        self.user_note = self.vault / "META_LEARNING" / "PROGRESS_REVIEW.md"
        self.user_note.write_text(
            "# User Progress Review\n\nRepeated failure modes across many cycles; "
            "anti-patterns and success patterns preserved between conversations.\n",
            encoding="utf-8")
        self.index = self.vault / "INDEX.md"
        self.index.write_text(
            "# Fabrica Ultima Obsidian Vault — Master Index\n\n"
            "## 19 Faculty Tags (primary organization)\n- **EXCELSIOR**\n",
            encoding="utf-8")
        self.estate = self.root / "estate"
        self.estate.mkdir()
        (self.estate / "alpha.py").write_text(
            "def alpha(x):\n    return x\n\nclass Alpha:\n    def run(self):\n        return alpha(1)\n",
            encoding="utf-8")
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
        engine.configure_vault_projection(str(self.vault), estate_root=str(self.estate))
        return engine

    def test_run_cycle_projects_notes_links_and_preserves_vault(self):
        with mock.patch.object(ai, "PersistenceManager", self._persistence_factory), \
             mock.patch.object(vp, "_render_canonical_hud",
                               return_value=f"# Operating HUD\n\n{SENTINEL}\n"):
            engine = self._engine()
            result = engine.run_cycle()

        progress = self.vault / vp.PROGRESS_REL
        hud = self.vault / vp.HUD_REL
        integration = self.vault / vp.INTEGRATION_REL
        for path in (progress, hud, integration):
            self.assertTrue(path.is_file(), f"missing projection note: {path}")

        progress_text = progress.read_text(encoding="utf-8")
        self.assertIn(f"| Cycle | `{result.cycle}` |", progress_text)
        self.assertIn("Vault-origin records", progress_text)
        self.assertIn("| Vault-origin records | `2` |", progress_text,
                      "only the two pre-projection vault notes should be ingested")

        hud_text = hud.read_text(encoding="utf-8")
        self.assertIn("Post-cycle runtime snapshot", hud_text)
        self.assertIn(SENTINEL, hud_text)
        self.assertEqual(hud_text.count("# Operating HUD"), 1)

        integration_text = integration.read_text(encoding="utf-8")
        self.assertIn("retrieve_knowledge", integration_text)
        self.assertIn("configure_vault_projection", integration_text)
        self.assertIn("Post-cycle guarantee", integration_text)

        index_text = self.index.read_text(encoding="utf-8")
        self.assertEqual(index_text.count(vp.LINK_START), 1)
        self.assertEqual(index_text.count(vp.LINK_END), 1)
        for target in ("EXCELSIOR/PROGRESS_TRACKER.md",
                       "EXCELSIOR/OPERATING_HUD.md",
                       "EXCELSIOR/CORE_INTEGRATION.md"):
            self.assertIn(f"]({target})", index_text)

        self.assertEqual(self.user_note.read_text(encoding="utf-8"),
                         "# User Progress Review\n\nRepeated failure modes across many "
                         "cycles; anti-patterns and success patterns preserved between "
                         "conversations.\n")
        self.assertEqual(
            [p.name for p in (self.vault / ".obsidian").iterdir()], [],
            "projection must not touch .obsidian internals")

    def test_projection_is_idempotent_for_index_and_notes(self):
        with mock.patch.object(ai, "PersistenceManager", self._persistence_factory), \
             mock.patch.object(vp, "_render_canonical_hud",
                               return_value=f"# Operating HUD\n\n{SENTINEL}\n"):
            engine = self._engine()
            result = engine.run_cycle()
            self.assertEqual(engine._vault_projection_last_status.get("cycle"),
                             result.cycle)
            index_once = self.index.read_text(encoding="utf-8")
            snapshot = engine._vault_projection_last_status
            engine._project_vault_after_cycle(result)
            index_twice = self.index.read_text(encoding="utf-8")

        self.assertEqual(index_once, index_twice,
                         "re-projecting the same cycle must not duplicate links")
        self.assertEqual(index_twice.count(vp.LINK_START), 1)
        self.assertEqual(
            engine._vault_projection_last_status.get("written"),
            snapshot.get("written"))
        for rel in (vp.PROGRESS_REL, vp.HUD_REL, vp.INTEGRATION_REL):
            self.assertTrue((self.vault / rel).is_file())

    def test_projection_throttle_respects_every_n(self):
        calls = []

        def fake_project(engine, result, *, vault_root, estate_root=None):
            calls.append((result.cycle, vault_root))
            return {"cycle": result.cycle, "projected_at_utc": "t",
                    "written": [], "snapshot": {}}

        with mock.patch("Core.vault_projection.project_core_to_vault",
                        side_effect=fake_project):
            engine = object.__new__(ai.AutonomousReconciliationEngine)
            engine.cycle_count = 10
            engine.configure_vault_projection(str(self.vault), every=2)
            first = mock.Mock(cycle=10)
            second = mock.Mock(cycle=11)
            third = mock.Mock(cycle=12)
            engine._project_vault_after_cycle(first)
            engine._project_vault_after_cycle(second)
            engine._project_vault_after_cycle(third)
        self.assertEqual([c[0] for c in calls], [10, 12])


if __name__ == "__main__":
    unittest.main(verbosity=2)
