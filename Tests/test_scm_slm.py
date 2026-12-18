"""Tests for SCM/SLM faculty."""

import unittest
from Core.semantics import (Observation, evidence_observation, EvidenceReference,
                           EvidenceState, ContentKey)
from Faculties.scm_slm import (Contradiction, detect_contradiction,
                               LearningStep, learn_from_transition,
                               Resolution, resolve)


class TestContradictionDetection(unittest.TestCase):
    """Tests for contradiction detection."""

    def setUp(self):
        self.claim_obs = Observation("claim:test", {"value": "test claim"})
        self.scope = {"domain": "test", "version": 1}

        # Create valid content keys for evidence references
        self.content_key = ContentKey('a' * 64, 12)

    def _make_evidence_ref(self, locator: str):
        return EvidenceReference(locator, self.content_key)

    def _make_evidence_obs(self, state: EvidenceState, supporting=(), opposing=()):
        return evidence_observation(self.claim_obs, self.scope,
                                    supporting=supporting, opposing=opposing)

    def test_no_contradiction_same_state(self):
        """Same evidence state should not be a contradiction."""
        obs1 = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        obs2 = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref2")])
        result = detect_contradiction(obs1, obs2)
        self.assertIsNone(result)

    def test_contradiction_support_vs_opposition(self):
        """SUPPORT_ONLY vs OPPOSITION_ONLY is a contradiction."""
        obs1 = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        obs2 = self._make_evidence_obs(EvidenceState.OPPOSITION_ONLY,
                                        opposing=[self._make_evidence_ref("ref2")])
        result = detect_contradiction(obs1, obs2)
        self.assertIsNotNone(result)
        self.assertIsInstance(result, Contradiction)
        self.assertEqual(result.first_state, EvidenceState.SUPPORT_ONLY)
        self.assertEqual(result.second_state, EvidenceState.OPPOSITION_ONLY)
        self.assertTrue(result.is_material)

    def test_contradiction_support_vs_conflict(self):
        """SUPPORT_ONLY vs CONFLICT is a contradiction."""
        obs1 = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        obs2 = self._make_evidence_obs(EvidenceState.CONFLICT,
                                        supporting=[self._make_evidence_ref("ref1")],
                                        opposing=[self._make_evidence_ref("ref2")])
        result = detect_contradiction(obs1, obs2)
        self.assertIsNotNone(result)
        self.assertTrue(result.is_material)

    def test_no_contradiction_with_unknown(self):
        """UNKNOWN is compatible with everything."""
        obs1 = self._make_evidence_obs(EvidenceState.UNKNOWN)
        obs2 = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        result = detect_contradiction(obs1, obs2)
        self.assertIsNone(result)

    def test_different_claim_no_contradiction(self):
        """Different claims should not produce contradiction."""
        claim2 = Observation("claim:other", {"value": "other claim"})
        obs1 = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        obs2 = evidence_observation(claim2, self.scope,
                                    supporting=[self._make_evidence_ref("ref2")])
        result = detect_contradiction(obs1, obs2)
        self.assertIsNone(result)

    def test_different_scope_no_contradiction(self):
        """Different scopes should not produce contradiction."""
        scope2 = {"domain": "test", "version": 2}
        obs1 = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        obs2 = evidence_observation(self.claim_obs, scope2,
                                    supporting=[self._make_evidence_ref("ref2")])
        result = detect_contradiction(obs1, obs2)
        self.assertIsNone(result)

    def test_non_evidence_observation_no_contradiction(self):
        """Non-evidence observations should not produce contradiction."""
        obs1 = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        obs2 = Observation("other", {"type": "interpretation"})
        result = detect_contradiction(obs1, obs2)
        self.assertIsNone(result)


