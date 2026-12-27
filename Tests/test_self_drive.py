"""R224 autonomous self-drive chain and proven-fidelity trend specs.

The chain is exercised on a synthetic estate inside the repository tree with
no-op persistence so the live FabricaUltima engine_state is never touched.
Only proven (executed) morphisms may score the trend; the relaxation
hypothesis is recorded separately and is barred from scoring.
"""

import _test_state  # noqa: F401  R231: isolate engine_state in tests
import io
import json
import shutil
import sys
import tempfile
import types
import unittest
import contextlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import Core.autonomous_integration as ai
import Core.self_drive as self_drive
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
            engine = ai.AutonomousReconciliationEngine(
                estate_roots=[str(self.estate)], source_roots=[str(self.estate)]
            )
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
                # R239: generated affix wrappers are rejected, so proven is 0.
            self.assertEqual(entry["proven_morphisms"], 0)
            # Recompute the last entry directly from the live proven table.
            self.assertAlmostEqual(entries[-1]["measured_fidelity"], engine._measured_fidelity(), places=9)
            self.assertEqual(entries[-1]["proven_morphisms"], len(proven))
            self.assertAlmostEqual(entries[-1]["hypothesis_fidelity"], 0.99, places=9)
            self.assertNotAlmostEqual(entries[-1]["hypothesis_fidelity"], entries[-1]["measured_fidelity"], places=3)

            # Trend summary scores measured evidence only.
            self.assertAlmostEqual(summary["latest_measured_fidelity"], entries[-1]["measured_fidelity"], places=9)
            self.assertAlmostEqual(summary["best_measured_fidelity"], max(e["measured_fidelity"] for e in entries), places=9)
            self.assertNotAlmostEqual(summary["latest_measured_fidelity"], 0.99, places=3)
            # R239: wrapper adapters are not measured evidence.
            self.assertEqual(summary["latest_proven_morphisms"], 0)

            # R239: synthesized capability wrappers are rejected by task-
            # grounded acceptance, so the honest proven set stays empty.
            self.assertEqual(proven, [])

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


class _FakeEngine:
    """Records configuration wiring without touching persistence or live state."""

    last = None

    def __init__(self, estate_roots=None, ledger_path=None, **kwargs):
        self.estate_roots = list(estate_roots or [])
        self.ledger_path = ledger_path
        self.transfer_engine = types.SimpleNamespace(capability_index={})
        self.assimilation_calls = []
        self.concept_model_calls = 0
        self.vault_projection_calls = []
        self.weave_projection_calls = []
        self.knowledge_sync_calls = []
        self._cycle = 0
        self.cycle_count = 0
        type(self).last = self

    def configure_assimilation(self, roots):
        self.assimilation_calls.append(list(roots))

    def configure_concept_model(self):
        self.concept_model_calls += 1

    def configure_weave_projection(self, enabled=True, scene=True, every=1):
        self.weave_projection_calls.append(
            {"enabled": enabled, "scene": scene, "every": every})
        return bool(enabled)

    def configure_knowledge_sync(self, enabled=True, every=1):
        self.knowledge_sync_calls.append({"enabled": enabled, "every": every})
        return bool(enabled)

    def configure_vault_projection(self, vault_root, every=1, estate_root=None):
        self.vault_projection_calls.append(
            {"vault_root": vault_root, "every": every, "estate_root": estate_root})
        return str(vault_root)

    def run_cycle(self):
        self._cycle += 1
        self.cycle_count += 1
        return types.SimpleNamespace(
            cycle=self._cycle,
            excelsior_fidelity=0.5,
            excelsior_hypothesis_fidelity=0.99,
            synthesis_count=0,
            assessment="synthetic",
        )

    def _get_all_morphisms(self):
        return []


