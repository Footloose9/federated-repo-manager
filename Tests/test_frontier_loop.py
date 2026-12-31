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

    def _adapter_registry(self):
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
        return reg

    def test_registry_provider_executes_a_generic_work_baton(self):
        reg = self._adapter_registry()
        bm.open_baton(self.es, work_id="WORK:X", objective="generic work X",
                      collision_scopes=["scope:x"], required_capabilities=["IMPLEMENT"],
                      bounded_context_refs=["CTX:X"])
        # limit=0: no FRONTIER_ITEM repair batons materialised; only the generic baton runs
        out = fl.run_once(self.repo, limit=0, provider_registry=reg, now=self.now)
        self.assertEqual(out["status"], "PASS", out)
        self.assertEqual(out["provider"]["kind"], "registry")
        self.assertEqual(out["cycle"]["executed"], 1)
        self.assertEqual(out["cycle"]["returned"], 1)
        full = bm.get(self.es, next(b["baton_id"] for b in bm.status(self.es)["batons"]
                                    if b["work_id"] == "WORK:X"))
        self.assertEqual(full["current_stage"], "COMPLETE")
        self.assertEqual(len(full.get("returns") or []), 1)

    def test_provider_is_deferred_for_repair_frontier_batons(self):
        reg = self._adapter_registry()
        out = fl.run_once(self.repo, limit=1, provider_registry=reg, now=self.now)
        self.assertEqual(out["status"], "PLAN_ONLY")
        self.assertEqual(out["reason"], "REPAIR_FRONTIER_ITEMS_NEED_STEWARD_EXECUTOR")
        self.assertEqual(out["provider"]["kind"], "registry_deferred")
        self.assertEqual(out["materialise"]["opened"], 1)
        self.assertEqual(out["cycle"]["executed"], 0)
        self.assertEqual(out["cycle"]["returned"], 0)
        stages = {b["work_id"]: b["current_stage"] for b in bm.status(self.es)["batons"]}
        self.assertEqual(stages["FRONTIER_ITEM:FRONTIER:FU:NEED:one_root"], "OPEN")


if __name__ == "__main__":
    unittest.main()
