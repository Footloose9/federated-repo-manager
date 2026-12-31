#!/usr/bin/env python3
import json
import tempfile
import unittest
from pathlib import Path

from Core.coordination.completion_replenishment_driver import replenish_catalog_from_terminal_projection
from Core.coordination.local_hive_service import _retire_stale_capsules
from Core.coordination.local_hive_supervisor import plan_local_hive, SLOT_SCHEMA


def record(alias, canonical, *, authority_state="ALLOW", authority_refs=None, priority=100):
    return {
        "work_id": alias,
        "work_quantum": canonical,
        "domain_id": "BLUEPRINT_GENESIS_ROOT",
        "readiness": "READY",
        "dependency_state": "SATISFIED",
        "authority_state": authority_state,
        "authority_refs": list(authority_refs or ["AUTH:1"]),
        "blocker_scope": [],
        "occupation_state": "FREE",
        "capability_requirements": ["IMPLEMENT"],
        "context_refs": [canonical],
        "completion_criteria": ["complete"],
        "checkpoint_requirement": {"required": True, "kind": "DURABLE_CHECKPOINT"},
        "selection_vector": {"dimensions": ["priority"], "values": [priority]},
        "collision_scope": ["SCOPE:" + alias],
        "temporary_role": "GLOBAL_PORTFOLIO_WORKER",
        "privacy_locality": "LOCAL_FIRST",
        "provider_runtime_constraints": {"required_providers": []},
        "provenance_refs": ["SRC:1"],
    }


def catalog(*records, applied=None):
    return {
        "schema": "PB_PORTFOLIO_READY_WORK_CATALOG_V1",
        "status": "ACTIVE_CURRENT_PROJECTION",
        "catalog_id": "CAT:1",
        "observed_main_ref": "main@test",
        "root_portfolio_ref": "ROOT:1",
        "source_state_ref": "STATE:1",
        "source_projects": [],
        "terminal_work_ids_applied": list(applied or []),
        "work_records": list(records),
    }


def projection(*completed):
    return {
        "schema": "PB_SESSION_CLERICAL_PROJECTION_V1",
        "status": "PASS",
        "feed_revision": "REV:1",
        "active_work_intents": [],
        "terminal_work": [
            {"work_id": wid, "session_id": "S", "event_id": "E:" + str(i), "state": "COMPLETE"}
            for i, wid in enumerate(completed)
        ],
        "collision_warnings": [],
    }


