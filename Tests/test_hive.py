"""Tests for S5 — hive glue (Core.coordination.hive): slots from the presence ledger and the
scope-intent coordination projection feeding the ported local_hive_supervisor planner.

The planner / capsule executor semantics are covered by their ported prototype tests
(Tests/test_local_hive_supervisor.py, test_hive_capsule_executor.py).
"""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from Core.coordination import hive, workers as wk
from Core.coordination import local_hive_supervisor as lhs
from Core.recomposition import scope_intents

T0 = "2026-12-31T10:00:00Z"


def _at(seconds: int) -> str:
    base = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
    return datetime.fromtimestamp(base.timestamp() + seconds, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _ci(worker_id, caps=("IMPLEMENT",), domain="alpha"):
    return {"schema": "PB_WORKER_CHECK_IN_V1", "worker_id": worker_id, "session_id": "sess-" + worker_id,
            "process_id": "pid:1", "domain_scope": [domain], "supported_capabilities": list(caps),
            "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
            "constraints": {"allowed_domains": [domain], "available_providers": [],
                            "denied_collision_scopes": []}}


class HiveSlotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.es = Path(self.tmp.name) / "engine_state"
        self.es.mkdir()
        for wid, exp in (("worker:a", _at(600)), ("worker:b", _at(60))):
            self.assertEqual(wk.register_or_refresh(
                self.es, worker_check_in=_ci(wid), subject_id="SUBJ:" + wid, domain_id="alpha",
                heartbeat_at_utc=T0, expires_at_utc=exp,
                capacity_profile={"worker_id": wid, "max_active_batons": 1,
                                  "max_mutating_batons": 1})["status"], "ACTIVE")

    def tearDown(self):
        self.tmp.cleanup()

    def test_slots_from_state_only_active_workers_and_planner_valid_slots(self):
        slots = hive.slots_from_state(self.es, now_utc=_at(30))
        self.assertEqual([s["slot_id"] for s in slots], ["worker:a", "worker:b"])
        for slot in slots:
            self.assertIsNone(lhs._validate_slot(slot))
            self.assertEqual(slot["schema"], "PB_LOCAL_HIVE_WORKER_SLOT_V1")
            self.assertEqual(slot["slot_kind"], "REASONING_PROVIDER_NEUTRAL")
            self.assertEqual(slot["supported_capabilities"], ["IMPLEMENT"])
        # worker:b expired → excluded, deterministically ordered by worker_id
        later = hive.slots_from_state(self.es, now_utc=_at(120))
        self.assertEqual([s["slot_id"] for s in later], ["worker:a"])
        capped = hive.slots_from_state(self.es, now_utc=_at(30), max_slots=1)
        self.assertEqual(len(capped), 1)

    def test_slot_from_presence_refuses_incomplete_rows(self):
        self.assertIsNone(hive.slot_from_presence({"worker_id": "w", "domain_scope": [],
                                                   "supported_capabilities": ["IMPLEMENT"]}))
        self.assertIsNone(hive.slot_from_presence({"worker_id": "w", "domain_scope": ["a"],
                                                   "supported_capabilities": []}))
        slot = hive.slot_from_presence({"worker_id": "w", "domain_scope": ["a"],
                                        "supported_capabilities": ["READ"]},
                                       slot_kind="DETERMINISTIC_LOCAL")
        self.assertEqual(slot["slot_kind"], "DETERMINISTIC_LOCAL")
        self.assertEqual(slot["available_providers"], [])

    def test_scope_intent_projection_for_hive_planner(self):
        base = Path(self.tmp.name)
        scope_intents.claim("hermes:s1", "Core/recomposition/weave.py", base=base)
        proj = scope_intents.projection(base=base)
        self.assertEqual(proj["schema"], "PB_SESSION_CLERICAL_PROJECTION_V1")
        self.assertEqual(proj["status"], "PASS")
        self.assertEqual(proj["active_work_intents"][0]["session_id"], "hermes:s1")
        self.assertEqual(proj["active_work_intents"][0]["collision_scopes"],
                         ["core/recomposition/weave.py"])
        self.assertEqual(hive.project_from_scope_intents(base=base)["schema"],
                         "PB_SESSION_CLERICAL_PROJECTION_V1")


if __name__ == "__main__":
    unittest.main()
