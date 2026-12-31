#!/usr/bin/env python3
import unittest

from Core.coordination.local_hive_supervisor import (
    SLOT_SCHEMA,
    plan_local_hive,
)


def work(work_id, priority, scope, domain="PROJECT_BRAIN_PLATFORM"):
    return {
        "work_id": work_id,
        "domain_id": domain,
        "readiness": "READY",
        "dependency_state": "SATISFIED",
        "authority_state": "ALLOW",
        "authority_refs": ["AUTH:TEST"],
        "blocker_scope": [],
        "occupation_state": "FREE",
        "capability_requirements": ["IMPLEMENT"],
        "context_refs": ["CTX:" + work_id],
        "completion_criteria": ["complete " + work_id],
        "checkpoint_requirement": {
            "kind": "DURABLE_PROJECT_BRAIN_CHECKPOINT_OR_NO_DELTA",
            "required": True,
        },
        "selection_vector": {
            "dimensions": ["priority"],
            "values": [priority],
        },
        "privacy_locality": "LOCAL_FIRST",
        "provider_runtime_constraints": {
            "required_providers": ["LOCAL_PROJECT_BRAIN_RUNTIME"]
        },
        "collision_scope": [scope],
        "temporary_role": "GLOBAL_PORTFOLIO_WORKER",
        "service_function": "IMPLEMENTATION",
        "work_quantum": work_id,
    }


def catalog(*records):
    return {
        "schema": "PB_PORTFOLIO_READY_WORK_CATALOG_V1",
        "status": "ACTIVE_CURRENT_PROJECTION",
        "catalog_id": "CAT:TEST",
        "observed_main_ref": "main@test",
        "source_state_ref": "STATE:TEST",
        "work_records": list(records),
    }


def projection(*, active=None, terminal=None):
    return {
        "schema": "PB_SESSION_CLERICAL_PROJECTION_V1",
        "status": "PASS",
        "feed_revision": "REV:TEST",
        "active_work_intents": list(active or []),
        "terminal_work": list(terminal or []),
        "collision_warnings": [],
    }


def slot(slot_id, *, domains=None):
    return {
        "schema": SLOT_SCHEMA,
        "slot_id": slot_id,
        "slot_kind": "REASONING_PROVIDER_NEUTRAL",
        "domain_scope": list(domains or ["PROJECT_BRAIN_PLATFORM"]),
        "supported_capabilities": ["IMPLEMENT"],
        "available_providers": ["LOCAL_PROJECT_BRAIN_RUNTIME"],
        "privacy_locality": "LOCAL_FIRST",
    }


class LocalHiveSupervisorTests(unittest.TestCase):
    def test_two_slots_receive_different_noncolliding_work(self):
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(
                work("W1", 100, "SCOPE_A"),
                work("W2", 90, "SCOPE_B"),
            ),
            current_main_ref="main@test",
            worker_slots=[slot("A"), slot("B")],
            coordination_projection=projection(),
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual(2, out["capsule_count"])
        self.assertEqual(["W1", "W2"], [x["work_id"] for x in out["capsules"]])
        self.assertFalse(out["authority_granted"])
        self.assertFalse(out["provider_calls_performed"])

    def test_same_collision_scope_prevents_second_colliding_offer(self):
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(
                work("W1", 100, "SAME"),
                work("W2", 90, "SAME"),
                work("W3", 80, "OTHER"),
            ),
            current_main_ref="main@test",
            worker_slots=[slot("A"), slot("B")],
            coordination_projection=projection(),
        )
        self.assertEqual(["W1", "W3"], [x["work_id"] for x in out["capsules"]])

    def test_existing_external_occupation_is_respected(self):
        active = [
            {
                "work_id": "EXTERNAL",
                "session_id": "OTHER_SESSION",
                "event_id": "E1",
                "collision_scopes": ["BUSY"],
                "observed_main_ref": "main@test",
            }
        ]
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(
                work("W1", 100, "BUSY"),
                work("W2", 90, "FREE_SCOPE"),
            ),
            current_main_ref="main@test",
            worker_slots=[slot("A")],
            coordination_projection=projection(active=active),
        )
        self.assertEqual(1, out["capsule_count"])
        self.assertEqual("W2", out["capsules"][0]["work_id"])

    def test_collision_only_park_is_reported_as_waiting_not_incompatible(self):
        active = [
            {
                "work_id": "EXTERNAL",
                "session_id": "OTHER_SESSION",
                "event_id": "E1",
                "collision_scopes": ["BUSY"],
                "observed_main_ref": "main@test",
            }
        ]
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(work("W1", 100, "BUSY")),
            current_main_ref="main@test",
            worker_slots=[slot("A")],
            coordination_projection=projection(active=active),
        )
        self.assertEqual(0, out["capsule_count"])
        self.assertEqual(
            "WAITING_ON_OCCUPIED_WORK",
            out["slot_results"][0]["status"],
        )
        self.assertEqual(
            "ALL_CURRENT_COMPATIBLE_READY_WORK_OCCUPIED",
            out["slot_results"][0]["reason"],
        )
        self.assertEqual(
            ["W1"],
            out["slot_results"][0]["occupied_work_ids"],
        )

    def test_resource_limit_bounds_capsules(self):
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(
                work("W1", 100, "A"),
                work("W2", 90, "B"),
                work("W3", 80, "C"),
            ),
            current_main_ref="main@test",
            worker_slots=[slot("A"), slot("B"), slot("C")],
            coordination_projection=projection(),
            max_active_slots=2,
        )
        self.assertEqual(2, out["capsule_count"])
        self.assertEqual("RESOURCE_LIMITED", out["slot_results"][2]["status"])

    def test_domain_incompatible_slot_does_not_receive_capsule(self):
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(work("W1", 100, "A")),
            current_main_ref="main@test",
            worker_slots=[slot("HF", domains=["HYPERFABRIC_EVOLUTION"])],
            coordination_projection=projection(),
        )
        self.assertEqual(0, out["capsule_count"])
        self.assertEqual("NO_CAPSULE", out["slot_results"][0]["status"])
        self.assertEqual(
            "PARKED_NO_COMPATIBLE_WORK_FOR_THIS_WORKER",
            out["slot_results"][0]["broker_status"],
        )

    def test_terminal_work_is_not_reoffered(self):
        terminal = [
            {
                "work_id": "W1",
                "session_id": "OLD",
                "event_id": "DONE",
                "state": "COMPLETE",
            }
        ]
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(
                work("W1", 100, "A"),
                work("W2", 90, "B"),
            ),
            current_main_ref="main@test",
            worker_slots=[slot("A")],
            coordination_projection=projection(terminal=terminal),
        )
        self.assertEqual("W2", out["capsules"][0]["work_id"])

    def test_capsule_contains_bounded_context_but_no_authority(self):
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(work("W1", 100, "A")),
            current_main_ref="main@test",
            worker_slots=[slot("A")],
            coordination_projection=projection(),
        )
        capsule = out["capsules"][0]
        self.assertTrue(capsule["context_envelope"]["bounded"])
        self.assertFalse(capsule["execution_performed"])
        self.assertFalse(capsule["claim_created"])
        self.assertFalse(capsule["lease_created"])
        self.assertFalse(capsule["authority_granted"])


