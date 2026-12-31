"""Tests for S4 close — typed worker return flow (Core.coordination.worker_returns)."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from Core.coordination import batons as bm
from Core.coordination import worker_returns as wr
from Core.coordination import workers as wk

T0 = "2026-12-31T10:00:00Z"


def _at(seconds: int) -> str:
    base = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
    return datetime.fromtimestamp(base.timestamp() + seconds, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _check_in(worker_id):
    return {"schema": "PB_WORKER_CHECK_IN_V1", "worker_id": worker_id, "session_id": "sess-1",
            "process_id": "pid:4242", "domain_scope": ["alpha"],
            "supported_capabilities": ["IMPLEMENT"], "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
            "constraints": {"allowed_domains": ["alpha"], "available_providers": [],
                            "denied_collision_scopes": []}}


class WorkerReturnTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.es = Path(self.tmp.name) / "engine_state"
        self.es.mkdir()
        self.assertEqual(wk.register_or_refresh(
            self.es, worker_check_in=_check_in("worker:a"), subject_id="SUBJ:1", domain_id="alpha",
            heartbeat_at_utc=T0, expires_at_utc=_at(600),
            capacity_profile={"worker_id": "worker:a", "max_active_batons": 2,
                              "max_mutating_batons": 1})["status"], "ACTIVE")
        self.bid = bm.open_baton(
            self.es, work_id="WORK:S4-CLOSE", objective="typed worker return",
            collision_scopes=["repo:coordination"], required_capabilities=["IMPLEMENT"],
            bounded_context_refs=["CTX:SPEC"], completion_criteria=["return recorded"],
            source_refs=["STATE:1"])["baton"]["baton_id"]
        self.assertEqual(bm.activate(self.es, self.bid, worker="worker:a")["status"], "BATON_ACTIVE")

    def tearDown(self):
        self.tmp.cleanup()

    def _return(self, **kw):
        args = dict(baton_id=self.bid, worker="worker:a", result_ref="commit:abc123",
                    evidence_refs=["evidence:test_run"], now_utc=_at(30))
        args.update(kw)
        return wr.record_worker_return(self.es, **args)

    def test_dry_run_validates_without_mutation(self):
        out = self._return(dry_run=True)
        self.assertEqual(out["status"], "RETURN_VALIDATED")
        self.assertFalse(out["mutation_performed"])
        self.assertTrue(out["return_id"].startswith("PB_TYPED_WORKER_RETURN:"))
        self.assertEqual(out["return"]["session_id"], "sess-1")
        self.assertEqual(out["return"]["process_id"], "pid:4242")
        self.assertEqual(bm.get(self.es, self.bid)["current_stage"], "ACTIVE")

    def test_record_completes_baton_and_attaches_return(self):
        out = self._return()
        self.assertEqual(out["status"], "RETURN_RECORDED")
        self.assertTrue(out["mutation_performed"])
        baton = bm.get(self.es, self.bid)
        self.assertEqual(baton["current_stage"], "COMPLETE")
        self.assertEqual(baton["result_ref"], "commit:abc123")
        self.assertEqual(len(baton.get("returns") or []), 1)
        self.assertEqual(baton["returns"][0]["return_id"], out["return_id"])
        self.assertEqual(baton["returns"][0]["evidence_refs"], ["evidence:test_run"])
        st = wr.status(self.es)
        self.assertEqual(st["count"], 1)
        self.assertEqual(st["returns"][0]["worker_id"], "worker:a")
        # a completed baton refuses another return
        again = self._return()
        self.assertEqual(again["reason"], "BATON_ALREADY_COMPLETE")

    def test_presence_and_evidence_refusals(self):
        expired = self._return(now_utc=_at(700))
        self.assertEqual(expired["reason"], "WORKER_PRESENCE_NOT_ACTIVE")
        self.assertEqual(expired["presence_status"], "STALE_RECOVERY_CANDIDATE")
        unknown = self._return(worker="worker:nobody")
        self.assertEqual(unknown["reason"], "WORKER_PRESENCE_NOT_ACTIVE")
        self.assertEqual(unknown["presence_status"], "ABSENT")
        no_result = self._return(result_ref="")
        self.assertEqual(no_result["reason"], "EVIDENCE_REQUIRED")
        no_evidence = self._return(evidence_refs=[])
        self.assertEqual(no_evidence["reason"], "EVIDENCE_REQUIRED")
        blank_evidence = self._return(evidence_refs=[""])
        self.assertEqual(blank_evidence["reason"], "EVIDENCE_REQUIRED")
        # presence is checked before baton ownership: an absent worker is refused as such
        wrong_worker = wr.record_worker_return(
            self.es, baton_id=self.bid, worker="worker:b", result_ref="r",
            evidence_refs=["e"], now_utc=_at(30))
        self.assertEqual(wrong_worker["reason"], "WORKER_PRESENCE_NOT_ACTIVE")
        self.assertEqual(wrong_worker["presence_status"], "ABSENT")
        # a present worker that does not hold the baton is refused as holder mismatch
        self.assertEqual(wk.register_or_refresh(
            self.es, worker_check_in=_check_in("worker:b"), subject_id="SUBJ:2", domain_id="alpha",
            heartbeat_at_utc=T0, expires_at_utc=_at(600),
            capacity_profile={"worker_id": "worker:b", "max_active_batons": 1,
                              "max_mutating_batons": 1})["status"], "ACTIVE")
        mismatch = wr.record_worker_return(
            self.es, baton_id=self.bid, worker="worker:b", result_ref="r",
            evidence_refs=["e"], now_utc=_at(30))
        self.assertEqual(mismatch["reason"], "LEASE_WORKER_MISMATCH")

    def test_open_baton_refuses_and_custody_view_is_checked(self):
        other = bm.open_baton(self.es, work_id="WORK:OPEN", objective="x",
                              collision_scopes=["repo:x"], required_capabilities=["IMPLEMENT"],
                              bounded_context_refs=["CTX:SPEC"])["baton"]["baton_id"]
        not_active = wr.record_worker_return(
            self.es, baton_id=other, worker="worker:a", result_ref="r", evidence_refs=["e"],
            now_utc=_at(30))
        self.assertEqual(not_active["reason"], "BATON_NOT_ACTIVE")
        empty = self._return(custody_view={})
        self.assertEqual(empty["reason"], "CUSTODY_VIEW_INVALID")
        view = {"frontier": None, "task": None, "lease": None, "active_task_leases": [],
                "frontier_id": "F:1", "task_id": "T:1", "lease_id": "L:1",
                "worker_id": "worker:a", "session_id": "sess-1", "process_id": "pid:4242",
                "expected_task_state_version": 1, "expected_lease_state_version": 1}
        refused = self._return(custody_view=view)
        self.assertEqual(refused["reason"], "CUSTODY_REFUSED")
        self.assertEqual(refused["custody_status"], "FAIL_CLOSED")
        self.assertEqual(refused["custody_reason"], "FRONTIER_NOT_BOUND")
        bad = self._return(custody_view="not-a-mapping")
        self.assertEqual(bad["reason"], "CUSTODY_VIEW_INVALID")
        self.assertEqual(bm.get(self.es, self.bid)["current_stage"], "ACTIVE")


if __name__ == "__main__":
    unittest.main()
