#!/usr/bin/env python3
import copy
import unittest

from Core.coordination.ready_work_source import materialize_ready_work_source


def value_vector():
    return {
        "goal_relevance": 0.8,
        "dependency_leverage": 0.9,
        "uncertainty_reduction": 0.5,
        "decision_impact": 0.7,
        "evidence_reliability": 0.6,
        "uniqueness": 0.4,
        "time_sensitivity": 0.3,
        "conflict_resolution_value": 0.2,
        "cross_domain_unlock_value": 0.8,
        "human_only_information_advantage": 0.1,
        "privacy_security_cost": 0.2,
        "acquisition_computational_cost": 0.2,
        "reversibility": 1.0,
    }


def inputs():
    frontier = {
        "object_id": "FRONTIER:A",
        "frontier_kind": "LATENT_OPPORTUNITY",
        "frontier_status": "OPEN",
        "goal_refs": ["GOAL:1"],
        "dependency_refs": ["DEP:1"],
        "value_vector": value_vector(),
        "state_version": 7,
    }
    schedule_item = copy.deepcopy(frontier)
    schedule_item.update({
        "required_capability": "IMPLEMENT",
        "capability_requirements": ["IMPLEMENT"],
        "context_refs": ["FRONTIER:A", "DEP:1"],
        "completion_criteria": ["bounded adapter result complete"],
        "checkpoint_requirement": {"required": True, "kind": "DURABLE"},
        "evidence_requirement": {"level": "LEVEL_1_LOCAL_DETERMINISTIC"},
        "work_quantum": "READY_WORK_SOURCE:R001",
    })
    return {
        "frontier_projection": {
            "schema": "PB_FRONTIER_PROJECTION_V1",
            "domains": [{"domain_id": "CORE", "object_refs": [frontier]}],
        },
        "dependency_projection": {
            "schema": "PB_DEPENDENCY_PROJECTION_V1",
            "domains": [{
                "domain_id": "CORE",
                "object_refs": [{
                    "object_id": "DEP:1",
                    "dependency_kind": "ARTIFACT",
                    "dependency_status": "SATISFIED",
                    "target_object_ids": ["FRONTIER:A"],
                    "requires": ["ARTIFACT:1"],
                    "satisfaction_mode": "ALL",
                    "state_version": 4,
                }],
            }],
        },
        "schedule_results": [{
            "status": "SCHEDULE_CANDIDATE",
            "frontier_item": schedule_item,
            "candidate": {
                "status": "CANDIDATE",
                "value_band": "HIGH",
                "priority_dimensions": [
                    "value_band", "time_sensitivity", "dependency_leverage"
                ],
                "priority_tuple": [3, 0.3, 0.9],
            },
            "eligible_worker_ids": ["WORKER:1"],
        }],
        "task_records": [],
        "lease_records": [],
        "task_claim_state": {
            "schema": "HF_TASK_CLAIM_STATE_V1",
            "state_version": 3,
            "tasks": [],
        },
        "authority_decisions": [{
            "frontier_id": "FRONTIER:A",
            "decision": "ALLOW",
            "grant_refs": ["GRANT:1"],
            "state_ref": "AUTHORITY@12",
        }],
        "source_refs": {
            "canonical_main": "main@abc",
            "frontier_projection": "frontier@9",
            "scheduler_projection": "scheduler@11",
            "task_state": "tasks@3",
            "claim_state": "claims@3",
            "lease_state": "leases@2",
            "authority_state": "AUTHORITY@12",
        },
    }


