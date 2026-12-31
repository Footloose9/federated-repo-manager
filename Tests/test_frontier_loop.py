"""Tests for INCR-033 — frontier_loop.run_once: frontier -> baton -> hive plan / execute."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from Core.coordination import batons as bm
from Core.coordination import coordinator_leases as cl
from Core.recomposition import frontier as fr
from Core.recomposition import frontier_loop as fl


class FrontierLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.es = self.repo / "engine_state"
        self.es.mkdir()
        (self.es / "steward.json").write_text(json.dumps({
            "needs": [{"action": "one_root", "evidence": {"fresh": False}}]}), encoding="utf-8")
        (self.es / "trace_gap.json").write_text(json.dumps({
            "ok": True, "gaps": [], "verification": {"suite_green": "PASS"}}), encoding="utf-8")
        self.now = cl.now_utc()

    def tearDown(self):
        self.tmp.cleanup()

    def test_plan_only_without_provider_materialises_and_plans_one_slot(self):
        out = fl.run_once(self.repo, now=self.now)
        self.assertEqual(out["status"], "PLAN_ONLY")
        self.assertTrue(out["frontier"]["ok"])
        self.assertEqual(out["materialise"]["opened"], 1)
        self.assertEqual(out["presence"]["status"], "ACTIVE")
        self.assertEqual(out["provider"]["kind"], "none")
        self.assertEqual(out["cycle"]["plan_status"], "PASS")
        self.assertEqual(out["cycle"]["capsule_count"], 1)   # one hive slot -> one offer
        self.assertEqual(out["cycle"]["executed"], 0)
        self.assertEqual(out["cycle"]["returned"], 0)
        stages = {b["work_id"]: b["current_stage"] for b in bm.status(self.es)["batons"]}
        self.assertEqual(stages["FRONTIER_ITEM:FRONTIER:FU:NEED:one_root"], "OPEN")
        # second step: baton already exists, nothing opened
        again = fl.run_once(self.repo, now=self.now)
        self.assertEqual(again["materialise"]["opened"], 0)
        self.assertEqual(again["cycle"]["capsule_count"], 1)

    def test_registry_provider_executes_and_completes_the_frontier_baton(self):
        adapter = self.repo / "adapter.py"
        adapter.write_text(
            "import json,sys\n"
            "req=json.loads(sys.stdin.buffer.read().decode('utf-8'))\n"
            "refs=sorted({s for item in req.get('context',{}).get('items',[]) for s in item.get('source_ids',[])})\n"
            "out={'schema':'PB_JSON_STDIO_PROVIDER_RESPONSE_V1','status':'PASS','answer':'loop-ok',"
            "'provenance_refs':refs,'model_metadata':{'adapter':'test'}}\n"
            "sys.stdout.write(json.dumps(out))\n", encoding="utf-8")
        from Core.coordination.provider_connection_manager import (
            build_provider_connection, upsert_provider)
        reg = self.repo / "providers.json"
        entry = build_provider_connection(provider_id="provider:test", kind="STDIO_ADAPTER",
                                          display_name="Loop Adapter",
                                          endpoint_ref=f'"{sys.executable}" "{adapter.as_posix()}"',
                                          secret_ref=None, budget_policy={}, enabled=True)
        self.assertEqual(upsert_provider(reg, entry=entry)["status"], "PASS")
        out = fl.run_once(self.repo, provider_registry=reg, now=self.now)
        self.assertEqual(out["status"], "PASS", out)
        self.assertEqual(out["provider"]["kind"], "registry")
        self.assertEqual(out["cycle"]["executed"], 1)
        self.assertEqual(out["cycle"]["returned"], 1)
        baton = next(b for b in bm.status(self.es)["batons"]
                     if b["work_id"] == "FRONTIER_ITEM:FRONTIER:FU:NEED:one_root")
        full = bm.get(self.es, baton["baton_id"])
        self.assertEqual(full["current_stage"], "COMPLETE")
        self.assertEqual(len(full.get("returns") or []), 1)
        # the returned FRONTIER_ITEM capsule fed the reconciliation chain: events written,
        # terminal frontier reconciliation resolved the FRONTIER_ITEM in the frontier store
        rec = out["reconciliation"]
        self.assertEqual(rec["events_written"], 2)
        self.assertEqual(rec["terminal"]["status"], "RECONCILED")
        self.assertEqual(rec["terminal"]["frontiers_resolved"], 1)
        self.assertIn(rec["result_reconciliation"]["status"], ("PASS", "NO_ACTION"))
        self.assertTrue((self.es / "frontier_events.jsonl").is_file())
        self.assertTrue(any((self.es / "frontier_results").glob("*.json")))
        from Core.coordination.sqlite_store import ProjectBrainStore
        store = ProjectBrainStore(self.es / fr.STORE_NAME)
        store.initialize()
        items = store.list_objects(object_types=["FRONTIER_ITEM"])
        ref = next(i for i in items if i["object_id"] == "FRONTIER:FU:NEED:one_root")
        self.assertEqual(ref["frontier_status"], "RESOLVED")


if __name__ == "__main__":
    unittest.main()
