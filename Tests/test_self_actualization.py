"""R221 end-to-end self-actualization verification.

These specs deliberately place the synthetic estate inside the repository tree.
EstateScanner skips anything whose path contains 'Temp'/'Cache'/'AppData', so a
fixture created with tempfile's default location is silently scanned as empty;
that would make an end-to-end check vacuous.  All persistence is redirected to a
per-test temporary base path, never to the live FabricaUltima engine_state.
"""

import _test_state  # noqa: F401  R231: isolate engine_state in tests
import json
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

_SOURCES = {
    "alpha.py": "def greet(x):\n    return x\n\nclass Alpha:\n    def run(self):\n        return greet(1)\n",
    "beta.py": "def compute(x):\n    return x * 2\n\nclass Beta:\n    def step(self):\n        return compute(2)\n",
    "gamma.py": "def describe(x):\n    return str(x)\n\nclass Gamma:\n    def show(self):\n        return describe(3)\n",
}


class IsolatedPersistence:
    consolidation_active = False

    def __init__(self):
        self.events = []

    def load_engine_state(self, engine):
        return False

    def save_engine_state(self, engine):
        self.events.append("save_engine_state")
        return True

    def save_cycle_checkpoint(self, engine, cycle, stats):
        self.events.append(("save_cycle_checkpoint", cycle))
        return True


class SelfActualizationEndToEndTests(unittest.TestCase):
    """A prepared estate must produce measured evidence and replayable continuity."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix=".r221_fixture_", dir=str(REPO_ROOT)))
        self.estate = self.root / "estate"
        self.estate.mkdir()
        for name, body in _SOURCES.items():
            (self.estate / name).write_text(body, encoding="utf-8")
        self.ledger = self.root / "cycle_ledger.jsonl"
        self.state_base = self.root / "state_base"
        self.state_base.mkdir()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _real_persistence_factory(self, *args, **kwargs):
        # Engine calls PersistenceManager() with no arguments and keeps the
        # default base path. Redirect that constructor to the per-test base.
        return PersistenceManager(str(self.state_base))

    def _read_ledger(self):
        if not self.ledger.exists():
            return []
        return [json.loads(line) for line in self.ledger.read_text(encoding="utf-8").splitlines() if line.strip()]

    def test_distilled_estate_becomes_downstream_measured_evidence(self):
        with mock.patch.object(ai, "PersistenceManager", IsolatedPersistence):
            engine = ai.AutonomousReconciliationEngine(
                estate_roots=[str(self.estate)],
                source_roots=[str(self.estate)],
                ledger_path=str(self.ledger),
            )
            self.assertEqual(engine.scanner.files_scanned, len(_SOURCES))
            initial_names = {
                comp.name for comp in engine.scanner.components.values()
            }
            first = engine.run_cycle()
            second = engine.run_cycle()

            # R239: an adapter that only wraps the input in constant affixes
            # is not task-grounded evidence. The estate's auto-generated
            # adapters are therefore rejected, and the honest measured score
            # is zero while the exploratory hypothesis still relaxes upward.
            all_morphs = engine._get_all_morphisms()
            measured = [m for m in all_morphs if m.proven]
            rejected = [m for m in all_morphs
                        if (m.metadata or {}).get("acceptance_state") == "rejected"]
            self.assertEqual(measured, [],
                             "trivial wrapper adapters must not be marked proven")
            self.assertTrue(any(
                (m.metadata or {}).get("acceptance_reason") == "trivial_wrapper_only"
                for m in rejected))
            self.assertEqual(second.excelsior_fidelity, 0.0)
            self.assertIsNotNone(second.excelsior_hypothesis_fidelity)
            self.assertGreater(second.excelsior_hypothesis_fidelity, 0.0)
            self.assertTrue(
                all((m.metadata or {}).get("provenance") != "relaxation-seed" for m in measured),
                "relaxation seed morphisms must never enter measured evidence",
            )
            # R240: with no proven parent route, synthesis is honestly zero
            # (bounded, never phantom capabilities).
            self.assertGreaterEqual(second.synthesis_count, 0)
            self.assertLessEqual(second.synthesis_count,
                                 engine.MAX_SYNTHESIS_PER_CYCLE)
            if second.synthesis_count == 0:
                self.assertFalse(any("_synthesis" in n for n in engine.transfer_engine.capability_index))
            self.assertGreater(second.monsters_detected, 0)

            entries = self._read_ledger()
            self.assertEqual([e["cycle"] for e in entries], [1, 2])
            self.assertEqual(entries[-1]["cycle"], engine.cycle_count)
            self.assertAlmostEqual(entries[-1]["evidence"]["fidelity"], second.excelsior_fidelity)
            self.assertEqual(entries[-1]["evidence"]["measured_morphisms"], len(measured))

    def test_ledger_replay_and_restart_continuity(self):
        with mock.patch.object(ai, "PersistenceManager", self._real_persistence_factory):
            engine = ai.AutonomousReconciliationEngine(
                estate_roots=[str(self.estate)],
                source_roots=[str(self.estate)],
                ledger_path=str(self.ledger),
            )
            results = [engine.run_cycle() for _ in range(5)]
            caps_before = len(engine.transfer_engine.capability_index)
            morphs_before = len(engine._get_all_morphisms())
            fidelity_before = engine._measured_fidelity()
            self.assertGreaterEqual(caps_before, 3)
            self.assertGreater(morphs_before, 3)

            first_entries = self._read_ledger()
            self.assertEqual([e["cycle"] for e in first_entries], [1, 2, 3, 4, 5])
            # R222: heavy persistence (every 5th cycle) consolidates dead-end
            # synthesis BEFORE evidence is measured, so the ledger, the returned
            # result and the live persisted state all report the same fidelity.
            for entry, result in zip(first_entries, results):
                self.assertAlmostEqual(entry["excelsior_fidelity"], entry["evidence"]["fidelity"])
                self.assertAlmostEqual(entry["excelsior_fidelity"], result.excelsior_fidelity)
            self.assertAlmostEqual(first_entries[-1]["excelsior_fidelity"], fidelity_before)
            self.assertAlmostEqual(results[-1].excelsior_fidelity, fidelity_before)

        # Restart against the same persisted state: cycle count, capabilities,
        # morphisms and measured fidelity must survive; the next cycle appends
        # one more ledger entry rather than restarting at cycle 1.
        with mock.patch.object(ai, "PersistenceManager", self._real_persistence_factory):
            resumed = ai.AutonomousReconciliationEngine(
                estate_roots=[str(self.estate)],
                source_roots=[str(self.estate)],
                ledger_path=str(self.ledger),
            )
            self.assertEqual(resumed.cycle_count, 5)
            self.assertGreaterEqual(len(resumed.transfer_engine.capability_index), caps_before)
            self.assertGreaterEqual(len(resumed._get_all_morphisms()), morphs_before)
            self.assertAlmostEqual(resumed._measured_fidelity(), fidelity_before, places=9)

            sixth = resumed.run_cycle()
            self.assertEqual(sixth.cycle, 6)

        entries = self._read_ledger()
        self.assertEqual([e["cycle"] for e in entries], [1, 2, 3, 4, 5, 6])
        self.assertAlmostEqual(entries[-1]["excelsior_fidelity"], sixth.excelsior_fidelity)
        # R239: wrapper adapters are not measured evidence.
        self.assertEqual(entries[-1]["evidence"]["measured_morphisms"], 0)


if __name__ == "__main__":
    unittest.main()
