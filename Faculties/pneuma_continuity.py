"""Pneuma continuity consumer: observes material changes without authority.

A Pneuma evaluation is a local observation of whether something materially
changed, not a permission, verdict, or trigger. It consumes the clean
semantic contract and produces a continuation signal for downstream
consumers to interpret.
"""
from dataclasses import dataclass
from Core.semantics import Observation, Change, compare


@dataclass(frozen=True, slots=True)
class Continuation:
    """Result of a Pneuma continuity observation."""
    change: Change
    evaluation_needed: bool
    previous_fingerprint: str | None
    current_fingerprint: str

    @property
    def material_fingerprint(self) -> str:
        """Alias for current_fingerprint for test compatibility."""
        return self.current_fingerprint


def observe(previous: Observation | None, current: Observation) -> Continuation:
    """Compare two observations for material continuity.

    Args:
        previous: The prior observation, or None for baseline
        current: The current observation

    Returns:
        Continuation with change classification and evaluation signal
    """
    if not isinstance(current, Observation):
        raise TypeError("Current observation required")
    if previous is not None and not isinstance(previous, Observation):
        raise TypeError("Previous observation must be Observation or None")

    ch = compare(previous, current)
    return Continuation(
        change=ch,
        evaluation_needed=ch != Change.UNCHANGED,
        previous_fingerprint=previous.material_fingerprint if previous else None,
        current_fingerprint=current.material_fingerprint,
    )
