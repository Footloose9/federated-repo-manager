"""Contradiction detection between evidence observations.

Two evidence observations contradict when they refer to the same claim
and scope but their evidence states are logically incompatible.
"""

from dataclasses import dataclass
from typing import Optional
from Core.semantics import EvidenceState, Observation


@dataclass(frozen=True, slots=True)
class Contradiction:
    """A detected contradiction between two evidence observations."""
    claim_fingerprint: str
    scope: dict
    first: Observation
    second: Observation
    first_state: EvidenceState
    second_state: EvidenceState

    @property
    def is_material(self) -> bool:
        """True if the contradiction involves non-UNKNOWN states."""
        return (self.first_state is not EvidenceState.UNKNOWN
                and self.second_state is not EvidenceState.UNKNOWN)

    @property
    def claim_subject(self) -> str:
        """The human-readable claim subject (from first observation)."""
        return self.first.material.get("claim_subject", "")


def _is_evidence_observation(obs: Observation) -> bool:
    """Check if an observation is an evidence observation by its material structure."""
    mat = obs.material
    return all(k in mat for k in ("claim", "scope", "claim_subject",
                                   "supporting", "opposing", "evidence_state"))


def _extract_evidence_state(obs: Observation) -> Optional[EvidenceState]:
    """Extract EvidenceState from an evidence observation."""
    if not _is_evidence_observation(obs):
        return None
    state_str = obs.material.get("evidence_state")
    try:
        return EvidenceState(state_str)
    except ValueError:
        return None


def _same_claim_and_scope(obs1: Observation, obs2: Observation) -> bool:
    """Check if two evidence observations refer to the same claim and scope."""
    return (obs1.material.get("claim") == obs2.material.get("claim") and
            obs1.material.get("scope") == obs2.material.get("scope"))


def _incompatible_states(s1: EvidenceState, s2: EvidenceState) -> bool:
    """Check if two evidence states are logically incompatible."""
    # UNKNOWN is compatible with everything (absence of evidence)
    if s1 is EvidenceState.UNKNOWN or s2 is EvidenceState.UNKNOWN:
        return False
    # CONFLICT is incompatible with SUPPORT_ONLY and OPPOSITION_ONLY
    if s1 is EvidenceState.CONFLICT or s2 is EvidenceState.CONFLICT:
        return True
    # SUPPORT_ONLY and OPPOSITION_ONLY are incompatible with each other
    return (s1 is EvidenceState.SUPPORT_ONLY and s2 is EvidenceState.OPPOSITION_ONLY) or \
           (s1 is EvidenceState.OPPOSITION_ONLY and s2 is EvidenceState.SUPPORT_ONLY)


def detect_contradiction(obs1: Observation, obs2: Observation) -> Optional[Contradiction]:
    """Detect a contradiction between two observations.

    Returns a Contradiction if both observations are evidence observations
    referring to the same claim and scope with incompatible evidence states.
    Returns None otherwise.
    """
    if not _is_evidence_observation(obs1) or not _is_evidence_observation(obs2):
        return None

    if not _same_claim_and_scope(obs1, obs2):
        return None

    state1 = _extract_evidence_state(obs1)
    state2 = _extract_evidence_state(obs2)

    if state1 is None or state2 is None:
        return None

    if not _incompatible_states(state1, state2):
        return None

    return Contradiction(
        claim_fingerprint=obs1.material["claim"],
        scope=obs1.material["scope"],
        first=obs1,
        second=obs2,
        first_state=state1,
        second_state=state2,
    )
