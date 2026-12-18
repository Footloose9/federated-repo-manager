"""Tests for Ariadne faculty."""
import unittest
from Core.events import Event, EventKind, EventBus
from Faculties.ariadne import Ariadne, Lineage, Frontier, create_ariadne


class TestAriadne(unittest.TestCase):
    """Ariadne contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.ariadne = create_ariadne(self.bus)

    def test_trace_lineage(self):
        # Add some events
        e1 = Event(EventKind.OBSERVED, "sub1", {"a": 1}, "core")
        e2 = Event(EventKind.INDEXED, "sub1", {"b": 2}, "librarian")
        e3 = Event(EventKind.UNDERSTOOD, "sub1", {"c": 3}, "pneuma")
        self.bus.publish(e1)
        self.bus.publish(e2)
        self.bus.publish(e3)

        lineage = self.ariadne.trace_lineage("sub1")

        self.assertEqual(len(lineage.entries), 3)
        self.assertEqual(lineage.entries[0].kind, "observed")
        self.assertEqual(lineage.entries[1].kind, "indexed")
        self.assertEqual(lineage.entries[2].kind, "understood")

    def test_trace_lineage_empty(self):
        lineage = self.ariadne.trace_lineage("nonexistent")
        self.assertEqual(len(lineage.entries), 0)

    def test_derive_frontier(self):
        e1 = Event(EventKind.RETAINED, "fp1", {"x": 1}, "scm_slm", event_id="evt1")
        e2 = Event(EventKind.RETAINED, "fp2", {"x": 2}, "scm_slm", event_id="evt2")
        e3 = Event(EventKind.RETAINED, "fp1", {"x": 3}, "scm_slm", event_id="evt3")  # duplicate
        self.bus.publish(e1)
        self.bus.publish(e2)
        self.bus.publish(e3)

        frontier = self.ariadne.derive_frontier([e1, e2, e3], limit=5)

        self.assertEqual(frontier.subjects, ["fp1", "fp2"])
        self.assertEqual(frontier.derived_from, ["evt1", "evt2", "evt3"])

    def test_derive_frontier_limit(self):
        events = [
            Event(EventKind.RETAINED, f"fp{i}", {}, "scm_slm", event_id=f"evt{i}")
            for i in range(10)
        ]
        frontier = self.ariadne.derive_frontier(events, limit=3)
        self.assertEqual(len(frontier.subjects), 3)

    def test_derive_frontier_event_published(self):
        e1 = Event(EventKind.RETAINED, "fp1", {}, "scm_slm")
        self.bus.publish(e1)

        self.ariadne.derive_frontier([e1])

        events = self.bus.history(kind=EventKind.CONTINUED)
        self.assertEqual(len(events), 1)
        self.assertIn("next_subjects", events[0].payload)


if __name__ == "__main__":
    unittest.main()
