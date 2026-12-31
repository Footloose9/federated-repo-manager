#!/usr/bin/env python3
import unittest

from Core.coordination.portfolio_dispatch_broker import (
    build_portfolio_work_intent_event,
    offer_portfolio_work,
)


def record(
    work_id,
    priority,
    collision,
    *,
    capability_requirements=None,
    required_providers=None,
    service_function="CURRENTNESS_INSPECTION",
):
    return {
        "work_id": work_id,
        "domain_id": "PROJECT_BRAIN_PLATFORM",
        "work_quantum": work_id,
        "readiness": "READY",
        "dependency_state": "SATISFIED",
        "authority_state": "ALLOW",
        "authority_refs": ["AUTH:PB"],
        "blocker_scope": [],
        "occupation_state": "FREE",
        "capability_requirements": capability_requirements or [],
        "context_refs": ["CTX:" + work_id],
        "completion_criteria": ["DONE"],
        "checkpoint_requirement": {"required": True},
        "selection_vector": {"dimensions": ["priority"], "values": [priority]},
        "collision_scope": [collision],
        "temporary_role": "TEMP",
        "service_function": service_function,
        "privacy_locality": "PROJECT_PRIVATE",
        "provider_runtime_constraints": {
            "required_providers": required_providers or []
        },
    }


def catalog(records=None):
    return {
        "schema": "PB_PORTFOLIO_READY_WORK_CATALOG_V1",
        "catalog_id": "CAT:1",
        "status": "ACTIVE_CURRENT_PROJECTION",
        "observed_main_ref": "main@abc",
        "source_state_ref": "PORTFOLIO:STATE:1",
        "work_records": records
        if records is not None
        else [
            record("W-HIGH", 100, "SCOPE-A"),
            record("W-NEXT", 90, "SCOPE-B"),
        ],
    }


def worker(*, allowed_domains=None, capabilities=None, providers=None):
    return {
        "schema": "PB_WORKER_CHECK_IN_V1",
        "worker_id": "WORKER:1",
        "session_id": "SESSION:1",
        "process_id": "PROCESS:1",
        "domain_scope": ["*"],
        "supported_capabilities": capabilities or ["DOMAIN_ANALYSIS"],
        "dispatch_mode": "OPPORTUNISTIC_DISPATCH",
        "constraints": {
            "allowed_domains": allowed_domains or ["*"],
            "privacy_locality": "PROJECT_PRIVATE",
            "available_providers": providers or [],
            "denied_collision_scopes": [],
        },
        "authority_granted": False,
    }


