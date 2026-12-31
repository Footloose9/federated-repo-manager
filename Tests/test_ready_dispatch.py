#!/usr/bin/env python3
import unittest

from Core.coordination.ready_dispatch import (
    build_dispatch_queue,
    build_ready_work_index,
    dispatch_offer,
)


def work(work_id, *, domain="CORE", value=1.0, capability="ANALYZE", **overrides):
    row = {
        "work_id": work_id,
        "domain_id": domain,
        "work_quantum": work_id + ":Q1",
        "readiness": "READY",
        "dependency_state": "SATISFIED",
        "authority_state": "ALLOW",
        "authority_refs": ["AUTH:1"],
        "blocker_scope": [],
        "occupation_state": "FREE",
        "capability_requirements": [capability],
        "context_refs": ["OBJECT:" + work_id, "DEP:" + work_id],
        "completion_criteria": ["bounded quantum complete"],
        "checkpoint_requirement": {"required": True, "kind": "DURABLE"},
        "selection_vector": {
            "dimensions": ["dependency_leverage", "goal_relevance"],
            "values": [value, 0.5],
        },
        "structural_unlock_vector": {"direct": value},
        "evidence_need": {"level": "LEVEL_1_LOCAL_DETERMINISTIC"},
        "risk": {"class": "LOW"},
        "cost_time": {"class": "BOUNDED"},
        "privacy_locality": "LOCAL",
        "provider_runtime_constraints": {"required_providers": []},
        "collision_scope": ["SURFACE:" + work_id],
        "temporary_role": "BOUNDED_IMPLEMENTER",
        "evidence_requirement": {"required": True},
        "provenance_refs": ["GRAPH:" + work_id],
    }
    row.update(overrides)
    return row


def check_in(mode="OPPORTUNISTIC_DISPATCH", target=None):
    row = {
        "session_id": "SESSION:1",
        "process_id": "PROCESS:1",
        "dispatch_mode": mode,
        "capabilities": ["ANALYZE", "IMPLEMENT"],
        "constraints": {
            "allowed_domains": ["*"],
            "privacy_locality": "LOCAL",
            "available_providers": [],
            "denied_collision_scopes": [],
        },
    }
    if target is not None:
        row["directed_target"] = target
    return row


class ReadyDispatchTests(unittest.TestCase):
    def test_ready_index_fails_closed_on_missing_gating_input(self):
        row = work("A")
        del row["authority_state"]
        result = build_ready_work_index([row], source_state_ref="main@abc")
        self.assertEqual(result["status"], "FAIL_CLOSED")
        self.assertEqual(result["failures"][0]["reason"], "READY_INDEX_INPUT_INCOMPLETE")

    def test_not_blocked_is_not_ready_and_occupied_is_not_indexed(self):
        rows = [
            work("A", readiness="NOT_BLOCKED"),
            work("B", occupation_state="CLAIMED"),
            work("C"),
        ]
        result = build_ready_work_index(rows, source_state_ref="main@abc")
        self.assertEqual([x["work_id"] for x in result["entries"]], ["C"])
        self.assertEqual(
            {x["work_id"]: x["reason"] for x in result["excluded"]},
            {"A": "NOT_READY", "B": "WORK_OCCUPIED"},
        )

    def test_authority_and_dependency_are_independent_gates(self):
        rows = [
            work("A", authority_state="DENY"),
            work("B", dependency_state="BLOCKED"),
            work("C"),
        ]
        result = build_ready_work_index(rows, source_state_ref="main@abc")
        self.assertEqual([x["work_id"] for x in result["entries"]], ["C"])

    def test_opportunistic_dispatch_preserves_vector_and_is_deterministic(self):
        index = build_ready_work_index(
            [work("LOW", value=0.2), work("HIGH", value=0.9)],
            source_state_ref="main@abc",
        )
        queue = build_dispatch_queue(index, check_in())
        self.assertEqual([x["work_id"] for x in queue["entries"]], ["HIGH", "LOW"])
        offer = dispatch_offer(index, check_in())
        self.assertEqual(offer["work_id"], "HIGH")
        self.assertEqual(
            offer["selection_rationale"]["selection_vector"]["dimensions"],
            ["dependency_leverage", "goal_relevance"],
        )
        self.assertFalse(offer["authority_state"]["offer_grants_authority"])
        self.assertEqual(offer["authority_effect"], "NONE")

    def test_directed_dispatch_filters_before_offer(self):
        index = build_ready_work_index(
            [work("A", domain="CORE", value=1.0), work("B", domain="FRONTIER", value=0.1)],
            source_state_ref="main@abc",
        )
        offer = dispatch_offer(index, check_in("DIRECTED_DISPATCH", "FRONTIER"))
        self.assertEqual(offer["work_id"], "B")

    def test_session_constraints_can_make_queue_empty(self):
        index = build_ready_work_index([work("A", capability="IMPLEMENT")], source_state_ref="main@abc")
        session = check_in()
        session["capabilities"] = ["ANALYZE"]
        offer = dispatch_offer(index, session)
        self.assertEqual(offer["status"], "NO_OFFER")

    def test_context_envelope_is_bounded(self):
        index = build_ready_work_index([work("A")], source_state_ref="main@abc")
        offer = dispatch_offer(index, check_in())
        envelope = offer["context_envelope"]
        self.assertTrue(envelope["bounded"])
        self.assertEqual(envelope["context_refs"], ["DEP:A", "OBJECT:A"])
        self.assertFalse(envelope["authoritative"])

    def test_duplicate_work_identity_fails_closed(self):
        index = build_ready_work_index([work("A"), work("A")], source_state_ref="main@abc")
        self.assertEqual(index["status"], "FAIL_CLOSED")
        self.assertEqual(index["failures"][0]["reason"], "DUPLICATE_WORK_ID")


if __name__ == "__main__":
    unittest.main()
