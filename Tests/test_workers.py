"""Tests for S4 — worker presence ledger (Core.coordination.workers), capacity and ported helpers.

The pure helper modules have their own ported prototype tests
(Tests/test_worker_capacity.py, test_work_field.py, test_ready_dispatch.py); these tests
cover the FU presence ledger and its capacity coupling.
"""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from Core.coordination import workers as wk

T0 = "2026-12-31T10:00:00Z"


def _at(seconds: int) -> str:
    base = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
    return datetime.fromtimestamp(base.timestamp() + seconds, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _check_in(worker_id="worker:a"):
    return {"schema": "PB_WORKER_CHECK_IN_V1", "worker_id": worker_id, "session_id": "sess-1",
            "process_id": "pid:4242", "domain_scope": ["alpha"],
            "supported_capabilities": ["IMPLEMENT"], "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
            "constraints": {"allowed_domains": ["alpha"], "available_providers": [],
                            "denied_collision_scopes": []}}


def _profile(worker_id="worker:a", max_active=2, max_mutating=1):
    return {"worker_id": worker_id, "max_active_batons": max_active,
            "max_mutating_batons": max_mutating}


class WorkerPresenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.es = Path(self.tmp.name) / "engine_state"
        self.es.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def _register(self, worker_id="worker:a", **kw):
        args = dict(worker_check_in=_check_in(worker_id), subject_id="SUBJ:1", domain_id="alpha",
                    heartbeat_at_utc=T0, expires_at_utc=_at(600),
                    capacity_profile=_profile(worker_id))
        args.update(kw)
        return wk.register_or_refresh(self.es, **args)

    def test_register_evaluate_registry_and_capacity(self):
        out = self._register()
        self.assertEqual(out["status"], "ACTIVE")
        self.assertEqual(out["worker_id"], "worker:a")
        self.assertFalse(out["authority_granted"])
        self.assertEqual(out["presence_id"], wk.worker_presence_id("worker:a"))
        self.assertTrue((self.es / wk.STATE_NAME).is_file())
        ev = wk.evaluate(self.es, worker_id="worker:a", now_utc=_at(30))
        self.assertEqual(ev["status"], "ACTIVE")
        self.assertTrue(ev["dispatch_eligible"])
        reg = wk.registry(self.es, now_utc=_at(30))
        self.assertEqual(reg["status"], "PASS")
        self.assertEqual(reg["worker_count"], 1)
        self.assertEqual(reg["workers"][0]["worker_id"], "worker:a")
        self.assertEqual(reg["workers"][0]["max_mutating_batons"], 1)
        # capacity: free, then full for another MUTATING baton at the cap
        cap = wk.capacity(self.es, worker_id="worker:a", active_batons=[],
                          requested_mutation_class="MUTATING")
        self.assertEqual(cap["status"], "CAPACITY_AVAILABLE")
        batons = [{"worker_id": "worker:a", "state": "ACTIVE", "mutation_class": "MUTATING",
                   "work_id": "WORK:1", "lease_id": "L1"}]
        cap2 = wk.capacity(self.es, worker_id="worker:a", active_batons=batons,
                           requested_mutation_class="MUTATING")
        self.assertEqual(cap2["status"], "CAPACITY_FULL")
        self.assertEqual(cap2["active_mutating_baton_count"], 1)
        cap3 = wk.capacity(self.es, worker_id="worker:a", active_batons=batons,
                           requested_mutation_class="READ_ONLY")
        self.assertEqual(cap3["status"], "CAPACITY_AVAILABLE")

    def test_absent_worker_evaluates_absent_and_fails_closed_for_capacity(self):
        ev = wk.evaluate(self.es, worker_id="worker:nobody", now_utc=_at(30))
        self.assertEqual(ev["status"], "ABSENT")
        self.assertFalse(ev["dispatch_eligible"])
        cap = wk.capacity(self.es, worker_id="worker:nobody", active_batons=[],
                          requested_mutation_class="MUTATING")
        self.assertEqual(cap["reason"], "WORKER_PRESENCE_ABSENT")
        self.assertEqual(wk.registry(self.es, now_utc=_at(30))["worker_count"], 0)

    def test_expired_presence_is_stale_candidate_then_stale_with_event(self):
        self._register()
        ev = wk.evaluate(self.es, worker_id="worker:a", now_utc=_at(601))
        self.assertEqual(ev["status"], "STALE_RECOVERY_CANDIDATE")
        self.assertFalse(ev["dispatch_eligible"])
        reg = wk.registry(self.es, now_utc=_at(601))
        self.assertEqual(reg["stale_recovery_candidates"], ["worker:a"])
        self.assertEqual(reg["worker_count"], 0)
        marked = wk.mark_expired_stale(self.es, worker_id="worker:a", now_utc=_at(601),
                                       observed_main_ref="main:abc")
        self.assertEqual(marked["status"], "WORKER_MARKED_STALE")
        self.assertTrue(marked["event_id"].startswith("PB_COORD_EVENT:"))
        st = wk.status(self.es, now=_at(601))
        self.assertEqual(st["stale_recovery_candidates"], [])
        self.assertEqual(st["events"], 1)
        ev2 = wk.evaluate(self.es, worker_id="worker:a", now_utc=_at(602))
        self.assertEqual(ev2["status"], "STALE")
        # not expired → cannot be marked stale
        self._register(worker_id="worker:b")
        fresh = wk.mark_expired_stale(self.es, worker_id="worker:b", now_utc=_at(10),
                                      observed_main_ref="main:abc")
        self.assertEqual(fresh["status"], "FAIL_CLOSED")
        self.assertEqual(fresh["reason"], "WORKER_PRESENCE_NOT_EXPIRED")
        missing_ref = wk.mark_expired_stale(self.es, worker_id="worker:a", now_utc=_at(700),
                                            observed_main_ref="")
        self.assertEqual(missing_ref["reason"], "OBSERVED_MAIN_REF_REQUIRED")

    def test_refresh_replaces_presence_and_validates_inputs(self):
        self._register()
        self.assertEqual(wk.registry(self.es, now_utc=_at(30))["worker_count"], 1)
        again = self._register(heartbeat_at_utc=_at(100), expires_at_utc=_at(1000))
        self.assertEqual(again["status"], "ACTIVE")
        self.assertEqual(wk.evaluate(self.es, worker_id="worker:a", now_utc=_at(700))["status"],
                         "ACTIVE")
        bad_ci = self._register(worker_check_in={"schema": "nope"})
        self.assertEqual(bad_ci["reason"], "WORKER_CHECK_IN_INVALID")
        mismatch = self._register(capacity_profile=_profile("worker:other"))
        self.assertEqual(mismatch["reason"], "CAPACITY_PROFILE_WORKER_MISMATCH")
        ordering = self._register(heartbeat_at_utc=_at(100), expires_at_utc=_at(50))
        self.assertEqual(ordering["reason"], "PRESENCE_EXPIRY_MUST_BE_FUTURE")
        bad_max = self._register(capacity_profile=_profile(max_active=1, max_mutating=2))
        self.assertEqual(bad_max["reason"], "MAX_MUTATING_BATONS_INVALID")
        scope = self._register(subject_id="SUBJ:OTHER", domain_id="alpha")
        self.assertEqual(scope["reason"], "WORKER_PRESENCE_SCOPE_COLLISION")


if __name__ == "__main__":
    unittest.main()