def currentness_observation(
    *,
    catalog_source_main_ref="main@abc",
    current_main_ref="main@new",
    noncolliding=True,
    dependencies_current=True,
):
    return {
        "schema": "PB_PORTFOLIO_CATALOG_CURRENTNESS_OBSERVATION_V1",
        "status": "PASS",
        "observation_ref": "OBS:1",
        "catalog_id": "CAT:1",
        "catalog_source_main_ref": catalog_source_main_ref,
        "current_main_ref": current_main_ref,
        "catalog_lineage_valid": True,
        "catalog_present_on_current_main": True,
        "relevant_dependencies_current": dependencies_current,
        "intervening_changes_noncolliding": noncolliding,
        "revalidated_source_refs": ["CAT:1", "SOURCE:1"],
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def coordination(active=None, terminal=None):
    return {
        "schema": "PB_SESSION_CLERICAL_PROJECTION_V1",
        "status": "PASS",
        "feed_revision": "REV:1",
        "active_work_intents": active or [],
        "terminal_work": terminal or [],
        "collision_warnings": [],
    }


class PortfolioDispatchBrokerTests(unittest.TestCase):
    def test_highest_priority_portfolio_work_is_offered_with_service_function(self):
        out = offer_portfolio_work(
            catalog=catalog(),
            worker_check_in=worker(),
            current_main_ref="main@abc",
            coordination_projection=coordination(),
        )
        self.assertEqual(out["status"], "PORTFOLIO_DISPATCH_OFFER")
        self.assertEqual(out["offer"]["work_id"], "W-HIGH")
        self.assertEqual(out["service_function"], "CURRENTNESS_INSPECTION")
        self.assertEqual(
            out["offer"]["context_envelope"]["service_function"],
            "CURRENTNESS_INSPECTION",
        )
        self.assertFalse(out["selection_is_assignment"])
        self.assertFalse(out["selection_grants_authority"])
        self.assertFalse(out["portfolio_exhaustion_proven"])

    def test_active_other_worker_collision_routes_to_next_item(self):
        active = [{
            "work_id": "OTHER",
            "session_id": "SESSION:OTHER",
            "event_id": "EVENT:1",
            "collision_scopes": ["SCOPE-A"],
            "observed_main_ref": "main@abc",
        }]
        out = offer_portfolio_work(
            catalog=catalog(),
            worker_check_in=worker(),
            current_main_ref="main@abc",
            coordination_projection=coordination(active=active),
        )
        self.assertEqual(out["status"], "PORTFOLIO_DISPATCH_OFFER")
        self.assertEqual(out["offer"]["work_id"], "W-NEXT")

    def test_frontier_alias_is_not_reoffered_after_durable_quantum_completed(self):
        rows = [record("PB_FRONTIER:ONE", 100, "SCOPE:A"), record("NEXT", 90, "SCOPE:B")]
        rows[0]["work_quantum"] = "PB_WORK:ONE"
        terminal = [{"work_id": "PB_WORK:ONE", "session_id": "SESSION:OLD",
                     "event_id": "EVENT:DONE", "state": "COMPLETE"}]
        out = offer_portfolio_work(catalog=catalog(rows), worker_check_in=worker(),
                                   current_main_ref="main@abc",
                                   coordination_projection=coordination(terminal=terminal))
        self.assertEqual("PORTFOLIO_DISPATCH_OFFER", out["status"])
        self.assertEqual("NEXT", out["offer"]["work_id"])

    def test_noncomplete_terminal_alias_remains_offerable(self):
        rows = [record("PB_FRONTIER:ONE", 100, "SCOPE:A")]
        rows[0]["work_quantum"] = "PB_WORK:ONE"
        terminal = [{"work_id": "PB_WORK:ONE", "session_id": "SESSION:OLD",
                     "event_id": "EVENT:BLOCKED", "state": "BLOCKED"}]
        out = offer_portfolio_work(catalog=catalog(rows), worker_check_in=worker(),
                                   current_main_ref="main@abc",
                                   coordination_projection=coordination(terminal=terminal))
        self.assertEqual("PORTFOLIO_DISPATCH_OFFER", out["status"])
        self.assertEqual("PB_FRONTIER:ONE", out["offer"]["work_id"])

    def test_frontier_alias_is_not_reoffered_while_quantum_active(self):
        rows = [record("PB_FRONTIER:ONE", 100, "SCOPE:A"), record("NEXT", 90, "SCOPE:B")]
        rows[0]["work_quantum"] = "PB_WORK:ONE"
        active = [{"work_id": "PB_WORK:ONE", "session_id": "SESSION:OLD",
                   "event_id": "EVENT:INTENT", "collision_scopes": ["OTHER:SCOPE"]}]
        out = offer_portfolio_work(catalog=catalog(rows), worker_check_in=worker(),
                                   current_main_ref="main@abc",
                                   coordination_projection=coordination(active=active))
        self.assertEqual("PORTFOLIO_DISPATCH_OFFER", out["status"])
        self.assertEqual("NEXT", out["offer"]["work_id"])

    def test_terminal_work_is_not_reoffered(self):
        terminal = [{
            "work_id": "W-HIGH",
            "session_id": "SESSION:OLD",
            "event_id": "EVENT:DONE",
            "state": "COMPLETE",
        }]
        out = offer_portfolio_work(
            catalog=catalog(),
            worker_check_in=worker(),
            current_main_ref="main@abc",
            coordination_projection=coordination(terminal=terminal),
        )
        self.assertEqual(out["status"], "PORTFOLIO_DISPATCH_OFFER")
        self.assertEqual(out["offer"]["work_id"], "W-NEXT")

    def test_stale_catalog_cannot_park_worker(self):
        out = offer_portfolio_work(
            catalog=catalog(),
            worker_check_in=worker(),
            current_main_ref="main@new",
            coordination_projection=coordination(),
        )
        self.assertEqual(out["status"], "REVALIDATE")
        self.assertFalse(out["park_permitted"])
        self.assertFalse(out["portfolio_exhaustion_proven"])

    def test_worker_incompatibility_is_not_portfolio_exhaustion(self):
        records = [
            record(
                "LOCAL",
                100,
                "SCOPE-L",
                required_providers=["LOCAL_PROJECT_BRAIN_RUNTIME"],
            )
        ]
        out = offer_portfolio_work(
            catalog=catalog(records),
            worker_check_in=worker(providers=[]),
            current_main_ref="main@abc",
            coordination_projection=coordination(),
        )
        self.assertEqual(out["status"], "PARKED_NO_COMPATIBLE_WORK_FOR_THIS_WORKER")
        self.assertEqual(out["ready_entry_count"], 1)
        self.assertFalse(out["portfolio_exhaustion_proven"])
        self.assertFalse(out["global_processor_gap_inferred"])
        self.assertEqual(
            out["rejected_by_worker"][0]["reason_codes"],
            ["PROVIDER_RUNTIME"],
        )

    def test_current_catalog_with_zero_ready_entries_proves_exhaustion(self):
        rows = [record("DONE", 100, "SCOPE-D")]
        terminal = [{
            "work_id": "DONE",
            "session_id": "SESSION:OLD",
            "event_id": "EVENT:DONE",
            "state": "COMPLETE",
        }]
        out = offer_portfolio_work(
            catalog=catalog(rows),
            worker_check_in=worker(),
            current_main_ref="main@abc",
            coordination_projection=coordination(terminal=terminal),
        )
        self.assertEqual(out["status"], "PORTFOLIO_READY_WORK_EXHAUSTED")
        self.assertEqual(out["ready_entry_count"], 0)
        self.assertTrue(out["portfolio_exhaustion_proven"])
        self.assertTrue(out["park_permitted"])

    def test_offer_builds_existing_work_intent_event_with_service_function(self):
        out = offer_portfolio_work(
            catalog=catalog(),
            worker_check_in=worker(),
            current_main_ref="main@abc",
            coordination_projection=coordination(),
        )
        event = build_portfolio_work_intent_event(
            out,
            emitted_at_utc="2026-09-23T07:00:00Z",
        )
        self.assertEqual(event["status"], "PASS")
        payload = event["event"]
        self.assertEqual(payload["event_type"], "WORK_INTENT")
        self.assertEqual(payload["work_id"], "W-HIGH")
        self.assertEqual(payload["collision_scopes"], ["SCOPE-A"])
        self.assertEqual(payload["service_function"], "CURRENTNESS_INSPECTION")
        self.assertEqual(payload["authority_effect"], "NONE")

    def test_capability_mismatch_is_worker_local_park(self):
        rows = [
            record(
                "SPECIAL",
                100,
                "SCOPE-S",
                capability_requirements=["SPECIAL_CAPABILITY"],
            )
        ]
        out = offer_portfolio_work(
            catalog=catalog(rows),
            worker_check_in=worker(capabilities=["DOMAIN_ANALYSIS"]),
            current_main_ref="main@abc",
            coordination_projection=coordination(),
        )
        self.assertEqual(out["status"], "PARKED_NO_COMPATIBLE_WORK_FOR_THIS_WORKER")
        self.assertFalse(out["portfolio_exhaustion_proven"])
        self.assertEqual(
            out["rejected_by_worker"][0]["reason_codes"],
            ["CAPABILITY"],
        )

    def test_post_merge_catalog_remains_usable_with_material_currentness_observation(self):
        out = offer_portfolio_work(
            catalog=catalog(),
            worker_check_in=worker(),
            current_main_ref="main@new",
            coordination_projection=coordination(),
            currentness_observation=currentness_observation(),
        )
        self.assertEqual(out["status"], "PORTFOLIO_DISPATCH_OFFER")
        self.assertEqual(out["offer"]["work_id"], "W-HIGH")
        self.assertEqual(
            out["currentness_basis"]["currentness_class"],
            "MATERIAL_DEPENDENCY_REVALIDATION",
        )
        self.assertEqual(
            out["currentness_basis"]["catalog_source_main_ref"],
            "main@abc",
        )
        self.assertEqual(
            out["currentness_basis"]["current_main_ref"],
            "main@new",
        )

    def test_material_currentness_collision_forbids_parking(self):
        out = offer_portfolio_work(
            catalog=catalog(),
            worker_check_in=worker(),
            current_main_ref="main@new",
            coordination_projection=coordination(),
            currentness_observation=currentness_observation(noncolliding=False),
        )
        self.assertEqual(out["status"], "REVALIDATE")
        self.assertFalse(out["park_permitted"])
        self.assertFalse(out["portfolio_exhaustion_proven"])
        self.assertEqual(
            out["failed_predicate"],
            "intervening_changes_noncolliding",
        )

    def test_material_dependency_drift_forbids_dispatch(self):
        out = offer_portfolio_work(
            catalog=catalog(),
            worker_check_in=worker(),
            current_main_ref="main@new",
            coordination_projection=coordination(),
            currentness_observation=currentness_observation(
                dependencies_current=False
            ),
        )
        self.assertEqual(out["status"], "REVALIDATE")
        self.assertEqual(out["failed_predicate"], "relevant_dependencies_current")


if __name__ == "__main__":
    unittest.main()
