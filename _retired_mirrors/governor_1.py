"""Governor — policy enforcement and workflow orchestration.

Enforces policy constraints on work flow. Does not execute work — only
validates that proposed actions comply with policy. No authority to
execute — only to permit, defer, or require escalation.
"""
from dataclasses import dataclass
from typing import Any, Callable
from Core.events import Event, EventKind, EventBus


@dataclass(frozen=True, slots=True)
class PolicyRule:
    """A single policy rule."""
    name: str
    predicate: Callable[[dict], bool]  # Returns True if allowed
    description: str
    severity: str  # "block", "warn", "escalate"


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    """Result of a policy check."""
    allowed: bool
    rule_name: str
    reason: str
    severity: str
    requires_escalation: bool = False


class Governor:
    """Policy enforcement faculty."""

    def __init__(self, event_bus: EventBus):
        self._bus = event_bus
        self._rules: list[PolicyRule] = []

    def add_rule(self, name: str, predicate: Callable[[dict], bool],
                 description: str, severity: str = "block") -> None:
        """Add a policy rule."""
        self._rules.append(PolicyRule(name, predicate, description, severity))

    def check(self, action_type: str, context: dict) -> PolicyDecision:
        """Check if an action is permitted under current policy."""
        for rule in self._rules:
            try:
                if not rule.predicate(context):
                    decision = PolicyDecision(
                        allowed=False,
                        rule_name=rule.name,
                        reason=rule.description,
                        severity=rule.severity,
                        requires_escalation=(rule.severity == "escalate"),
                    )
                    self._bus.publish(Event(
                        EventKind.CHALLENGED, action_type,
                        {"rule": rule.name, "reason": rule.description, "context": context, "severity": rule.severity},
                        "governor"
                    ))
                    return decision
            except Exception as e:
                # Predicate error = conservative block
                return PolicyDecision(
                    allowed=False,
                    rule_name=rule.name,
                    reason=f"Policy predicate error: {e}",
                    severity="block",
                    requires_escalation=True,
                )

        # All rules passed
        return PolicyDecision(
            allowed=True,
            rule_name="all",
            reason="All policy rules passed",
            severity="none",
        )

    def check_batch(self, actions: list[tuple[str, dict]]) -> list[PolicyDecision]:
        """Check multiple actions."""
        return [self.check(action_type, context) for action_type, context in actions]


def create_governor(event_bus: EventBus) -> Governor:
    """Factory for creating a Governor instance."""
    return Governor(event_bus)


__all__ = [
    "PolicyRule",
    "PolicyDecision",
    "Governor",
    "create_governor",
]
