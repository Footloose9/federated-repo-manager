"""R241/R242: bounded composition births + event-driven causality.

R241: native composition registers at most MAX_COMPOSITION_BIRTHS_PER_CYCLE
per invocation; the remainder is reported as deferred (never silently lost).

R242: the trigger event is causal input. Only knowledge formats are actionable,
the engine's own outputs are ignored, and a bare object.__new__ engine still
falls back to the default birth cap.
"""
import _test_state  # noqa: F401  R231: isolate engine_state in tests
import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Core.autonomous_integration import AutonomousReconciliationEngine, ReconciliationResult
from Core.event_daemon import EstateEventHandler, EventDrivenDaemon
from Core.events import EventBus
from Core.mathematics.transfer_learning import (
    Capability, CapabilityMorphism, TransferDirection, TransferEngine)


def cap(name):
    return Capability(name=name, faculty="test", description=name,
                      input_contract="in", output_contract="out",
                      requires=(), provides=(), version="1.0")


def morph(source, target, fidelity=0.9):
    return CapabilityMorphism(source_capability=source, target_capability=target,
                              direction=TransferDirection.FORWARD,
                              transfer_function=lambda value: value,
                              fidelity=fidelity)


def chain_engine(n_nodes=100, budget=None):
    engine = object.__new__(AutonomousReconciliationEngine)
    engine.transfer_engine = TransferEngine()
    caps = [cap(f"N{i}") for i in range(n_nodes)]
    for source, target in zip(caps, caps[1:]):
        engine.transfer_engine.register_morphism(morph(source, target))
    if budget is not None:
        engine.NATIVE_PATH_PAIR_BUDGET = budget
    return engine


class CompositionBirthCap(unittest.TestCase):
    def test_registered_is_bounded_and_deferred_is_reported(self):
        engine = chain_engine(100)
        engine.MAX_COMPOSITION_BIRTHS_PER_CYCLE = 5
        report = engine._compose_native_paths()
        self.assertEqual(report["registered"], 5)
        self.assertGreater(report["deferred"], 0)
        self.assertIn("deferred", report)

    def test_bare_engine_uses_default_cap_of_64(self):
        engine = chain_engine(100)
        report = engine._compose_native_paths()
        self.assertEqual(report["registered"], 64)
        self.assertGreater(report["deferred"], 0)


class EventDrivenCausality(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _handler(self, seen):
        return EstateEventHandler(trigger_callback=seen.append,
                                  roots=[self.root])

    def test_engine_state_outputs_are_ignored(self):
        seen = []
        h = self._handler(seen)
        path = os.path.join(self.root, "engine_state", "checkpoint.json")
        event = types.SimpleNamespace(is_directory=False, src_path=path)
        h.on_any_event(event)
        self.assertEqual(seen, [])

    def test_non_knowledge_suffix_is_not_a_trigger(self):
        seen = []
        h = self._handler(seen)
        path = os.path.join(self.root, "bundle.js")
        open(path, "w", encoding="utf-8").write("x")
        event = types.SimpleNamespace(is_directory=False, src_path=path)
        h.on_any_event(event)
        self.assertEqual(seen, [])

    def test_knowledge_suffix_is_accepted(self):
        seen = []
        h = self._handler(seen)
        path = os.path.join(self.root, "note.md")
        open(path, "w", encoding="utf-8").write("x")
        event = types.SimpleNamespace(is_directory=False, src_path=path)
        h.on_any_event(event)
        # accepted for admission: the path is queued for delivery
        self.assertIn(path, h._pending_paths)


class EventDaemonRegression(unittest.TestCase):
    def test_file_change_handles_reconciliation_result_fields(self):
        class FakeEngine:
            activity_enabled = True
            event_bus = EventBus()

            def run_cycle(self, trigger_event=None):
                return ReconciliationResult(cycle=2, assessment="OK",
                                            evidence={"treasures": []})

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "note.md")
            open(path, "w", encoding="utf-8").write("x")
            daemon = EventDrivenDaemon(FakeEngine(), [tmp], startup_scan=False)
            daemon._on_file_changes({path})  # must not raise AttributeError


if __name__ == "__main__":
    unittest.main()
