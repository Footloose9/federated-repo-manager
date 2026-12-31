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

    def test_run_executes_first_need_and_stops_without_progress(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            calls = []

            def fake(action, argv, repo):
                calls.append((action, tuple(argv)))
                return 0

            res = steward.run(t, executor=fake)
            self.assertEqual(len(calls), 1)
            first_need = steward._needs(t)[0][0]["action"]
            self.assertEqual([c[0] for c in calls], [first_need])
            self.assertEqual(len(res["actions"]), 1)
            self.assertTrue(res["actions"][0]["ok"])
            self.assertEqual(res["stop_reason"], "no_progress")
            self.assertEqual(res["authority_effect"], "NONE")

            log = [json.loads(x) for x in (t / "engine_state" / "steward.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
            kinds = [r["kind"] for r in log]
            self.assertEqual(kinds, ["steward_action", "steward_run"])
            self.assertIn("rc", log[0])
            self.assertIn("before", log[0])
            snap = json.loads((t / "engine_state" / "steward.json").read_text(encoding="utf-8"))
            self.assertEqual(snap["engine"], steward.ENGINE)
            self.assertIn("digest", snap)
            self.assertEqual(snap["log_rows"], 2)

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

    def test_unbounded_run_continues_until_step_reports_convergence(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            progress = {"n": 0}
            calls = []

            def fake_step(repo, executor=None):
                progress["n"] += 1
                calls.append(progress["n"])
                return {"acted": {"action": "proof", "rc": 0, "ok": True}}

            def needs(repo):
                if progress["n"] >= 21:
                    return [], []
                return ([{"action": "proof", "evidence": {"completed": progress["n"]}}], [])

            from unittest.mock import patch
            with patch.object(steward, "step", side_effect=fake_step), \
                    patch.object(steward, "_needs", side_effect=needs):
                res = steward.run(t, executor=lambda *args: 0)

            self.assertEqual(len(calls), 21)
            self.assertTrue(res["converged"])
            self.assertIsNone(res["stop_reason"])

    def test_run_stops_after_one_success_without_state_progress(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            calls = []
            res = steward.run(t, executor=lambda a, v, r: calls.append(a) or 0)
            self.assertEqual(len(calls), 1)
            self.assertEqual(res["stop_reason"], "no_progress")

    def test_pending_piece_action_uses_live_pending_count(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            calls = []
            from unittest.mock import patch
            with patch.object(steward, "_needs", return_value=(
                    [{"action": "decide_pending_pieces", "evidence": {"pending": 125}}], [])), \
                    patch.object(steward, "_pending_pieces", return_value={"pending": 125}):
                steward.step(t, executor=lambda action, argv, repo: calls.append((action, argv)) or 0)
            self.assertEqual(calls[0][0], "decide_pending_pieces")
            self.assertEqual(calls[0][1], ["run", "--max", "125"])

    def test_signature_changes_with_needs(self):
        a = steward._signature([{"action": "proof"}], [])
        b = steward._signature([{"action": "suite"}], [])
        c = steward._signature([{"action": "proof"}], [{"kind": "tests_failing"}])
        self.assertNotEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(a, steward._signature([{"action": "proof"}], []))

    def test_signature_changes_with_need_evidence(self):
        a = steward._signature([{"action": "run", "evidence": {"pending": 3}}], [])
        b = steward._signature([{"action": "run", "evidence": {"pending": 2}}], [])
        self.assertNotEqual(a, b)

    def test_live_status_shape(self):
        st = steward.status()
        for k in ("engine", "present", "fresh", "ok", "converged", "needs",
                  "escalations", "signature", "actions_ok", "converged_runs"):
            self.assertIn(k, st)

    # ---- spiral guards (2026-12-31): bounded repeats, failure backoff, one driver ----
    def test_same_action_streak_stops_a_spiral_stall(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            counter = {"n": 0}
            calls = []

            def needs(repo):
                counter["n"] += 1
                # weave's own evidence never moves; an unrelated need's evidence drifts so
                # the overall signature changes every probe (the loop that used to spin).
                return ([{"action": "weave", "evidence": {"ok": False, "checks": {"digest_current": False}}},
                         {"action": "godmode", "evidence": {"age_s": counter["n"]}}], [])

            def fake_step(repo, executor=None):
                calls.append(1)
                return {"acted": {"action": "weave", "rc": 0, "ok": True}}

            with patch.object(steward, "step", side_effect=fake_step), \
                    patch.object(steward, "_needs", side_effect=needs):
                res = steward.run(t, executor=lambda *a: 0)
            self.assertEqual(len(calls), steward.MAX_ACTION_STREAK)
            self.assertEqual(res["stop_reason"], "spiral_action_streak")
            self.assertTrue(any(e.get("kind") == "repair_spiral_streak" for e in res["escalations"]))

    def test_failed_action_backs_off_across_runs(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            calls = []
            need = ([{"action": "weave", "evidence": {"fresh": False}}], [])
            row = {"kind": "steward_action", "seq": 1, "engine": steward.ENGINE, "action": "weave",
                   "argv": ["weave", "--action", "run"], "rc": 1, "ok": False,
                   "before": {}, "ts": steward._now(), "authority_effect": "NONE"}
            log = t / "engine_state" / "steward.jsonl"
            log.write_text(json.dumps(row) + "\n", encoding="utf-8")
            with patch.object(steward, "_needs", return_value=need):
                res = steward.run(t, executor=lambda a, v, r: calls.append(a) or 0)
            self.assertEqual(calls, [])
            self.assertEqual(res["stop_reason"], "action_backoff")
            self.assertTrue(any(e.get("kind") == "action_backoff" for e in res["escalations"]))
            # an old failure is outside the window: the action is attempted again
            import time as _time
            old = dict(row, ts=_time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime(_time.time() - 3600)))
            log.write_text(json.dumps(old) + "\n", encoding="utf-8")
            with patch.object(steward, "_needs", return_value=need):
                res2 = steward.run(t, executor=lambda a, v, r: calls.append(a) or 0)
            self.assertEqual(calls, ["weave"])
            self.assertNotEqual(res2["stop_reason"], "action_backoff")

    def test_concurrent_run_is_skipped_by_driver_lock(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            lock = steward._driver_lock(t)
            self.assertIsNotNone(lock)
            try:
                with patch.object(steward, "_needs", return_value=([{"action": "proof", "evidence": {}}], [])):
                    res = steward.run(t, executor=lambda *a: 0)
                self.assertTrue(res.get("skipped"))
                self.assertEqual(res.get("stage"), "driver_busy")
                self.assertEqual(res.get("stop_reason"), "driver_busy")
            finally:
                lock.release()

    def test_anchor_need_follows_anchor_status(self):
        from unittest.mock import patch
        from Core.recomposition import witness
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "engine_state").mkdir()
            with patch.object(witness, "anchor_status", return_value={
                    "anchored": "DRIFTED", "last_seq": 5, "chain_ok": True, "signed_records": 5,
                    "signer": {"trusted": True}, "pinned_changed": ["scope.Core/recomposition/cli.py"],
                    "receipts_invalid": []}):
                need, ev = steward._probe("anchor", t)
            self.assertTrue(need)
            self.assertEqual(ev["anchored"], "DRIFTED")
            with patch.object(witness, "anchor_status", return_value={
                    "anchored": "CURRENT", "last_seq": 5, "chain_ok": True, "signed_records": 5,
                    "signer": {"trusted": True}, "receipts_invalid": []}):
                need, ev = steward._probe("anchor", t)
            self.assertFalse(need)
            argv = steward._action_argv("anchor", t)
            self.assertEqual(argv[:3], ["witness", "--action", "anchor"])
            self.assertIn("--key", argv)
            self.assertIn("--note", argv)

    def test_witness_anchor_cli_refusal_is_nonzero(self):
        from unittest.mock import patch
        from Core.recomposition import cli, witness
        with patch.object(witness, "record_anchor", side_effect=RuntimeError("REGRESSION")):
            self.assertEqual(cli.main(["witness", "--action", "anchor"]), 1)
        with patch.object(witness, "record_anchor", return_value={"recorded": True, "seq": 7}):
            self.assertEqual(cli.main(["witness", "--action", "anchor"]), 0)

    def test_cli_remaining_run_actions_exit_nonzero_on_failure(self):
        from unittest.mock import patch
        from Core.recomposition import (cli, math_bridge, physics_bridge, proof,
                                        scm_sync, self_challenge)
        with patch.object(physics_bridge, "run", return_value={"valid": False}):
            self.assertEqual(cli.main(["physics-bridge", "--action", "run"]), 1)
        with patch.object(physics_bridge, "run", return_value={"valid": True}):
            self.assertEqual(cli.main(["physics-bridge", "--action", "run"]), 0)
        with patch.object(math_bridge, "run", return_value={"valid": False}):
            self.assertEqual(cli.main(["math-bridge", "--action", "run"]), 1)
        with patch.object(math_bridge, "run", return_value={"valid": True}):
            self.assertEqual(cli.main(["math-bridge", "--action", "run"]), 0)
        with patch.object(proof, "run", return_value={"present": True, "counts": {"INVALIDATED": 1}}):
            self.assertEqual(cli.main(["proof-engine", "--action", "run"]), 1)
        with patch.object(proof, "run", return_value={"present": True, "counts": {"CORE_ATTESTED": 1}}):
            self.assertEqual(cli.main(["proof-engine", "--action", "run"]), 0)
        with patch.object(scm_sync, "sync", return_value={"ok": False}):
            self.assertEqual(cli.main(["scm-sync", "--action", "sync"]), 1)
        with patch.object(scm_sync, "sync", return_value={"ok": True}):
            self.assertEqual(cli.main(["scm-sync", "--action", "sync"]), 0)
        with patch.object(self_challenge, "run", return_value={"ok": False}):
            self.assertEqual(cli.main(["self-challenge", "--action", "run"]), 1)
        with patch.object(self_challenge, "run", return_value={"ok": True}):
            self.assertEqual(cli.main(["self-challenge", "--action", "run"]), 0)

    def test_cli_run_actions_exit_nonzero_on_failure(self):
        from unittest.mock import patch
        from Core.recomposition import cli, one_root, brains, trace_gap, weave
        with patch.object(weave, "refresh", return_value={"ok": False, "stage": "blender_scene"}):
            self.assertEqual(cli.main(["weave", "--action", "run"]), 1)
        with patch.object(weave, "refresh", return_value={"ok": True, "changed": False}):
            self.assertEqual(cli.main(["weave", "--action", "run"]), 0)
        with patch.object(one_root, "run", return_value={"ok": False}):
            self.assertEqual(cli.main(["one-root", "--action", "run"]), 1)
        with patch.object(brains, "run", return_value={"ok": False}):
            self.assertEqual(cli.main(["brains", "--action", "run"]), 1)
        with patch.object(trace_gap, "run", return_value={"ok": False}):
            self.assertEqual(cli.main(["trace-gap", "--action", "run"]), 1)


if __name__ == "__main__":
    unittest.main()
