"""Contradiction resolution strategies.

Provides pure functions for resolving detected contradictions.
No new authority, registry, or scheduler.
"""

from dataclasses import dataclass
from typing import Optional, Literal
from Core.semantics import EvidenceState, Observation
from .contradiction import Contradiction
from .learning import LearningStep


@dataclass(frozen=True, slots=True)
class Resolution:
    """A resolution of a contradiction."""
    contradiction: Contradiction
    strategy: Literal["prefer_latest", "prefer_stronger", "require_human", "mark_unresolved"]
    resolved_state: EvidenceState
    rationale: str

    @property
    def is_definitive(self) -> bool:
        """True if the resolution produces a definitive evidence state."""
        return self.resolved_state is not EvidenceState.UNKNOWN and                self.strategy != "mark_unresolved"


def resolve(contradiction: Contradiction,
            strategy: Literal["prefer_latest", "prefer_stronger",
                              "require_human", "mark_unresolved"] = "mark_unresolved",
            *, latest_first: bool = True) -> Resolution:
    """Resolve a contradiction using the specified strategy.

    Args:
        contradiction: The contradiction to resolve.
        strategy: Resolution strategy.
            - "prefer_latest": Use the state from the later observation.
            - "prefer_stronger": Prefer CONFLICT > SUPPORT_ONLY/OPPOSITION_ONLY > UNKNOWN.
            - "require_human": Return UNRESOLVED, requires human intervention.
            - "mark_unresolved": Return CONFLICT as the resolved state (default).
        latest_first: If True, contradiction.first is the later observation.
                      If False, contradiction.second is the later observation.

    Returns:
        A Resolution with the resolved state and rationale.
    """
    if strategy == "prefer_latest":
        if latest_first:
            resolved_state = contradiction.first_state
            rationale = "Preferred latest observation (first)"
        else:
            resolved_state = contradiction.second_state
            rationale = "Preferred latest observation (second)"

    elif strategy == "prefer_stronger":
        # Order of strength: CONFLICT > SUPPORT_ONLY/OPPOSITION_ONLY > UNKNOWN
        strength = {
            EvidenceState.UNKNOWN: 0,
            EvidenceState.SUPPORT_ONLY: 1,
            EvidenceState.OPPOSITION_ONLY: 1,
            EvidenceState.CONFLICT: 2,
        }
        if strength[contradiction.first_state] >= strength[contradiction.second_state]:
            resolved_state = contradiction.first_state
            rationale = "Preferred stronger evidence state (first)"
        else:
            resolved_state = contradiction.second_state
            rationale = "Preferred stronger evidence state (second)"

    elif strategy == "require_human":
        resolved_state = EvidenceState.UNKNOWN
        rationale = "Human intervention required; marked unresolved"

    else:  # "mark_unresolved"
        resolved_state = EvidenceState.CONFLICT
        rationale = "Marked as unresolved conflict"

    return Resolution(
        contradiction=contradiction,
        strategy=strategy,
        resolved_state=resolved_state,
        rationale=rationale,
    )


def resolve_learning_step(step: LearningStep,
                          strategy: Literal["prefer_latest", "prefer_stronger",
                                            "require_human", "mark_unresolved"] = "mark_unresolved") -> Optional[Resolution]:
    """Resolve a contradiction detected in a learning step."""
    if step.contradiction is None:
        return None
    return resolve(step.contradiction, strategy)
