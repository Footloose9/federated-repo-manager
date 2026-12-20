"""Independent acceptance tests for the additive R004 M056 propagation slice."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from root_global_portfolio_r004_m056_propagation import (
    IMMUTABLE_ROOT,
    R006_PATH,
    R006_SHA256,
    cold_process_receipt,
    run_projection,
    sha256_file,
)


class GlobalPortfolioR004PropagationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r006_before = sha256_file(R006_PATH)
        cls.source_before = {
            str(path): sha256_file(path)
            for path in (
                IMMUTABLE_ROOT / "src" / "core" / "roadmap_evolution.py",
                IMMUTABLE_ROOT / "src" / "core" / "roadmap_evolution_automation.py",
                IMMUTABLE_ROOT / "src" / "product" / "public_roadmap_projection.py",
            )
        }
        cls.result = run_projection()

    def test_r006_source_is_verified_and_root_gate_is_preserved(self):
        self.assertEqual(self.result["status"], "PASS")
        self.assertEqual(self.result["source_receipts"]["r006_checkpoint"]["sha256"], R006_SHA256)
        self.assertEqual(self.result["root_observation_gate"]["control_plane_effect"], "READ_ONLY")
        self.assertEqual(self.result["root_observation_gate"]["authority_effect"], "NONE")
        self.assertEqual(
            self.result["root_observation_gate"]["cryptographic_root_native_currentness"],
            "NOT_ESTABLISHED",
        )

    def test_existing_roadmap_automation_consumes_evidence_without_authority(self):
        evolution = self.result["evolution"]
        self.assertEqual(evolution["status"], "PASS")
        self.assertFalse(evolution["ready_work_created"])
        self.assertFalse(evolution["task_created"])
        self.assertFalse(evolution["grant_created"])
        self.assertFalse(evolution["worker_created"])
        self.assertFalse(evolution["implementation_authority"])
        self.assertEqual(evolution["authority_effect"], "NONE")

    def test_duplicate_replay_is_idempotent_and_drift_invalidates_derived_claim(self):
        duplicate = self.result["duplicate_replay"]
        drift = self.result["controlled_drift"]
        self.assertEqual(duplicate["status"], "PASS")
        self.assertFalse(duplicate["roadmap_change_event"]["changed"])
        self.assertEqual(len(duplicate["ledger"]["entries"]), 1)
        self.assertEqual(drift["status"], "PASS")
        self.assertTrue(drift["roadmap_change_event"]["changed"])
        self.assertEqual(drift["capability_graph"]["nodes"][0]["state"], "REGRESSED")

    def test_two_product_projections_remain_incomplete(self):
        self.assertEqual(len(self.result["products"]), 2)
        for product in self.result["products"]:
            self.assertEqual(product["product_milestone_status"], "INCOMPLETE")
            self.assertEqual(product["shared_capability_status"], "AVAILABLE_FOR_INTEGRATION")
            self.assertTrue(product["missing_requirements"])
            self.assertFalse(product["deployment_authority_granted"])
            self.assertTrue(product["projection_only"])

    def test_huds_share_digest_and_resource_effects_are_zero(self):
        self.assertEqual(
            self.result["human_hud"]["semantic_facts_digest"],
            self.result["brain_hud"]["semantic_facts_digest"],
        )
        effects = self.result["resource_effects"]
        self.assertFalse(any(effects.values()))
        self.assertFalse(self.result["portfolio_projection"]["cross_project_authority_inheritance"])
        self.assertFalse(self.result["portfolio_projection"]["cross_project_truth_inheritance"])

    def test_cold_process_reproduces_semantic_digest(self):
        cold = cold_process_receipt()
        self.assertEqual(cold["status"], "PASS")
        self.assertEqual(cold["semantic_facts_digest"], self.result["semantic_facts_digest"])
        self.assertTrue(cold["same_digest"])
        self.assertFalse(cold["protected_store_mutation"])

    def test_incremental_rollback_guard_preserves_inputs(self):
        self.assertEqual(sha256_file(R006_PATH), self.r006_before)
        for path, expected in self.source_before.items():
            self.assertEqual(sha256_file(Path(path)), expected)
        self.assertFalse(self.result["rollback"]["source_mutation"])
        self.assertFalse(self.result["rollback"]["protected_state_mutated"])


if __name__ == "__main__":
    unittest.main()
