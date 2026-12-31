"""Tests for the steward ↔ coordination baton bridge (Core.recomposition.steward_batons)."""
import json
import tempfile
import unittest
from pathlib import Path

from Core.coordination import batons as bm
from Core.coordination import worker_returns as wr
from Core.coordination import workers as wk
from Core.recomposition import steward, steward_batons as sb

T0 = "2026-12-31T10:00:00Z"


class StewardBatonsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "engine_state").mkdir()
        self.es = self.repo / "engine_state"

    def tearDown(self):
        self.tmp.cleanup()

    def test_claim_settle_complete_reopen_and_checkpoint(self):
        c1 = sb.claim(self.repo, "proof", {"failing": 1}, now=T0)
        self.assertTrue(c1["ok"])
        self.assertTrue(c1.get("opened"))
        bid = c1["baton_id"]
        self.assertEqual(bm.get(self.es, bid)["current_stage"], "ACTIVE")
        self.assertEqual(bm.get(self.es, bid)["holder"], sb.WORKER_ID)
        self.assertEqual(bm.get(self.es, bid)["work_id"], "STEWARD_ACTION:proof")
        # same need while ACTIVE → reused
        c2 = sb.claim(self.repo, "proof", {"failing": 1}, now=T0)
        self.assertTrue(c2["ok"])
        self.assertTrue(c2.get("reused"))
        self.assertEqual(c2["baton_id"], bid)
        # rc 0 → typed return completes the baton
        s0 = sb.settle(self.repo, "proof", 0, {"failing": 1}, seq=7, now=T0)
        self.assertTrue(s0["ok"])
        self.assertEqual(s0["return"], "RETURN_RECORDED")
        baton = bm.get(self.es, bid)
        self.assertEqual(baton["current_stage"], "COMPLETE")
        self.assertEqual(baton["result_ref"], "steward_action:7:rc:0")
        self.assertEqual(len(baton.get("returns") or []), 1)
        self.assertEqual(wr.status(self.es)["count"], 1)
        # the need comes back → a new episode baton, not the completed one
        c3 = sb.claim(self.repo, "proof", {"failing": 2}, now=T0)
        self.assertTrue(c3["ok"])
        self.assertNotEqual(c3["baton_id"], bid)
        self.assertEqual(bm.get(self.es, c3["baton_id"])["current_stage"], "ACTIVE")
        # rc != 0 → checkpoint, baton stays ACTIVE for the next attempt
        s1 = sb.settle(self.repo, "proof", 1, {"failing": 2}, seq=8, now=T0)
        self.assertTrue(s1["ok"])
        self.assertTrue(str(s1.get("checkpoint") or "").startswith("PB_BATON_CHECKPOINT:"))
        b3 = bm.get(self.es, c3["baton_id"])
        self.assertEqual(b3["current_stage"], "ACTIVE")
        self.assertEqual(len(b3.get("checkpoints") or []), 1)

    def test_reconcile_cancels_cleared_needs_and_marks_expired_presence_stale(self):
        c = sb.claim(self.repo, "weave", {"stale": True}, now=T0)
        self.assertTrue(c["ok"])
        # need still reported → nothing cancelled
        r1 = sb.reconcile(self.repo, [{"action": "weave"}], now=T0)
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["changes"], [])
        # need gone → ACTIVE baton cancelled
        r2 = sb.reconcile(self.repo, [], now=T0)
        self.assertTrue(any(ch.get("cancel") == "BATON_CANCELLED" for ch in r2["changes"]))
        self.assertEqual(bm.get(self.es, c["baton_id"])["current_stage"], "CANCELLED")
        # expired steward presence is marked STALE by reconcile
        late = "2026-12-31T17:00:01Z"  # TTL is 6h
        self.assertEqual(wk.evaluate(self.es, worker_id=sb.WORKER_ID, now_utc=late)["status"],
                         "STALE_RECOVERY_CANDIDATE")
        r3 = sb.reconcile(self.repo, [{"action": "weave"}], now=late)
        self.assertTrue(any(ch.get("presence") == "WORKER_MARKED_STALE" for ch in r3["changes"]))
        self.assertEqual(wk.evaluate(self.es, worker_id=sb.WORKER_ID, now_utc=late)["status"],
                         "STALE")

    def test_steward_step_logs_baton_claim_and_return(self):
        res = steward.step(self.repo, executor=lambda a, v, r: 0)
        self.assertIsNotNone(res["acted"])
        rec = res["acted"]
        self.assertTrue(rec["baton"]["claim"]["ok"])
        self.assertEqual(rec["baton"]["settle"]["return"], "RETURN_RECORDED")
        baton = bm.get(self.es, rec["baton"]["claim"]["baton_id"])
        self.assertEqual(baton["current_stage"], "COMPLETE")
        self.assertEqual(baton["work_id"], "STEWARD_ACTION:" + rec["action"])
        rows = [json.loads(x) for x in (self.es / "steward.jsonl").read_text(
            encoding="utf-8").splitlines() if x.strip()]
        self.assertIn("baton", rows[0])


if __name__ == "__main__":
    unittest.main()
