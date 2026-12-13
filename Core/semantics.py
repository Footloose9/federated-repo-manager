"""Clean semantic observation contract, independent of historical schemas.

An observation records a producer's assertion, not established truth or
authorization. The producer defines which observed values are material.
Provenance and reporting are separate from those values. Fingerprints
describe content; they neither establish identity nor confer permission.
"""
from dataclasses import dataclass
from enum import Enum
import hashlib
import json
import math


def _validate_json(value):
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is list:
        for item in value:
            _validate_json(item)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise TypeError("Observation keys must be strings")
            _validate_json(item)
        return
    raise TypeError("Observation value is not finite JSON data")


def _snapshot(value):
    if type(value) is not dict:
        raise TypeError("Observation content must be a JSON object")
    _validate_json(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True, slots=True, init=False)
class Observation:
    """Immutable assertion about one subject under a clean producer contract."""

    subject: str
    source: str | None
    _material: str
    _reporting: str

    def __init__(self, subject, material, *, source=None, reporting=None):
        if type(subject) is not str or not subject.strip():
            raise ValueError("A subject must be explicitly identified")
        if source is not None and type(source) is not str:
            raise TypeError("Source is a reference or unknown (None)")
        object.__setattr__(self, "subject", subject)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "_material", _snapshot(material))
        object.__setattr__(self, "_reporting", _snapshot({} if reporting is None else reporting))

    @property
    def material(self):
        return json.loads(self._material)

    @property
    def reporting(self):
        return json.loads(self._reporting)

    @property
    def material_fingerprint(self):
        content = _snapshot({"subject": self.subject, "material": self.material})
        return hashlib.sha256(content.encode("utf-8")).hexdigest()


class Change(Enum):
    BASELINE = "baseline"
    CHANGED = "changed"
    UNCHANGED = "unchanged"


def compare(previous: Observation | None, current: Observation) -> Change:
    """Compare material assertions, not source labels, clocks or reporting.

    A first observation is a baseline, not evidence of a prior change.
    Equality here is exact typed JSON equality. Domain-specific semantic
    equivalence belongs in the producer contract, not a generic heuristic.
    """
    if not isinstance(current, Observation):
        raise TypeError("Current observation required")
    if previous is None:
        return Change.BASELINE
    if not isinstance(previous, Observation):
        raise TypeError("Previous observation required")
    if previous.subject != current.subject:
        raise ValueError("Observations describe different subjects")
    return Change.UNCHANGED if previous._material == current._material else Change.CHANGED
