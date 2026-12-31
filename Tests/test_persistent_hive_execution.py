#!/usr/bin/env python3
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from Core.coordination.local_coordination_bridge import LocalCoordinationBridge
from Core.coordination.persistent_hive_execution import execute_persistent_hive_capsules
from Core.coordination.worker_presence_sidecar import current_sidecar_worker_registry
from Core.coordination.sqlite_store import ProjectBrainStore


def capsule():
    return {
        "schema": "PB_LOCAL_HIVE_WORK_CAPSULE_V1",
        "status": "READY_FOR_PROVIDER_OR_LOCAL_EXECUTOR",
        "capsule_id": "PB_LOCAL_HIVE_WORK_CAPSULE:TEST",
        "hive_id": "H1",
        "cycle_id": "C1",
        "slot_id": "R1",
        "slot_kind": "REASONING_PROVIDER_NEUTRAL",
        "worker_id": "PB_WORKER:HIVE:H1:R1",
        "session_id": "PB_SESSION:HIVE:C1:R1",
        "process_id": "PB_PROCESS:HIVE:C1:R1:1",
        "work_id": "PB_WORK:FRONTIER_EVALUATE:TEST",
        "temporary_role": "FRONTIER_EVALUATOR",
        "service_function": "FRONTIER_EVALUATION",
        "collision_scopes": ["SCOPE:FRONTIER:TEST"],
        "context_envelope": {
            "schema": "PB_SESSION_CONTEXT_ENVELOPE_V1",
            "bounded": True,
            "authoritative": False,
            "work_id": "PB_WORK:FRONTIER_EVALUATE:TEST",
            "session_id": "PB_SESSION:HIVE:C1:R1",
            "process_id": "PB_PROCESS:HIVE:C1:R1:1",
            "domain_id": "BLUEPRINT_GENESIS_ROOT",
            "context_refs": ["CTX:SOURCE:1"],
            "privacy_locality": "LOCAL_FIRST",
        },
        "completion_criteria": [
            "CLASSIFY_COMPLETION_MATERIAL_DELTA",
            "EMIT_STRUCTURED_FOLLOW_ON_CANDIDATES_OR_EXPLICIT_NO_FOLLOW_ON_DELTA",
        ],
        "checkpoint_requirement": {"required": True, "kind": "TEST"},
        "source_state_ref": "STATE:1",
        "catalog_id": "CAT:1",
        "current_main_ref": "main@" + ("a" * 40),
        "available_providers": ["LOCAL_PROJECT_BRAIN_RUNTIME"],
        "supported_capabilities": ["RETRIEVE"],
        "execution_performed": False,
        "assignment_created": False,
        "claim_created": False,
        "lease_created": False,
        "authority_granted": False,
        "authority_effect": "NONE",
        "control_plane_effect": "COORDINATION_ONLY",
    }


def provider_result():
    answer = json.dumps({
        "schema": "PB_FRONTIER_EVALUATION_RESULT_V1",
        "status": "PASS",
        "work_id": "PB_WORK:FRONTIER_EVALUATE:TEST",
        "frontier_evaluation_complete": True,
        "material_delta": False,
        "follow_on_candidates": [],
        "summary": "No bounded follow-on delta.",
        "provenance_refs": ["CTX:SOURCE:1"],
        "authority_granted": False,
    })
    return {
        "schema": "PB_LOCAL_HIVE_PROVIDER_ACTIVATION_V1",
        "status": "READY_FOR_VALIDATION",
        "execution_result": {
            "schema": "PB_LOCAL_HIVE_EXECUTION_RESULT_V1",
            "status": "READY_FOR_VALIDATION",
            "answer": answer,
        },
        "authority_granted": False,
        "promotion_performed": False,
    }


class PersistentHiveExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "brain.sqlite"
        ProjectBrainStore(self.db).initialize()
        self.sidecar = self.root / "presence.sqlite"
        self.registry = self.root / "providers.json"
        self.registry.write_text(json.dumps({
            "schema": "PB_PROVIDER_CONNECTION_REGISTRY_V1",
            "status": "PASS",
            "providers": [],
            "secret_material_present": False,
            "authority_granted": False,
        }), encoding="utf-8")
        self.results = self.root / "results"
        self.frontier = self.root / "frontier"

    def tearDown(self):
        self.temp.cleanup()

    @patch("Core.coordination.persistent_hive_execution.execute_configured_hive_capsule")
    def test_frontier_capsule_executes_completes_and_emits_durable_lifecycle(self, mocked):
        mocked.return_value = provider_result()
        out = execute_persistent_hive_capsules(
            capsules=[capsule()],
            brain_store_path=self.db,
            worker_presence_store_path=self.sidecar,
            provider_registry_path=self.registry,
            provider_id="LOCAL_PROJECT_BRAIN_RUNTIME",
            repo_root=Path(__file__).resolve().parents[2],
            result_dir=self.results,
            frontier_result_dir=self.frontier,
            subject_id="SUBJECT:TEST",
            max_executions=1,
        )
        self.assertEqual("PASS", out["status"])
        self.assertEqual(1, out["attempted_count"])
        self.assertEqual(1, out["work_intent_count"])
        self.assertEqual(1, out["completed_count"])
        self.assertTrue(out["provider_calls_performed"])
        self.assertTrue(out["durable_work_intents_emitted"])
        self.assertFalse(out["promotion_performed"])
        self.assertFalse(out["authority_granted"])
        registry = current_sidecar_worker_registry(
            self.sidecar,
            now_utc="2000-01-01T00:00:00Z",
        )
        self.assertEqual(["RETRIEVE"], registry["workers"][0]["supported_capabilities"])
        frontier_files = list(self.frontier.glob("*.json"))
        self.assertEqual(1, len(frontier_files))
        parsed = json.loads(frontier_files[0].read_text(encoding="utf-8"))
        self.assertTrue(parsed["frontier_evaluation_complete"])
        snap = LocalCoordinationBridge(str(self.db)).snapshot()["projection"]
        terminal = [
            row for row in snap["terminal_work"]
            if row.get("work_id") == capsule()["work_id"]
            and row.get("session_id") == capsule()["session_id"]
        ]
        self.assertEqual("COMPLETE", terminal[-1]["state"])

    @patch("Core.coordination.persistent_hive_execution.execute_configured_hive_capsule")
    def test_completed_capsule_is_not_executed_twice(self, mocked):
        mocked.return_value = provider_result()
        kwargs = dict(
            capsules=[capsule()],
            brain_store_path=self.db,
            worker_presence_store_path=self.sidecar,
            provider_registry_path=self.registry,
            provider_id="LOCAL_PROJECT_BRAIN_RUNTIME",
            repo_root=Path(__file__).resolve().parents[2],
            result_dir=self.results,
            frontier_result_dir=self.frontier,
            subject_id="SUBJECT:TEST",
            max_executions=1,
        )
        first = execute_persistent_hive_capsules(**kwargs)
        second = execute_persistent_hive_capsules(**kwargs)
        self.assertEqual("PASS", first["status"])
        self.assertEqual("NO_WORK", second["status"])
        self.assertEqual(0, second["attempted_count"])
        self.assertEqual(1, second["skipped_count"])
        self.assertEqual(1, mocked.call_count)

    def test_zero_execution_budget_is_distinct_from_portfolio_exhaustion(self):
        out = execute_persistent_hive_capsules(
            capsules=[capsule()],
            brain_store_path=self.db,
            worker_presence_store_path=self.sidecar,
            provider_registry_path=self.registry,
            provider_id="LOCAL_PROJECT_BRAIN_RUNTIME",
            repo_root=Path(__file__).resolve().parents[2],
            result_dir=self.results,
            frontier_result_dir=self.frontier,
            subject_id="SUBJECT:TEST",
            max_executions=0,
        )
        self.assertEqual("EXECUTION_BUDGET_EXHAUSTED", out["status"])
        self.assertTrue(out["execution_budget_exhausted"])
        self.assertFalse(out["portfolio_exhaustion_proven"])
        self.assertFalse(out["provider_calls_performed"])
        self.assertFalse(out["durable_work_intents_emitted"])


if __name__ == "__main__":
    unittest.main()
