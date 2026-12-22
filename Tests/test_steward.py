"""Tests for Core/recomposition/steward.py — the L5 self-drive steward."""
import json
import tempfile
import unittest
from pathlib import Path

from Core.recomposition import steward


class StewardTests(unittest.TestCase):
    def test_status_on_bare_tree_is_not_converged_and_not_ok(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            st = steward.status(t)
            self.assertEqual(st["engine"], steward.ENGINE)
            self.assertFalse(st["present"])
            self.assertFalse(st["fresh"])
            self.assertFalse(st["ok"])
            self.assertFalse(st["converged"])
            self.assertTrue(st["needs"], "a bare tree must report repair needs, not silence")
            self.assertIsInstance(st["escalations"], list)

    def test_run_executes_first_needs_in_fixed_order_and_records(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            calls = []

            def fake(action, argv, repo):
                calls.append((action, tuple(argv)))
                return 0

            res = steward.run(t, max_steps=2, executor=fake)
            self.assertEqual(len(calls), 2)
            # the fake executor repairs nothing, so the first need stays first: fixed order, no skipping
            first_need = steward._needs(t)[0][0]["action"]
            self.assertEqual([c[0] for c in calls], [first_need, first_need])
            self.assertEqual(len(res["actions"]), 2)
            self.assertTrue(all(a["ok"] for a in res["actions"]))
            self.assertEqual(res["authority_effect"], "NONE")

            log = [json.loads(x) for x in (t / "engine_state" / "steward.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
            kinds = [r["kind"] for r in log]
            self.assertEqual(kinds, ["steward_action", "steward_action", "steward_run"])
            self.assertIn("rc", log[0])
            self.assertIn("before", log[0])
            snap = json.loads((t / "engine_state" / "steward.json").read_text(encoding="utf-8"))
            self.assertEqual(snap["engine"], steward.ENGINE)
            self.assertIn("digest", snap)
            self.assertEqual(snap["log_rows"], 3)

    def test_run_zero_steps_acts_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            calls = []
            res = steward.run(t, max_steps=0, executor=lambda a, v, r: calls.append(a) or 0)
            self.assertEqual(calls, [])
            self.assertEqual(res["actions"], [])

    def test_step_returns_acted_record_or_none(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            res = steward.step(t, executor=lambda a, v, r: 0)
            self.assertIsNotNone(res["acted"])
            self.assertEqual(res["acted"]["kind"], "steward_action")
            self.assertTrue(res["acted"]["ok"])
            self.assertIn("needs_before", res)

    def test_signature_changes_with_needs(self):
        a = steward._signature([{"action": "proof"}], [])
        b = steward._signature([{"action": "suite"}], [])
        c = steward._signature([{"action": "proof"}], [{"kind": "tests_failing"}])
        self.assertNotEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(a, steward._signature([{"action": "proof"}], []))

    def test_live_status_shape(self):
        st = steward.status()
        for k in ("engine", "present", "fresh", "ok", "converged", "needs",
                  "escalations", "signature", "actions_ok", "converged_runs"):
            self.assertIn(k, st)


if __name__ == "__main__":
    unittest.main()
