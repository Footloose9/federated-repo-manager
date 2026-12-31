import unittest

from Core.coordination.frontier_specialist_bridge import (
    evaluate_schedule_specialist_eligibility
)

def registry(active=True):
    return {
        "schema":"PB_SPECIALIST_REGISTRY_V1","version":"1.0.0",
        "specialists":[{
            "specialist_id":"SYNTH-PB-CORE",
            "status":"ACTIVE" if active else "DISABLED",
            "domains":["PB-CORE"],
            "capabilities":["RESEARCH"],
            "supported_outputs":["NO_DELTA"],
            "prohibited_authority":["CANONICAL_WRITE"],
            "required_deterministic_services":["AUTHORITY_EVALUATION"],
            "allowed_privacy_classes":["PROJECT_PRIVATE"],
            "priority":100
        }]
    }

def candidate(worker_ids=None):
    return {
        "status":"SCHEDULE_CANDIDATE",
        "frontier_item":{"object_id":"F1","domain_id":"PB-CORE"},
        "candidate":{"status":"CANDIDATE"},
        "eligible_worker_ids":worker_ids if worker_ids is not None else ["SYNTH-PB-CORE"]
    }

class FrontierSpecialistBridgeTest(unittest.TestCase):
    def test_schedule_candidate_revalidates_specialist_and_stops_before_task(self):
        out=evaluate_schedule_specialist_eligibility(
            candidate(),registry(),required_capability="RESEARCH",
            privacy_classes=["PROJECT_PRIVATE"]
        )
        self.assertEqual(out["status"],"ELIGIBLE")
        self.assertEqual(out["eligible_specialist_ids"],["SYNTH-PB-CORE"])
        boundary=out["boundary"]
        self.assertTrue(boundary["schedule_candidate"])
        self.assertFalse(boundary["task_created"])
        self.assertFalse(boundary["lease_acquired"])
        self.assertFalse(boundary["specialist_activated_by_bridge"])
        self.assertFalse(boundary["execution_authority_granted"])

    def test_scheduler_registry_mismatch_fails_closed(self):
        out=evaluate_schedule_specialist_eligibility(
            candidate(["UNKNOWN"]),registry(),required_capability="RESEARCH",
            privacy_classes=["PROJECT_PRIVATE"]
        )
        self.assertEqual(out["status"],"FAIL_CLOSED")
        self.assertEqual(out["reason"],"SCHEDULER_SPECIALIST_ELIGIBILITY_MISMATCH")

    def test_disabled_specialist_cannot_become_eligible(self):
        out=evaluate_schedule_specialist_eligibility(
            candidate(),registry(active=False),required_capability="RESEARCH",
            privacy_classes=["PROJECT_PRIVATE"]
        )
        self.assertEqual(out["status"],"FAIL_CLOSED")

    def test_non_schedule_result_is_no_action(self):
        out=evaluate_schedule_specialist_eligibility(
            {"status":"BLOCKED","frontier_item":{"domain_id":"PB-CORE"}},
            registry(),required_capability="RESEARCH",
            privacy_classes=["PROJECT_PRIVATE"]
        )
        self.assertEqual(out["status"],"NO_ACTION")
        self.assertFalse(out["boundary"]["task_created"])

if __name__=="__main__":
    unittest.main()
