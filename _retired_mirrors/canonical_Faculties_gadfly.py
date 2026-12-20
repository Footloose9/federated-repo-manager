"""Gadfly — challenge and hypothesis testing faculty.

Generates and tests hypotheses against observations. Challenges
assumptions by proposing alternative interpretations and checking
if evidence supports them. No authority to decide — only to challenge.
"""
from dataclasses import dataclass
from typing import Any
import json
from Core.content_store import ContentKey
from Core.semantics import Observation, EvidenceState
from Core.events import Event, EventKind, EventBus


@dataclass(frozen=True, slots=True)
class Hypothesis:
    """A testable hypothesis about an observation."""
    claim: str
    scope: dict
    claim_subject: str
    predicted_state: EvidenceState
    rationale: str


@dataclass(frozen=True, slots=True)
class ChallengeResult:
    """Result of a challenge."""
    hypothesis: Hypothesis
    supported: bool
    evidence: dict  # supporting/opposing refs found
    reason: str
    applicable: bool = True
    content_ref: dict | None = None
    event_id: str | None = None


class Gadfly:
    """Challenge and hypothesis testing faculty."""

    def __init__(self, event_bus: EventBus, librarian=None):
        self._bus = event_bus
        self._librarian = librarian

    def generate_hypothesis(self, obs: Observation,
                            predicted_state: EvidenceState,
                            rationale: str) -> Hypothesis:
        """Generate a hypothesis from an observation."""
        claim = obs.material.get("claim", "")
        scope = obs.material.get("scope", {})
        claim_subject = obs.material.get("claim_subject", "")

        hypothesis = Hypothesis(
            claim=claim,
            scope=scope,
            claim_subject=claim_subject,
            predicted_state=predicted_state,
            rationale=rationale,
        )

        return hypothesis

    def _challenge_result(self, obs, hypothesis, *, content_ref=None, parent=None, unresolved=None):
        material = obs.material if obs is not None else {}
        applicable = False
        supported = False
        evidence = {}
        observed_state = None
        if unresolved is not None:
            reason = unresolved
        elif 'evidence_state' not in material:
            reason = 'Not an evidence observation'
        else:
            actual = [material.get('claim', ''), material.get('scope', {}), material.get('claim_subject', '')]
            expected = [hypothesis.claim, hypothesis.scope, hypothesis.claim_subject]
            if json.dumps(actual, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True, allow_nan=False):
                reason = 'Observation does not match hypothesis claim, scope and subject'
            else:
                try:
                    observed_state = EvidenceState(material['evidence_state'])
                except (ValueError, TypeError):
                    reason = 'Invalid evidence state: ' + str(material['evidence_state'])
                else:
                    applicable = True
                    supported = observed_state == hypothesis.predicted_state
                    evidence = {'supporting': material.get('supporting', []), 'opposing': material.get('opposing', [])}
                    reason = f"Observed state {observed_state.name} {'matches' if supported else 'differs from'} predicted {hypothesis.predicted_state.name}"
        evt = Event(EventKind.CHALLENGED, obs.material_fingerprint if obs is not None else hypothesis.claim_subject or 'unresolved_challenge',
            {'hypothesis': {'claim': hypothesis.claim, 'scope': hypothesis.scope, 'claim_subject': hypothesis.claim_subject,
             'predicted_state': hypothesis.predicted_state.name, 'rationale': hypothesis.rationale},
             'observed_state': observed_state.name if observed_state is not None else None,
             'applicable': applicable, 'supported': supported, 'evidence': evidence, 'reason': reason,
             'content_ref': content_ref}, 'gadfly')
        if parent is not None:
            evt = evt.with_parent(parent)
        self._bus.publish(evt)
        return ChallengeResult(hypothesis, supported, evidence, reason, applicable, content_ref, evt.event_id)

    def challenge(self, obs: Observation, hypothesis: Hypothesis) -> ChallengeResult:
        # Comparison of an asserted polarity, not a verdict on factual truth.
        return self._challenge_result(obs, hypothesis)

    def challenge_recovered(self, fingerprint: str, hypothesis: Hypothesis,
                            content_key: ContentKey | None = None) -> ChallengeResult:
        if self._librarian is None:
            return self._challenge_result(None, hypothesis, unresolved='Librarian not bound')
        entry = self._librarian.recover_by_fingerprint(fingerprint, content_key)
        # Explicit serial producer-consumer relationship; do not infer concurrency.
        events = self._bus.history(kind=EventKind.RECOVERED, subject=fingerprint)
        parent = events[-1].event_id if events else None
        if entry is None:
            return self._challenge_result(None, hypothesis, parent=parent, unresolved='Recovered evidence absent or ambiguous')
        ref = {'sha256': entry.content_key.sha256, 'bytes': entry.content_key.size}
        obs = self._librarian.restore_observation(entry.content_key)
        if obs is None or obs.subject != entry.subject or obs.material_fingerprint != fingerprint:
            return self._challenge_result(None, hypothesis, content_ref=ref, parent=parent, unresolved='Recovered content missing or mismatched')
        return self._challenge_result(obs, hypothesis, content_ref=ref, parent=parent)

    def challenge_alternative(self, obs: Observation,
                              alternative_state: EvidenceState,
                              rationale: str) -> ChallengeResult:
        """Convenience: challenge with an alternative state."""
        hypothesis = self.generate_hypothesis(obs, alternative_state, rationale)
        return self.challenge(obs, hypothesis)


def create_gadfly(event_bus: EventBus, librarian=None) -> Gadfly:
    """Factory for creating a Gadfly instance."""
    return Gadfly(event_bus, librarian)


__all__ = [
    "Hypothesis",
    "ChallengeResult",
    "Gadfly",
    "create_gadfly",
]
