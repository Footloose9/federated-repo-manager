from __future__ import annotations

import unittest
from pathlib import Path

from root_global_r011_delegation_result_convergence import run_r011_convergence


WORK = Path(__file__).parent
PACKET = WORK / "ROOT_SOVEREIGN_MESH_COCKPIT_STATE_PACKET_R011.json"
LINEAGE = WORK / "ROOT_SOVEREIGN_MESH_INTEGRATION_REGRESSION_R014.json"
RECEIPT = Path(r"C:\Users\iamhu\Documents\ChatGPT\Hyperfabric Evolution\ROOT_PROJECT_CHECKPOINT_R001_HF_R010_LANE_B_20261029-001.json")
RECEIPT_SHA256 = "B65C19CD51068F682BCC8E33A5F16D5062B7682ED1C27C92A4375D955B2D0A65"
THREAD_ID = "01a17b92-a723-7512-b0a2-f3317226a7f2"
SOURCE_GENERATION = "R029-R030AD lineage -> R030T/R009 paper qualification -> R010 isolated paper runner R003 candidate"


class RootGlobalR011DelegationResultConvergenceTests(unittest.TestCase):
    def test_existing_root_lifecycle_consumes_external_receipt_and_recovers(self):
        dispatch = {
            "thread_id": THREAD_ID,
            "tool_result_thread_id": THREAD_ID,
            "transport": "mcp__codex_app__send_message_to_thread",
            "tool_result_status": "OBSERVED_SUCCESS",
            "expected_worker_id": f"CODEX_THREAD:{THREAD_ID}",
        }
        result = run_r011_convergence(
            PACKET,
            LINEAGE,
            RECEIPT,
            expected_receipt_sha256=RECEIPT_SHA256,
            dispatch=dispatch,
            expected_assignment_id="R010-LANE-B-HF-001",
            expected_source_generation=SOURCE_GENERATION,
        )
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["root_lifecycle"]["status"], "PASS")
        self.assertEqual(result["external_result"]["result_classification"], "ACCEPTED_PAPER_ONLY")
        self.assertTrue(result["completion_reconciliation"]["replacement_worker_recovery"] == "PASS_COLD_REHYDRATION")
        self.assertFalse(result["resource_effects"]["claims_created"])
        self.assertFalse(result["resource_effects"]["leases_created"])
        self.assertEqual(result["semantic_projection"]["human_projection"], result["semantic_projection"]["brain_projection"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
