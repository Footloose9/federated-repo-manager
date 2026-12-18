"""Cyclops — independent cold readback verification.

Verifies applied changes by reading back the actual state and comparing
against expected outcomes. No authority to apply changes — only to verify.
Consumes Core.semantics contracts and the event bus.
"""
from dataclasses import dataclass
from typing import Any, Callable
from Core.events import Event, EventKind, EventBus


@dataclass(frozen=True, slots=True)
class VerificationResult:
    """Result of a verification."""
    subject: str
    expected: dict
    actual: dict
    verified: bool
    details: dict | None = None


class Cyclops:
    """Independent cold readback verification faculty."""

    def __init__(self, event_bus: EventBus, reader: Callable[[str], dict] | None = None):
        self._bus = event_bus
        self._reader = reader or (lambda _: {})  # Default no-op reader

    def set_reader(self, reader: Callable[[str], dict]) -> None:
        """Set the function to read actual state for a subject."""
        self._reader = reader

    def verify(self, subject: str, expected: dict) -> VerificationResult:
        """Verify that actual state matches expected state."""
        actual = self._reader(subject)

        verified = expected == actual
        details = {"mismatch_keys": []} if not verified else None

        if not verified:
            all_keys = set(expected.keys()) | set(actual.keys())
            for k in all_keys:
                if expected.get(k) != actual.get(k):
                    details["mismatch_keys"].append({
                        "key": k,
                        "expected": expected.get(k),
                        "actual": actual.get(k),
                    })

        result = VerificationResult(
            subject=subject,
            expected=expected,
            actual=actual,
            verified=verified,
            details=details,
        )

        # Emit event
        evt = Event(
            kind=EventKind.VERIFIED,
            subject=subject,
            payload={
                "expected": expected,
                "actual": actual,
                "verified": verified,
                "details": details,
            },
            source_faculty="cyclops",
        )
        self._bus.publish(evt)

        return result

    def verify_with_transform(self, subject: str, expected: dict,
                              transform: Callable[[dict], dict]) -> VerificationResult:
        """Verify with a transformation applied to actual before comparison."""
        actual = self._reader(subject)
        actual_transformed = transform(actual)

        verified = expected == actual_transformed
        details = {"mismatch_keys": []} if not verified else None

        if not verified:
            all_keys = set(expected.keys()) | set(actual_transformed.keys())
            for k in all_keys:
                if expected.get(k) != actual_transformed.get(k):
                    details["mismatch_keys"].append({
                        "key": k,
                        "expected": expected.get(k),
                        "actual": actual_transformed.get(k),
                    })

        result = VerificationResult(
            subject=subject,
            expected=expected,
            actual=actual_transformed,
            verified=verified,
            details=details,
        )

        evt = Event(
            kind=EventKind.VERIFIED,
            subject=subject,
            payload={
                "expected": expected,
                "actual": actual_transformed,
                "verified": verified,
                "details": details,
                "raw_actual": actual,
            },
            source_faculty="cyclops",
        )
        self._bus.publish(evt)

        return result


def create_cyclops(event_bus: EventBus, reader: Callable[[str], dict] | None = None) -> Cyclops:
    """Factory for creating a Cyclops instance."""
    return Cyclops(event_bus, reader)


__all__ = [
    "VerificationResult",
    "Cyclops",
    "create_cyclops",
]