class ReadyWorkSourceTests(unittest.TestCase):
    def test_current_projection_materializes_pr57_compatible_record(self):
        result = materialize_ready_work_source(**inputs())
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(len(result["work_records"]), 1)
        record = result["work_records"][0]
        self.assertEqual(record["readiness"], "READY")
        self.assertEqual(record["dependency_state"], "SATISFIED")
        self.assertEqual(record["authority_state"], "ALLOW")
        self.assertEqual(record["occupation_state"], "FREE")
        self.assertEqual(record["capability_requirements"], ["IMPLEMENT"])
        self.assertTrue(record["completion_criteria"])
        self.assertTrue(record["checkpoint_requirement"]["required"])

    def test_blocked_dependency_excluded(self):
        data = inputs()
        data["dependency_projection"]["domains"][0]["object_refs"][0]["dependency_status"] = "BLOCKED"
        result = materialize_ready_work_source(**data)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["work_records"], [])
        self.assertEqual(result["excluded"][0]["reason"], "DEPENDENCIES_NOT_SATISFIED")

    def test_current_authority_denial_excluded(self):
        data = inputs()
        data["authority_decisions"][0]["decision"] = "DENY"
        result = materialize_ready_work_source(**data)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["work_records"], [])
        self.assertEqual(result["excluded"][0]["reason"], "CURRENT_AUTHORITY_NOT_ALLOW")

    def test_active_lease_excluded(self):
        data = inputs()
        data["task_records"] = [{
            "object_id": "TASK:1",
            "object_type": "TASK",
            "frontier_id": "FRONTIER:A",
            "task_status": "REGISTERED",
        }]
        data["lease_records"] = [{
            "object_id": "LEASE:1",
            "object_type": "LEASE",
            "lease_class": "WORK_ITEM",
            "lease_status": "ACTIVE",
            "task_id": "TASK:1",
        }]
        result = materialize_ready_work_source(**data)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["work_records"], [])
        self.assertEqual(result["excluded"][0]["reason"], "CURRENT_WORK_OCCUPIED")

    def test_baton_children_do_not_count_as_duplicate_root_tasks(self):
        data = inputs()
        data["task_records"] = [
            {
                "object_id": "TASK:ROOT",
                "object_type": "TASK",
                "frontier_id": "FRONTIER:A",
                "task_kind": "READY_WORK_DISPATCH",
                "task_status": "REGISTERED",
            },
            {
                "object_id": "TASK:CHILD:ACTIVE",
                "object_type": "TASK",
                "frontier_id": "FRONTIER:A",
                "task_kind": "BATON_CHILD",
                "task_status": "REGISTERED",
            },
            {
                "object_id": "TASK:CHILD:DONE",
                "object_type": "TASK",
                "frontier_id": "FRONTIER:A",
                "task_kind": "BATON_CHILD",
                "task_status": "COMPLETE",
            },
        ]
        data["lease_records"] = [
            {
                "object_id": "LEASE:ROOT",
                "object_type": "LEASE",
                "lease_class": "WORK_ITEM",
                "lease_status": "ACTIVE",
                "task_id": "TASK:ROOT",
            },
            {
                "object_id": "LEASE:CHILD",
                "object_type": "LEASE",
                "lease_class": "WORK_ITEM",
                "lease_status": "ACTIVE",
                "task_id": "TASK:CHILD:ACTIVE",
            },
        ]
        result = materialize_ready_work_source(**data)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["work_records"], [])
        self.assertEqual(result["excluded"][0]["reason"], "CURRENT_WORK_OCCUPIED")
        self.assertEqual(result["excluded"][0]["occupied_refs"], ["LEASE:ROOT"])

    def test_multiple_root_tasks_still_fail_closed(self):
        data = inputs()
        data["task_records"] = [
            {
                "object_id": "TASK:ROOT:1",
                "object_type": "TASK",
                "frontier_id": "FRONTIER:A",
                "task_kind": "READY_WORK_DISPATCH",
                "task_status": "REGISTERED",
            },
            {
                "object_id": "TASK:ROOT:2",
                "object_type": "TASK",
                "frontier_id": "FRONTIER:A",
                "task_kind": "READY_WORK_DISPATCH",
                "task_status": "REGISTERED",
            },
        ]
        result = materialize_ready_work_source(**data)
        self.assertEqual(result["status"], "FAIL_CLOSED")
        self.assertEqual(
            result["failures"][0]["reason"],
            "MULTIPLE_CURRENT_TASKS_FOR_FRONTIER",
        )
        self.assertEqual(
            result["failures"][0]["task_ids"],
            ["TASK:ROOT:1", "TASK:ROOT:2"],
        )

    def test_active_claim_excluded(self):
        data = inputs()
        data["task_records"] = [{
            "object_id": "TASK:1",
            "object_type": "TASK",
            "frontier_id": "FRONTIER:A",
            "task_status": "REGISTERED",
        }]
        data["task_claim_state"]["tasks"] = [{"task_id": "TASK:1", "state": "ACTIVE"}]
        result = materialize_ready_work_source(**data)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["work_records"], [])
        self.assertEqual(result["excluded"][0]["reason"], "CURRENT_WORK_OCCUPIED")

    def test_missing_required_upstream_contract_field_fails_closed(self):
        data = inputs()
        del data["schedule_results"][0]["frontier_item"]["completion_criteria"]
        result = materialize_ready_work_source(**data)
        self.assertEqual(result["status"], "FAIL_CLOSED")
        self.assertEqual(
            result["failures"][0]["reason"],
            "MISSING_UPSTREAM_WORK_CONTRACT_FIELDS",
        )
        self.assertIn("completion_criteria", result["failures"][0]["missing"])

    def test_authority_state_ref_mismatch_fails_closed(self):
        data = inputs()
        data["authority_decisions"][0]["state_ref"] = "AUTHORITY@STALE"
        result = materialize_ready_work_source(**data)
        self.assertEqual(result["status"], "FAIL_CLOSED")
        self.assertEqual(
            result["failures"][0]["reason"],
            "AUTHORITY_DECISION_SOURCE_STATE_MISMATCH",
        )

    def test_source_state_ref_binds_all_authoritative_inputs(self):
        first = materialize_ready_work_source(**inputs())
        data = inputs()
        data["source_refs"]["lease_state"] = "leases@3"
        second = materialize_ready_work_source(**data)
        self.assertNotEqual(first["source_state_ref"], second["source_state_ref"])
        self.assertIn("main@abc", first["work_records"][0]["provenance_refs"])

    def test_no_claim_lease_or_authority_side_effects(self):
        data = inputs()
        before = copy.deepcopy(data)
        materialize_ready_work_source(**data)
        self.assertEqual(data, before)

    def test_deterministic_rebuild_idempotent(self):
        data = inputs()
        first = materialize_ready_work_source(**data)
        second = materialize_ready_work_source(**copy.deepcopy(data))
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
