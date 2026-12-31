"""Tests for S6 item 5 — hive_cycle.run_cycle: baton → catalog → slots → plan → execute → typed return."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from Core.coordination import batons as bm
from Core.coordination import hive_cycle as hc
from Core.coordination import worker_returns as wr
from Core.coordination import workers as wk
from Core.coordination.worker_interface import EchoProvider


def _ci(worker_id):
    return {"schema": "PB_WORKER_CHECK_IN_V1", "worker_id": worker_id, "session_id": "sess-" + worker_id,
            "process_id": "pid:1", "domain_scope": ["alpha"], "supported_capabilities": ["IMPLEMENT"],
            "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
            "constraints": {"allowed_domains": ["alpha"], "available_providers": [],
                            "denied_collision_scopes": []}}


def _projection():
    return {"schema": "PB_SESSION_CLERICAL_PROJECTION_V1", "status": "PASS", "feed_revision": "r1",
            "active_work_intents": [], "terminal_work": [], "collision_warnings": []}


class HiveCycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.es = Path(self.tmp.name) / "engine_state"
        self.es.mkdir()
        now = datetime.now(timezone.utc)
        hb = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        exp = datetime.fromtimestamp(now.timestamp() + 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.now = hb
        for wid in ("worker:a", "worker:b"):
            self.assertEqual(wk.register_or_refresh(
                self.es, worker_check_in=_ci(wid), subject_id="SUBJ:" + wid, domain_id="alpha",
                heartbeat_at_utc=hb, expires_at_utc=exp,
                capacity_profile={"worker_id": wid, "max_active_batons": 1,
                                  "max_mutating_batons": 1})["status"], "ACTIVE")
        self.a = bm.open_baton(self.es, work_id="WORK:A", objective="A",
                               collision_scopes=["scope:a"], required_capabilities=["IMPLEMENT"],
                               bounded_context_refs=["CTX:A"], completion_criteria=["done A"],
                               source_refs=["STATE:1"])["baton"]["baton_id"]
        self.b = bm.open_baton(self.es, work_id="WORK:B", objective="B",
                               collision_scopes=["scope:b"], required_capabilities=["IMPLEMENT"],
                               bounded_context_refs=["CTX:B"], completion_criteria=["done B"],
                               source_refs=["STATE:1"])["baton"]["baton_id"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_dry_run_plans_without_execution(self):
        out = hc.run_cycle(self.es, hive_id="H1", cycle_id="C1", current_main_ref="main@t1",
                           domain_id="alpha", projection=_projection(), dry_run=True,
                           now_utc=self.now)
        self.assertEqual(out["status"], "PLAN_ONLY")
        self.assertEqual(out["capsule_count"], 2)
        self.assertEqual(out["executed"], 0)
        self.assertEqual(bm.get(self.es, self.a)["current_stage"], "OPEN")

    def test_provider_required(self):
        out = hc.run_cycle(self.es, hive_id="H1", cycle_id="C1", current_main_ref="main@t1",
                           domain_id="alpha", projection=_projection(), now_utc=self.now)
        self.assertEqual(out["status"], "FAIL_CLOSED")
        self.assertEqual(out["reason"], "PROVIDER_REQUIRED")

    def test_cycle_executes_capsules_and_records_typed_returns(self):
        out = hc.run_cycle(self.es, hive_id="H1", cycle_id="C1", current_main_ref="main@t1",
                           domain_id="alpha", projection=_projection(), provider=EchoProvider(),
                           now_utc=self.now)
        self.assertEqual(out["status"], "PASS", out.get("results"))
        self.assertEqual(out["executed"], 2)
        self.assertEqual(out["returned"], 2)
        self.assertEqual([r["work_id"] for r in out["results"]], ["WORK:A", "WORK:B"])
        for row in out["results"]:
            self.assertEqual(row["status"], "RETURNED")
            self.assertEqual(row["return_status"], "RETURN_RECORDED")
            self.assertTrue(row["return_id"].startswith("PB_TYPED_WORKER_RETURN:"))
        self.assertEqual(bm.get(self.es, self.a)["current_stage"], "COMPLETE")
        self.assertEqual(bm.get(self.es, self.b)["current_stage"], "COMPLETE")
        self.assertEqual(bm.get(self.es, self.a)["result_ref"],
                         "capsule:" + out["results"][0]["execution_result_id"])
        st = wr.status(self.es)
        self.assertEqual(st["count"], 2)
        # derived hive-slot presences were registered for the capsule workers
        reg = wk.registry(self.es, now_utc=self.now)
        self.assertEqual(reg["status"], "PASS")
        self.assertEqual(reg["worker_count"], 4)

    def test_registry_provider_runs_cycle_end_to_end(self):
        import sys as _sys
        adapter = Path(self.tmp.name) / "adapter.py"
        adapter.write_text(
            "import json,sys\n"
            "req=json.loads(sys.stdin.buffer.read().decode('utf-8'))\n"
            "refs=sorted({s for item in req.get('context',{}).get('items',[]) for s in item.get('source_ids',[])})\n"
            "out={'schema':'PB_JSON_STDIO_PROVIDER_RESPONSE_V1','status':'PASS','answer':'configured-provider-ok',"
            "'provenance_refs':refs,'model_metadata':{'adapter':'test'}}\n"
            "sys.stdout.write(json.dumps(out))\n", encoding="utf-8")
        from Core.coordination.provider_connection_manager import (
            build_provider_connection, upsert_provider)
        reg = Path(self.tmp.name) / "providers.json"
        ref = f'"{_sys.executable}" "{adapter.as_posix()}"'
        entry = build_provider_connection(provider_id="provider:test", kind="STDIO_ADAPTER",
                                          display_name="Test Provider", endpoint_ref=ref,
                                          secret_ref=None, budget_policy={}, enabled=True)
        self.assertEqual(upsert_provider(reg, entry=entry)["status"], "PASS")
        built = hc.provider_from_registry(reg)
        self.assertEqual(built["status"], "PASS", built)
        out = hc.run_cycle(self.es, hive_id="H1", cycle_id="C1", current_main_ref="main@t1",
                           domain_id="alpha", projection=_projection(),
                           provider=built["provider"], now_utc=self.now)
        self.assertEqual(out["status"], "PASS", out.get("results"))
        self.assertEqual(out["returned"], 2)
        self.assertEqual(bm.get(self.es, self.a)["current_stage"], "COMPLETE")
        missing = hc.provider_from_registry(Path(self.tmp.name) / "nope.json")
        self.assertIn(missing["reason"], ("PROVIDER_REGISTRY_UNREADABLE",
                                          "NO_ENABLED_CONFIGURED_PROVIDER"))


if __name__ == "__main__":
    unittest.main()
