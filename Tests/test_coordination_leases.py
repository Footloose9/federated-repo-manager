"""Tests for the S1 coordination lease kernel (Core.coordination) and its driver bindings.

Ported/adapted from the Project Brain prototype tests
(project-brain-control-plane tests/core/test_task_lease_frontier.py, test_lease_liveness.py,
test_baton_continuity.py) plus Fabrica Ultima binding tests for the existing pid locks.
"""
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from Core.coordination import coordinator_leases as cl
from Core.coordination import driver_leases as dl
from Core.coordination import lease_liveness as ll
from Core.coordination import task_claims as tc


T0 = "2026-12-31T10:00:00Z"


def _at(seconds: int) -> str:
    base = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
    return datetime.fromtimestamp(base.timestamp() + seconds, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _req(state, *, lease_class="WORK_ITEM", scope="scope-1", role="weave", holder="pid:1",
         ttl=60, lease_id="L1", now=T0, head="FU_ESTATE"):
    return cl.build_request(lease_class=lease_class, scope_id=scope, holder_role=role,
                            holder_instance_id=holder, ttl_s=ttl, lease_id=lease_id,
                            now=now, expected_state_version=state["state_version"],
                            head=head)


class CoordinatorLeaseTests(unittest.TestCase):
    def test_acquire_activates_and_conflicts_on_same_scope(self):
        state = cl.new_state(T0)
        res = cl.acquire(state, _req(state, lease_id="L1"), "FU_ESTATE")
        self.assertEqual(res["status"], "ACTIVE")
        self.assertEqual(res["result"]["state"], "ACTIVE")
        self.assertEqual(res["state_version"], 1)
        # another WORK_ITEM on the same scope conflicts with the live lease
        res2 = cl.acquire(res["state"], _req(res["state"], lease_id="L2"), "FU_ESTATE")
        self.assertEqual(res2["status"], "CONFLICT")
        self.assertEqual(res2["result"]["conflicting_lease_ids"], ["L1"])
        # a different scope is independent
        res3 = cl.acquire(res["state"], _req(res["state"], lease_id="L3", scope="scope-2"), "FU_ESTATE")
        self.assertEqual(res3["status"], "ACTIVE")

    def test_master_writer_second_holder_gets_read_reconcile_only(self):
        state = cl.new_state(T0)
        a = cl.acquire(state, _req(state, lease_class="MASTER_WRITER", scope="estate",
                                   lease_id="M1"), "FU_ESTATE")
        self.assertEqual(a["status"], "ACTIVE")
        b = cl.acquire(a["state"], _req(a["state"], lease_class="MASTER_WRITER", scope="estate",
                                        lease_id="M2"), "FU_ESTATE")
        self.assertEqual(b["status"], "READ_RECONCILE_ONLY")
        self.assertEqual(b["result"]["conflicting_lease_ids"], ["M1"])

    def test_baseline_and_state_version_are_enforced(self):
        state = cl.new_state(T0)
        req = _req(state, lease_id="L1")
        req["expected_state_version"] = 5
        with self.assertRaises(cl.LeaseError):
            cl.acquire(state, req, "FU_ESTATE")
        req2 = dict(_req(state, lease_id="L1"), baseline_exchange_head="OTHER")
        with self.assertRaises(cl.LeaseError):
            cl.acquire(state, req2, "FU_ESTATE")

    def test_validation_refusals_keep_prototype_reasons(self):
        state = cl.new_state(T0)
        with self.assertRaises(cl.LeaseError) as cm:
            cl.acquire(state, _req(state, lease_class="NOPE"), "FU_ESTATE")
        self.assertEqual(cm.exception.reason, "invalid lease class")
        r = _req(state, lease_id="L1")
        del r["holder_role"]
        with self.assertRaises(cl.LeaseError) as cm:
            cl.acquire(state, r, "FU_ESTATE")
        self.assertEqual(cm.exception.reason, "missing holder_role")
        r2 = _req(state, lease_id="L1")
        r2["expires_at_utc"] = r2["heartbeat_at_utc"]
        with self.assertRaises(cl.LeaseError) as cm:
            cl.acquire(state, r2, "FU_ESTATE")
        self.assertEqual(cm.exception.reason, "invalid lease time ordering")
        a = cl.acquire(state, _req(state, lease_id="L1"), "FU_ESTATE")
        with self.assertRaises(cl.LeaseError) as cm:
            cl.acquire(a["state"], _req(a["state"], lease_id="L1", scope="x"), "FU_ESTATE")
        self.assertEqual(cm.exception.reason, "lease_id already exists")

    def test_heartbeat_and_release_lifecycle(self):
        state = cl.new_state(T0)
        a = cl.acquire(state, _req(state, lease_id="L1"), "FU_ESTATE")
        st = a["state"]
        hb = {"expected_state_version": st["state_version"], "lease_id": "L1",
              "holder_instance_id": "pid:1", "heartbeat_at_utc": _at(30),
              "expires_at_utc": _at(120)}
        hres = cl.heartbeat(st, hb)
        self.assertEqual(hres["status"], "ACTIVE")
        self.assertEqual(hres["result"]["expires_at_utc"], _at(120))
        # wrong holder cannot heartbeat or release
        with self.assertRaises(cl.LeaseError) as cm:
            cl.heartbeat(hres["state"], dict(hb, expected_state_version=hres["state_version"],
                                             holder_instance_id="pid:2",
                                             heartbeat_at_utc=_at(31), expires_at_utc=_at(130)))
        self.assertEqual(cm.exception.reason, "holder mismatch")
        # expired lease cannot heartbeat
        late = {"expected_state_version": hres["state_version"], "lease_id": "L1",
                "holder_instance_id": "pid:1", "heartbeat_at_utc": _at(200),
                "expires_at_utc": _at(300)}
        with self.assertRaises(cl.LeaseError) as cm:
            cl.heartbeat(hres["state"], late)
        self.assertEqual(cm.exception.reason, "lease already expired")
        # release frees the scope
        rel = cl.release(hres["state"], {"expected_state_version": hres["state_version"],
                                         "lease_id": "L1", "holder_instance_id": "pid:1",
                                         "released_at_utc": _at(40)})
        self.assertEqual(rel["status"], "RELEASED")
        nxt = cl.acquire(rel["state"], _req(rel["state"], lease_id="L2"), "FU_ESTATE")
        self.assertEqual(nxt["status"], "ACTIVE")

    def test_recover_requires_expiry_and_marks_predecessor_stale(self):
        state = cl.new_state(T0)
        a = cl.acquire(state, _req(state, lease_id="L1"), "FU_ESTATE")
        early = _req(a["state"], lease_id="L2", now=_at(30), ttl=60)
        early["predecessor_lease_id"] = "L1"
        with self.assertRaises(cl.LeaseError) as cm:
            cl.recover(a["state"], early, "FU_ESTATE")
        self.assertEqual(cm.exception.reason, "predecessor lease not expired")
        late = _req(a["state"], lease_id="L2", now=_at(61), ttl=60)
        late["predecessor_lease_id"] = "L1"
        rec = cl.recover(a["state"], late, "FU_ESTATE")
        self.assertEqual(rec["status"], "ACTIVE")
        old = cl.find_lease(rec["state"], "L1")
        self.assertEqual(old["state"], "STALE")
        self.assertEqual(old["stale_reason"], "LEASE_EXPIRED")
        self.assertEqual(rec["result"]["predecessor_lease_id"], "L1")

    def test_recover_dead_holder_allows_unexpired_predecessor(self):
        state = cl.new_state(T0)
        a = cl.acquire(state, _req(state, lease_id="L1"), "FU_ESTATE")
        req = _req(a["state"], lease_id="L2", now=_at(10), ttl=60)
        req["predecessor_lease_id"] = "L1"
        rec = cl.recover(a["state"], req, "FU_ESTATE", dead_holder=True)
        self.assertEqual(rec["status"], "ACTIVE")
        self.assertEqual(cl.find_lease(rec["state"], "L1")["stale_reason"], "HOLDER_DEAD")


class LeaseLivenessTests(unittest.TestCase):
    def test_healthy_then_stale_and_mark_expired_is_explicit(self):
        state = cl.new_state(T0)
        a = cl.acquire(state, _req(state, lease_id="L1"), "FU_ESTATE")["state"]
        lease = cl.find_lease(a, "L1")
        self.assertEqual(ll.evaluate(lease, _at(30))["status"], "HEALTHY")
        ev = ll.evaluate(lease, _at(60))
        self.assertEqual(ev["status"], "STALE_RECOVERY_CANDIDATE")
        self.assertFalse(ev["mutation_performed"])
        marked = ll.mark_expired_stale(a, _at(60))
        self.assertEqual(marked["marked"], ["L1"])
        after = cl.find_lease(marked["state"], "L1")
        self.assertEqual(after["state"], "STALE")
        self.assertEqual(after["stale_reason"], "LEASE_EXPIRED")
        # STALE_LEASE != FREE_WORK: the scope is still blocked until an explicit recover
        blocked = cl.acquire(marked["state"], _req(marked["state"], lease_id="L2"), "FU_ESTATE")
        self.assertEqual(blocked["status"], "CONFLICT")
        req = _req(marked["state"], lease_id="L3", now=_at(70), ttl=60)
        req["predecessor_lease_id"] = "L1"
        rec = cl.recover(marked["state"], req, "FU_ESTATE")
        self.assertEqual(rec["status"], "ACTIVE")
        self.assertEqual(cl.find_lease(rec["state"], "L1")["state"], "STALE")
        self.assertEqual(cl.find_lease(rec["state"], "L3")["predecessor_lease_id"], "L1")

    def test_released_lease_evaluates_inactive(self):
        state = cl.new_state(T0)
        a = cl.acquire(state, _req(state, lease_id="L1"), "FU_ESTATE")["state"]
        rel = cl.release(a, {"expected_state_version": a["state_version"], "lease_id": "L1",
                             "holder_instance_id": "pid:1", "released_at_utc": _at(10)})["state"]
        ev = ll.evaluate(cl.find_lease(rel, "L1"), _at(10))
        self.assertEqual(ev["status"], "INACTIVE")
        self.assertFalse(ev["stale_recovery_candidate"])

    def test_iso_after(self):
        self.assertEqual(ll.iso_after(T0, 90), _at(90))


class TaskClaimsTests(unittest.TestCase):
    def _claim_req(self, state, task_id="T1", **kw):
        req = {"task_id": task_id, "task_type": "WORK", "owner_role": "worker",
               "owner_instance_id": "pid:1", "lease_id": "L1", "authority_class": "COORDINATION",
               "baseline_exchange_head": "FU_ESTATE", "claimed_at_utc": T0,
               "expected_state_version": state["state_version"]}
        req.update(kw)
        return req

    def test_claim_attach_and_advance_to_complete(self):
        st = tc.new_state(T0)
        r = tc.claim(st, self._claim_req(st), "FU_ESTATE")
        self.assertEqual(r["status"], "CLAIMED")
        self.assertEqual(r["result"]["state"], "CLAIMED")
        again = tc.claim(r["state"], self._claim_req(r["state"]), "FU_ESTATE")
        self.assertEqual(again["status"], "ATTACHED_TO_EXISTING")
        cur = r["state"]
        for target in ("ACTIVE", "RESULT_READY", "VALIDATING", "INTEGRATING"):
            req = {"task_id": "T1", "owner_instance_id": "pid:1", "target_state": target,
                   "baseline_exchange_head": "FU_ESTATE", "at_utc": T0,
                   "expected_state_version": cur["state_version"]}
            adv = tc.advance(cur, req, "FU_ESTATE")
            self.assertEqual(adv["status"], target)
            cur = adv["state"]
        done = tc.advance(cur, {"task_id": "T1", "owner_instance_id": "pid:1",
                                "target_state": "COMPLETE", "result_ref": "R1",
                                "release_ref": "REL1", "baseline_exchange_head": "FU_ESTATE",
                                "at_utc": T0, "expected_state_version": cur["state_version"]},
                          "FU_ESTATE")
        self.assertEqual(done["status"], "COMPLETE")
        self.assertEqual(done["result"]["completed_at_utc"], T0)
        after = tc.claim(done["state"], self._claim_req(done["state"]), "FU_ESTATE")
        self.assertEqual(after["status"], "ALREADY_COMPLETE")

    def test_advance_refusals(self):
        st = tc.new_state(T0)
        r = tc.claim(st, self._claim_req(st), "FU_ESTATE")
        cur = r["state"]
        # can't jump CLAIMED → COMPLETE; owner must match; complete needs refs
        with self.assertRaises(tc.ClaimError) as cm:
            tc.advance(cur, {"task_id": "T1", "owner_instance_id": "pid:1",
                             "target_state": "COMPLETE", "result_ref": "R", "release_ref": "X",
                             "baseline_exchange_head": "FU_ESTATE", "at_utc": T0,
                             "expected_state_version": cur["state_version"]}, "FU_ESTATE")
        self.assertEqual(cm.exception.reason, "invalid task transition")
        with self.assertRaises(tc.ClaimError) as cm:
            tc.advance(cur, {"task_id": "T1", "owner_instance_id": "pid:2",
                             "target_state": "ACTIVE", "baseline_exchange_head": "FU_ESTATE",
                             "at_utc": T0, "expected_state_version": cur["state_version"]},
                       "FU_ESTATE")
        self.assertEqual(cm.exception.reason, "owner mismatch")


class DriverLeaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.es = Path(self.tmp.name) / "engine_state"
        self.es.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_acquire_status_release_roundtrip(self):
        res = dl.acquire(self.es, scope_id="weave_refresh.lock", holder_role="weave_refresh",
                         ttl_s=60, now=T0)
        self.assertEqual(res["status"], "ACTIVE")
        st = dl.status(self.es, now=_at(10))
        self.assertEqual(len(st["active"]), 1)
        self.assertEqual(st["active"][0]["scope_id"], "weave_refresh.lock")
        rel = dl.release(self.es, lease_id=res["lease_id"], holder_instance_id=f"pid:{os.getpid()}",
                         now=_at(20))
        self.assertEqual(rel["status"], "RELEASED")
        st2 = dl.status(self.es, now=_at(20))
        self.assertEqual(st2["active"], [])
        self.assertEqual(st2["leases"][0]["state"], "RELEASED")

    def test_live_holder_conflicts_and_lock_helper_answers_false(self):
        held = dl.acquire(self.es, scope_id="suite_run.lock", holder_role="suite_run",
                          holder_instance_id=f"pid:{os.getpid()}", ttl_s=3600,
                          lease_id="LHELD")
        self.assertEqual(held["status"], "ACTIVE")
        self.assertFalse(dl.acquire_for_lock(self.es, scope_id="suite_run.lock",
                                             holder_role="suite_run"))
        # status shows the holder lease; conflict is reported, not silently stolen
        st = dl.status(self.es)
        self.assertEqual([x["scope_id"] for x in st["active"]], ["suite_run.lock"])

    def test_dead_holder_lease_is_recovered_as_stale_not_free(self):
        dead = dl.acquire(self.es, scope_id="weave_refresh.lock", holder_role="weave_refresh",
                          holder_instance_id="pid:99999999", ttl_s=600, now=T0, lease_id="LDEAD")
        self.assertEqual(dead["status"], "ACTIVE")
        rec = dl.acquire(self.es, scope_id="weave_refresh.lock", holder_role="weave_refresh",
                         ttl_s=600, now=_at(5))
        self.assertEqual(rec["status"], "ACTIVE")
        self.assertEqual(rec.get("recovered_from"), "LDEAD")
        self.assertEqual(rec.get("recovered_reason"), "HOLDER_DEAD")
        state = dl.load_state(self.es)
        old = cl.find_lease(state, "LDEAD")
        self.assertEqual(old["state"], "STALE")
        self.assertEqual(old["stale_reason"], "HOLDER_DEAD")

    def test_expired_lease_is_recovered_after_ttl(self):
        held = dl.acquire(self.es, scope_id="weave_refresh.lock", holder_role="weave_refresh",
                          holder_instance_id=f"pid:{os.getpid()}", ttl_s=30, now=T0,
                          lease_id="LEXP")
        self.assertEqual(held["status"], "ACTIVE")
        st = dl.status(self.es, now=_at(31))
        self.assertEqual([x["lease_id"] for x in st["stale"]], ["LEXP"])
        rec = dl.acquire(self.es, scope_id="weave_refresh.lock", holder_role="weave_refresh",
                         ttl_s=60, now=_at(31))
        self.assertEqual(rec["status"], "ACTIVE")
        self.assertEqual(rec.get("recovered_from"), "LEXP")
        self.assertEqual(rec.get("recovered_reason"), "LEASE_EXPIRED")

    def test_two_blocking_leases_on_one_scope_are_reconciled_together(self):
        # One crashed successor on top of a stale predecessor both block the scope;
        # a new acquire must supersede them one after another instead of deadlocking.
        state = cl.new_state(T0)
        r1 = cl.acquire(state, cl.build_request(
            lease_class="WORK_ITEM", scope_id="suite_run.lock", holder_role="suite_run",
            holder_instance_id="pid:99999991", ttl_s=300, lease_id="LOLD1", now=T0,
            expected_state_version=state["state_version"], head="FU_ESTATE"), "FU_ESTATE")
        state = r1["state"]
        r2 = cl.recover(state, cl.build_request(
            lease_class="WORK_ITEM", scope_id="suite_run.lock", holder_role="suite_run",
            holder_instance_id="pid:99999992", ttl_s=300, lease_id="LOLD2", now=T0,
            expected_state_version=state["state_version"], head="FU_ESTATE",
            predecessor_lease_id="LOLD1"), "FU_ESTATE", dead_holder=True)
        self.assertEqual(r2["status"], "ACTIVE")
        dl.save_state(self.es, r2["state"])
        rec = dl.acquire(self.es, scope_id="suite_run.lock", holder_role="suite_run",
                         ttl_s=60, now=_at(400))
        self.assertEqual(rec["status"], "ACTIVE")
        st = dl.load_state(self.es)
        self.assertEqual(cl.find_lease(st, "LOLD1")["state"], "STALE")
        self.assertEqual(cl.find_lease(st, "LOLD2")["state"], "STALE")
        self.assertEqual([x["lease_id"] for x in cl.active_leases(st, scope_id="suite_run.lock")],
                         [rec["lease_id"]])

    def test_heartbeat_extends_lease(self):
        res = dl.acquire(self.es, scope_id="s", holder_role="r", ttl_s=30, now=T0, lease_id="LH")
        hb = dl.heartbeat(self.es, lease_id="LH", holder_instance_id=f"pid:{os.getpid()}",
                          ttl_s=300, now=_at(10))
        self.assertEqual(hb["status"], "ACTIVE")
        self.assertEqual(hb["expires_at_utc"], _at(310))
        self.assertEqual(dl.status(self.es, now=_at(200))["active"][0]["lease_id"], "LH")

    def test_weave_refresh_lock_is_lease_bound(self):
        from Core.recomposition import weave
        lock = weave._RefreshLock(self.es, wait_s=0.0)
        self.assertTrue(lock.acquire())
        st = dl.status(self.es, now=cl.now_utc())
        self.assertEqual([x["scope_id"] for x in st["active"]], ["weave_refresh.lock"])
        self.assertIsNotNone(lock.lease_id)
        # the shared writers report sees the live lock holder lease-bound
        rep = dl.writers_report(self.es)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["live_locks"], {"weave_refresh.lock": os.getpid()})
        self.assertEqual(rep["unbonded"], [])
        # a second lock on the same scope cannot be taken while the first is held
        lock2 = weave._RefreshLock(self.es, wait_s=0.0)
        self.assertFalse(lock2.acquire())
        lock.release()
        st2 = dl.status(self.es, now=cl.now_utc())
        self.assertEqual(st2["active"], [])

    def test_writers_report_flags_unbonded_lock_and_stale_lease(self):
        # ledger must exist first: a lease that was acquired and released
        r0 = dl.acquire(self.es, scope_id="other", holder_role="other", ttl_s=60)
        dl.release(self.es, lease_id=r0["lease_id"], holder_instance_id=f"pid:{os.getpid()}")
        (self.es / "weave_refresh.lock").write_text(f"{os.getpid()}\n", encoding="utf-8")
        rep = dl.writers_report(self.es)
        self.assertTrue(rep["present"])
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["unbonded"], [{"scope": "weave_refresh.lock", "pid": os.getpid()}])
        # bind the live lock holder to its lease scope → ok
        dl.acquire(self.es, scope_id="weave_refresh.lock", holder_role="weave_refresh", ttl_s=600)
        rep2 = dl.writers_report(self.es)
        self.assertTrue(rep2["ok"])
        self.assertEqual(rep2["unbonded"], [])
        # an expired lease left on the ledger is a stale gap (never silently free)
        dl.acquire(self.es, scope_id="stale_scope", holder_role="x",
                   holder_instance_id="pid:99999999", ttl_s=5, now=T0)
        rep3 = dl.writers_report(self.es, now=_at(100))
        self.assertFalse(rep3["ok"])
        self.assertTrue(rep3["stale_ids"])

    def test_heartbeat_thread_renews_lease(self):
        res = dl.acquire(self.es, scope_id="hb", holder_role="r", ttl_s=2)
        self.assertEqual(res["status"], "ACTIVE")
        hb = dl.start_heartbeat(self.es, res["lease_id"], f"pid:{os.getpid()}", ttl_s=60,
                                interval_s=0.05)
        try:
            deadline = time.time() + 3
            while time.time() < deadline and hb.renewals < 1:
                time.sleep(0.05)
            self.assertGreaterEqual(hb.renewals, 1)
            st = dl.status(self.es, now=cl.now_utc())
            self.assertEqual([x["lease_id"] for x in st["active"]], [res["lease_id"]])
        finally:
            hb.stop()
            dl.release(self.es, lease_id=res["lease_id"], holder_instance_id=f"pid:{os.getpid()}")

    def test_writers_lease_bound_criterion_and_rule_registered(self):
        from Core.recomposition import godmode, trace_gap
        self.assertIn("writers_lease_bound", dict(godmode.CRITERIA))
        l2 = next(level for level in godmode.LEVELS if level[0] == "L2")
        self.assertIn("writers_lease_bound", l2[3])
        self.assertIn("writers_lease_bound", godmode.GROUP)
        self.assertTrue(any(r[0] == "G14" and r[4] == "writers_lease_bound"
                            for r in trace_gap.RULES))

    def test_suite_lock_is_lease_bound(self):
        from Core.recomposition import suite
        repo = Path(self.tmp.name)
        self.assertTrue(suite._acquire_lock(repo, wait_s=0.0))
        st = dl.status(self.es, now=cl.now_utc())
        self.assertEqual([x["scope_id"] for x in st["active"]], ["suite_run.lock"])
        suite._release_lock(repo)
        st2 = dl.status(self.es, now=cl.now_utc())
        self.assertEqual(st2["active"], [])


if __name__ == "__main__":
    unittest.main()
