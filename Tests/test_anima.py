"""Tests for Anima faculty."""
import unittest
from Core.events import Event, EventKind, EventBus
from Faculties.anima import Anima, SessionState, ContinuityResult, create_anima


class TestAnima(unittest.TestCase):
    """Anima contract tests."""

    def setUp(self):
        self.bus = EventBus()
        self.anima = create_anima(self.bus)

    def test_snapshot(self):
        e1 = Event(EventKind.OBSERVED, "sub1", {"a": 1}, "core")
        e2 = Event(EventKind.INDEXED, "sub1", {"b": 2}, "librarian")
        self.bus.publish(e1)
        self.bus.publish(e2)

        state = self.anima.snapshot("session1", {"version": "1.0"})

        self.assertEqual(state.session_id, "session1")
        self.assertEqual(len(state.events), 2)
        self.assertEqual(state.metadata["version"], "1.0")
        self.assertEqual(state.events[0]["subject"], "sub1")

    def test_snapshot_empty(self):
        state = self.anima.snapshot("empty")
        self.assertEqual(len(state.events), 0)
        self.assertEqual(state.metadata, {})

    def test_restore(self):
        e1 = Event(EventKind.OBSERVED, "sub1", {"a": 1}, "core", event_id="evt1")
        e2 = Event(EventKind.INDEXED, "sub1", {"b": 2}, "librarian", event_id="evt2")
        # Add to bus first so we can snapshot
        self.bus.publish(e1)
        self.bus.publish(e2)

        state = self.anima.snapshot("session1")
        # Create new bus for restore
        new_bus = EventBus()
        new_anima = create_anima(new_bus)

        result = new_anima.restore(state)

        self.assertTrue(result.success)
        self.assertEqual(result.restored_events, 2)
        self.assertEqual(len(new_bus.history()), 2)

    def test_restore_error_handling(self):
        # Create a state with invalid event kind
        state = SessionState(
            session_id="bad",
            events=[{"event_id": "evt1", "kind": "invalid_kind", "subject": "s",
                     "payload": {}, "timestamp": "2024-01-01", "source_faculty": "test"}],
            metadata={},
            timestamp="2024-01-01",
        )
        result = self.anima.restore(state)
        self.assertFalse(result.success)
        self.assertIsNotNone(result.error)

    def test_continue_from(self):
        e1 = Event(EventKind.OBSERVED, "sub1", {"a": 1}, "core")
        self.bus.publish(e1)

        state = self.anima.snapshot("session1")

        def loader(sid):
            return state

        # Clear and restore using new bus
        new_bus = EventBus()
        new_anima = create_anima(new_bus)
        result = new_anima.continue_from("session1", loader)

        self.assertTrue(result.success)
        self.assertEqual(len(new_bus.history()), 1)


if __name__ == "__main__":
    unittest.main()