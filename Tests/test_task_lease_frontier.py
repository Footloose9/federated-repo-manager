import tempfile
import unittest
from pathlib import Path

from Core.coordination.task_lease_frontier import (
    acquire_work_item_lease,build_task_candidate,evaluate_execution_authority,
    evaluate_lease_eligibility,register_task_candidate,revalidate_lease_authority
)
from Core.coordination.sqlite_store import ProjectBrainStore


def schedule():
    return {
        "status":"SCHEDULE_CANDIDATE",
        "frontier_item":{"object_id":"F1"},
        "eligible_worker_ids":["SPEC-1"],
        "specialist_eligibility":{
            "status":"ELIGIBLE","eligible_specialist_ids":["SPEC-1"],
            "boundary":{
                "SCHEDULE_CANDIDATE_IS_NOT_TASK":True,
                "TASK_IS_NOT_LEASE":True,
                "LEASE_IS_NOT_SPECIALIST_ACTIVATION":True,
                "SPECIALIST_ACTIVATION_IS_NOT_EXECUTION_AUTHORITY":True,
                "schedule_candidate":True,"task_created":False,"lease_acquired":False,
                "specialist_registry_mutated":False,"specialist_activated_by_bridge":False,
                "execution_authority_granted":False
            }
        },
        "candidate":{
            "value_band":"HIGH",
            "priority_tuple":[1.0,0.9,0.8],
            "priority_dimensions":["goal_relevance","dependency_leverage","uncertainty_reduction"]
        },
        "causal_trace":[
            {"stage":"GOAL_RELEVANCE_REEVALUATION","frontier_id":"F1"},
            {"stage":"DEPENDENCY_PROPAGATION","newly_satisfied_dependency_ids":["D1"]},
            {"stage":"READINESS","ready":True},
            {"stage":"AUTHORITY_AND_PRIORITY","status":"CANDIDATE"},
            {"stage":"WORKER_DISCOVERY","eligible_worker_ids":["SPEC-1"]}
        ]
    }


