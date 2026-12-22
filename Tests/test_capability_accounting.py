"""Capability accounting tests: published counters come from the AST
inventory, the evidence-index size is carried separately, and the legacy
lineage counter is corrected idempotently."""
import json
import tempfile
import types
import unittest
from pathlib import Path

import _test_state  # noqa: F401  (isolates engine state base)

from Core import capability_accounting as ca
from Core.persistence_manager import PersistenceManager


def _mini_repo(root: Path) -> None:
    (root / "Core" / "pkg").mkdir(parents=True)
    (root / "Faculties").mkdir()
    (root / "Tests").mkdir()
    (root / "Core" / "pkg" / "alpha.py").write_text(
        "def run():\n    return 1\n", encoding="utf-8")
    (root / "Core" / "pkg" / "beta.py").write_text(
        "def helper():\n    return 2\n", encoding="utf-8")
    (root / "Faculties" / "gamma.py").write_text(
        "def _private():\n    return 3\n", encoding="utf-8")
    (root / "Tests" / "test_alpha.py").write_text(
        "from Core.pkg import alpha\n", encoding="utf-8")


class TestCapabilityAccounting(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="cap_acct_")
        self.repo = Path(self._td.name) / "repo"
        self.repo.mkdir()
        _mini_repo(self.repo)

    def tearDown(self):
        self._td.cleanup()

    def test_verified_counts_come_from_ast_inventory(self):
        v = ca.verified_counts(self.repo)
        # alpha + beta have public callables; gamma does not
        self.assertEqual(v["capabilities_count"], 2)
        self.assertEqual(v["modules_total"], 3)
        self.assertEqual(v["capabilities_tested"], 1)
        self.assertEqual(v["capability_basis"], ca.BASIS)

    def test_evidence_size_is_kept_distinct_from_capabilities(self):
        out = ca.publish_counts(162000, self.repo)
        self.assertEqual(out["capabilities_count"], 2)
        self.assertEqual(out["evidence_index_count"], 162000)
        self.assertNotEqual(out["capabilities_count"],
                            out["evidence_index_count"])

    def test_checkpoint_publishes_verified_counts(self):
        state_base = Path(self._td.name) / "base"
        state_base.mkdir()
        pm = PersistenceManager(base_path=str(state_base))
        engine = types.SimpleNamespace(
            transfer_engine=types.SimpleNamespace(
                capability_index={f"cap-{i}": object() for i in range(1000)},
                morphisms={"m": [1, 2]},
            ),
            _excelsior_convergence=None,
        )
        self.assertTrue(pm.save_cycle_checkpoint(engine, 7, {"treasures": 0}))
        saved = json.loads(
            (Path(pm.state_dir) / "checkpoint_cycle_7.json").read_text(
                encoding="utf-8"))
        live = ca.verified_counts()  # live repo, the default derivation root
        self.assertEqual(saved["capabilities_count"],
                         live["capabilities_count"])
        self.assertEqual(saved["evidence_index_count"], 1000)
        self.assertEqual(saved["capabilities_tested"],
                         live["capabilities_tested"])
        self.assertEqual(saved["capability_basis"], ca.BASIS)

    def test_legacy_lineage_correction_is_idempotent(self):
        legacy = Path(self._td.name) / "lineage.json"
        legacy.write_text(json.dumps({
            "current_capabilities": 42722,
            "current_generation": 120,
        }), encoding="utf-8")
        first = ca.correct_legacy_lineage(legacy, self.repo)
        second = ca.correct_legacy_lineage(legacy, self.repo)
        data = json.loads(legacy.read_text(encoding="utf-8"))
        self.assertEqual(data["current_capabilities"], 2)
        self.assertEqual(data["legacy_evidence_corpus_count"], 42722)
        self.assertEqual(data["current_generation"], 120)
        self.assertEqual(first, second)
        self.assertEqual(data["capability_accounting"]["evidence_index_count"],
                         42722)


if __name__ == "__main__":
    unittest.main()
