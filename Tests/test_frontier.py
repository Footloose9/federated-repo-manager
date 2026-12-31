"""Tests for S7/INCR-030 — FU estate frontier on the ported PB frontier chain (Core.recomposition.frontier)."""
import json
import tempfile
import unittest
from pathlib import Path

from Core.coordination import batons as bm
from Core.coordination import frontier_persistence as fp
from Core.coordination.sqlite_store import ProjectBrainStore
from Core.recomposition import frontier as fr


class FrontierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.es = self.repo / "engine_state"
        self.es.mkdir()
        (self.es / "steward.json").write_text(json.dumps({
            "kind": "steward", "converged": False,
            "needs": [
                {"action": "suite", "evidence": {"tests_failing": {"tests": 1555, "returncode": 1}}},
                {"action": "godmode", "evidence": {"fidelity": 0.98}},
            ]}), encoding="utf-8")
        (self.es / "trace_gap.json").write_text(json.dumps({
            "ok": False,
            "gaps": [{"id": "G05", "kind": "source_newer_than_stamp",
                      "predicted_criterion": "weave_projection_current"}],
            "verification": {"suite_green": "FAIL", "weave_views_current": "PASS"},
        }), encoding="utf-8")
        opened = bm.open_baton(self.es, work_id="WORK:X", objective="ready work X",
                               collision_scopes=["scope:x"], required_capabilities=["IMPLEMENT"],
                               bounded_context_refs=["CTX:X"])
        self.assertEqual(opened["status"], "BATON_OPEN")

    def tearDown(self):
        self.tmp.cleanup()

    def test_sync_builds_goal_and_items_persists_and_ranks(self):
        out = fr.sync(self.repo)
        self.assertTrue(out["ok"])
        self.assertEqual(out["goal_id"], fr.GOAL_ID)
        self.assertEqual(out["item_count"], 5)
        self.assertEqual(out["counts"], {"RISK_SIGNAL": 1, "BLOCKED_DEPENDENCY": 1,
                                         "INFORMATION_GAP": 1, "UNVERIFIED_CLAIM": 1,
                                         "LATENT_OPPORTUNITY": 1})
        top = [t["object_id"] for t in out["top"]]
        # HIGH band (RISK_SIGNAL ts=.8, BLOCKED_DEPENDENCY ts=.6) ranks above MEDIUM items
        self.assertEqual(top[:2], ["FRONTIER:FU:NEED:suite", "FRONTIER:FU:NEED:godmode"])
        self.assertEqual(out["top"][0]["value_band"], "HIGH")
        self.assertEqual(out["missing_in_store"], [])
        # durable store: 1 GOAL + 5 FRONTIER_ITEM persisted and projected back
        store = ProjectBrainStore(self.es / fr.STORE_NAME)
        proj = fp.load_frontier_projection(store, subject_id=fr.SUBJECT_ID, domain_id=fr.DOMAIN_ID)
        types = sorted(o["object_type"] for o in proj["objects"])
        self.assertEqual(types, ["FRONTIER_ITEM"] * 5 + ["GOAL"])
        self.assertEqual(out["store_object_count"], 6)
        # S7 scheduler pass: top items evaluated by the ported frontier_scheduler with the
        # honest DENY authority (no frontier grants exist in the estate)
        self.assertEqual(out["scheduler"]["status"], "PASS")
        verdicts = dict(out["scheduler"]["items"])
        self.assertEqual(verdicts.get("FRONTIER:FU:NEED:suite"), "BLOCKED")
        saved = json.loads((self.es / fr.STATE_NAME).read_text(encoding="utf-8"))
        first = saved["scheduler"]["items"][0]
        # FU grant producer: reversible self-maintenance is self-grantable (ALLOW);
        # without a compatible worker presence the item is BLOCKED at worker discovery
        self.assertEqual(first["authority_decision"], "ALLOW")
        self.assertEqual(first["effect"], "repo.test")
        self.assertTrue(first["grant_id"])
        self.assertEqual(first["stages"], ["GOAL_RELEVANCE_REEVALUATION", "DEPENDENCY_PROPAGATION",
                                           "READINESS", "AUTHORITY_AND_PRIORITY", "WORKER_DISCOVERY"])
        self.assertTrue((self.es / fr.STATE_NAME).is_file())
        st = fr.status(self.repo)
        self.assertTrue(st["present"])
        self.assertTrue(st["fresh"])
        self.assertEqual(st["item_count"], 5)
        self.assertEqual(st["goal_id"], fr.GOAL_ID)
        self.assertEqual(st["store_object_count"], 6)
        self.assertEqual(st["scheduler_status"], "PASS")
        self.assertEqual(st["scheduler_verdicts"].get("FRONTIER:FU:NEED:suite"), "BLOCKED")
        # re-sync with unchanged inputs → identical projection digest, no new store objects
        again = fr.sync(self.repo)
        self.assertEqual(again["projection_digest"], out["projection_digest"])
        self.assertEqual(again["store_object_count"], 6)

    def test_resolved_inputs_leave_history_and_shrink_current_frontier(self):
        first = fr.sync(self.repo)
        (self.es / "steward.json").write_text(json.dumps({"needs": []}), encoding="utf-8")
        (self.es / "trace_gap.json").write_text(json.dumps(
            {"ok": True, "gaps": [], "verification": {"suite_green": "PASS"}}), encoding="utf-8")
        second = fr.sync(self.repo)
        self.assertEqual(second["item_count"], 1)  # only the ready baton remains
        self.assertEqual(second["counts"], {"LATENT_OPPORTUNITY": 1})
        self.assertEqual(second["store_object_count"], 6)   # store keeps superseded items
        self.assertEqual(second["store_history_count"], 5)
        self.assertNotEqual(second["projection_digest"], first["projection_digest"])

    def test_materialise_opens_batons_for_items_and_reconciles_closed_ones(self):
        fr.sync(self.repo)
        out = fr.materialise(self.repo, limit=10)
        self.assertTrue(out["ok"])
        # 2 steward needs + 1 gap + 1 criterion; the LATENT_OPPORTUNITY item is an
        # existing ready baton and is skipped
        self.assertEqual(out["opened_count"], 4)
        self.assertEqual(out["skipped"], 1)
        st = bm.status(self.es)
        work_ids = {b["work_id"] for b in st["batons"]}
        self.assertIn("FRONTIER_ITEM:FRONTIER:FU:NEED:suite", work_ids)
        self.assertIn("FRONTIER_ITEM:FRONTIER:FU:GAP:G05", work_ids)
        # second call: everything is already covered
        again = fr.materialise(self.repo, limit=10)
        self.assertEqual(again["opened_count"], 0)
        # a steward need covered by a STEWARD_ACTION baton is skipped too
        bm.open_baton(self.es, work_id="STEWARD_ACTION:godmode", objective="steward need godmode",
                      collision_scopes=["steward:godmode"], required_capabilities=["IMPLEMENT"],
                      bounded_context_refs=["CTX:STEWARD:godmode"])
        (self.es / "steward.json").write_text(json.dumps({"needs": []}), encoding="utf-8")
        (self.es / "trace_gap.json").write_text(json.dumps(
            {"ok": True, "gaps": [], "verification": {"suite_green": "PASS"}}), encoding="utf-8")
        fr.sync(self.repo)
        closed = fr.materialise(self.repo, limit=10)
        self.assertEqual(closed["opened_count"], 0)
        self.assertEqual(len(closed["cancelled"]), 4)
        stages = {b["work_id"]: b["current_stage"] for b in bm.status(self.es)["batons"]}
        self.assertEqual(stages["FRONTIER_ITEM:FRONTIER:FU:NEED:suite"], "CANCELLED")
        # closure is recorded as frontier events and the terminal reconciliation resolves
        # the FRONTIER_ITEM objects in the frontier store
        self.assertEqual(closed["events_written"], 8)          # 4 closures x 2 events
        self.assertEqual(closed["terminal"]["status"], "RECONCILED")
        self.assertEqual(closed["terminal"]["frontiers_resolved"], 4)
        self.assertIn(closed["result_reconciliation"]["status"], ("PASS", "NO_ACTION"))
        from Core.coordination.sqlite_store import ProjectBrainStore
        store = ProjectBrainStore(self.es / fr.STORE_NAME)
        store.initialize()
        objs = {o["object_id"]: o for o in store.list_objects(object_types=["FRONTIER_ITEM"])}
        self.assertEqual(objs["FRONTIER:FU:NEED:suite"]["frontier_status"], "RESOLVED")
        self.assertEqual(objs["FRONTIER:FU:GAP:G05"]["frontier_status"], "RESOLVED")

    def test_materialise_cancels_duplicate_need_baton_when_steward_action_exists(self):
        fr.sync(self.repo)
        first = fr.materialise(self.repo, limit=10)
        self.assertEqual(first["opened_count"], 4)
        bm.open_baton(self.es, work_id="STEWARD_ACTION:suite", objective="steward suite",
                      collision_scopes=["steward:suite"], required_capabilities=["IMPLEMENT"],
                      bounded_context_refs=["CTX:STEWARD:suite"])
        second = fr.materialise(self.repo, limit=10)
        by_id = {b["baton_id"]: b for b in bm.status(self.es)["batons"]}
        cancelled_wids = [by_id[c]["work_id"] for c in second["cancelled"]]
        self.assertEqual(cancelled_wids, ["FRONTIER_ITEM:FRONTIER:FU:NEED:suite"])
        # the item itself is not claimed resolved (it is still in the frontier snapshot)
        self.assertEqual(second["events_written"], 0)
        stages = {b["work_id"]: b["current_stage"] for b in by_id.values()}
        self.assertEqual(stages["FRONTIER_ITEM:FRONTIER:FU:NEED:suite"], "CANCELLED")
        self.assertEqual(stages["FRONTIER_ITEM:FRONTIER:FU:NEED:godmode"], "OPEN")

    def test_empty_repo_syncs_goal_with_zero_items(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "engine_state").mkdir()
            out = fr.sync(repo)
            self.assertTrue(out["ok"])
            self.assertEqual(out["item_count"], 0)
            self.assertEqual(out["counts"], {})
            self.assertEqual(out["top"], [])
            self.assertEqual(fr.status(repo)["item_count"], 0)
            # status on a bare engine_state without a state file is present=False
            with tempfile.TemporaryDirectory() as td2:
                (Path(td2) / "engine_state").mkdir()
                self.assertFalse(fr.status(Path(td2))["present"])


if __name__ == "__main__":
    unittest.main()
