"""Tests for the trace-gap causal-predictive engine."""
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import trace_gap


class TestTraceGap(unittest.TestCase):
    def _store(self, t: Path, lex: bytes = b'{"kind":"definition"}\n'):
        (t / "engine_state").mkdir(parents=True, exist_ok=True)
        (t / "engine_state" / "lexicon.jsonl").write_bytes(lex)

    def test_missing_snapshots_are_gaps_with_predictions(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            self._store(t)
            gaps = trace_gap.detect(t)
            ids = {g["id"] for g in gaps}
            self.assertTrue({"G01", "G02", "G03", "G05"}.issubset(ids))
            for g in gaps:
                self.assertEqual(g["kind"], "snapshot_missing")
                self.assertTrue(g["predicted_effect"])
                self.assertTrue(g["predicted_criterion"])

    def test_lexicon_drift_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            self._store(t)
            (t / "engine_state" / "proof.json").write_text(json.dumps({"lexicon_sha": "f" * 64}), encoding="utf-8")
            gaps = [g for g in trace_gap.detect(t) if g["id"] == "G01"]
            self.assertEqual(len(gaps), 1)
            self.assertEqual(gaps[0]["kind"], "lexicon_drift")
            self.assertIn("spartan_proof_engine_synergy", gaps[0]["predicted_effect"])

    def test_fresh_snapshot_is_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            self._store(t)
            import hashlib
            sha = hashlib.sha256((t / "engine_state" / "lexicon.jsonl").read_bytes()).hexdigest()
            M = "0.0"
            for snap in ("proof.json", "math_bridge.json", "physics_surface.json"):
                (t / "engine_state" / snap).write_text(json.dumps({"lexicon_sha": sha}), encoding="utf-8")
            (t / "engine_state" / "lexicon_scm_dictionary.json").write_text(json.dumps({"lexicon_sha": sha}), encoding="utf-8")
            (t / "engine_state" / "test_run.json").write_text(json.dumps({"started_epoch": 9e12}), encoding="utf-8")
            (t / "Tests").mkdir(); (t / "Tests" / "a.py").write_text("x=1", encoding="utf-8")
            ids = {g["id"] for g in trace_gap.detect(t)}
            self.assertTrue({"G01", "G02", "G03"}.isdisjoint(ids))

    def test_self_test_on_live_repo(self):
        st = trace_gap._self_test(trace_gap.REPO)
        self.assertTrue(st["ok"])
        self.assertGreaterEqual(st["gaps_detected"], 3)


if __name__ == "__main__":
    unittest.main()
