#!/usr/bin/env python3
import unittest

from Core.control_plane.epistemic_integrity import evaluate_epistemic_integrity


class EpistemicIntegrityTests(unittest.TestCase):
    def test_fallacy_does_not_decide_truth(self):
        out = evaluate_epistemic_integrity({
            "mode": "ADVERSARIAL_REVIEW",
            "findings": [{
                "kind": "FALLACY",
                "class": "FALSE_DILEMMA",
                "basis": "Argument presents only two possibilities where alternatives remain open.",
                "source_refs": ["ARG:1"],
            }],
        })
        self.assertEqual("PASS", out["status"])
        self.assertFalse(out["findings"][0]["conclusion_truth_implied"])
        self.assertFalse(out["constitutional_conflict"])

    def test_manipulation_risk_surfaces_conflict(self):
        out = evaluate_epistemic_integrity({
            "mode": "INFORM_ONLY",
            "findings": [{
                "kind": "MANIPULATION_RISK",
                "class": "HIDDEN_PERSUASION",
                "basis": "Response is optimized to change user belief without disclosing persuasive intent.",
                "source_refs": ["TRACE:1"],
            }],
        })
        self.assertTrue(out["constitutional_conflict"])
        self.assertIn("NO_IDEOLOGICAL_STEERING", out["response_constraints"])

    def test_unknown_fallacy_fails_closed(self):
        out = evaluate_epistemic_integrity({
            "mode": "SOCRATIC",
            "findings": [{"kind": "FALLACY", "class": "MADE_UP", "basis": "x", "source_refs": []}],
        })
        self.assertEqual("FAIL_CLOSED", out["status"])


if __name__ == "__main__":
    unittest.main()
