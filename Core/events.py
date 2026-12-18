"""Shared state and event contracts for Fabrica Ultima.

Provides a minimal, pure-Python event bus and state store that all faculties
consume and produce through. No I/O, no external dependencies, no authority.
Clean consumers coordinate through observed events, not a control plane.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable
import uuid


class EventKind(Enum):
    """Canonical event kinds in the clean lifecycle."""
    OBSERVED = "observed"           # New observation recorded
    RECOVERED = "recovered"         # Historical capability/data recovered
    INDEXED = "indexed"             # Observation indexed by Librarian
    QUERIED = "queried"             # Knowledge query executed
    UNDERSTOOD = "understood"       # Semantic interpretation completed
    CHALLENGED = "challenged"       # Hypothesis challenged (Gadfly/Professor)
    SELECTED = "selected"           # Eligible work selected (PPD)
    QUALIFIED = "qualified"         # Successor qualified (tests/verification)
    APPLIED = "applied"             # Change applied through authorized interface
    VERIFIED = "verified"           # Independent cold readback confirmed
    RETAINED = "retained"           # Learning assimilated into contracts
    CONTINUED = "continued"         # Next frontier derived


@dataclass(frozen=True, slots=True)
class Event:
    """Immutable causal event in the clean lifecycle."""
    kind: EventKind
    subject: str
    payload: dict
    source_faculty: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    event_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    causal_parent: str | None = None

    def with_parent(self, parent_event_id: str) -> "Event":
        return Event(
            kind=self.kind,
            subject=self.subject,
            payload=self.payload,
            source_faculty=self.source_faculty,
            timestamp=self.timestamp,
            event_id=self.event_id,
            causal_parent=parent_event_id,
        )


class EventBus:
    """Minimal synchronous event bus. No persistence, no authority.

    Clean consumers subscribe to kinds they care about. Producers publish
    events through the bus. The bus does not decide eligibility, priority,
    or truth — it only delivers.
    """
    def __init__(self):
        self._subscribers: dict[EventKind, list[Callable[[Event], None]]] = {
            k: [] for k in EventKind
        }
        self._history: list[Event] = []

    def subscribe(self, kind: EventKind, handler: Callable[[Event], None]) -> None:
        self._subscribers[kind].append(handler)

    def publish(self, event: Event) -> None:
        self._history.append(event)
        for handler in self._subscribers[event.kind]:
            try:
                handler(event)
            except Exception:
                # Bus never blocks on handler failures; log if needed upstream
                pass

    def history(self, kind: EventKind | None = None, subject: str | None = None) -> list[Event]:
        result = self._history
        if kind:
            result = [e for e in result if e.kind == kind]
        if subject:
            result = [e for e in result if e.subject == subject]
        return result


@dataclass(frozen=True, slots=True)
class Capability:
    """A discoverable capability in the clean system."""
    name: str
    faculty: str
    input_contract: str  # Reference to semantic contract (e.g., "Observation")
    output_contract: str
    description: str
    version: str = "1.0.0"
    requires: tuple[str, ...] = ()
    provides: tuple[str, ...] = ()


class CapabilityRegistry:
    """Dynamic capability registry for clean faculty discovery.

    Faculties register their capabilities at import time. Consumers query
    the registry to find compatible producers. No central planner.
    """
    def __init__(self):
        self._capabilities: dict[str, Capability] = {}
        self._by_faculty: dict[str, list[Capability]] = {}

    def register(self, capability: Capability) -> None:
        key = f"{capability.faculty}.{capability.name}"
        self._capabilities[key] = capability
        self._by_faculty.setdefault(capability.faculty, []).append(capability)

    def get(self, faculty: str, name: str) -> Capability | None:
        return self._capabilities.get(f"{faculty}.{name}")

    def find_by_input(self, contract: str) -> list[Capability]:
        return [c for c in self._capabilities.values() if c.input_contract == contract]

    def find_by_output(self, contract: str) -> list[Capability]:
        return [c for c in self._capabilities.values() if c.output_contract == contract]

    def find_by_faculty(self, faculty: str) -> list[Capability]:
        return self._by_faculty.get(faculty, [])

    def all(self) -> list[Capability]:
        return list(self._capabilities.values())


# Global instances — single system, single bus, single registry
event_bus = EventBus()
capability_registry = CapabilityRegistry()
