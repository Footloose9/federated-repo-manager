"""Tests for S2 — lease-backed scope claims (Core.coordination.scope_leases), the
scope_intents lease binding + constraints(), and the ported dispatch_coordination module.

Prototype provenance: project-brain-control-plane (HEAD 82268637) src/core/dispatch_coordination.py.
"""
import json
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from Core.coordination import coordinator_leases as cl
from Core.coordination import dispatch_coordination as dc
from Core.coordination import scope_leases as sl
from Core.recomposition import scope_intents

T0 = "2026-12-31T10:00:00Z"


def _at(seconds: int) -> str:
    base = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
    return datetime.fromtimestamp(base.timestamp() + seconds, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


class ScopeLeaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.es = Path(self.tmp.name) / "engine_state"
        self.es.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_acquire_conflict_on_same_and_overlapping_paths(self):
        a = sl.acquire(self.es, actor="hermes:s1", path="core/recomposition", ttl_s=600, now=T0)
        self.assertEqual(a["status"], "ACTIVE")
        self.assertTrue((self.es / sl.STATE_NAME).is_file())
        # same path, other actor → CONFLICT (never silently free)
        b = sl.acquire(self.es, actor="codex:w1", path="core/recomposition", ttl_s=600, now=T0)
        self.assertEqual(b["status"], "CONFLICT")
        self.assertEqual(b["conflicting_lease_ids"], [a["lease_id"]])
        self.assertEqual(b["conflicting_holders"], ["actor:hermes:s1"])
        # overlapping prefix, other actor → CONFLICT
        c = sl.acquire(self.es, actor="codex:w1", path="core/recomposition/weave.py", ttl_s=600, now=T0)
        self.assertEqual(c["status"], "CONFLICT")
        # same actor may overlap its own claims
        d = sl.acquire(self.es, actor="hermes:s1", path="core/recomposition/weave.py", ttl_s=600, now=T0)
        self.assertEqual(d["status"], "ACTIVE")
        st = sl.status(self.es, now=T0)
        self.assertEqual(len(st["active"]), 2)
        # exact re-claim of the same actor's path reuses the lease
        again = sl.acquire(self.es, actor="hermes:s1", path="core/recomposition", ttl_s=600, now=T0)
        self.assertEqual(again["status"], "ACTIVE")
        self.assertTrue(again.get("reused"))
        self.assertEqual(again["lease_id"], a["lease_id"])

    def test_release_frees_the_path_for_another_actor(self):
        a = sl.acquire(self.es, actor="hermes:s1", path="core/x.py", ttl_s=600, now=T0)
        rel = sl.release(self.es, actor="hermes:s1", path="core/x.py", now=_at(10))
        self.assertEqual(rel["status"], "RELEASED")
        self.assertEqual(rel["released"], [a["lease_id"]])
        b = sl.acquire(self.es, actor="codex:w1", path="core/x.py", ttl_s=600, now=_at(11))
        self.assertEqual(b["status"], "ACTIVE")

    def test_expired_lease_is_stale_and_recovered_explicitly(self):
        a = sl.acquire(self.es, actor="hermes:s1", path="tests/test_x.py", ttl_s=30, now=T0)
        st = sl.status(self.es, now=_at(31))
        self.assertEqual([x["lease_id"] for x in st["stale"]], [a["lease_id"]])
        self.assertEqual(st["active"], [])
        b = sl.acquire(self.es, actor="codex:w1", path="tests/test_x.py", ttl_s=60, now=_at(31))
        self.assertEqual(b["status"], "ACTIVE")
        self.assertEqual(b.get("recovered_from"), a["lease_id"])
        state = sl.load_state(self.es)
        old = cl.find_lease(state, a["lease_id"])
        self.assertEqual(old["state"], "STALE")
        self.assertEqual(old["stale_reason"], "LEASE_EXPIRED")
        # an unrelated path is free; the recovered lease is the one that later goes stale
        c = sl.acquire(self.es, actor="hermes:s1", path="core/x.py", ttl_s=600, now=_at(40))
        self.assertEqual(c["status"], "ACTIVE")
        later = sl.status(self.es, now=_at(100))
        self.assertEqual([x["lease_id"] for x in later["stale"]], [b["lease_id"]])


class ScopeIntentLeaseBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_claim_is_lease_backed_and_release_closes_lease(self):
        out = scope_intents.claim("hermes:s1", ["Core/recomposition/weave.py"], purpose="s2",
                                  base=self.base)
        self.assertTrue(out["ok"])
        self.assertTrue(out["lease_backed"])
        self.assertEqual(out["lease"]["status"], "OK")
        self.assertEqual(len(out["lease"]["granted"]), 1)
        g = out["lease"]["granted"][0]
        self.assertEqual(g["path"], "core/recomposition/weave.py")
        st = sl.status(self.base / "engine_state")
        self.assertEqual([x["scope_id"] for x in st["active"]], ["core/recomposition/weave.py"])
        self.assertEqual(st["active"][0]["holder_instance_id"], "actor:hermes:s1")
        # status() exposes the lease ledger summary
        sst = scope_intents.status(self.base)
        self.assertTrue(sst["lease_ledger"]["present"])
        self.assertEqual(sst["lease_ledger"]["active"], 1)
        # release closes the lease
        rel = scope_intents.release(out["intent"]["id"], out["release_token"], base=self.base)
        self.assertTrue(rel["ok"])
        st2 = sl.status(self.base / "engine_state")
        self.assertEqual(st2["active"], [])
        self.assertEqual(st2["leases"][0]["state"], "RELEASED")

    def test_overlapping_claim_reports_conflict_and_marks_lease_conflicted(self):
        a = scope_intents.claim("hermes:s1", "Core/recomposition", base=self.base)
        self.assertTrue(a["lease_backed"])
        b = scope_intents.claim("codex:w1", ["Core/recomposition/weave.py"], base=self.base)
        self.assertTrue(b["ok"])
        self.assertTrue(b["overlap"])
        self.assertFalse(b["lease_backed"])
        self.assertTrue(b["lease"]["conflicted"])
        self.assertEqual(b["lease"]["conflicted"][0]["path"], "core/recomposition/weave.py")
        self.assertTrue(b["lease"]["conflicted"][0]["conflicting_lease_ids"])

    def test_constraints_deny_other_actors_scopes_only(self):
        scope_intents.claim("hermes:s1", "Core/recomposition", base=self.base)
        other = scope_intents.constraints("codex:w1", base=self.base)
        self.assertEqual(other["status"], "PASS")
        self.assertEqual(other["denied_collision_scopes"], ["core/recomposition"])
        self.assertEqual(other["active_other_work"][0]["session_id"], "hermes:s1")
        own = scope_intents.constraints("hermes:s1", base=self.base)
        self.assertEqual(own["status"], "PASS")
        self.assertEqual(own["denied_collision_scopes"], [])
        empty = scope_intents.constraints("", base=self.base)
        self.assertEqual(empty["status"], "FAIL_CLOSED")
        self.assertEqual(empty["reason"], "SESSION_ID_REQUIRED")

    def test_released_claims_are_terminal_not_denied(self):
        a = scope_intents.claim("hermes:s1", "Core/recomposition/weave.py", base=self.base)
        scope_intents.release(a["intent"]["id"], a["release_token"], base=self.base)
        other = scope_intents.constraints("codex:w1", base=self.base)
        self.assertEqual(other["denied_collision_scopes"], [])
        self.assertEqual(other["terminal_work_count"], 1)


class DispatchCoordinationTests(unittest.TestCase):
    def _projection(self):
        return {"schema": dc.PROJECTION_SCHEMA, "status": "PASS", "feed_revision": "r1",
                "active_work_intents": [
                    {"session_id": "hermes:s1", "work_id": "adv-1", "event_id": "e1",
                     "collision_scopes": ["Core/recomposition"]},
                    {"session_id": "codex:w1", "work_id": "adv-2", "event_id": "e2",
                     "collision_scopes": ["Tests"]},
                ],
                "terminal_work": [{"work_id": "adv-0"}], "collision_warnings": []}

    def test_derive_denies_other_sessions_only(self):
        out = dc.derive_dispatch_collision_constraints(self._projection(), session_id="codex:w1")
        self.assertEqual(out["status"], "PASS")
        self.assertEqual(out["denied_collision_scopes"], ["Core/recomposition"])
        self.assertEqual(out["active_other_work"][0]["session_id"], "hermes:s1")
        self.assertEqual(out["terminal_work_count"], 1)
        self.assertFalse(out["grants_authority"])
        self.assertTrue(out["coordination_state_ref"].startswith("PB_DISPATCH_COORDINATION_STATE_V1:"))

    def test_fail_closed_reasons(self):
        self.assertEqual(dc.derive_dispatch_collision_constraints({}, session_id="x")["reason"],
                         "COORDINATION_PROJECTION_SCHEMA_MISMATCH")
        bad = dict(self._projection(), status="FAIL_CLOSED")
        self.assertEqual(dc.derive_dispatch_collision_constraints(bad, session_id="x")["reason"],
                         "COORDINATION_PROJECTION_NOT_PASS")
        self.assertEqual(dc.derive_dispatch_collision_constraints(self._projection(), session_id="")["reason"],
                         "SESSION_ID_REQUIRED")

    def test_apply_merges_existing_denied_scopes(self):
        check_in = {"session_id": "codex:w1",
                    "constraints": {"denied_collision_scopes": ["docs"]}}
        out = dc.apply_coordination_constraints(check_in, self._projection())
        self.assertEqual(out["status"], "PASS")
        self.assertEqual(out["check_in"]["constraints"]["denied_collision_scopes"],
                         ["Core/recomposition", "docs"])


if __name__ == "__main__":
    unittest.main()
