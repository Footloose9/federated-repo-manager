"""Tests for the self-drive status heartbeat and the derived stale-metric HUD finding.

Watch mode never exits, so a status written only at exit stayed stale and a skipped
invocation erased the last measurement. These tests pin the per-cycle heartbeat, the
preserved measurement on skip, and a HUD finding that cannot close on stale evidence.
"""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO))

from Core import autonomous_integration as ai  # noqa: E402
from Core import event_daemon, self_drive  # noqa: E402

_ENGINE = _REPO / "engine_state"
_hud_spec = importlib.util.spec_from_file_location("hud_self_drive_metric_test", _ENGINE / "estate_operating_hud.py")
hud = importlib.util.module_from_spec(_hud_spec)
_hud_spec.loader.exec_module(hud)


def _read_jsonl(path: Path) -> list:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class _EmbeddingEngine:
    """Minimal engine surface for the watch publisher: a cycle result plus morphism list."""

    def __init__(self):
        self.cycle_count = 0
        self.transfer_engine = types.SimpleNamespace(capability_index={"cap": 1})
        self._morphisms = [types.SimpleNamespace(proven=True), types.SimpleNamespace(proven=False)]

    def _get_all_morphisms(self):
        return self._morphisms

    def next_result(self):
        self.cycle_count += 1
        return types.SimpleNamespace(
            cycle=self.cycle_count,
            excelsior_fidelity=0.75,
            excelsior_hypothesis_fidelity=0.99,
            synthesis_count=2,
            assessment="IN_PROGRESS",
        )


class WatchHeartbeat(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.trend = self.root / "trend.jsonl"
        self.status = self.root / "status.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_each_watched_cycle_writes_trend_and_fresh_status(self):
        engine = _EmbeddingEngine()
        publish = self_drive._watch_cycle_publisher(engine, self.trend, self.status, 100.0, 0)
        publish(engine.next_result())
        publish(engine.next_result())
        rows = _read_jsonl(self.trend)
        self.assertEqual([r["cycle"] for r in rows], [1, 2])
        self.assertEqual(rows[-1]["measured_fidelity"], 0.75)
        status = json.loads(self.status.read_text(encoding="utf-8"))
        self.assertEqual(status["last_outcome"], "watching")
        self.assertEqual(status["measured_fidelity"], 0.75)
        self.assertEqual(status["proven_morphisms"], 1)
        self.assertEqual(status["cycles_run"], 2)
        self.assertEqual(status["cycle_after"], 2)
        self.assertIsInstance(status["measured_at"], float)

    def test_write_status_without_measurement_leaves_measured_at_empty(self):
        status = self_drive._write_status(
            self.status, outcome="ran", started_at=1.0, cycles_requested=1, cycles_run=0,
            active_drivers=[], cycle_before=None, cycle_after=None,
            measured_fidelity=None, proven_morphisms=None, error=None,
        )
        self.assertIsNone(status["measured_at"])
        self.assertIsNone(json.loads(self.status.read_text(encoding="utf-8"))["measured_at"])


class SkipPreservesMeasurement(unittest.TestCase):
    def test_skipped_invocation_leaves_the_live_heartbeat_untouched_and_logs_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            estate = root / "estate"
            estate.mkdir()
            trend = root / "trend.jsonl"
            status_path = root / "self_drive_status.json"
            prior = {
                "schema": self_drive.STATUS_SCHEMA,
                "last_outcome": "watching", "measured_fidelity": 0.91,
                "proven_morphisms": 12, "measured_at": 1700.0, "updated_at": 1700.0,
            }
            status_path.write_text(json.dumps(prior), encoding="utf-8")
            with mock.patch.object(self_drive, "_other_live_drivers", return_value=["1 python.exe x"]), \
                    mock.patch.object(ai, "AutonomousReconciliationEngine",
                                      side_effect=AssertionError("engine must not be built")), \
                    contextlib.redirect_stdout(io.StringIO()):
                rc = self_drive.main([
                    "--estate-root", str(estate), "--trend", str(trend), "--skip-if-other-driver",
                ])
            self.assertEqual(rc, 0)
            # the watcher's heartbeat is not replaced by the skip (a skipped status would read
            # as "not a current watch-cycle measurement")
            status = json.loads(status_path.read_text(encoding="utf-8"))
            self.assertEqual(status, prior)
            # the skip is still audited, with the carried measurement for context
            rows = _read_jsonl(root / "self_drive_runs.jsonl")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["outcome"], "skipped")
            self.assertEqual(rows[0]["cycles_run"], 0)
            self.assertEqual(rows[0]["measured_fidelity"], 0.91)
            self.assertEqual(rows[0]["active_drivers"], ["1 python.exe x"])


