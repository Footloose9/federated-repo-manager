"""Pneuma consumes the clean semantic observation contract.

Classify material continuity without dispatching work or granting permission.
No legacy frames, source pins, historical schemas, timer or scheduler.
"""
from dataclasses import dataclass
from Core.semantics import Change, Observation, compare


@dataclass(frozen=True, slots=True)
class Continuity:
    change: Change
    material_fingerprint: str

    @property
    def evaluation_needed(self):
        return self.change is not Change.UNCHANGED


def observe(previous: Observation | None, current: Observation) -> Continuity:
    return Continuity(compare(previous, current), current.material_fingerprint)
