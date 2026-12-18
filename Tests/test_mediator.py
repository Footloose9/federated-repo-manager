"""Tests for Mediator faculty."""
import unittest
from Core.events import Event, EventKind, EventBus
from Faculties.mediator import (
    Mediator, Conflict, Resolution, ResolutionMethod, ConflictStatus, create_mediator
)


class TestMediator(unittest.TestCase):
    """Mediator contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.mediator = create_mediator(self.bus)

    def test_register_conflict(self):
        conflict = self.mediator.register_conflict(
            "conflict1", "subject1", ["party1", "party2"], ResolutionMethod.STRONGER_EVIDENCE
        )
        self.assertEqual(conflict.conflict_id, "conflict1")
        self.assertEqual(conflict.subject, "subject1")
        self.assertEqual(conflict.parties, ["party1", "party2"])
        self.assertEqual(conflict.method, ResolutionMethod.STRONGER_EVIDENCE)
        self.assertEqual(conflict.status, ConflictStatus.PENDING)

    def test_resolve_with_winner(self):
        self.mediator.register_conflict(
            "conflict1", "subject1", ["party1", "party2"], ResolutionMethod.CONSENSUS
        )
        resolution = self.mediator.resolve("conflict1", "party1", "Party 1 has stronger evidence")
        self.assertTrue(resolution.resolved)
        self.assertEqual(resolution.winning_party, "party1")
        self.assertEqual(resolution.method_used, ResolutionMethod.CONSENSUS)
        self.assertFalse(resolution.requires_human)

        conflict = self.mediator.get_conflict("conflict1")
        self.assertEqual(conflict.status, ConflictStatus.RESOLVED)

    def test_resolve_deferred(self):
        self.mediator.register_conflict(
            "conflict1", "subject1", ["party1", "party2"], ResolutionMethod.DEFER
        )
        resolution = self.mediator.resolve("conflict1", None, "Insufficient evidence")
        self.assertFalse(resolution.resolved)
        self.assertIsNone(resolution.winning_party)

        conflict = self.mediator.get_conflict("conflict1")
        self.assertEqual(conflict.status, ConflictStatus.DEFERRED)

    def test_escalate(self):
        self.mediator.register_conflict(
            "conflict1", "subject1", ["party1", "party2"], ResolutionMethod.HUMAN_REVIEW
        )
        resolution = self.mediator.escalate("conflict1", "Requires human judgment")
        self.assertFalse(resolution.resolved)
        self.assertTrue(resolution.requires_human)

        conflict = self.mediator.get_conflict("conflict1")
        self.assertEqual(conflict.status, ConflictStatus.ESCALATED)

    def test_resolve_already_resolved_fails(self):
        self.mediator.register_conflict(
            "conflict1", "subject1", ["party1", "party2"], ResolutionMethod.CONSENSUS
        )
        self.mediator.resolve("conflict1", "party1", "Done")
        with self.assertRaises(ValueError):
            self.mediator.resolve("conflict1", "party2", "Again")

    def test_resolve_nonexistent_fails(self):
        with self.assertRaises(ValueError):
            self.mediator.resolve("nonexistent", "party1", "Test")

    def test_get_conflict(self):
        self.mediator.register_conflict(
            "conflict1", "subject1", ["party1", "party2"], ResolutionMethod.CONSENSUS
        )
        conflict = self.mediator.get_conflict("conflict1")
        self.assertIsNotNone(conflict)
        self.assertEqual(conflict.conflict_id, "conflict1")

        # Non-existent
        self.assertIsNone(self.mediator.get_conflict("nonexistent"))

    def test_get_resolution(self):
        self.mediator.register_conflict(
            "conflict1", "subject1", ["party1", "party2"], ResolutionMethod.CONSENSUS
        )
        self.mediator.resolve("conflict1", "party1", "Test")
        resolution = self.mediator.get_resolution("conflict1")
        self.assertIsNotNone(resolution)
        self.assertEqual(resolution.conflict_id, "conflict1")

    def test_pending_conflicts(self):
        self.mediator.register_conflict("c1", "s1", ["p1"], ResolutionMethod.CONSENSUS)
        self.mediator.register_conflict("c2", "s2", ["p2"], ResolutionMethod.CONSENSUS)
        self.mediator.resolve("c1", "p1", "Done")

        pending = self.mediator.pending_conflicts()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].conflict_id, "c2")

    def test_conflicts_by_subject(self):
        self.mediator.register_conflict("c1", "subject1", ["p1"], ResolutionMethod.CONSENSUS)
        self.mediator.register_conflict("c2", "subject1", ["p2"], ResolutionMethod.CONSENSUS)
        self.mediator.register_conflict("c3", "subject2", ["p3"], ResolutionMethod.CONSENSUS)

        conflicts = self.mediator.conflicts_by_subject("subject1")
        self.assertEqual(len(conflicts), 2)
        self.assertEqual({c.conflict_id for c in conflicts}, {"c1", "c2"})


if __name__ == "__main__":
    unittest.main()