class DaemonObserverHook(unittest.TestCase):
    def test_publish_cycle_forwards_result_and_swallows_observer_errors(self):
        seen = []
        host = types.SimpleNamespace(on_cycle=seen.append)
        event_daemon.EventDrivenDaemon._publish_cycle(host, "result")
        self.assertEqual(seen, ["result"])

        def boom(_result):
            raise RuntimeError("observer down")
        host = types.SimpleNamespace(on_cycle=boom)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            event_daemon.EventDrivenDaemon._publish_cycle(host, "result")
        self.assertIn("on_cycle observer failed", out.getvalue())

    def test_absent_observer_is_a_no_op(self):
        event_daemon.EventDrivenDaemon._publish_cycle(types.SimpleNamespace(on_cycle=None), "result")


class StaleMetricFinding(unittest.TestCase):
    def _status(self, fidelity):
        return {"measured_fidelity": fidelity, "last_outcome": "watching", "measured_at": 1798.0}

    def test_unrecorded_probe_stays_open(self):
        f = hud.self_drive_stale_metric_finding({"fidelity": 0.91}, self._status(0.91), 60.0, {})
        self.assertEqual(f["status"], "open")
        self.assertIn("current=True", f["finding"])

    def test_recorded_probe_with_fresh_matching_status_is_fixed(self):
        probe = {"self_drive_status_probe": {"ok": True, "recorded_at_utc": "2026-12-27T23:00:00Z"}}
        f = hud.self_drive_stale_metric_finding({"fidelity": 0.91}, self._status(0.91), 60.0, probe)
        self.assertEqual(f["status"], "fixed_and_verified")

    def test_recorded_probe_cannot_close_a_stale_unmeasured_or_skipped_status(self):
        probe = {"self_drive_status_probe": {"ok": True, "recorded_at_utc": "2026-12-27T23:00:00Z"}}
        stale = hud.self_drive_stale_metric_finding({"fidelity": 0.91}, self._status(0.91), 90000.0, probe)
        absent = hud.self_drive_stale_metric_finding({"fidelity": 0.91}, self._status(None), 60.0, probe)
        skipped = hud.self_drive_stale_metric_finding(
            {"fidelity": 0.91}, {"measured_fidelity": 0.0, "last_outcome": "skipped"}, 60.0, probe)
        self.assertEqual(stale["status"], "open")
        self.assertEqual(absent["status"], "open")
        self.assertEqual(skipped["status"], "open")

    def test_gate_fidelity_is_a_separate_metric_not_required_to_equal_watch_fidelity(self):
        probe = {"self_drive_status_probe": {"ok": True, "recorded_at_utc": "2026-12-27T23:00:00Z"}}
        f = hud.self_drive_stale_metric_finding({"fidelity": 0.9091}, self._status(0.0), 30.0, probe)
        self.assertEqual(f["status"], "fixed_and_verified")
        self.assertIn("separate engine metric", f["finding"])

    def test_non_boolean_probe_ok_never_closes(self):
        probe = {"self_drive_status_probe": {"ok": "true"}}
        f = hud.self_drive_stale_metric_finding({"fidelity": 0.91}, self._status(0.91), 60.0, probe)
        self.assertEqual(f["status"], "open")


if __name__ == "__main__":
    unittest.main()
