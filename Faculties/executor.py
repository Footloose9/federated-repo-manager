"""Executor — authorized change application.

Applies changes through the authorized interface. Does not decide what
changes to apply — only executes authorized transactions. Consumes
Core.semantics contracts and the event bus.
"""
from dataclasses import dataclass
from typing import Any, Callable
from Core.events import Event, EventKind, EventBus


@dataclass(frozen=True, slots=True)
class Transaction:
    """A change transaction."""
    subject: str
    change_type: str  # "create", "update", "delete", "custom"
    payload: dict
    metadata: dict | None = None


@dataclass(frozen=True, slots=True)
class ApplyResult:
    """Result of applying a change."""
    subject: str
    success: bool
    transaction: Transaction
    result: dict | None = None
    error: str | None = None


class Executor:
    """Authorized change application faculty."""

    def __init__(self, event_bus: EventBus, writer: Callable[[Transaction], dict] | None = None):
        self._bus = event_bus
        self._writer = writer or (lambda t: {"success": True})

    def set_writer(self, writer: Callable[[Transaction], dict]) -> None:
        """Set the function to write/apply changes."""
        self._writer = writer

    def apply(self, transaction: Transaction) -> ApplyResult:
        """Apply a transaction."""
        try:
            result = self._writer(transaction)
            success = result.get("success", True) if isinstance(result, dict) else True

            apply_result = ApplyResult(
                subject=transaction.subject,
                success=success,
                transaction=transaction,
                result=result if success else None,
                error=None if success else str(result),
            )
        except Exception as e:
            apply_result = ApplyResult(
                subject=transaction.subject,
                success=False,
                transaction=transaction,
                result=None,
                error=str(e),
            )

        # Emit event
        evt = Event(
            kind=EventKind.APPLIED,
            subject=transaction.subject,
            payload={
                "change_type": transaction.change_type,
                "payload": transaction.payload,
                "success": apply_result.success,
                "result": apply_result.result,
                "error": apply_result.error,
            },
            source_faculty="executor",
        )
        self._bus.publish(evt)

        return apply_result

    def apply_batch(self, transactions: list[Transaction]) -> list[ApplyResult]:
        """Apply multiple transactions."""
        return [self.apply(t) for t in transactions]


def create_executor(event_bus: EventBus, writer: Callable[[Transaction], dict] | None = None) -> Executor:
    """Factory for creating an Executor instance."""
    return Executor(event_bus, writer)


__all__ = [
    "Transaction",
    "ApplyResult",
    "Executor",
    "create_executor",
]
