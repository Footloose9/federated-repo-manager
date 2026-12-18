"""Tests for Gadfly faculty."""
import unittest
from Core.semantics import Observation, EvidenceState
from Core.events import Event, EventKind, EventBus
from Faculties.gadfly import Gadfly, Hypothesis, ChallengeResult, create_gadfly


class TestGadfly(unittest.TestCase):
    """Gadfly contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.gadfly = create_gadfly(self.bus)

    def _make_observation(self, subject: str, material: dict | None = None) -> Observation:
        if material is None:
            material = {"claim": "test_claim", "scope": {}, "claim_subject": "test",
                        "supporting": [], "opposing": [], "evidence_state": "support_only"}
        return Observation(subject, material)

    def test_generate_hypothesis(self):
        obs = self._make_observation("test", {"claim": "claim1", "evidence_state": "support_only"})
        hypothesis = self.gadfly.generate_hypothesis(obs, EvidenceState.OPPOSITION_ONLY, "rationale")

        self.assertIsInstance(hypothesis, Hypothesis)
        self.assertEqual(hypothesis.claim, "claim1")
        self.assertEqual(hypothesis.predicted_state, EvidenceState.OPPOSITION_ONLY)
        self.assertEqual(hypothesis.rationale, "rationale")

    def test_challenge_supported(self):
        obs = self._make_observation("test", {"claim": "claim1", "evidence_state": "support_only"})
        hypothesis = self.gadfly.generate_hypothesis(obs, EvidenceState.SUPPORT_ONLY, "rationale")

        result = self.gadfly.challenge(obs, hypothesis)

        self.assertTrue(result.supported)
        self.assertEqual(result.reason, "Observed state SUPPORT_ONLY matches predicted SUPPORT_ONLY")

        # Check event
        events = self.bus.history(kind=EventKind.CHALLENGED)
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0].payload["supported"])

    def test_challenge_not_supported(self):
        obs = self._make_observation("test", {"claim": "claim1", "evidence_state": "support_only"})
        hypothesis = self.gadfly.generate_hypothesis(obs, EvidenceState.OPPOSITION_ONLY, "rationale")

        result = self.gadfly.challenge(obs, hypothesis)

        self.assertFalse(result.supported)
        self.assertIn("differs from", result.reason)

        # Check event
        events = self.bus.history(kind=EventKind.CHALLENGED)
        self.assertFalse(events[0].payload["supported"])

    def test_challenge_non_evidence_observation(self):
        obs = self._make_observation("test", {"claim": "claim1"})  # No evidence_state
        hypothesis = self.gadfly.generate_hypothesis(obs, EvidenceState.SUPPORT_ONLY, "rationale")

        result = self.gadfly.challenge(obs, hypothesis)

        self.assertFalse(result.supported)
        self.assertEqual(result.reason, "Not an evidence observation")

    def test_challenge_alternative(self):
        obs = self._make_observation("test", {"claim": "claim1", "evidence_state": "support_only"})

        result = self.gadfly.challenge_alternative(obs, EvidenceState.SUPPORT_ONLY, "test rationale")

        self.assertTrue(result.supported)
        self.assertEqual(result.hypothesis.rationale, "test rationale")

    def test_challenge_evidence_included(self):
        obs = self._make_observation("test", {
            "claim": "claim1",
            "evidence_state": "support_only",
            "supporting": ["ref1", "ref2"],
            "opposing": ["ref3"]
        })
        hypothesis = self.gadfly.generate_hypothesis(obs, EvidenceState.SUPPORT_ONLY, "rationale")

        result = self.gadfly.challenge(obs, hypothesis)

        self.assertEqual(result.evidence["supporting"], ["ref1", "ref2"])
        self.assertEqual(result.evidence["opposing"], ["ref3"])


if __name__ == "__main__":
    unittest.main()
