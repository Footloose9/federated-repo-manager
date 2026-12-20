from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import root_causal_pb_epoch_full_loop_r001 as pb_loop


WORK = Path(__file__).resolve().parent
R030 = WORK / "ROOT_PROJECT_CHECKPOINT_GLOBAL_SOVEREIGN_CONVERGENCE_R030_PB_CURRENTNESS_RECOVERY_R001_20261029.json"
WORKER = Path(r"C:\Users\iamhu\Documents\ChatGPT\Project Brain — Constituent Engineering\ROOT_PROJECT_CHECKPOINT_R001_PB_EPOCH024_CURRENTNESS_CAUSAL_DIAGNOSTIC_20261030_0015.md")


class PBEpochFullLoopTests(unittest.TestCase):
    def test_real_pb_trace_preserves_remaining_gaps_and_selector_refusal(self):
        receipt = pb_loop.run(R030, WORKER)
        self.assertEqual(receipt["status"], "PASS_WITH_PROTECTED_CURRENTNESS_BLOCKER")
        self.assertEqual(receipt["flow"]["trace_gap"]["before_gap_count"], 4)
        self.assertEqual(receipt["flow"]["trace_gap"]["after_gap_count"], 3)
        self.assertEqual(receipt["flow"]["analysis"]["work_graph"]["status"], "PASS")
        self.assertEqual(receipt["flow"]["analysis"]["incremental"]["status"], "DELTA_READY")
        self.assertEqual(receipt["flow"]["analysis"]["certificate"]["status"], "BLOCKED")
        self.assertEqual(receipt["root_work_lifecycle"]["selection"]["status"], "BLOCKED")
        self.assertEqual(receipt["root_work_lifecycle"]["selection_refusal"], "PROTECTED_EFFECT_OR_QUALIFICATION_GATE")
        self.assertIsNone(receipt["root_work_lifecycle"]["selected_candidate_id"])
        self.assertFalse(receipt["authority_boundary"]["pb_runtime_mutated"])

    def test_cold_replay_is_stable(self):
        with tempfile.TemporaryDirectory() as td:
            one = Path(td) / "one.json"
            two = Path(td) / "two.json"
            script = WORK / "root_causal_pb_epoch_full_loop_r001.py"
            args = [sys.executable, str(script), "--r030", str(R030), "--worker", str(WORKER)]
            subprocess.run(args + ["--output", str(one)], check=True, capture_output=True, text=True)
            subprocess.run(args + ["--output", str(two)], check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(one.read_text()), json.loads(two.read_text()))


if __name__ == "__main__":
    unittest.main()