class FrontierTaskLeaseTest(unittest.TestCase):
    def make(self):
        td=tempfile.TemporaryDirectory(); s=ProjectBrainStore(Path(td.name)/"b.db"); s.initialize()
        return td,s

    def grant(self,s,capability,gid):
        s.register_authority_grant({
            "grant_id":gid,"actor_id":"W1","subject_id":"S","domain_id":"PB-CORE",
            "capability":capability,"authorized_by":"HUMAN_OWNER"
        },audit_event_id="AUD-"+gid)

    def candidate(self):
        return build_task_candidate(
            schedule_result=schedule(),subject_id="S",domain_id="PB-CORE",
            work_capability="RESEARCH",source_event_id="PBEX:E1"
        )

    def test_task_candidate_requires_canonical_specialist_eligibility(self):
        bad=schedule(); bad.pop("specialist_eligibility")
        out=build_task_candidate(
            schedule_result=bad,subject_id="S",domain_id="PB-CORE",
            work_capability="RESEARCH",source_event_id="PBEX:E1"
        )
        self.assertEqual(out["status"],"FAIL_CLOSED")
        self.assertEqual(out["reason"],"CANONICAL_SPECIALIST_ELIGIBILITY_REQUIRED")

    def test_task_id_is_deterministic_and_priority_is_not_authority(self):
        a=self.candidate(); b=self.candidate()
        self.assertEqual(a["task"]["object_id"],b["task"]["object_id"])
        self.assertEqual(a["task"]["priority"]["value_band"],"HIGH")
        td,s=self.make()
        blocked=register_task_candidate(
            s,a,actor_id="W1",audit_event_id="AUD-TASK-DENY"
        )
        self.assertEqual(blocked["status"],"BLOCKED")
        self.assertEqual(blocked["reason"],"TASK_AUTHORITY_NOT_CURRENT")
        self.assertEqual(s.list_objects(object_types=["TASK"]),[])
        td.cleanup()

    def test_task_registration_is_idempotent_and_replay_does_not_duplicate(self):
        td,s=self.make(); self.grant(s,"RESEARCH","G-WORK")
        c=self.candidate()
        first=register_task_candidate(s,c,actor_id="W1",audit_event_id="AUD-TASK-1")
        second=register_task_candidate(s,c,actor_id="W1",audit_event_id="AUD-TASK-2")
        self.assertEqual(first["status"],"REGISTERED")
        self.assertEqual(second["status"],"ATTACHED_TO_EXISTING")
        self.assertEqual(len(s.list_objects(object_types=["TASK"])),1)
        td.cleanup()

    def test_task_identity_collision_fails_closed(self):
        td,s=self.make(); self.grant(s,"RESEARCH","G-WORK")
        c=self.candidate()
        first=register_task_candidate(s,c,actor_id="W1",audit_event_id="AUD-TASK-1")
        task=s.get_object(first["task_id"])
        clean=dict(task); clean.pop("_state_version"); clean.pop("_source_ids")
        clean["task_identity"]=dict(clean["task_identity"]); clean["task_identity"]["source_event_id"]="OTHER"
        s.upsert_object(clean,expected_state_version=task["_state_version"])
        collision=register_task_candidate(s,c,actor_id="W1",audit_event_id="AUD-TASK-2")
        self.assertEqual(collision["status"],"FAIL_CLOSED")
        self.assertEqual(collision["reason"],"TASK_IDENTITY_COLLISION")
        td.cleanup()

    def test_lease_is_separate_and_requires_fresh_authority(self):
        td,s=self.make(); self.grant(s,"RESEARCH","G-WORK")
        reg=register_task_candidate(s,self.candidate(),actor_id="W1",audit_event_id="AUD-TASK")
        self.assertEqual(s.list_objects(object_types=["LEASE"]),[])
        eligible=evaluate_lease_eligibility(
            s,task_id=reg["task_id"],specialist_id="SPEC-1",actor_id="W1",
            audit_event_id="AUD-LEASE-E"
        )
        self.assertEqual(eligible["status"],"LEASE_ELIGIBLE")
        s.revoke_authority_grant("G-WORK",audit_event_id="AUD-REV",revoked_by="HUMAN_OWNER")
        acquired=acquire_work_item_lease(
            s,eligible,actor_id="W1",audit_event_id="AUD-LEASE-A",
            acquired_at_utc="2026-09-21T09:30:00Z",expires_at_utc="2026-09-21T10:30:00Z"
        )
        self.assertEqual(acquired["status"],"BLOCKED")
        self.assertEqual(acquired["reason"],"LEASE_ACQUIRE_AUTHORITY_NOT_CURRENT")
        self.assertEqual(s.list_objects(object_types=["LEASE"]),[])
        td.cleanup()

    def test_lease_acquisition_does_not_activate_specialist_or_execution(self):
        td,s=self.make(); self.grant(s,"RESEARCH","G-WORK")
        reg=register_task_candidate(s,self.candidate(),actor_id="W1",audit_event_id="AUD-TASK")
        e=evaluate_lease_eligibility(
            s,task_id=reg["task_id"],specialist_id="SPEC-1",actor_id="W1",
            audit_event_id="AUD-E"
        )
        a=acquire_work_item_lease(
            s,e,actor_id="W1",audit_event_id="AUD-A",
            acquired_at_utc="2026-09-21T09:30:00Z",expires_at_utc="2026-09-21T10:30:00Z"
        )
        self.assertEqual(a["status"],"LEASE_ACQUIRED")
        self.assertFalse(a["specialist_activation"])
        self.assertFalse(a["execution_authority"])
        denied=evaluate_execution_authority(
            s,lease_id=a["lease_id"],actor_id="W1",execution_capability="EXECUTE",
            audit_event_id="AUD-X"
        )
        self.assertEqual(denied["status"],"BLOCKED")
        self.assertFalse(denied["execution_authority"])
        self.grant(s,"EXECUTE","G-EXEC")
        allowed=evaluate_execution_authority(
            s,lease_id=a["lease_id"],actor_id="W1",execution_capability="EXECUTE",
            audit_event_id="AUD-X2"
        )
        self.assertEqual(allowed["status"],"EXECUTION_ELIGIBLE")
        self.assertFalse(allowed["specialist_activation"])
        td.cleanup()

    def test_revocation_invalidates_active_lease_eligibility(self):
        td,s=self.make(); self.grant(s,"RESEARCH","G-WORK")
        reg=register_task_candidate(s,self.candidate(),actor_id="W1",audit_event_id="AUD-TASK")
        e=evaluate_lease_eligibility(
            s,task_id=reg["task_id"],specialist_id="SPEC-1",actor_id="W1",
            audit_event_id="AUD-E"
        )
        a=acquire_work_item_lease(
            s,e,actor_id="W1",audit_event_id="AUD-A",
            acquired_at_utc="2026-09-21T09:30:00Z",expires_at_utc="2026-09-21T10:30:00Z"
        )
        s.revoke_authority_grant("G-WORK",audit_event_id="AUD-REV",revoked_by="HUMAN_OWNER")
        out=revalidate_lease_authority(
            s,lease_id=a["lease_id"],actor_id="W1",audit_event_id="AUD-R"
        )
        self.assertEqual(out["status"],"INELIGIBLE")
        self.assertEqual(s.get_object(a["lease_id"])["lease_status"],"AUTHORITY_INVALIDATED")
        td.cleanup()

    def test_lineage_survives_task_and_lease(self):
        td,s=self.make(); self.grant(s,"RESEARCH","G-WORK")
        reg=register_task_candidate(s,self.candidate(),actor_id="W1",audit_event_id="AUD-TASK")
        task=s.get_object(reg["task_id"])
        self.assertEqual(task["source_event_id"],"PBEX:E1")
        self.assertEqual(task["frontier_id"],"F1")
        e=evaluate_lease_eligibility(
            s,task_id=reg["task_id"],specialist_id="SPEC-1",actor_id="W1",
            audit_event_id="AUD-E"
        )
        a=acquire_work_item_lease(
            s,e,actor_id="W1",audit_event_id="AUD-A",
            acquired_at_utc="2026-09-21T09:30:00Z",expires_at_utc="2026-09-21T10:30:00Z"
        )
        lease=s.get_object(a["lease_id"])
        self.assertEqual(lease["lineage"]["source_event_id"],"PBEX:E1")
        self.assertEqual(lease["lineage"]["frontier_id"],"F1")
        td.cleanup()


if __name__=="__main__":
    unittest.main()
