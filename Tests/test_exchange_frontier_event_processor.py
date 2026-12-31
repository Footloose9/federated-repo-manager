import tempfile
import unittest
from pathlib import Path

from Core.coordination.dependencies import dependency_object
from Core.coordination.frontier_event_processor import (
    expand_exchange_promotion_event,process_exchange_promotion_event
)
from Core.coordination.frontier_persistence import persist_dependency,persist_frontier_item,persist_goal
from Core.coordination.goals import goal_object
from Core.coordination.knowledge_frontier import frontier_object
from Core.coordination.sqlite_store import ProjectBrainStore


def vv():
    return {
        "goal_relevance":0.1,"dependency_leverage":0.9,"uncertainty_reduction":0.8,
        "decision_impact":0.9,"evidence_reliability":0.8,"uniqueness":0.7,
        "time_sensitivity":0.6,"conflict_resolution_value":0.7,
        "cross_domain_unlock_value":0.6,"human_only_information_advantage":0.1,
        "privacy_security_cost":0.2,"acquisition_computational_cost":0.2,
        "reversibility":0.9
    }


def registry(active=True):
    return {"schema":"PB_SPECIALIST_REGISTRY_V1","version":"1.0.0","specialists":[{
        "specialist_id":"PB-CORE-WORKER","status":"ACTIVE" if active else "DISABLED",
        "domains":["PB-CORE"],"capabilities":["RESEARCH"],
        "supported_outputs":["NO_DELTA","FRONTIER_CANDIDATE"],
        "prohibited_authority":["CANONICAL_WRITE"],
        "required_deterministic_services":["AUTHORITY_EVALUATION"],
        "allowed_privacy_classes":["PROJECT_PRIVATE"],"priority":100
    }]}


class ExchangeFrontierEventProcessorTest(unittest.TestCase):
    def make(self):
        td=tempfile.TemporaryDirectory(); s=ProjectBrainStore(Path(td.name)/"b.db"); s.initialize()
        p=[{"source_type":"TEST","source_ref":"x"}]
        g=goal_object(
            object_id="G1",subject_id="S",domain_id="PB-CORE",objective="Ship Frontier",
            goal_kind="PROJECT",provenance=p,success_criteria=["green"]
        )["object"]
        d=dependency_object(
            object_id="D1",subject_id="S",domain_id="PB-CORE",
            dependency_kind="INFORMATION",requires=["FACT-1"],target_object_ids=["F1"],provenance=p
        )["object"]
        f=frontier_object(
            object_id="F1",subject_id="S",domain_id="PB-CORE",
            frontier_kind="INFORMATION_GAP",statement="Need fact",provenance=p,
            privacy_class="PROJECT_PRIVATE",epistemic_class="MODEL_INFERENCE",
            value_vector=vv(),goal_refs=["G1"],dependency_refs=["D1"]
        )["object"]
        persist_goal(s,g); persist_dependency(s,d); persist_frontier_item(s,f)
        s.register_authority_grant({
            "grant_id":"G-R","actor_id":"W1","subject_id":"S","domain_id":"PB-CORE",
            "capability":"RETRIEVE","authorized_by":"HUMAN_OWNER"
        },audit_event_id="AUD-G-R")
        return td,s

    def event(self):
        return {
            "event_id":"PBEX:E1","event_type":"PB_EXCHANGE_PROMOTION_DURABLE",
            "import_id":"I1","manifest_ref":"I1","source_content_sha256":"f"*64,
            "subject_id":"S","promoted_targets":[{
                "candidate_id":"C1","stable_target_id":"FACT-1","domain_id":"PB-CORE",
                "content_sha256":"a"*64,"candidate_kind":"CURRENTLY_MISSING"
            }]
        }

    def test_exchange_event_normalizes_to_target_frontier_change(self):
        out=expand_exchange_promotion_event(self.event())
        self.assertEqual(out["status"],"PASS")
        self.assertEqual(out["events"][0]["source_object_id"],"FACT-1")
        self.assertEqual(out["events"][0]["domain_id"],"PB-CORE")

    def test_information_unlock_persists_but_denied_work_does_not_schedule(self):
        td,s=self.make()
        out=process_exchange_promotion_event(
            s,self.event(),actor_id="W1",projection_request_id="P1",
            work_audit_event_id_prefix="AUD-WORK",specialist_registry=registry(),
            work_capability="RESEARCH",privacy_classes=["PROJECT_PRIVATE"]
        )
        self.assertEqual(out["status"],"REEVALUATED")
        child=out["child_results"][0]
        self.assertEqual(child["work_authority_decision"],"DENY")
        self.assertEqual(s.get_object("D1")["dependency_status"],"SATISFIED")
        self.assertEqual(child["results"][0]["candidate"]["reason"],"HIGH_VALUE_BUT_NOT_AUTHORIZED")
        self.assertEqual(s.list_objects(subject_id="S",domain_id="PB-CORE",object_types=["TASK"]),[])
        td.cleanup()

    def test_authorized_active_specialist_reaches_candidate_only_and_replay_is_no_action(self):
        td,s=self.make()
        s.register_authority_grant({
            "grant_id":"G-W","actor_id":"W1","subject_id":"S","domain_id":"PB-CORE",
            "capability":"RESEARCH","authorized_by":"HUMAN_OWNER"
        },audit_event_id="AUD-G-W")
        kwargs=dict(
            actor_id="W1",projection_request_id="P2",work_audit_event_id_prefix="AUD-WORK2",
            specialist_registry=registry(),work_capability="RESEARCH",
            privacy_classes=["PROJECT_PRIVATE"]
        )
        first=process_exchange_promotion_event(s,self.event(),**kwargs)
        r=first["child_results"][0]["results"][0]
        self.assertEqual(r["status"],"SCHEDULE_CANDIDATE")
        self.assertEqual(r["eligible_worker_ids"],["PB-CORE-WORKER"])
        self.assertEqual(s.list_objects(subject_id="S",domain_id="PB-CORE",object_types=["TASK"]),[])
        second=process_exchange_promotion_event(s,self.event(),**kwargs)
        self.assertEqual(second["status"],"NO_ACTION")
        self.assertEqual(second["reason"],"EVENT_REPLAY")
        td.cleanup()


if __name__=="__main__":
    unittest.main()
