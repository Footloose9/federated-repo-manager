"""R224 autonomous self-drive chain and proven-fidelity trend specs.

The chain is exercised on a synthetic estate inside the repository tree with
no-op persistence so the live FabricaUltima engine_state is never touched.
Only proven (executed) morphisms may score the trend; the relaxation
hypothesis is recorded separately and is barred from scoring.
"""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import Core.autonomous_integration as ai
from Core.self_drive import SelfDriveChain, summarize_trend

REPO_ROOT = Path(__file__).resolve().parents[1]

_SOURCES = {
    "alpha.py": "def greet(x):\n    return x\n\nclass Alpha:\n    def run(self):\n        return greet(1)\n",
    "beta.py": "def compute(x):\n    return x * 2\n\nclass Beta:\n    def step(self):\n        return compute(2)\n",
    "gamma.py": "def describe(x):\n    return str(x)\n\nclass Gamma:\n    def show(self):\n        return describe(3)\n",
}


class IsolatedPersistence:
    consolidation_active = False

    def load_engine_state(self, engine):
        return False

    def save_engine_state(self, engine, *args, **kwargs):
        return True

    def save_cycle_checkpoint(self, engine, cycle, stats):
        return True


def _read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


class SelfDriveChainSpecs(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix=".r224_fixture_", dir=str(REPO_ROOT)))
        self.estate = self.root / "estate"
        self.estate.mkdir()
        for name, body in _SOURCES.items():
            (self.estate / name).write_text(body, encoding="utf-8")
        self.trend = self.root / "self_drive_trend.jsonl"

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_chain_schedules_cycles_records_measured_trend_and_consumes_synthesis(self):
        slept = []
        with mock.patch.object(ai, "PersistenceManager", IsolatedPersistence):
            engine = ai.AutonomousReconciliationEngine(estate_roots=[str(self.estate)])
            initial_names = {cap.name for cap in engine.transfer_engine.capability_index.values()}
            chain = SelfDriveChain(engine, self.trend, interval=1.25, sleep=slept.append)

            summary = chain.run(2)

            self.assertEqual(slept, [1.25], "interval must schedule exactly the gap between cycles")
            self.assertEqual(summary["cycles_run"], 2)
            self.assertTrue(summary["hypothesis_barred_from_scoring"])

            entries = _read_jsonl(self.trend)
            self.assertEqual([e["cycle"] for e in entries], [1, 2])
            results = [engine._get_all_morphisms()]  # current live morphism table
            proven = [m for m in results[0] if m.proven]

            # The recorded trend payload carries measured and hypothesis channels separately.
            for entry in entries:
                self.assertIn("measured_fidelity", entry)
                self.assertIn("hypothesis_fidelity", entry)
                self.assertIn("proven_morphisms", entry)
                self.assertGreaterEqual(entry["proven_morphisms"], 3)
            # Recompute the last entry directly from the live proven table.
            self.assertAlmostEqual(entries[-1]["measured_fidelity"], engine._measured_fidelity(), places=9)
            self.assertEqual(entries[-1]["proven_morphisms"], len(proven))
            self.assertAlmostEqual(entries[-1]["hypothesis_fidelity"], 0.99, places=9)
            self.assertNotAlmostEqual(entries[-1]["hypothesis_fidelity"], entries[-1]["measured_fidelity"], places=3)

            # Trend summary scores measured evidence only.
            self.assertAlmostEqual(summary["latest_measured_fidelity"], entries[-1]["measured_fidelity"], places=9)
            self.assertAlmostEqual(summary["best_measured_fidelity"], max(e["measured_fidelity"] for e in entries), places=9)
            self.assertNotAlmostEqual(summary["latest_measured_fidelity"], 0.99, places=3)
            self.assertGreater(summary["latest_proven_morphisms"], 0)

            # A capability synthesized in cycle 1 is consumed as a proven
            # morphism endpoint after cycle 2, from a scanned-estate source.
            synthesized_after_1 = {
                cap.name for cap in engine.transfer_engine.capability_index.values()
            } - initial_names
            self.assertTrue(synthesized_after_1)
            consumed = [
                m for m in proven
                if (m.source_capability.name in initial_names or m.target_capability.name in initial_names)
                and (m.source_capability.name in synthesized_after_1 or m.target_capability.name in synthesized_after_1)
            ]
            self.assertTrue(consumed, "cycle 1 synthesis must reach proven outputs by cycle 2")

    def test_hypothesis_channel_cannot_score_trend_summary(self):
        path = self.root / "crafted.jsonl"
        path.write_text(
            json.dumps({"cycle": 1, "measured_fidelity": 0.20, "hypothesis_fidelity": 0.99, "proven_morphisms": 4}) + "\n"
            + json.dumps({"cycle": 2, "measured_fidelity": 0.40, "hypothesis_fidelity": 0.99, "proven_morphisms": 6}) + "\n",
            encoding="utf-8",
        )
        summary = summarize_trend(path)
        self.assertTrue(summary["hypothesis_barred_from_scoring"])
        self.assertEqual(summary["observations"], 2)
        self.assertAlmostEqual(summary["latest_measured_fidelity"], 0.40)
        self.assertAlmostEqual(summary["first_measured_fidelity"], 0.20)
        self.assertAlmostEqual(summary["measured_fidelity_delta"], 0.20)
        self.assertAlmostEqual(summary["best_measured_fidelity"], 0.40)
        self.assertEqual(summary["latest_proven_morphisms"], 6)


if __name__ == "__main__":
    unittest.main()
