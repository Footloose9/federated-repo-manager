"""Learning from evidence state transitions.

Manages semantic learning when evidence states change for the same claim.
No new authority, registry, or scheduler.
"""

from dataclasses import dataclass
from typing import Optional
from Core.semantics import EvidenceState, Observation
from .contradiction import Contradiction, detect_contradiction


@dataclass(frozen=True, slots=True)
class LearningStep:
    """A learning step from an evidence state transition."""
    claim_fingerprint: str
    scope: dict
    claim_subject: str
    previous_state: EvidenceState
    current_state: EvidenceState
    transition_type: str  # "escalation", "de-escalation", "contradiction", "confirmation", "baseline"
    contradiction: Optional[Contradiction] = None

    @property
    def is_escalation(self) -> bool:
        """True if evidence moved toward stronger conflict."""
        order = [EvidenceState.UNKNOWN,
                 EvidenceState.SUPPORT_ONLY,
                 EvidenceState.OPPOSITION_ONLY,
                 EvidenceState.CONFLICT]
        return order.index(self.current_state) > order.index(self.previous_state)

    @property
    def is_de_escalation(self) -> bool:
        """True if evidence moved away from conflict."""
        order = [EvidenceState.UNKNOWN,
                 EvidenceState.SUPPORT_ONLY,
                 EvidenceState.OPPOSITION_ONLY,
                 EvidenceState.CONFLICT]
        return order.index(self.current_state) < order.index(self.previous_state)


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


def _classify_transition(prev: EvidenceState, curr: EvidenceState) -> str:
    """Classify the type of evidence state transition."""
    if prev is EvidenceState.UNKNOWN:
        return "baseline"
    if curr is EvidenceState.UNKNOWN:
        return "de-escalation"  # loss of evidence
    if prev is curr:
        return "confirmation"
    if prev is EvidenceState.CONFLICT:
        return "de-escalation"
    if curr is EvidenceState.CONFLICT:
        return "escalation"
    # SUPPORT_ONLY <-> OPPOSITION_ONLY transitions are contradictions
    if (prev is EvidenceState.SUPPORT_ONLY and curr is EvidenceState.OPPOSITION_ONLY) or \
       (prev is EvidenceState.OPPOSITION_ONLY and curr is EvidenceState.SUPPORT_ONLY):
        return "contradiction"
    # Same polarity, different reference sets = confirmation (or minor change)
    return "confirmation"


def learn_from_transition(previous: Observation | None,
                          current: Observation) -> Optional[LearningStep]:
    """Learn from an evidence state transition.

    Returns a LearningStep if both observations are evidence observations
    for the same claim and scope. Returns None otherwise.
    """
    if not _is_evidence_observation(current):
        return None

    if previous is None:
        curr_state = _extract_evidence_state(current)
        if curr_state is None:
            return None
        return LearningStep(
            claim_fingerprint=current.material["claim"],
            scope=current.material["scope"],
            claim_subject=current.material["claim_subject"],
            previous_state=EvidenceState.UNKNOWN,
            current_state=curr_state,
            transition_type="baseline",
        )

    if not _is_evidence_observation(previous):
        return None

    if current.material.get("claim") != previous.material.get("claim") or \
       current.material.get("scope") != previous.material.get("scope"):
        return None

    prev_state = _extract_evidence_state(previous)
    curr_state = _extract_evidence_state(current)

    if prev_state is None or curr_state is None:
        return None

    transition_type = _classify_transition(prev_state, curr_state)

    contradiction = None
    if transition_type == "contradiction":
        contradiction = detect_contradiction(previous, current)

    return LearningStep(
        claim_fingerprint=current.material["claim"],
        scope=current.material["scope"],
        claim_subject=current.material["claim_subject"],
        previous_state=prev_state,
        current_state=curr_state,
        transition_type=transition_type,
        contradiction=contradiction,
    )
