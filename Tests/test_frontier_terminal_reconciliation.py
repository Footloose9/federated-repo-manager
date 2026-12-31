#!/usr/bin/env python3
import unittest

from Core.coordination.frontier_terminal_reconciliation import reconcile_terminal_frontiers


class Store:
    def __init__(self, rows):
        self.rows={x["object_id"]:dict(x, _state_version=1, _source_ids=[]) for x in rows}
    def list_objects(self, *, object_types):
        return [dict(x) for x in self.rows.values() if x.get("object_type") in object_types]
    def upsert_object(self, obj, source_ids=None, expected_state_version=None):
        current=self.rows[obj["object_id"]]
        if current["_state_version"] != expected_state_version:
            raise RuntimeError("state_version_mismatch")
        value=dict(obj, _state_version=expected_state_version+1, _source_ids=[])
        self.rows[obj["object_id"]]=value
        return {"status":"UPDATED","object_id":obj["object_id"],"state_version":expected_state_version+1}


def frontier(status="OPEN"):
    return {
        "object_id":"F:1","object_type":"FRONTIER_ITEM",
        "subject_id":"S","domain_id":"D","privacy_class":"PROJECT_PRIVATE",
        "epistemic_class":"MODEL_INFERENCE","frontier_kind":"INFORMATION_GAP",
        "frontier_status":status,"work_quantum":"W:1",
        "value_vector":{
            "goal_relevance":1.0,"dependency_leverage":1.0,
            "uncertainty_reduction":1.0,"decision_impact":1.0,
            "evidence_reliability":1.0,"uniqueness":1.0,
            "time_sensitivity":1.0,"conflict_resolution_value":1.0,
            "cross_domain_unlock_value":1.0,"human_only_information_advantage":0.0,
            "privacy_security_cost":0.0,"acquisition_computational_cost":0.0,
            "reversibility":1.0,
        },
    }


def events(*, main="main@test", no_follow_on=True):
    rows=[{
        "event_id":"E:COMPLETE","event_type":"WORK_COMPLETE","work_id":"W:1",
        "observed_main_ref":main,"authority_effect":"NONE",
    }]
    if no_follow_on:
        rows.append({
            "event_id":"E:EVAL","event_type":"WORK_COMPLETE","work_id":"W:EVAL",
            "observed_main_ref":main,"authority_effect":"NONE",
            "related_refs":["W:1"],"frontier_evaluation_complete":True,
            "follow_on_candidates":[],
        })
    return rows


class Tests(unittest.TestCase):
    def test_resolves_only_with_terminal_and_explicit_no_follow_on(self):
        s=Store([frontier()])
        out=reconcile_terminal_frontiers(s,events=events(),current_main_ref="main@test")
        self.assertEqual("RECONCILED",out["status"])
        self.assertEqual(1,out["frontiers_resolved"])
        self.assertEqual("RESOLVED",s.rows["F:1"]["frontier_status"])
        self.assertTrue(out["runtime_rebind_required"])
        self.assertFalse(out["work_invented"])

    def test_terminal_without_evaluation_does_not_resolve(self):
        s=Store([frontier()])
        out=reconcile_terminal_frontiers(
            s,events=events(no_follow_on=False),current_main_ref="main@test"
        )
        self.assertEqual("NO_ACTION",out["status"])
        self.assertEqual("OPEN",s.rows["F:1"]["frontier_status"])
        self.assertEqual("NO_FOLLOW_ON_EVALUATION_NOT_PROVEN",out["skipped"][0]["reason"])

    def test_stale_main_evidence_does_not_resolve(self):
        s=Store([frontier()])
        out=reconcile_terminal_frontiers(s,events=events(main="main@old"),current_main_ref="main@test")
        self.assertEqual("NO_ACTION",out["status"])
        self.assertEqual("OPEN",s.rows["F:1"]["frontier_status"])

    def test_structured_evidence_event_can_bridge_legacy_evaluator_completion(self):
        s=Store([frontier()])
        rows=events(no_follow_on=False)
        rows.append({
            "event_id":"E:LEGACY_BRIDGE",
            "event_type":"EVIDENCE_PUBLISHED",
            "observed_main_ref":"main@test",
            "authority_effect":"NONE",
            "related_refs":["W:1"],
            "frontier_evaluation_complete":True,
            "follow_on_candidates":[],
        })
        out=reconcile_terminal_frontiers(s,events=rows,current_main_ref="main@test")
        self.assertEqual("RECONCILED",out["status"])
        self.assertEqual("RESOLVED",s.rows["F:1"]["frontier_status"])
        self.assertEqual("E:LEGACY_BRIDGE",out["resolved"][0]["evaluation_event_id"])

    def test_already_resolved_is_idempotent(self):
        s=Store([frontier("RESOLVED")])
        out=reconcile_terminal_frontiers(s,events=events(),current_main_ref="main@test")
        self.assertEqual("NO_ACTION",out["status"])
        self.assertEqual(0,out["frontiers_resolved"])


if __name__=="__main__":
    unittest.main()