class TestLearningSteps(unittest.TestCase):
    """Tests for learning from evidence state transitions."""

    def setUp(self):
        self.claim_obs = Observation("claim:test", {"value": "test claim"})
        self.scope = {"domain": "test", "version": 1}
        self.content_key = ContentKey('a' * 64, 12)

    def _make_evidence_ref(self, locator: str):
        return EvidenceReference(locator, self.content_key)

    def _make_evidence_obs(self, state: EvidenceState, supporting=(), opposing=()):
        return evidence_observation(self.claim_obs, self.scope,
                                    supporting=supporting, opposing=opposing)

    def test_baseline_learning(self):
        """First observation creates baseline learning step."""
        obs = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                       supporting=[self._make_evidence_ref("ref1")])
        step = learn_from_transition(None, obs)
        self.assertIsNotNone(step)
        self.assertEqual(step.transition_type, "baseline")
        self.assertEqual(step.previous_state, EvidenceState.UNKNOWN)
        self.assertEqual(step.current_state, EvidenceState.SUPPORT_ONLY)
        self.assertIsNone(step.contradiction)

    def test_escalation_learning(self):
        """Escalation from SUPPORT_ONLY to CONFLICT."""
        prev = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        curr = self._make_evidence_obs(EvidenceState.CONFLICT,
                                        supporting=[self._make_evidence_ref("ref1")],
                                        opposing=[self._make_evidence_ref("ref2")])
        step = learn_from_transition(prev, curr)
        self.assertIsNotNone(step)
        self.assertEqual(step.transition_type, "escalation")
        self.assertTrue(step.is_escalation)
        self.assertFalse(step.is_de_escalation)

    def test_de_escalation_learning(self):
        """De-escalation from CONFLICT to SUPPORT_ONLY."""
        prev = self._make_evidence_obs(EvidenceState.CONFLICT,
                                        supporting=[self._make_evidence_ref("ref1")],
                                        opposing=[self._make_evidence_ref("ref2")])
        curr = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        step = learn_from_transition(prev, curr)
        self.assertIsNotNone(step)
        self.assertEqual(step.transition_type, "de-escalation")
        self.assertTrue(step.is_de_escalation)
        self.assertFalse(step.is_escalation)

    def test_contradiction_learning(self):
        """Transition from SUPPORT_ONLY to OPPOSITION_ONLY is a contradiction."""
        prev = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        curr = self._make_evidence_obs(EvidenceState.OPPOSITION_ONLY,
                                        opposing=[self._make_evidence_ref("ref2")])
        step = learn_from_transition(prev, curr)
        self.assertIsNotNone(step)
        self.assertEqual(step.transition_type, "contradiction")
        self.assertIsNotNone(step.contradiction)
        self.assertTrue(step.contradiction.is_material)

    def test_confirmation_learning(self):
        """Same state with different refs is confirmation."""
        prev = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        curr = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref2")])
        step = learn_from_transition(prev, curr)
        self.assertIsNotNone(step)
        self.assertEqual(step.transition_type, "confirmation")
        self.assertIsNone(step.contradiction)

    def test_non_evidence_returns_none(self):
        """Non-evidence observations return None."""
        obs = Observation("other", {"type": "interpretation"})
        step = learn_from_transition(None, obs)
        self.assertIsNone(step)


class TestResolution(unittest.TestCase):
    """Tests for contradiction resolution."""

    def setUp(self):
        self.claim_obs = Observation("claim:test", {"value": "test claim"})
        self.scope = {"domain": "test", "version": 1}
        self.content_key = ContentKey('a' * 64, 12)

    def _make_evidence_ref(self, locator: str):
        return EvidenceReference(locator, self.content_key)

    def _make_evidence_obs(self, state: EvidenceState, supporting=(), opposing=()):
        return evidence_observation(self.claim_obs, self.scope,
                                    supporting=supporting, opposing=opposing)

    def _make_contradiction(self):
        obs1 = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        obs2 = self._make_evidence_obs(EvidenceState.OPPOSITION_ONLY,
                                        opposing=[self._make_evidence_ref("ref2")])
        return detect_contradiction(obs1, obs2)

    def test_resolve_mark_unresolved(self):
        """Default strategy marks as unresolved conflict."""
        contradiction = self._make_contradiction()
        resolution = resolve(contradiction)
        self.assertEqual(resolution.strategy, "mark_unresolved")
        self.assertEqual(resolution.resolved_state, EvidenceState.CONFLICT)
        self.assertFalse(resolution.is_definitive)

    def test_resolve_prefer_latest_first(self):
        """Prefer latest when first is latest."""
        contradiction = self._make_contradiction()
        resolution = resolve(contradiction, "prefer_latest", latest_first=True)
        self.assertEqual(resolution.strategy, "prefer_latest")
        self.assertEqual(resolution.resolved_state, EvidenceState.SUPPORT_ONLY)

    def test_resolve_prefer_latest_second(self):
        """Prefer latest when second is latest."""
        contradiction = self._make_contradiction()
        resolution = resolve(contradiction, "prefer_latest", latest_first=False)
        self.assertEqual(resolution.resolved_state, EvidenceState.OPPOSITION_ONLY)

    def test_resolve_prefer_stronger(self):
        """Prefer stronger evidence state."""
        # CONFLICT is stronger than SUPPORT_ONLY
        obs1 = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        obs2 = self._make_evidence_obs(EvidenceState.CONFLICT,
                                        supporting=[self._make_evidence_ref("ref1")],
                                        opposing=[self._make_evidence_ref("ref2")])
        contradiction = detect_contradiction(obs1, obs2)
        self.assertIsNotNone(contradiction)

        resolution = resolve(contradiction, "prefer_stronger")
        self.assertEqual(resolution.resolved_state, EvidenceState.CONFLICT)
        self.assertTrue(resolution.is_definitive)

    def test_resolve_require_human(self):
        """Require human marks as UNKNOWN."""
        contradiction = self._make_contradiction()
        resolution = resolve(contradiction, "require_human")
        self.assertEqual(resolution.resolved_state, EvidenceState.UNKNOWN)
        self.assertFalse(resolution.is_definitive)

    def test_resolve_learning_step(self):
        """Resolve contradiction from learning step."""
        prev = self._make_evidence_obs(EvidenceState.SUPPORT_ONLY,
                                        supporting=[self._make_evidence_ref("ref1")])
        curr = self._make_evidence_obs(EvidenceState.OPPOSITION_ONLY,
                                        opposing=[self._make_evidence_ref("ref2")])
        step = learn_from_transition(prev, curr)
        self.assertIsNotNone(step)
        self.assertIsNotNone(step.contradiction)

        resolution = resolve(step.contradiction, "mark_unresolved")
        self.assertEqual(resolution.resolved_state, EvidenceState.CONFLICT)


if __name__ == "__main__":
    unittest.main()