class CompletionReplenishmentDriverTests(unittest.TestCase):
    def test_alias_completion_generates_frontier_evaluator(self):
        canonical = "PB_WORK:ROOT:X:R001"
        out = replenish_catalog_from_terminal_projection(
            current_catalog=catalog(record("PB_FRONTIER:ROOT:X:R001", canonical)),
            coordination_projection=projection(canonical),
            current_main_ref="main@test",
        )
        self.assertEqual("REFRESHED", out["status"])
        self.assertEqual([canonical], out["processed_work_ids"])
        self.assertEqual(1, out["generated_frontier_evaluator_count"])
        records = out["refreshed_catalog"]["work_records"]
        self.assertEqual(1, len(records))
        self.assertTrue(records[0]["frontier_evaluation_of_completion"])
        self.assertEqual(canonical, records[0]["source_completion_work_id"])
        self.assertFalse(out["portfolio_exhaustion_proven"])
        self.assertFalse(out["work_invented"])

    def test_authority_not_allow_blocks_generation(self):
        canonical = "PB_WORK:ROOT:X:R001"
        out = replenish_catalog_from_terminal_projection(
            current_catalog=catalog(record("PB_FRONTIER:ROOT:X:R001", canonical, authority_state="REVIEW_REQUIRED")),
            coordination_projection=projection(canonical),
            current_main_ref="main@test",
        )
        self.assertEqual("AUTHORITY_BLOCKED", out["status"])
        self.assertEqual(0, out["generated_frontier_evaluator_count"])
        self.assertFalse(out["catalog_mutation_required"])

    def test_already_applied_completion_is_no_delta(self):
        canonical = "PB_WORK:ROOT:X:R001"
        out = replenish_catalog_from_terminal_projection(
            current_catalog=catalog(record("PB_FRONTIER:ROOT:X:R001", canonical), applied=[canonical]),
            coordination_projection=projection(canonical),
            current_main_ref="main@test",
        )
        self.assertEqual("NO_DELTA", out["status"])
        self.assertEqual(0, out["processed_completion_count"])

    def test_multiple_completions_generate_deterministically(self):
        a = "PB_WORK:ROOT:A:R001"
        b = "PB_WORK:ROOT:B:R001"
        out = replenish_catalog_from_terminal_projection(
            current_catalog=catalog(
                record("PB_FRONTIER:ROOT:A:R001", a, priority=100),
                record("PB_FRONTIER:ROOT:B:R001", b, priority=90),
            ),
            coordination_projection=projection(a, b),
            current_main_ref="main@test",
        )
        self.assertEqual("REFRESHED", out["status"])
        self.assertEqual([a, b], out["processed_work_ids"])
        self.assertEqual(2, out["generated_frontier_evaluator_count"])
        self.assertEqual(2, len(out["refreshed_catalog"]["work_records"]))

    def test_generated_frontier_evaluator_is_not_retired_by_predecessor_context(self):
        canonical = "PB_WORK:ROOT:X:R001"
        refreshed = replenish_catalog_from_terminal_projection(
            current_catalog=catalog(record("PB_FRONTIER:ROOT:X:R001", canonical)),
            coordination_projection=projection(canonical),
            current_main_ref="main@test",
        )
        slot = {
            "schema": SLOT_SCHEMA,
            "slot_id": "A",
            "slot_kind": "REASONING_PROVIDER_NEUTRAL",
            "domain_scope": ["BLUEPRINT_GENESIS_ROOT"],
            "supported_capabilities": ["IMPLEMENT"],
            "available_providers": [],
            "privacy_locality": "LOCAL_FIRST",
        }
        plan = plan_local_hive(
            hive_id="H1",
            cycle_id="C1",
            catalog=refreshed["refreshed_catalog"],
            current_main_ref="main@test",
            worker_slots=[slot],
            coordination_projection=projection(canonical),
        )
        self.assertEqual("PASS", plan["status"])
        self.assertEqual(1, plan["capsule_count"])
        self.assertTrue(
            plan["capsules"][0]["work_id"].startswith("PB_WORK:FRONTIER_EVALUATE:")
        )
        self.assertEqual(0, plan["completed_catalog_records_retired"])

    def test_completed_frontier_evaluator_requires_structured_result_not_recursive_evaluator(self):
        source = "PB_WORK:ROOT:X:R001"
        first = replenish_catalog_from_terminal_projection(
            current_catalog=catalog(record("PB_FRONTIER:ROOT:X:R001", source)),
            coordination_projection=projection(source),
            current_main_ref="main@test",
        )
        evaluator = first["refreshed_catalog"]["work_records"][0]
        evaluator_id = evaluator["work_id"]
        second = replenish_catalog_from_terminal_projection(
            current_catalog=first["refreshed_catalog"],
            coordination_projection=projection(evaluator_id),
            current_main_ref="main@test",
        )
        self.assertEqual("AWAITING_FRONTIER_RESULT", second["status"])
        self.assertEqual(1, second["awaiting_frontier_result_count"])
        self.assertEqual(0, second["generated_frontier_evaluator_count"])
        self.assertFalse(second["catalog_mutation_required"])
        self.assertFalse(second["portfolio_exhaustion_proven"])
        self.assertEqual(
            "STRUCTURED_FRONTIER_EVALUATION_RESULT_REQUIRED",
            second["awaiting_frontier_results"][0]["reason"],
        )

    def test_structured_no_follow_on_result_retires_evaluator_without_recursion(self):
        source = "PB_WORK:ROOT:X:R001"
        first = replenish_catalog_from_terminal_projection(
            current_catalog=catalog(record("PB_FRONTIER:ROOT:X:R001", source)),
            coordination_projection=projection(source),
            current_main_ref="main@test",
        )
        evaluator = first["refreshed_catalog"]["work_records"][0]
        evaluator_id = evaluator["work_id"]
        result = {
            "schema": "PB_FRONTIER_EVALUATION_RESULT_V1",
            "status": "PASS",
            "work_id": evaluator_id,
            "frontier_evaluation_complete": True,
            "material_delta": False,
            "follow_on_candidates": [],
            "summary": "No bounded follow-on exists.",
            "provenance_refs": [source],
            "authority_granted": False,
        }
        second = replenish_catalog_from_terminal_projection(
            current_catalog=first["refreshed_catalog"],
            coordination_projection=projection(evaluator_id),
            current_main_ref="main@test",
            frontier_results={evaluator_id: result},
        )
        self.assertEqual("REFRESHED", second["status"])
        self.assertEqual([evaluator_id], second["processed_work_ids"])
        self.assertEqual(0, second["generated_frontier_evaluator_count"])
        self.assertEqual([], second["refreshed_catalog"]["work_records"])
        self.assertFalse(second["portfolio_exhaustion_proven"])

    def test_invalid_structured_frontier_result_fails_closed(self):
        source = "PB_WORK:ROOT:X:R001"
        first = replenish_catalog_from_terminal_projection(
            current_catalog=catalog(record("PB_FRONTIER:ROOT:X:R001", source)),
            coordination_projection=projection(source),
            current_main_ref="main@test",
        )
        evaluator = first["refreshed_catalog"]["work_records"][0]
        evaluator_id = evaluator["work_id"]
        invalid = {
            "schema": "PB_FRONTIER_EVALUATION_RESULT_V1",
            "status": "PASS",
            "work_id": "WRONG",
            "frontier_evaluation_complete": True,
            "follow_on_candidates": [],
            "authority_granted": False,
        }
        second = replenish_catalog_from_terminal_projection(
            current_catalog=first["refreshed_catalog"],
            coordination_projection=projection(evaluator_id),
            current_main_ref="main@test",
            frontier_results={evaluator_id: invalid},
        )
        self.assertEqual("FAIL_CLOSED", second["status"])
        self.assertEqual("FRONTIER_EVALUATION_RESULT_INVALID", second["reason"])

    def test_stale_capsule_retirement_is_archive_not_delete(self):
        with tempfile.TemporaryDirectory() as td:
            outbox = Path(td)
            stale = outbox / "PB_LOCAL_HIVE_WORK_CAPSULE_stale.json"
            active = outbox / "PB_LOCAL_HIVE_WORK_CAPSULE_active.json"
            stale.write_text(json.dumps({"capsule_id": "stale"}), encoding="utf-8")
            active.write_text(json.dumps({"capsule_id": "active"}), encoding="utf-8")
            retired = _retire_stale_capsules(
                outbox,
                active_capsule_ids=["PB_LOCAL_HIVE_WORK_CAPSULE:active"],
                cycle_id="CYCLE:1",
            )
            self.assertEqual(1, len(retired))
            self.assertFalse(stale.exists())
            self.assertTrue(active.exists())
            archived = Path(retired[0])
            self.assertTrue(archived.exists())
            self.assertIn("retired", archived.parts)


if __name__ == "__main__":
    unittest.main()
