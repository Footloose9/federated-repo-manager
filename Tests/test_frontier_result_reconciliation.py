#!/usr/bin/env python3
from pathlib import Path
import tempfile
import unittest

from Core.coordination.frontier_result_reconciliation import (
    reconcile_missing_frontier_results,
)

MAIN = "main@test"
EVAL = "PB_WORK:FRONTIER_EVALUATE:TEST"
SOURCE = "PB_WORK:PB:SOURCE"
DOWNSTREAM = "PB_WORK:REPLENISHED:FOLLOW_ON"

def replenishment():
    return {
        "schema": "PB_COMPLETION_REPLENISHMENT_DRIVER_V1",
        "status": "AWAITING_FRONTIER_RESULT",
        "awaiting_frontier_results": [{
            "work_id": EVAL,
            "source_completion_work_id": SOURCE,
            "reason": "STRUCTURED_FRONTIER_EVALUATION_RESULT_REQUIRED",
        }],
    }

def events(*, downstream=True, related=True, main_ref=MAIN):
    rows = [
        {
            "schema":"PB_SESSION_COORDINATION_EVENT_V1",
            "event_id":"E:EVAL",
            "event_type":"WORK_COMPLETE",
            "work_id":EVAL,
            "observed_main_ref":main_ref,
            "authority_effect":"NONE",
        },
    ]
    if downstream:
        rows.append({
            "schema":"PB_SESSION_COORDINATION_EVENT_V1",
            "event_id":"E:DOWNSTREAM",
            "event_type":"WORK_BLOCKED",
            "work_id":DOWNSTREAM,
            "observed_main_ref":main_ref,
            "authority_effect":"NONE",
            "related_refs":[SOURCE] if related else [],
        })
    return rows
class FrontierResultReconciliationTests(unittest.TestCase):
    def test_reconciles_only_when_terminal_downstream_is_proven(self):
        with tempfile.TemporaryDirectory() as td:
            out = reconcile_missing_frontier_results(
                replenishment_state=replenishment(),
                events=events(),
                current_main_ref=MAIN,
                frontier_result_dir=Path(td),
            )
            self.assertEqual("RECONCILED", out["status"])
            self.assertEqual(1, out["result_files_written"])
            path = Path(out["written"][0]["result_path"])
            self.assertTrue(path.is_file())
            import json
            value=json.loads(path.read_text())
            self.assertFalse(value["material_delta"])
            self.assertEqual([], value["follow_on_candidates"])
            self.assertEqual(
                "CURRENT_STATE_ALREADY_APPLIED_FOLLOW_ON",
                value["reconciliation_class"],
            )
            self.assertFalse(value["historical_evaluation_result_reconstructed"])
            self.assertEqual("BLOCKED", value["downstream_terminal_state"])

    def test_missing_downstream_fails_safe_without_file(self):
        with tempfile.TemporaryDirectory() as td:
            out = reconcile_missing_frontier_results(
                replenishment_state=replenishment(),
                events=events(downstream=False),
                current_main_ref=MAIN,
                frontier_result_dir=Path(td),
            )
            self.assertEqual("NO_SAFE_RECONCILIATION", out["status"])
            self.assertEqual(0, out["result_files_written"])
            self.assertEqual(
                "TERMINAL_DOWNSTREAM_FOLLOW_ON_NOT_PROVEN",
                out["unresolved"][0]["reason"],
            )
    def test_unrelated_terminal_work_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            out = reconcile_missing_frontier_results(
                replenishment_state=replenishment(),
                events=events(related=False),
                current_main_ref=MAIN,
                frontier_result_dir=Path(td),
            )
            self.assertEqual("NO_SAFE_RECONCILIATION", out["status"])
            self.assertEqual(0, out["result_files_written"])

    def test_stale_main_evidence_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            out = reconcile_missing_frontier_results(
                replenishment_state=replenishment(),
                events=events(main_ref="main@old"),
                current_main_ref=MAIN,
                frontier_result_dir=Path(td),
            )
            self.assertEqual("NO_SAFE_RECONCILIATION", out["status"])
            self.assertEqual(
                "EVALUATOR_COMPLETION_NOT_FOUND",
                out["unresolved"][0]["reason"],
            )

    def test_existing_result_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            target=root/(EVAL.replace(":","_")+".json")
            target.write_text('{"sentinel":true}\n',encoding="utf-8")
            before=target.read_bytes()
            out = reconcile_missing_frontier_results(
                replenishment_state=replenishment(),
                events=events(),
                current_main_ref=MAIN,
                frontier_result_dir=root,
            )
            self.assertEqual("ALREADY_PRESENT", out["status"])
            self.assertEqual(before,target.read_bytes())
    def test_complete_downstream_is_also_terminal_proof(self):
        rows=events()
        rows[-1]["event_type"]="WORK_COMPLETE"
        with tempfile.TemporaryDirectory() as td:
            out = reconcile_missing_frontier_results(
                replenishment_state=replenishment(),
                events=rows,
                current_main_ref=MAIN,
                frontier_result_dir=Path(td),
            )
            self.assertEqual("RECONCILED",out["status"])
            self.assertEqual("COMPLETE",out["written"][0]["downstream_terminal_state"])

    def test_no_awaiting_frontier_is_no_action(self):
        with tempfile.TemporaryDirectory() as td:
            out = reconcile_missing_frontier_results(
                replenishment_state={
                    "schema":"PB_COMPLETION_REPLENISHMENT_DRIVER_V1",
                    "status":"NO_DELTA",
                    "awaiting_frontier_results":[],
                },
                events=events(),
                current_main_ref=MAIN,
                frontier_result_dir=Path(td),
            )
            self.assertEqual("NO_ACTION",out["status"])
            self.assertFalse(out["portfolio_exhaustion_proven"])
            self.assertFalse(out["work_invented"])

if __name__=="__main__":
    unittest.main()
