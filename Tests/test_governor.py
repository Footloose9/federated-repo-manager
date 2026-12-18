"""Tests for Governor faculty."""
import unittest
from Core.events import Event, EventKind, EventBus
from Faculties.governor import Governor, PolicyDecision, create_governor


class TestGovernor(unittest.TestCase):
    """Governor contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.governor = create_governor(self.bus)

    def test_no_rules_allows_all(self):
        decision = self.governor.check("apply", {"subject": "test"})
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.severity, "none")

    def test_add_rule_allows(self):
        self.governor.add_rule(
            "test_rule",
            lambda ctx: ctx.get("approved", False),
            "Must be approved",
            severity="block"
        )
        decision = self.governor.check("apply", {"approved": True})
        self.assertTrue(decision.allowed)

    def test_add_rule_blocks(self):
        self.governor.add_rule(
            "test_rule",
            lambda ctx: ctx.get("approved", False),
            "Must be approved",
            severity="block"
        )
        decision = self.governor.check("apply", {"approved": False})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.rule_name, "test_rule")
        self.assertEqual(decision.severity, "block")

    def test_escalation_severity(self):
        self.governor.add_rule(
            "escalate_rule",
            lambda ctx: ctx.get("level", 0) >= 5,
            "Requires level 5+",
            severity="escalate"
        )
        decision = self.governor.check("apply", {"level": 3})
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.requires_escalation)

    def test_warn_severity(self):
        self.governor.add_rule(
            "warn_rule",
            lambda ctx: ctx.get("safe", True),
            "Should be safe",
            severity="warn"
        )
        decision = self.governor.check("apply", {"safe": False})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.severity, "warn")
        self.assertFalse(decision.requires_escalation)

    def test_check_batch(self):
        self.governor.add_rule(
            "rule1",
            lambda ctx: ctx.get("ok", False),
            "Must be ok",
            severity="block"
        )
        results = self.governor.check_batch([
            ("apply", {"ok": True}),
            ("apply", {"ok": False}),
        ])
        self.assertTrue(results[0].allowed)
        self.assertFalse(results[1].allowed)

    def test_event_emitted_on_block(self):
        self.governor.add_rule(
            "block_rule",
            lambda ctx: False,
            "Always blocks",
            severity="block"
        )
        self.governor.check("apply", {})
        events = self.bus.history(kind=EventKind.CHALLENGED)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].payload["rule"], "block_rule")
        self.assertEqual(events[0].payload["severity"], "block")

    def test_predicate_error_blocks_conservatively(self):
        self.governor.add_rule(
            "error_rule",
            lambda ctx: ctx["missing_key"],  # Will raise KeyError
            "Broken rule",
            severity="block"
        )
        decision = self.governor.check("apply", {})
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.requires_escalation)


if __name__ == "__main__":
    unittest.main()