"""Tests for S6 — FU estate catalog builder (Core.coordination.estate_catalog) and
hive.plan_from_estate: baton ledger -> PB_PORTFOLIO_READY_WORK_CATALOG_V1 -> plan_local_hive."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from Core.coordination import batons as bm
from Core.coordination import estate_catalog as ec
from Core.coordination import hive, workers as wk
from Core.recomposition import scope_intents

T0 = "2026-12-31T10:00:00Z"


def _at(seconds: int) -> str:
    base = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
    return datetime.fromtimestamp(base.timestamp() + seconds, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _ci(worker_id):
    return {"schema": "PB_WORKER_CHECK_IN_V1", "worker_id": worker_id, "session_id": "sess-" + worker_id,
            "process_id": "pid:1", "domain_scope": ["alpha"], "supported_capabilities": ["IMPLEMENT"],
            "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
            "constraints": {"allowed_domains": ["alpha"], "available_providers": [],
                            "denied_collision_scopes": []}}


class EstateCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.es = self.base / "engine_state"
        self.es.mkdir()
        import time as _time
        now = datetime.now(timezone.utc)
        self.t0 = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.exp = datetime.fromtimestamp(now.timestamp() + 3600, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        for wid in ("worker:a", "worker:b"):
            self.assertEqual(wk.register_or_refresh(
                self.es, worker_check_in=_ci(wid), subject_id="SUBJ:" + wid, domain_id="alpha",
                heartbeat_at_utc=self.t0, expires_at_utc=self.exp,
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
        self.d = bm.open_baton(self.es, work_id="WORK:D", objective="D needs grant",
                               collision_scopes=["scope:d"], required_capabilities=["IMPLEMENT"],
                               authority_prerequisites=["GRANT:IMPLEMENT"],
                               bounded_context_refs=["CTX:D"], completion_criteria=["done D"],
                               source_refs=["STATE:1"])["baton"]["baton_id"]
        self.c = bm.open_baton(self.es, work_id="WORK:C", objective="C done",
                               collision_scopes=["scope:c"], required_capabilities=["IMPLEMENT"],
                               bounded_context_refs=["CTX:C"])["baton"]["baton_id"]
        bm.activate(self.es, self.c, worker="worker:a")
        bm.complete(self.es, self.c, worker="worker:a", result_ref="commit:done")

    def tearDown(self):
        self.tmp.cleanup()

    def test_catalog_offers_only_open_batons_and_never_invents_authority(self):
        cat = ec.build_catalog(self.es, current_main_ref="main@t1", domain_id="alpha",
                               priorities={"WORK:A": 10, "WORK:B": 5})
        self.assertEqual(cat["schema"], "PB_PORTFOLIO_READY_WORK_CATALOG_V1")
        self.assertEqual(cat["status"], "ACTIVE_CURRENT_PROJECTION")
        self.assertEqual(cat["observed_main_ref"], "main@t1")
        ids = [r["work_id"] for r in cat["work_records"]]
        self.assertEqual(ids, ["WORK:A", "WORK:B", "WORK:D"])
        by = {r["work_id"]: r for r in cat["work_records"]}
        self.assertEqual(by["WORK:A"]["authority_state"], "ALLOW")
        self.assertEqual(by["WORK:A"]["readiness"], "READY")
        self.assertEqual(by["WORK:D"]["authority_state"], "DENY")  # no grant supplied
        self.assertEqual(by["WORK:A"]["collision_scope"], ["scope:a"])
        self.assertEqual(by["WORK:A"]["source_baton_id"], self.a)
        # with the grant the gated baton becomes ALLOW with its reference
        cat2 = ec.build_catalog(self.es, current_main_ref="main@t1", domain_id="alpha",
                                granted_capabilities=["GRANT:IMPLEMENT"])
        by2 = {r["work_id"]: r for r in cat2["work_records"]}
        self.assertEqual(by2["WORK:D"]["authority_state"], "ALLOW")
        self.assertEqual(by2["WORK:D"]["authority_refs"], ["BATON_AUTH:GRANT:IMPLEMENT"])
        # catalog ids are deterministic for the same inputs
        cat3 = ec.build_catalog(self.es, current_main_ref="main@t1", domain_id="alpha",
                                granted_capabilities=["GRANT:IMPLEMENT"])
        self.assertEqual(cat3["catalog_id"], cat2["catalog_id"])
        with self.assertRaises(ValueError):
            ec.build_catalog(self.es, current_main_ref="")

    def test_plan_from_estate_dispatches_two_noncolliding_batons(self):
        proj = scope_intents.projection(base=self.base)
        out = hive.plan_from_estate(self.es, hive_id="H1", cycle_id="C1",
                                    current_main_ref="main@t1", domain_id="alpha",
                                    priorities={"WORK:A": 10, "WORK:B": 5}, projection=proj)
        self.assertEqual(out["status"], "PASS", out.get("reason"))
        self.assertEqual(out["capsule_count"], 2)
        self.assertEqual([c["work_id"] for c in out["capsules"]], ["WORK:A", "WORK:B"])
        self.assertFalse(out["authority_granted"])
        self.assertFalse(out["provider_calls_performed"])
        self.assertEqual(out["catalog_id"], ec.build_catalog(
            self.es, current_main_ref="main@t1", domain_id="alpha",
            priorities={"WORK:A": 10, "WORK:B": 5})["catalog_id"])
        # no live presence at a later time → no slots → nothing dispatched
        later = hive.slots_from_state(self.es, now_utc="2099-01-01T00:00:00Z")
        self.assertEqual(later, [])


if __name__ == "__main__":
    unittest.main()