class ScheduledSelfDriveCliSpecs(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix=".r225_fixture_", dir=str(REPO_ROOT)))
        self.estate = self.root / "estate"
        self.estate.mkdir()
        (self.estate / "alpha.py").write_text(_SOURCES["alpha.py"], encoding="utf-8")
        self.trend = self.root / "cli_trend.jsonl"

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_cli_wires_assimilation_roots_and_concept_model_into_engine(self):
        stream = io.StringIO()
        with mock.patch.object(ai, "AutonomousReconciliationEngine", _FakeEngine):
            with contextlib.redirect_stdout(stream):
                rc = self_drive.main([
                    "--estate-root", str(self.estate),
                    "--assimilation-root", str(self.estate),
                    "--assimilation-root", str(REPO_ROOT / "Knowledge"),
                    "--concept-model",
                    "--trend", str(self.trend),
                    "--cycles", "1",
                ])
        self.assertEqual(rc, 0)
        engine = _FakeEngine.last
        self.assertEqual(engine.estate_roots, [str(self.estate)])
        self.assertEqual(engine.assimilation_calls, [[str(self.estate), str(REPO_ROOT / "Knowledge")]])
        self.assertEqual(engine.concept_model_calls, 1)
        self.assertTrue(self.trend.exists())
        self.assertEqual(json.loads(stream.getvalue())["cycles_run"], 1)

    def test_cli_skips_without_building_engine_when_another_live_driver_is_active(self):
        log = self.root / "scheduler.log"
        stream = io.StringIO()
        with mock.patch.object(
            self_drive, "_other_live_drivers", return_value=["4242 python.exe g6_invivo_driver.py"]
        ), mock.patch.object(
            ai, "AutonomousReconciliationEngine", side_effect=AssertionError("engine must not be built")
        ):
            with contextlib.redirect_stdout(stream):
                rc = self_drive.main([
                    "--estate-root", str(self.estate),
                    "--trend", str(self.trend),
                    "--skip-if-other-driver",
                    "--log-file", str(log),
                ])
        self.assertEqual(rc, 0)
        self.assertFalse(self.trend.exists())
        text = log.read_text(encoding="utf-8")
        self.assertIn("skipped", text)
        self.assertIn("g6_invivo_driver.py", text)
        entries = _read_jsonl(self.root / "self_drive_runs.jsonl")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["outcome"], "skipped")
        self.assertEqual(entries[0]["cycles_run"], 0)
        self.assertEqual(entries[0]["active_drivers"], ["4242 python.exe g6_invivo_driver.py"])
        status = json.loads((self.root / "self_drive_status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["schema"], "self_drive_status_v1")
        self.assertEqual(status["last_outcome"], "skipped")
        self.assertIn("g6_invivo_driver.py", status["active_drivers"][0])

    def test_cli_records_structured_success_run_and_status(self):
        stream = io.StringIO()
        with mock.patch.object(ai, "AutonomousReconciliationEngine", _FakeEngine):
            with contextlib.redirect_stdout(stream):
                rc = self_drive.main([
                    "--estate-root", str(self.estate),
                    "--trend", str(self.trend),
                    "--cycles", "1",
                ])
        self.assertEqual(rc, 0)
        entries = _read_jsonl(self.root / "self_drive_runs.jsonl")
        self.assertEqual(len(entries), 1)
        record = entries[0]
        self.assertEqual(record["schema"], "self_drive_run_v1")
        self.assertEqual(record["outcome"], "ran")
        self.assertEqual(record["cycles_run"], 1)
        self.assertEqual(record["active_drivers"], [])
        self.assertEqual(record["cycle_before"], 0)
        self.assertEqual(record["cycle_after"], 1)
        self.assertAlmostEqual(record["measured_fidelity"], 0.5)
        self.assertEqual(record["proven_morphisms"], 0)
        self.assertIsNone(record["error"])
        self.assertGreaterEqual(record["duration_seconds"], 0)
        status = json.loads((self.root / "self_drive_status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["schema"], "self_drive_status_v1")
        self.assertEqual(status["last_outcome"], "ran")
        self.assertEqual(status["pid"], record["pid"])
        self.assertEqual(status["cycles_run"], 1)
        self.assertIsNone(status["last_error"])

    def test_cli_records_failed_run_when_cycle_raises(self):
        log = self.root / "failure.log"
        class _FailingChain:
            def __init__(self, *args, **kwargs):
                pass
            def run(self, cycles):
                raise RuntimeError("boom")
        with mock.patch.object(ai, "AutonomousReconciliationEngine", _FakeEngine), mock.patch.object(
            self_drive, "SelfDriveChain", _FailingChain
        ), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "boom"):
                self_drive.main([
                    "--estate-root", str(self.estate),
                    "--trend", str(self.trend),
                    "--log-file", str(log),
                    "--cycles", "1",
                ])
        entries = _read_jsonl(self.root / "self_drive_runs.jsonl")
        self.assertEqual(len(entries), 1)
        record = entries[0]
        self.assertEqual(record["outcome"], "failed")
        self.assertIn("RuntimeError: boom", record["error"])
        self.assertEqual(record["cycles_run"], 0)
        self.assertIsNone(record["measured_fidelity"])
        status = json.loads((self.root / "self_drive_status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["last_outcome"], "failed")
        self.assertIn("RuntimeError: boom", status["last_error"])

    def test_cli_wires_vault_projection_root_and_every(self):
        vault = self.root / "vault"
        vault.mkdir()
        with mock.patch.object(ai, "AutonomousReconciliationEngine", _FakeEngine), \
                contextlib.redirect_stdout(io.StringIO()):
            rc = self_drive.main([
                "--estate-root", str(self.estate),
                "--trend", str(self.trend),
                "--vault-root", str(vault),
                "--projection-every", "3",
                "--cycles", "1",
            ])
        self.assertEqual(rc, 0)
        engine = _FakeEngine.last
        self.assertEqual(len(engine.vault_projection_calls), 1)
        call = engine.vault_projection_calls[0]
        self.assertEqual(call["vault_root"], str(vault))
        self.assertEqual(call["every"], 3)
        self.assertIsNone(call["estate_root"])
        self.assertEqual(engine.knowledge_sync_calls, [{"enabled": True, "every": 3}])

    def test_cli_can_disable_knowledge_sync(self):
        with mock.patch.object(ai, "AutonomousReconciliationEngine", _FakeEngine), \
                contextlib.redirect_stdout(io.StringIO()):
            rc = self_drive.main([
                "--estate-root", str(self.estate),
                "--trend", str(self.trend),
                "--no-knowledge-sync",
                "--cycles", "1",
            ])
        self.assertEqual(rc, 0)
        self.assertEqual(_FakeEngine.last.knowledge_sync_calls, [])


if __name__ == "__main__":
    unittest.main()
