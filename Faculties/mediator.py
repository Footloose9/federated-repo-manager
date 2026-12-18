"""Mediator — conflict resolution and consensus building.

Resolves conflicts between competing observations or proposals. Does not
decide truth — only facilitates resolution through structured process.
No authority to impose — only to mediate, propose, and track resolution.
"""
from dataclasses import dataclass
from typing import Any
from enum import Enum
from Core.events import Event, EventKind, EventBus


class ResolutionMethod(Enum):
    """Methods for resolving conflicts."""
    STRONGER_EVIDENCE = "stronger_evidence"
    LATEST_TIMESTAMP = "latest_timestamp"
    HUMAN_REVIEW = "human_review"
    CONSENSUS = "consensus"
    DEFER = "defer"


class ConflictStatus(Enum):
    """Status of a conflict resolution."""
    PENDING = "pending"
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    DEFERRED = "deferred"


@dataclass(frozen=True, slots=True)
class Conflict:
    """A conflict between observations or proposals."""
    conflict_id: str
    subject: str
    parties: list[str]  # Observation IDs or proposal IDs
    method: ResolutionMethod
    status: ConflictStatus = ConflictStatus.PENDING
    metadata: dict | None = None


@dataclass(frozen=True, slots=True)
class Resolution:
    """Result of a mediation."""
    conflict_id: str
    resolved: bool
    winning_party: str | None
    method_used: ResolutionMethod
    rationale: str
    requires_human: bool = False


class Mediator:
    """Conflict resolution faculty."""

    def __init__(self, event_bus: EventBus):
        self._bus = event_bus
        self._conflicts: dict[str, Conflict] = {}
        self._resolutions: dict[str, Resolution] = {}

    def register_conflict(self, conflict_id: str, subject: str,
                          parties: list[str], method: ResolutionMethod,
                          metadata: dict | None = None) -> Conflict:
        """Register a new conflict for mediation."""
        conflict = Conflict(conflict_id, subject, parties, method, ConflictStatus.PENDING, metadata)
        self._conflicts[conflict_id] = conflict
        return conflict

    def resolve(self, conflict_id: str, winning_party: str | None,
                rationale: str, requires_human: bool = False) -> Resolution:
        """Record a resolution for a conflict."""
        conflict = self._conflicts.get(conflict_id)
        if not conflict:
            raise ValueError(f"Conflict {conflict_id} not found")

        if conflict.status != ConflictStatus.PENDING:
            raise ValueError(f"Conflict {conflict_id} already {conflict.status.value}")

        resolution = Resolution(
            conflict_id=conflict_id,
            resolved=winning_party is not None,
            winning_party=winning_party,
            method_used=conflict.method,
            rationale=rationale,
            requires_human=requires_human,
        )
        self._resolutions[conflict_id] = resolution

        # Update conflict status
        new_status = ConflictStatus.RESOLVED if winning_party else ConflictStatus.DEFERRED
        if requires_human:
            new_status = ConflictStatus.ESCALATED

        updated_conflict = Conflict(
            conflict_id=conflict.conflict_id,
            subject=conflict.subject,
            parties=conflict.parties,
            method=conflict.method,
            status=new_status,
            metadata=conflict.metadata,
        )
        self._conflicts[conflict_id] = updated_conflict

        return resolution

    def escalate(self, conflict_id: str, reason: str) -> Resolution:
        """Escalate a conflict for human review."""
        return self.resolve(conflict_id, None, reason, requires_human=True)

    def get_conflict(self, conflict_id: str) -> Conflict | None:
        """Get conflict by ID."""
        return self._conflicts.get(conflict_id)

    def get_resolution(self, conflict_id: str) -> Resolution | None:
        """Get resolution by ID."""
        return self._resolutions.get(conflict_id)

    def pending_conflicts(self) -> list[Conflict]:
        """Get all pending conflicts."""
        return [c for c in self._conflicts.values() if c.status == ConflictStatus.PENDING]

    def conflicts_by_subject(self, subject: str) -> list[Conflict]:
        """Get all conflicts for a subject."""
        return [c for c in self._conflicts.values() if c.subject == subject]


def create_mediator(event_bus: EventBus) -> Mediator:
    """Factory for creating a Mediator instance."""
    return Mediator(event_bus)


__all__ = [
    "ResolutionMethod",
    "ConflictStatus",
    "Conflict",
    "Resolution",
    "Mediator",
    "create_mediator",
]
