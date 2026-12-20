#!/usr/bin/env python3
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from root_contract_aware_causal_reconciliation_r001 import (
    FAIL_CLOSED,
    PASS,
    reconcile_selector,
)


class ContractAwareReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = self.root / "store.sqlite"
        self.store.write_bytes(b"synthetic-store")
        self.claims = self.root / "claims.json"
        self.scheduler = self.root / "scheduler.json"
        self.manifest = self.root / "manifest.json"
        self._write_claims([])
        self._write_scheduler([{"frontier_id": "frontier-a"}, {"frontier_id": "frontier-b"}])
        self._write_manifest()

    def tearDown(self):
        self.tmp.cleanup()

    def _sha(self, p):
        import hashlib
        return hashlib.sha256(p.read_bytes()).hexdigest()

    def _write_claims(self, tasks):
        self.claims.write_text(json.dumps({"schema": "HF_TASK_CLAIM_STATE_V1", "state_version": 0, "tasks": tasks}, sort_keys=True), encoding="utf-8")

    def _write_scheduler(self, rows):
        self.scheduler.write_text(json.dumps(rows, sort_keys=True), encoding="utf-8")

    def _write_manifest(self, **extra):
        m = {
            "schema": "PB_RUNTIME_EPOCH_MANIFEST_V1",
            "runtime_epoch_id": "PB_RUNTIME_EPOCH:TEST:1",
            "canonical_main_ref": "main@test",
            "scope": {"actor_id": "ACTOR:TEST", "subject_id": "SUBJECT:TEST", "domains": ["TEST"]},
            "authority_binding": {"capability": "RETRIEVE", "grant_refs": ["GRANT:TEST"], "authority_state_ref": "AUTH:TEST"},
            "brain_store": {"path": str(self.store), "sha256": self._sha(self.store)},
            "claim_state": {"path": str(self.claims), "sha256": self._sha(self.claims), "schema": "HF_TASK_CLAIM_STATE_V1", "state_version": 0},
            "scheduler_binding": {"binding_class": "CURRENT_OBSERVATION", "path": str(self.scheduler), "sha256": self._sha(self.scheduler), "source_version_ref": "SCHED:TEST"},
        }
        m.update(extra)
        self.manifest.write_text(json.dumps(m, sort_keys=True), encoding="utf-8")

    def test_nested_binding_and_two_results_are_source_derived(self):
        out = reconcile_selector(self.manifest)
        self.assertTrue(out["status"].startswith("PASS"))
        self.assertEqual(2, out["bound_sources"]["scheduler_binding"]["result_count"])
        self.assertFalse(out["selector"]["top_level_scheduler_ref_present"])
        self.assertEqual("UNKNOWN_PENDING_SOURCE_EVIDENCE", out["classifications"]["selector_to_scheduler"])

    def test_empty_claims_are_not_a_missing_claim_contract(self):
        out = reconcile_selector(self.manifest)
        self.assertEqual("OPTIONAL_OR_NOT_APPLICABLE", out["classifications"]["claims_to_scheduler"])
        self.assertEqual("OPTIONAL_OR_NOT_APPLICABLE", out["classifications"]["current_source_to_pr122"])

    def test_nonempty_claims_require_matching_scheduler_ids(self):
        self._write_claims([{"task_id": "task-a", "state": "CLAIMED"}])
        self._write_scheduler([{"frontier_id": "frontier-a", "task_id": "task-a"}])
        self._write_manifest()
        out = reconcile_selector(self.manifest)
        self.assertEqual("PRESENT_AND_CONSISTENT", out["classifications"]["claims_to_scheduler"])
        self._write_scheduler([{"frontier_id": "frontier-a", "task_id": "task-other"}])
        self._write_manifest()
        self.assertEqual(FAIL_CLOSED, reconcile_selector(self.manifest)["status"])

    def test_claim_hash_tamper_fails_closed(self):
        self.claims.write_text(self.claims.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.assertEqual(FAIL_CLOSED, reconcile_selector(self.manifest)["status"])

    def test_scheduler_hash_and_binding_tamper_fail_closed(self):
        self.scheduler.write_text("[]", encoding="utf-8")
        self.assertEqual(FAIL_CLOSED, reconcile_selector(self.manifest)["status"])
        self._write_scheduler([{"frontier_id": "frontier-a"}, {"frontier_id": "frontier-b"}])
        self._write_manifest(scheduler_binding={"binding_class": "GENESIS_EMPTY_SURFACE", "path": str(self.scheduler), "sha256": self._sha(self.scheduler), "source_version_ref": "SCHED:TEST"})
        self.assertEqual(FAIL_CLOSED, reconcile_selector(self.manifest)["status"])

    def test_expected_generation_and_namespace_are_fail_closed(self):
        out = reconcile_selector(self.manifest, expected_generation="generation-1", expected_namespace="PB")
        self.assertEqual(FAIL_CLOSED, out["status"])

    def test_wrong_selector_target_is_rejected(self):
        out = reconcile_selector(self.manifest, expected_runtime_epoch_id="PB_RUNTIME_EPOCH:OTHER")
        self.assertEqual(FAIL_CLOSED, out["status"])

    def test_duplicate_frontier_and_malformed_claims_are_rejected(self):
        self._write_scheduler([{"frontier_id": "same"}, {"frontier_id": "same"}])
        self._write_manifest()
        self.assertEqual(FAIL_CLOSED, reconcile_selector(self.manifest)["status"])
        self._write_scheduler([{"frontier_id": "frontier-a"}, {"frontier_id": "frontier-b"}])
        self._write_claims({"not": "a-list"})
        self._write_manifest()
        self.assertEqual(FAIL_CLOSED, reconcile_selector(self.manifest)["status"])

    def test_repeat_and_cold_process_are_deterministic(self):
        first = reconcile_selector(self.manifest)
        second = reconcile_selector(self.manifest)
        self.assertEqual(first, second)
        completed = subprocess.run([sys.executable, str(Path(__file__).with_name("root_contract_aware_causal_reconciliation_r001.py")), "--manifest", str(self.manifest)], capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode)
        cold = json.loads(completed.stdout)
        self.assertEqual(first["causal_graph"]["graph_ref"], cold["causal_graph"]["graph_ref"])


if __name__ == "__main__":
    unittest.main()