class CompletionAliasReconciliationTests(unittest.TestCase):
    def test_terminal_canonical_work_quantum_retires_frontier_alias_record(self):
        record = work("PB_FRONTIER:ROOT:PB_MCP_FALLBACK_PROOF:R001", 100, "MCP_FALLBACK")
        record["work_quantum"] = "PB_WORK:ROOT:PB_MCP_FALLBACK_PROOF:R001"
        record["context_refs"] = ["PB_WORK:ROOT:PB_MCP_FALLBACK_PROOF:R001"]
        terminal = [{
            "work_id": "PB_WORK:ROOT:PB_MCP_FALLBACK_PROOF:R001",
            "session_id": "DONE",
            "event_id": "E:DONE",
            "state": "COMPLETE",
        }]
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(record),
            current_main_ref="main@test",
            worker_slots=[slot("A")],
            coordination_projection=projection(terminal=terminal),
        )
        self.assertEqual(0, out["capsule_count"])
        self.assertEqual(1, out["completed_catalog_records_retired"])
        self.assertEqual(
            ["PB_WORK:ROOT:PB_MCP_FALLBACK_PROOF:R001"],
            out["retired_work_quantums"],
        )
        self.assertTrue(out["reselection_required"])
        self.assertTrue(out["frontier_evaluation_required"])
        self.assertTrue(out["replenishment_evaluation_required"])

    def test_multiple_completed_aliases_are_removed_before_dispatch(self):
        records = []
        terminal = []
        for name in ("PB_MCP_COMPATIBILITY", "PB_MCP_FALLBACK_PROOF", "SECURE_MCP_TUNNEL_INTEROP"):
            canonical = f"PB_WORK:ROOT:{name}:R001"
            record = work(f"PB_FRONTIER:ROOT:{name}:R001", 100, name)
            record["work_quantum"] = canonical
            record["context_refs"] = [canonical]
            records.append(record)
            terminal.append({
                "work_id": canonical,
                "session_id": "DONE",
                "event_id": "E:" + name,
                "state": "COMPLETE",
            })
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(*records),
            current_main_ref="main@test",
            worker_slots=[slot("A"), slot("B"), slot("C")],
            coordination_projection=projection(terminal=terminal),
        )
        self.assertEqual(0, out["capsule_count"])
        self.assertEqual(3, out["completed_catalog_records_retired"])

    def test_noncomplete_terminal_state_does_not_retire_record(self):
        record = work("PB_FRONTIER:ROOT:TEST:R001", 100, "TEST")
        record["work_quantum"] = "PB_WORK:ROOT:TEST:R001"
        terminal = [{
            "work_id": "PB_WORK:ROOT:TEST:R001",
            "session_id": "S",
            "event_id": "E",
            "state": "BLOCKED",
        }]
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(record),
            current_main_ref="main@test",
            worker_slots=[slot("A")],
            coordination_projection=projection(terminal=terminal),
        )
        self.assertEqual(1, out["capsule_count"])
        self.assertEqual(0, out["completed_catalog_records_retired"])

    def test_completed_record_retirement_preserves_other_ready_work(self):
        completed = work("PB_FRONTIER:ROOT:DONE:R001", 100, "DONE")
        completed["work_quantum"] = "PB_WORK:ROOT:DONE:R001"
        remaining = work("PB_FRONTIER:ROOT:NEXT:R001", 90, "NEXT")
        remaining["work_quantum"] = "PB_WORK:ROOT:NEXT:R001"
        terminal = [{
            "work_id": "PB_WORK:ROOT:DONE:R001",
            "session_id": "S",
            "event_id": "E",
            "state": "COMPLETE",
        }]
        out = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=catalog(completed, remaining),
            current_main_ref="main@test",
            worker_slots=[slot("A")],
            coordination_projection=projection(terminal=terminal),
        )
        self.assertEqual(1, out["capsule_count"])
        self.assertEqual("PB_FRONTIER:ROOT:NEXT:R001", out["capsules"][0]["work_id"])
        self.assertEqual(1, out["completed_catalog_records_retired"])


if __name__ == "__main__":
    unittest.main()
